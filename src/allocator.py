"""Interleaved weighted round-robin allocator with priority ordering and capacity.

The allocator is deterministic: given the same inputs, it always produces the
same allocation.  This makes it straightforward to test and reason about.

Algorithm
---------
1. If ``respect_priority`` is enabled, tasks are sorted by priority
   (high > normal > low).  Within the same priority level, original order is
   preserved (stable sort).
2. Each task is assigned by the Balinski-Young quota method.  Among agents
   below capacity, only those still short of their weighted share of the new
   total are candidates.  The one with the smallest ``(assigned + 1) / weight``
   wins, and ties go to the agent listed first.  While no agent is full, every
   agent stays within one task of its share for any batch size.  With equal
   weights this is plain round-robin.
3. If every agent is at capacity, the task is marked as unassigned.
"""

from typing import List, Tuple

from src.models import Agent, AllocationDecision, PolicyConfig, Task, PRIORITY_ORDER


def _sort_tasks(tasks: List[Task], respect_priority: bool) -> List[Task]:
    """Return tasks sorted by priority when enabled, preserving input order otherwise."""
    if not respect_priority:
        return list(tasks)
    return sorted(tasks, key=lambda t: PRIORITY_ORDER.get(t.priority, 99))


def _next_agent(agents: List[Agent], counts: List[int], active: List[int]) -> int:
    """Return the index of the agent that receives the next task.

    All arithmetic is on integers, so shares and ties are exact.
    """
    total_weight = sum(agents[i].weight for i in active)
    turn = sum(counts[i] for i in active) + 1
    best = -1
    for i in active:
        weight = agents[i].weight
        if counts[i] * total_weight >= turn * weight:
            continue  # Already holds its share of ``turn`` tasks.
        # (counts[i] + 1) / weight < (counts[best] + 1) / agents[best].weight
        if best < 0 or (counts[i] + 1) * agents[best].weight < (counts[best] + 1) * weight:
            best = i
    return best


def allocate(
    tasks: List[Task],
    agents: List[Agent],
    policy: PolicyConfig,
) -> Tuple[List[AllocationDecision], List[str]]:
    """Assign tasks to agents in proportion to their weights.

    Returns a tuple of (allocation decisions, unassigned task ids).
    """
    counts = [0] * len(agents)
    active = [i for i, a in enumerate(agents) if a.capacity != 0]

    decisions: List[AllocationDecision] = []
    unassigned: List[str] = []

    for task in _sort_tasks(tasks, policy.respect_priority):
        if not active:
            unassigned.append(task.task_id)
            continue
        index = _next_agent(agents, counts, active)
        agent = agents[index]
        decisions.append(AllocationDecision(task_id=task.task_id, agent_id=agent.agent_id))
        counts[index] += 1
        if agent.capacity is not None and counts[index] >= agent.capacity:
            active.remove(index)

    return decisions, unassigned
