"""Evidence logging for allocation runs.

Each run appends a single JSONL line to the evidence log file containing
the timestamp, policy identifier and hash, counts (including unassigned
tasks), raw, weighted, and excess skew ratios, and fairness label.
"""

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from src.models import AllocationMetrics, EvidenceEntry, PolicyConfig


def _hash_policy(policy: PolicyConfig) -> str:
    """Return a stable digest of every policy setting."""
    canonical = json.dumps(asdict(policy), sort_keys=True)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_evidence_entry(
    policy: PolicyConfig,
    task_count: int,
    agent_count: int,
    metrics: AllocationMetrics,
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
    }
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
