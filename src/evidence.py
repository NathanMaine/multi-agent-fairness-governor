"""Evidence logging for allocation runs.

Each run appends a single JSONL line to the evidence log file containing
the timestamp, policy identifier, counts, skew ratio, and fairness label.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from src.models import AllocationMetrics, EvidenceEntry, PolicyConfig


def build_evidence_entry(
    policy: PolicyConfig,
    task_count: int,
    agent_count: int,
    metrics: AllocationMetrics,
) -> EvidenceEntry:
    """Create an evidence entry from the current run's data.

    The ``policy_id`` is derived from the strategy name.  A future enhancement
    could hash the full policy configuration for a more unique identifier.
    """
    policy_id = policy.strategy
    return EvidenceEntry(
        timestamp=datetime.now(timezone.utc).isoformat(),
        policy_id=policy_id,
        task_count=task_count,
        agent_count=agent_count,
        skew_ratio=metrics.skew_ratio,
        fairness_label=metrics.fairness_label,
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
        "fairness_label": entry.fairness_label,
    }
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
