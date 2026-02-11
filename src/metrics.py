"""Fairness metrics computation and labeling.

Computes task_count_per_agent, min/max tasks, skew_ratio, and derives a
fairness label based on the policy's max_skew_ratio threshold.
"""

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

    fairness_label = _derive_label(skew_ratio, policy.max_skew_ratio)

    return AllocationMetrics(
        task_count_per_agent=task_count_per_agent,
        max_tasks=max_tasks,
        min_tasks=min_tasks,
        skew_ratio=round(skew_ratio, 4),
        fairness_label=fairness_label,
        unassigned_tasks=unassigned or [],
    )


def _derive_label(skew_ratio: float, max_skew_ratio: float) -> str:
    """Derive a human-readable fairness label from the skew ratio.

    - ``balanced``:          skew_ratio <= 1.5
    - ``mild_imbalance``:    1.5 < skew_ratio <= max_skew_ratio
    - ``strong_imbalance``:  skew_ratio > max_skew_ratio
    """
    if skew_ratio <= 1.5:
        return "balanced"
    if skew_ratio <= max_skew_ratio:
        return "mild_imbalance"
    return "strong_imbalance"
