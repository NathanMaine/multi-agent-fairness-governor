"""Interleaved weighted round-robin allocator with priority ordering and capacity.

The allocator is deterministic: given the same inputs, it always produces the
same allocation.  This makes it straightforward to test and reason about.

Algorithm
---------
1. If ``respect_priority`` is enabled, tasks are sorted by priority
   (high > normal > low).  Within the same priority level, original order is
   preserved (stable sort).
2. Each task goes to the agent with the smallest ``(assigned + 1/2) / weight``
   among those below capacity.  Ties go to the agent listed first.  This is the
   Webster (Sainte-Lague) apportionment rule: heavier agents are interleaved
   with lighter ones, so a batch of any size is split close to proportionally.
   With equal weights it is plain round-robin.
3. If every agent is at capacity, the task is marked as unassigned.
"""

import heapq
from fractions import Fraction
from typing import Dict, List, Tuple

from src.models import Agent, AllocationDecision, PolicyConfig, Task, PRIORITY_ORDER


def _sort_tasks(tasks: List[Task], respect_priority: bool) -> List[Task]:
    """Return tasks sorted by priority when enabled, preserving input order otherwise."""
    if not respect_priority:
        return list(tasks)
    return sorted(tasks, key=lambda t: PRIORITY_ORDER.get(t.priority, 99))


def _rank(assigned: int, weight: int) -> Fraction:
    """Return the agent's claim on the next task; the smallest value wins."""
    return Fraction(2 * assigned + 1, weight)


def allocate(
    tasks: List[Task],
    agents: List[Agent],
    policy: PolicyConfig,
) -> Tuple[List[AllocationDecision], List[str]]:
    """Assign tasks to agents in proportion to their weights.

    Returns a tuple of (allocation decisions, unassigned task ids).
    """
    counts: Dict[int, int] = {i: 0 for i in range(len(agents))}
    # Agents that can still take work, ordered by (rank, list position).
    queue = [(_rank(0, a.weight), i) for i, a in enumerate(agents) if a.capacity != 0]
    heapq.heapify(queue)

    decisions: List[AllocationDecision] = []
    unassigned: List[str] = []

    for task in _sort_tasks(tasks, policy.respect_priority):
        if not queue:
            unassigned.append(task.task_id)
            continue
        _, index = heapq.heappop(queue)
        agent = agents[index]
        decisions.append(AllocationDecision(task_id=task.task_id, agent_id=agent.agent_id))
        counts[index] += 1
        if agent.capacity is None or counts[index] < agent.capacity:
            heapq.heappush(queue, (_rank(counts[index], agent.weight), index))

    return decisions, unassigned
