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

Balances from earlier runs (the tasks each agent is owed) may be passed in.
Those of the agents that can work are first shifted to sum to zero, by weight.
An agent is then a candidate while ``balance + share - assigned`` is above zero,
and the smallest ``(assigned + 1 - balance) / weight`` wins. If limits leave no
candidate, the agent with room and the largest ``balance + share - assigned``
takes the task. With every balance at zero these are the rules above.
"""

import heapq
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

from src.models import Agent, AllocationDecision, PolicyConfig, Task, PRIORITY_ORDER

# Adding many balances can give a denominator of thousands of digits, which every
# later comparison would carry. The sum is exact up to this and off by less beyond it.
_SUM_PRECISION = 10**24


def _sort_tasks(tasks: List[Task], respect_priority: bool) -> List[Task]:
    """Return tasks sorted by priority when enabled, preserving input order otherwise."""
    if not respect_priority:
        return list(tasks)
    return sorted(tasks, key=lambda t: PRIORITY_ORDER.get(t.priority, 99))


def _shifted(
    agents: List[Agent], usable: List[int], balances: Optional[Dict[str, Fraction]]
) -> List[Fraction]:
    """Return each agent's balance, shifted so the usable ones sum to zero by weight."""
    shifted = [Fraction(0)] * len(agents)
    if not balances or not usable:
        return shifted
    total = sum((balances.get(agents[i].agent_id, Fraction(0)) for i in usable), Fraction(0))
    total = total.limit_denominator(_SUM_PRECISION)
    weight = sum(agents[i].weight for i in usable)
    for i in usable:
        shifted[i] = balances.get(agents[i].agent_id, Fraction(0)) - total * agents[i].weight / weight
    return shifted


def allocate(
    tasks: List[Task],
    agents: List[Agent],
    policy: PolicyConfig,
    balances: Optional[Dict[str, Fraction]] = None,
) -> Tuple[List[AllocationDecision], List[str]]:
    """Assign tasks to agents in proportion to their weights.

    Returns a tuple of (allocation decisions, unassigned task ids).

    At each turn every agent's share is ``min(capacity, level * weight)``, where
    ``level`` is the value that makes the shares add up to the tasks handed out.
    ``level`` only rises, so an agent that becomes a candidate stays one until
    it is chosen, and each task costs O(log agents). Only a task for which
    limits leave no candidate, possible with ``balances``, scans every agent.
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

    owed = _shifted(agents, usable, balances)

    def can_become_candidate(i: int) -> bool:
        capacity = agents[i].capacity
        return capacity is None or (counts[i] < capacity and counts[i] - owed[i] < capacity)

    # Each entry ends with the count it was made at; a later assignment voids it.
    waiting = [
        ((counts[i] - owed[i]) / agents[i].weight, i, counts[i])
        for i in usable if can_become_candidate(i)
    ]  # ((assigned - balance) / weight, index, assigned)
    heapq.heapify(waiting)
    ready: List[Tuple[Fraction, int, int]] = []  # ((assigned + 1 - balance) / weight, ...)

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
            _, i, made_at = heapq.heappop(waiting)
            if made_at == counts[i]:
                key = (counts[i] + 1 - owed[i]) / agents[i].weight
                heapq.heappush(ready, (key, i, counts[i]))
        while ready and ready[0][2] != counts[ready[0][1]]:
            heapq.heappop(ready)

        if ready:
            index = heapq.heappop(ready)[1]
        else:
            # Without balances one agent is always short: shares add up to ``turn``
            # and only ``turn - 1`` tasks are out. With them, limits can leave none.
            def shortfall(i: int) -> Fraction:
                share = level * agents[i].weight
                capacity = agents[i].capacity
                if capacity is not None:
                    share = min(share, Fraction(capacity))
                return owed[i] + share - counts[i]

            def has_room(i: int) -> bool:
                capacity = agents[i].capacity
                return capacity is None or counts[i] < capacity

            index = min(filter(has_room, usable), key=lambda i: (-shortfall(i), i))

        agent = agents[index]
        decisions.append(AllocationDecision(task_id=task.task_id, agent_id=agent.agent_id))
        counts[index] += 1
        if can_become_candidate(index):
            key = (counts[index] - owed[index]) / agent.weight
            heapq.heappush(waiting, (key, index, counts[index]))

    return decisions, unassigned
