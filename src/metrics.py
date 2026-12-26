"""Fairness metrics computation and labeling.

Computes task_count_per_agent, min/max tasks, skew_ratio, weighted_skew_ratio,
and excess_skew_ratio, and a row per agent. The fairness label reports, in this
order: an imbalance (excess_skew_ratio, the distance from the best achievable
split, against the policy's max_skew_ratio), unassigned tasks, or a split that a
capacity limit bent away from the weights.
"""

import math
import sys
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from src.models import Agent, AgentShare, AllocationDecision, AllocationMetrics, PolicyConfig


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
            fairness_label="incomplete" if unassigned else "balanced",
            unassigned_tasks=unassigned or [],
        )

    max_tasks = max(counts)
    min_tasks = min(counts)
    skew_ratio = max_tasks / max(1, min_tasks)

    weights = {a.agent_id: a.weight for a in agents}
    weighted_skew = _weighted_skew(task_count_per_agent, weights)

    excess_skew = _excess_skew(task_count_per_agent, agents)

    rows, bent_by_capacity = _agent_shares(len(decisions), task_count_per_agent, agents)
    # An avoidable imbalance outranks unfinished work, which outranks a bent split.
    fairness_label = _derive_label(excess_skew, policy.max_skew_ratio)
    if fairness_label == "balanced":
        if unassigned:
            fairness_label = "incomplete"
        elif bent_by_capacity:
            fairness_label = "constrained"

    return AllocationMetrics(
        task_count_per_agent=task_count_per_agent,
        max_tasks=max_tasks,
        min_tasks=min_tasks,
        skew_ratio=round(skew_ratio, 4),
        fairness_label=fairness_label,
        unassigned_tasks=unassigned or [],
        agents=rows,
        weighted_skew_ratio=round(weighted_skew, 4),
        excess_skew_ratio=round(excess_skew, 4),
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


def _fair_shares(total: int, agents: List[Agent]) -> Dict[str, Fraction]:
    """Split *total* tasks by weight, never giving an agent more than its capacity."""
    shares: Dict[str, Fraction] = {}
    remaining = total
    open_agents = list(agents)
    while open_agents:
        weight_sum = sum(a.weight for a in open_agents)
        full = {
            a.agent_id: a.capacity for a in open_agents
            if a.capacity is not None and a.capacity * weight_sum <= remaining * a.weight
        }
        if not full:
            for a in open_agents:
                shares[a.agent_id] = Fraction(remaining * a.weight, weight_sum)
            break
        for agent_id, capacity in full.items():
            shares[agent_id] = Fraction(capacity)
            remaining -= capacity
        open_agents = [a for a in open_agents if a.agent_id not in shares]
    return shares


def _excess_skew(counts: Dict[str, int], agents: List[Agent]) -> float:
    """Return how far the split is from the best achievable one (1.0 = no further).

    Tasks cannot be divided, so an agent holding its fair share rounded up or
    down is on target and has a load of exactly 1. Any other agent's load is its
    count over the nearest of those two targets, except that an agent with no
    share at all has a load of its count plus one. The result is the highest load
    over the lowest, where the lowest is never counted above 1 and is floored at
    one task on the largest target. When every share is a whole number, nothing
    is capped and at least one task is assigned, it equals
    ``weighted_skew_ratio``.
    """
    shares = _fair_shares(sum(counts.values()), agents)
    loads: List[Fraction] = []
    largest_target = 1
    for agent_id, count in counts.items():
        share = shares.get(agent_id, Fraction(0))
        target = min(max(count, math.floor(share)), math.ceil(share))
        largest_target = max(largest_target, target)
        if count == target:
            loads.append(Fraction(1))
        elif target:
            loads.append(Fraction(count, target))
        else:  # No share at all, so every task held is one too many.
            loads.append(Fraction(count + 1))
    lowest = min(Fraction(1), min(loads))  # Excess shared by every agent must not cancel out.
    return float(max(loads) / max(lowest, Fraction(1, largest_target)))


def _agent_shares(
    total: int, counts: Dict[str, int], agents: List[Agent]
) -> Tuple[List[AgentShare], bool]:
    """Compare each agent's count with its share by weight alone.

    Also returns whether capacity bent the split: an agent is off its share,
    rounded down or up, and some agent's capacity is below its share.
    """
    weight_sum = sum(a.weight for a in agents)
    rows: List[AgentShare] = []
    off_share = limited = False
    for agent in agents:
        share = Fraction(total * agent.weight, weight_sum)
        assigned = counts[agent.agent_id]
        at_capacity = agent.capacity is not None and assigned >= agent.capacity
        if assigned > math.ceil(share):
            result = "above_share"
        elif assigned >= math.floor(share):
            result = "on_share"
        else:
            result = "capped" if at_capacity else "below_share"
        off_share = off_share or result != "on_share"
        limited = limited or (agent.capacity is not None and agent.capacity < share)
        rows.append(AgentShare(
            agent_id=agent.agent_id,
            weight=agent.weight,
            capacity=agent.capacity,
            weight_share=float(share),
            assigned=assigned,
            at_capacity=at_capacity,
            result=result,
        ))
    return rows, off_share and limited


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
