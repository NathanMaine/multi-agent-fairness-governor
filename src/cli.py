"""CLI entry point for the Multi-Agent Fairness Governor.

Usage::

    python -m src.cli allocate \\
        --tasks fixtures/tasks.json \\
        --agents fixtures/agents.json \\
        --policy fixtures/policy.json \\
        [--log evidence.jsonl] \\
        [--carry-over] \\
        [--out allocation.json]
"""

import json
import os
import sys
from contextlib import nullcontext
from dataclasses import asdict, replace
from typing import List, Optional

import click

from src.allocator import allocate as run_allocation
from src.evidence import append_evidence, build_evidence_entry, run_digest
from src.loader import load_agents, load_policy, load_tasks
from src.memory import LockError, lock, lock_path, read_history, remember
from src.metrics import compute_metrics
from src.models import Agent, PolicyConfig, Task


def _error(message: str) -> click.ClickException:
    """Build a CLI error that always fits on one line."""
    return click.ClickException(" ".join(message.splitlines()))


def _same_file(first: str, second: str) -> bool:
    """True if both paths name one regular file, or would once it is created.

    Devices and pipes are left alone, so both outputs can go to the null device.
    """
    if os.path.exists(first) and os.path.exists(second):
        return os.path.isfile(first) and os.path.samefile(first, second)
    return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def _first_ten(items: List[str], separator: str) -> str:
    """Join at most ten items and say how many were left out."""
    text = separator.join(items[:10])
    if len(items) > 10:
        text += f"{separator}and {len(items) - 10} more"
    return text


@click.group()
def cli() -> None:
    """Multi-Agent Fairness Governor -- deterministic task allocation with fairness metrics."""


@cli.command()
@click.option("--tasks", required=True, type=click.Path(exists=True), help="Path to tasks JSON/YAML file.")
@click.option("--agents", required=True, type=click.Path(exists=True), help="Path to agents JSON/YAML file.")
@click.option("--policy", required=True, type=click.Path(exists=True), help="Path to policy config JSON/YAML file.")
@click.option("--log", default=None, type=click.Path(), help="Path to evidence log file (JSONL, append-only).")
@click.option("--out", default=None, type=click.Path(), help="Path to write allocation output JSON.")
@click.option("--carry-over", is_flag=True, help="Remember what each agent is owed, using --log.")
def allocate(
    tasks: str, agents: str, policy: str, log: Optional[str], out: Optional[str], carry_over: bool
) -> None:
    """Allocate tasks to agents using the configured policy and report fairness metrics."""
    # A written file must not replace an input or the evidence log of the same run.
    used = [("--tasks", tasks), ("--agents", agents), ("--policy", policy)]
    for option, target in (("--out", out), ("--log", log)):
        if not target:
            continue
        for other, path in used:
            if _same_file(target, path):
                raise click.UsageError(f"{option} and {other} name the same file; nothing was written.")
        used.append((option, target))

    if carry_over:
        if not log:
            raise click.UsageError("--carry-over needs --log; nothing was written.")
        if os.path.exists(log) and not os.path.isfile(log):
            raise click.UsageError("--carry-over needs --log to be a regular file; nothing was written.")
        for option, target in used:
            if _same_file(target, lock_path(log)):
                raise click.UsageError(f"{option} names the lock file of --log; nothing was written.")

    # Load inputs. Nothing is written until all three are valid.
    try:
        task_list = load_tasks(tasks)
        agent_list = load_agents(agents)
        policy_cfg = load_policy(policy)
    except (ValueError, OSError, ImportError) as exc:
        raise _error(str(exc)) from exc

    # The lock is held from reading the balances until the new ones are recorded.
    try:
        with lock(log) if carry_over and log else nullcontext():
            # A file system that ignores letter case shows this clash only once the lock exists.
            if carry_over and log and out and _same_file(out, lock_path(log)):
                raise click.UsageError("--out names the lock file of --log; nothing was written.")
            _run(task_list, agent_list, policy_cfg, log, out, carry_over)
    except LockError as exc:
        raise _error(str(exc)) from exc


def _run(
    task_list: List[Task],
    agent_list: List[Agent],
    policy_cfg: PolicyConfig,
    log: Optional[str],
    out: Optional[str],
    carry_over: bool,
) -> None:
    """Allocate, report and record one run."""
    history = None
    if carry_over and log:
        try:
            history = read_history(log)
        except (ValueError, OSError) as exc:
            raise _error(str(exc)) from exc

    # Run allocation.
    decisions, unassigned = run_allocation(
        task_list, agent_list, policy_cfg, history.balances if history else None
    )

    # Compute metrics.
    metrics = compute_metrics(decisions, agent_list, policy_cfg, unassigned)
    rows = [asdict(row) for row in metrics.agents]
    memory = None
    if history:
        memory = remember(history, agent_list, metrics, policy_cfg.max_skew_ratio)
        metrics = replace(metrics, fairness_label=memory.label)
        rows = [dict(row, **extra) for row, extra in zip(rows, memory.rows)]

    # Build output payload.
    allocation_output = [
        {"task_id": d.task_id, "agent_id": d.agent_id} for d in decisions
    ]

    metrics_output = {
        "task_count_per_agent": metrics.task_count_per_agent,
        "max_tasks": metrics.max_tasks,
        "min_tasks": metrics.min_tasks,
        "skew_ratio": metrics.skew_ratio,
        "weighted_skew_ratio": metrics.weighted_skew_ratio,
        "excess_skew_ratio": metrics.excess_skew_ratio,
        "fairness_label": metrics.fairness_label,
        "agents": rows,
    }
    if history:
        metrics_output["runs_remembered"] = history.runs
    if metrics.unassigned_tasks:
        metrics_output["unassigned_tasks"] = metrics.unassigned_tasks

    digest = run_digest(
        policy_cfg, task_list, agent_list, decisions, history.balances if history else None
    )
    result = {
        "run_digest": digest,
        "allocation": allocation_output,
        "metrics": metrics_output,
    }

    result_json = json.dumps(result, indent=2)

    # Write to file or stdout.
    if out:
        try:
            with open(out, "w", encoding="utf-8") as f:
                f.write(result_json + "\n")
        except OSError as exc:
            raise _error(f"Could not write allocation output to {out}: {exc}") from exc
        click.echo(f"Allocation written to {out}")
    else:
        click.echo(result_json)

    # Append evidence log if requested.
    if log:
        entry = build_evidence_entry(
            policy_cfg, len(task_list), len(agent_list), metrics,
            run_digest=digest, tasks=task_list, decisions=decisions, agent_rows=rows,
            balances_before=history.balances if history else None,
            balances_after=memory.balances_after if memory else None,
        )
        try:
            append_evidence(entry, log)
        except OSError as exc:
            forgotten = " This run is not remembered." if carry_over else ""
            raise _error(
                f"Allocation output was already produced, but evidence was not recorded in {log}: "
                f"{exc}{forgotten}"
            ) from exc
        click.echo(f"Evidence appended to {log}", err=True)

    # Print a short human-readable summary to stderr.
    click.echo(
        f"\nSummary: {len(decisions)} of {len(task_list)} tasks allocated to {len(agent_list)} agents "
        f"(strategy={policy_cfg.strategy}, fairness={metrics.fairness_label}, "
        f"skew={metrics.skew_ratio}, weighted_skew={metrics.weighted_skew_ratio}, "
        f"excess_skew={metrics.excess_skew_ratio})",
        err=True,
    )

    if history and not history.runs:
        click.echo(f"Carry-over: no earlier carry-over runs in {log}, starting from zero", err=True)

    if memory and memory.behind:
        behind = [
            f"{agent!r} share by weight {round(by_weight, 2):.15g}, "
            f"after limits {round(after, 2):.15g} over {runs} runs"
            for agent, by_weight, after, runs in memory.behind
        ]
        click.echo(f"Falling behind: {_first_ten(behind, '; ')}", err=True)

    if metrics.fairness_label != "balanced":
        # Ids are quoted so that one holding a newline cannot start a new line.
        # Whoever took extra work comes first, so a cut list still names them.
        off_share = [
            f"{row.agent_id!r} got {row.assigned}, "
            f"share by weight {round(row.weight_share, 2):.15g}"
            for row in sorted(metrics.agents, key=lambda row: row.result != "above_share")
            if row.result != "on_share"
        ]
        full = [f"{row.agent_id!r} ({row.capacity})" for row in metrics.agents if row.at_capacity]
        if off_share:
            click.echo(f"Off share: {_first_ten(off_share, '; ')}", err=True)
        if full:
            click.echo(f"At capacity: {_first_ten(full, ', ')}", err=True)

    if unassigned:
        click.echo(f"Warning: {len(unassigned)} task(s) could not be assigned: {unassigned}", err=True)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
