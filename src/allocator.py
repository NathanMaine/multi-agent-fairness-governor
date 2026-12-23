"""Interleaved weighted round-robin allocator with priority ordering and capacity.

The allocator is deterministic: given the same inputs, it always produces the
same allocation.  This makes it straightforward to test and reason about.

Algorithm
---------
1. If ``respect_priority`` is enabled, tasks are sorted by priority
   (high > normal > low).  Within the same priority level, original order is
   preserved (stable sort).
2. Each task is assigned by the Balinski-Young quota method.  Only agents still
   short of their weighted share of the new total are candidates.  The one with
   the smallest ``(assigned + 1) / weight`` wins, and ties go to the agent
   listed first.  A share is never larger than the agent's capacity; what a
   capped agent cannot take is spread over the others by weight.  With equal
   weights this is plain round-robin.
3. If every agent is at capacity, the task is marked as unassigned.
"""

import heapq
from fractions import Fraction
from typing import List, Tuple

from src.models import Agent, AllocationDecision, PolicyConfig, Task, PRIORITY_ORDER


def _sort_tasks(tasks: List[Task], respect_priority: bool) -> List[Task]:
    """Return tasks sorted by priority when enabled, preserving input order otherwise."""
    if not respect_priority:
        return list(tasks)
    return sorted(tasks, key=lambda t: PRIORITY_ORDER.get(t.priority, 99))


def allocate(
    tasks: List[Task],
    agents: List[Agent],
    policy: PolicyConfig,
) -> Tuple[List[AllocationDecision], List[str]]:
    """Assign tasks to agents in proportion to their weights.

    Returns a tuple of (allocation decisions, unassigned task ids).

    At each turn every agent's share is ``min(capacity, level * weight)``, where
    ``level`` is the value that makes the shares add up to the tasks handed out.
    ``level`` only rises, so an agent that becomes a candidate stays one until
    it is chosen, and each task costs O(log agents).
    """
    counts = [0] * len(agents)
    usable = [i for i, a in enumerate(agents) if a.capacity != 0]
    # Capped agents, in the order their share reaches capacity as level rises.
    capped = sorted(
        ((a.capacity, a.weight) for a in agents if a.capacity),
        key=lambda pair: Fraction(pair[0], pair[1]),
    )
    room = sum(c for c, _ in capped) if len(capped) == len(usable) else None
    open_weight = sum(agents[i].weight for i in usable)  # Agents whose share can still grow.
    held_at_capacity = 0  # Total share of the agents whose share cannot.
    reached = 0  # How many entries of ``capped`` that total covers.

    waiting = [(Fraction(0), i) for i in usable]  # (assigned / weight, index)
    ready: List[Tuple[Fraction, int]] = []  # ((assigned + 1) / weight, index)

    decisions: List[AllocationDecision] = []
    unassigned: List[str] = []

    for task in _sort_tasks(tasks, policy.respect_priority):
        turn = len(decisions) + 1
        if not usable or (room is not None and turn > room):
            unassigned.append(task.task_id)
            continue

        while reached < len(capped):
            capacity, weight = capped[reached]
            if capacity * open_weight >= (turn - held_at_capacity) * weight:
                break
            held_at_capacity += capacity
            open_weight -= weight
            reached += 1
        level = Fraction(turn - held_at_capacity, open_weight)

        while waiting and waiting[0][0] < level:
            _, i = heapq.heappop(waiting)
            heapq.heappush(ready, (Fraction(counts[i] + 1, agents[i].weight), i))

        # Shares add up to ``turn`` and only ``turn - 1`` tasks are out, so one agent is short.
        _, index = heapq.heappop(ready)
        agent = agents[index]
        decisions.append(AllocationDecision(task_id=task.task_id, agent_id=agent.agent_id))
        counts[index] += 1
        if agent.capacity is None or counts[index] < agent.capacity:
            heapq.heappush(waiting, (Fraction(counts[index], agent.weight), index))

    return decisions, unassigned
