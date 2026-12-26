"""The evidence log as memory: what each agent is owed from earlier runs.

A balance is the number of tasks an agent is owed. After a run it grows by the
agent's share after limits and shrinks by the tasks assigned, so rounding and
turn order are repaid while a limit the operator set creates no debt. Limits
that keep cutting an agent's share are reported as ``falling_behind``.
"""

import json
import math
import os
import re
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from typing import Deque, Dict, Iterator, List, Sequence, Tuple

from src.metrics import fair_shares
from src.models import Agent, AllocationMetrics

WINDOW = 20  # Runs looked at, per agent, for the falling-behind rule.
_PRECISION = 10**12  # Largest denominator a balance may have.
_LARGEST = 10**12  # No balance or share of one run, both counted in tasks, is above this.
# Bounded on purpose: Fraction("1e999999999") would take all the memory there is.
_BALANCE = re.compile(r"-?[0-9]{1,40}(/[0-9]{1,40})?")

# (share by weight, share after limits) for one agent in one run.
Shares = Tuple[Fraction, Fraction]


class LockError(Exception):
    """The log could not be locked: another run holds it, or a stopped one left its lock."""


@dataclass
class History:
    """What earlier carry-over runs in a log left behind."""

    balances: Dict[str, Fraction]
    rows: Dict[str, Deque[Shares]]  # Each agent's latest runs, oldest first.
    runs: int


@dataclass
class Remembered:
    """What this run adds to the memory, and what the memory says about it."""

    label: str
    rows: List[Dict[str, float]]  # Extra fields per agent, in agent order.
    behind: List[Tuple[str, float, float, int]]  # id, by weight, after limits, runs
    balances_after: Dict[str, Fraction]


def _balance(value: object) -> Fraction:
    if not isinstance(value, str) or not _BALANCE.fullmatch(value):
        raise ValueError("a balance is not a fraction")
    balance = Fraction(value)
    if abs(balance) > _LARGEST:
        raise ValueError("a balance is out of range")
    return balance


def _share(value: object) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("a share is not a number")
    if not 0 <= value <= _LARGEST:  # Also refuses NaN and infinity.
        raise ValueError("a share is out of range")
    return Fraction(value).limit_denominator(_PRECISION)


def read_history(path: str) -> History:
    """Read the balances and recent shares from the carry-over lines of a log.

    A missing or empty log is an empty history. A line that cannot be read is an
    error, because carrying on would silently forget what agents are owed.
    """
    history = History(balances={}, rows={}, runs=0)
    if not os.path.exists(path):
        return history
    unreadable = f"cannot be read; fix or move the log before using --carry-over ({path})."
    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            for number, line in enumerate(f, 1):
                if not line.endswith("\n"):
                    raise ValueError(f"The last line of {path} is cut off; fix or move the log.")
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    if not record.get("carry_over"):
                        continue
                    history.balances = {
                        agent: _balance(value) for agent, value in record["balances_after"].items()
                    }
                    for row in record["agents"]:
                        recent = history.rows.setdefault(row["agent_id"], deque(maxlen=WINDOW))
                        recent.append((_share(row["weight_share"]), _share(row["share_after_limits"])))
                    history.runs += 1
                except (ValueError, KeyError, TypeError, AttributeError,
                        ZeroDivisionError, RecursionError) as exc:
                    raise ValueError(f"Line {number} of the log {unreadable}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"The log {unreadable}") from exc
    return history


def _falling_behind(window: Sequence[Shares], max_skew_ratio: float) -> bool:
    """True if limits keep cutting this agent's share by more than the policy allows."""
    if not math.isfinite(max_skew_ratio) or sum(after < by for by, after in window) < 2:
        return False
    by_weight = sum((by for by, _ in window), Fraction(0))
    after_limits = sum((after for _, after in window), Fraction(0))
    return by_weight - after_limits >= 1 and by_weight > Fraction(max_skew_ratio) * after_limits


def remember(
    history: History,
    agents: List[Agent],
    metrics: AllocationMetrics,
    max_skew_ratio: float,
) -> Remembered:
    """Work out the new balances and the label for a carry-over run.

    The imbalance labels do not apply here: a run that repays an agent looks
    lopsided on its own.
    """
    total = sum(row.assigned for row in metrics.agents)
    weight_sum = sum(a.weight for a in agents)
    after_limits = fair_shares(total, agents)
    balances = dict(history.balances)
    rows: List[Dict[str, float]] = []
    behind: List[Tuple[str, float, float, int]] = []
    moved_by_a_limit = False
    for agent, row in zip(agents, metrics.agents):
        by_weight = Fraction(total * agent.weight, weight_sum)
        share = after_limits.get(agent.agent_id, Fraction(0))
        before = history.balances.get(agent.agent_id, Fraction(0))
        owed = (before + share - row.assigned).limit_denominator(_PRECISION)
        balances[agent.agent_id] = owed
        moved_by_a_limit = moved_by_a_limit or not (
            math.floor(by_weight) <= share <= math.ceil(by_weight)
        )
        window = list(history.rows.get(agent.agent_id, ()))[-(WINDOW - 1):]
        window.append((by_weight, share))
        if _falling_behind(window, max_skew_ratio):
            behind.append((
                agent.agent_id,
                float(sum((by for by, _ in window), Fraction(0))),
                float(sum((after for _, after in window), Fraction(0))),
                len(window),
            ))
        rows.append({
            "share_after_limits": float(share),
            "owed_before": float(before),
            "owed_after": float(owed),
        })

    if metrics.unassigned_tasks:
        label = "incomplete"
    elif behind:
        label = "falling_behind"
    elif moved_by_a_limit:
        label = "constrained"
    else:
        label = "balanced"
    return Remembered(label=label, rows=rows, behind=behind, balances_after=balances)


def lock_path(log_path: str) -> str:
    """The lock file for a log, the same however the log is spelled."""
    return os.path.realpath(log_path) + ".lock"


@contextmanager
def lock(log_path: str) -> Iterator[None]:
    """Hold the log for one run, so two runs cannot repay the same debt."""
    path = lock_path(log_path)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError as exc:
        raise LockError(f"Could not lock {log_path}: {exc}") from exc
    try:
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise LockError(
            f"Another run is using {log_path}, or a stopped run left {path}. "
            "Remove it if no run is active."
        ) from None
    except OSError as exc:
        raise LockError(f"Could not lock {log_path}: {exc}") from exc
    try:
        yield
    finally:
        # Remove only our own lock: it may have been removed by hand and taken again.
        mine = os.fstat(handle)
        try:
            ours = os.path.samestat(os.stat(path), mine)
        except FileNotFoundError:
            ours = False
        os.close(handle)
        if ours:
            os.remove(path)
