"""Fairness metrics computation and labeling.

Computes task_count_per_agent, min/max tasks, skew_ratio, and
weighted_skew_ratio. The fairness label compares weighted_skew_ratio with the
policy's max_skew_ratio threshold.
"""

import sys
from fractions import Fraction
from typing import Dict, List, Optional

from src.models import Agent, AllocationDecision, AllocationMetrics, PolicyConfig


def compute_metrics(
    decisions: List[AllocationDecision],
    agents: List[Agent],
    policy: PolicyConfig,
    unassigned: Optional[List[str]] = None,
) -> AllocationMetrics:
    """Compute fairness metrics for a set of allocation decisions.

    Parameters
    ----------
    decisions : list[AllocationDecision]
        The task-to-agent assignments produced by the allocator.
    agents : list[Agent]
        The full list of agents (used to include agents with zero tasks).
    policy : PolicyConfig
        The policy configuration (used for ``max_skew_ratio`` threshold).
    unassigned : Optional[list[str]]
        Task IDs that could not be assigned (capacity exhausted).

    Returns
    -------
    AllocationMetrics
        Computed metrics including fairness label.
    """
    # Initialize counts for all agents to zero so agents with no tasks appear.
    task_count_per_agent: Dict[str, int] = {a.agent_id: 0 for a in agents}
    for decision in decisions:
        task_count_per_agent[decision.agent_id] = (
            task_count_per_agent.get(decision.agent_id, 0) + 1
        )

    counts = list(task_count_per_agent.values())
    if not counts:
        return AllocationMetrics(
            task_count_per_agent={},
            max_tasks=0,
            min_tasks=0,
            skew_ratio=1.0,
            fairness_label="balanced",
            unassigned_tasks=unassigned or [],
        )

    max_tasks = max(counts)
    min_tasks = min(counts)
    skew_ratio = max_tasks / max(1, min_tasks)

    weights = {a.agent_id: a.weight for a in agents}
    weighted_skew = _weighted_skew(task_count_per_agent, weights)

    fairness_label = _derive_label(weighted_skew, policy.max_skew_ratio)

    return AllocationMetrics(
        task_count_per_agent=task_count_per_agent,
        max_tasks=max_tasks,
        min_tasks=min_tasks,
        skew_ratio=round(skew_ratio, 4),
        fairness_label=fairness_label,
        unassigned_tasks=unassigned or [],
        weighted_skew_ratio=round(weighted_skew, 4),
    )


def _weighted_skew(counts: Dict[str, int], weights: Dict[str, int]) -> float:
    """Return the ratio of the highest to the lowest load per unit of weight.

    The lowest load is floored at one task on the heaviest agent, the smallest
    non-zero load possible. Equal weights therefore give exactly ``skew_ratio``,
    and an idle light agent cannot pass as loaded. Fractions keep a boundary
    value such as 1.5 from drifting over the threshold through float rounding.
    """
    highest = max(Fraction(n, weights.get(a, 1)) for a, n in counts.items())
    floor = Fraction(1, max(weights.values(), default=1))
    lowest = max(floor, min(Fraction(n, weights.get(a, 1)) for a, n in counts.items()))
    # Clamp so that absurd weight ratios still serialise as a JSON number.
    return float(min(highest / lowest, Fraction(sys.float_info.max)))


def _derive_label(skew_ratio: float, max_skew_ratio: float) -> str:
    """Derive a human-readable fairness label from a skew ratio.

    - ``balanced``:          skew_ratio <= 1.5
    - ``mild_imbalance``:    1.5 < skew_ratio <= max_skew_ratio
    - ``strong_imbalance``:  skew_ratio > max_skew_ratio
    """
    if skew_ratio <= 1.5:
        return "balanced"
    if skew_ratio <= max_skew_ratio:
        return "mild_imbalance"
    return "strong_imbalance"
