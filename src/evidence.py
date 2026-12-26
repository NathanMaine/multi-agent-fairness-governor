"""Evidence logging for allocation runs.

Each run appends a single JSONL line to the evidence log file containing
the timestamp, policy identifier and hash, counts (including unassigned
tasks), raw, weighted, and excess skew ratios, and fairness label. Since
schema version 2 it also holds the settings, the tasks, a row per agent, every
assignment and a digest of the run, so one line describes the run on its own.
"""

import hashlib
import json
import math
from dataclasses import asdict
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from src.models import Agent, AllocationDecision, AllocationMetrics, EvidenceEntry, PolicyConfig, Task

ALLOCATOR_VERSION = 1  # Raise when the same inputs can be assigned differently.
SCHEMA_VERSION = 2  # Lines without this field are version 1.


def policy_record(policy: PolicyConfig) -> Dict[str, object]:
    """Return the policy settings in a form that is always valid JSON."""
    settings: Dict[str, object] = asdict(policy)
    if not math.isfinite(policy.max_skew_ratio):
        settings["max_skew_ratio"] = str(policy.max_skew_ratio)
    return settings


def balance_record(balances: Dict[str, Fraction]) -> Dict[str, str]:
    """Balances as exact strings, such as ``"-2/3"``."""
    return {agent: str(value) for agent, value in balances.items()}


def run_digest(
    policy: PolicyConfig,
    tasks: List[Task],
    agents: List[Agent],
    decisions: List[AllocationDecision],
    balances: Optional[Dict[str, Fraction]] = None,
) -> str:
    """Return a digest of what went into a run and what came out.

    It holds no time or random value, so the same run always has the same one.
    """
    run = {
        "allocator_version": ALLOCATOR_VERSION,
        "policy": policy_record(policy),
        "tasks": [[t.task_id, t.priority] for t in tasks],
        "agents": [[a.agent_id, a.weight, a.capacity] for a in agents],
        "assignments": [[d.task_id, d.agent_id] for d in decisions],
    }
    if balances is not None:  # A carry-over run also depends on what was owed.
        run["balances_before"] = balance_record(balances)
    canonical = json.dumps(run, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_policy(policy: PolicyConfig) -> str:
    """Return a stable digest of every policy setting."""
    canonical = json.dumps(asdict(policy), sort_keys=True)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_evidence_entry(
    policy: PolicyConfig,
    task_count: int,
    agent_count: int,
    metrics: AllocationMetrics,
    run_digest: str = "",
    tasks: Sequence[Task] = (),
    decisions: Sequence[AllocationDecision] = (),
    agent_rows: Optional[List[Dict[str, object]]] = None,
    balances_before: Optional[Dict[str, Fraction]] = None,
    balances_after: Optional[Dict[str, Fraction]] = None,
) -> EvidenceEntry:
    """Create an evidence entry from the current run's data.

    ``policy_id`` is the strategy name. ``policy_hash`` distinguishes runs that
    share a strategy but differ in any other setting.
    """
    policy_id = policy.strategy
    return EvidenceEntry(
        timestamp=datetime.now(timezone.utc).isoformat(),
        policy_id=policy_id,
        task_count=task_count,
        agent_count=agent_count,
        skew_ratio=metrics.skew_ratio,
        fairness_label=metrics.fairness_label,
        unassigned_count=len(metrics.unassigned_tasks),
        policy_hash=_hash_policy(policy),
        weighted_skew_ratio=metrics.weighted_skew_ratio,
        excess_skew_ratio=metrics.excess_skew_ratio,
        run_digest=run_digest,
        policy=policy_record(policy),
        agents=[asdict(row) for row in metrics.agents] if agent_rows is None else agent_rows,
        tasks=[[t.task_id, t.priority] for t in tasks],
        assignments=[[d.task_id, d.agent_id] for d in decisions],
        balances_before=None if balances_before is None else balance_record(balances_before),
        balances_after=None if balances_after is None else balance_record(balances_after),
    )


def append_evidence(entry: EvidenceEntry, log_path: str) -> None:
    """Append an evidence entry as a single JSONL line to *log_path*.

    Creates the file (and parent directories) if they do not exist.
    """
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)

    record = {
        "timestamp": entry.timestamp,
        "policy_id": entry.policy_id,
        "task_count": entry.task_count,
        "agent_count": entry.agent_count,
        "skew_ratio": entry.skew_ratio,
        "weighted_skew_ratio": entry.weighted_skew_ratio,
        "excess_skew_ratio": entry.excess_skew_ratio,
        "fairness_label": entry.fairness_label,
        "unassigned_count": entry.unassigned_count,
        "policy_hash": entry.policy_hash,
        "schema_version": SCHEMA_VERSION,
        "allocator_version": ALLOCATOR_VERSION,
        "run_digest": entry.run_digest,
        "policy": entry.policy,
        "agents": entry.agents,
        "tasks": entry.tasks,
        "assignments": entry.assignments,
    }
    if entry.balances_after is not None:
        record["carry_over"] = True
        record["balances_before"] = entry.balances_before
        record["balances_after"] = entry.balances_after
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
