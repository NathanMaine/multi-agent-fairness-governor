"""Weighted round-robin allocator with optional priority ordering and capacity.

The allocator is deterministic: given the same inputs, it always produces the
same allocation.  This makes it straightforward to test and reason about.

Algorithm
---------
1. If ``respect_priority`` is enabled, tasks are sorted by priority
   (high > normal > low).  Within the same priority level, original order is
   preserved (stable sort).
2. An agent rotation is built from the agent list, expanding each agent by
   its ``weight``.  For example, agents ``[A(w=1), B(w=2), C(w=1)]`` produce
   the rotation ``[A, B, B, C]``.
3. A round-robin pointer iterates over the rotation.  For each task the
   allocator picks the next agent in the rotation that has not reached its
   capacity.  If the full rotation is exhausted without finding an eligible
   agent, the task is marked as unassigned.
"""

from typing import Dict, List, Optional, Tuple

from src.models import Agent, AllocationDecision, PolicyConfig, Task, PRIORITY_ORDER


def _sort_tasks(tasks: List[Task], respect_priority: bool) -> List[Task]:
    """Return tasks sorted by priority when enabled, preserving input order otherwise."""
    if not respect_priority:
        return list(tasks)
    return sorted(tasks, key=lambda t: PRIORITY_ORDER.get(t.priority, 99))


def _build_rotation(agents: List[Agent]) -> List[Agent]:
    """Expand agents by weight into a round-robin rotation list.

    Example: agents [A(w=1), B(w=2)] -> [A, B, B].
    """
    rotation: List[Agent] = []
    for agent in agents:
        rotation.extend([agent] * agent.weight)
    return rotation


def allocate(
    tasks: List[Task],
    agents: List[Agent],
    policy: PolicyConfig,
) -> Tuple[List[AllocationDecision], List[str]]:
    """Assign tasks to agents using weighted round-robin.

    Returns a tuple of (allocation decisions, unassigned task ids).
    """
    if not agents:
        return [], [t.task_id for t in tasks]

    sorted_tasks = _sort_tasks(tasks, policy.respect_priority)
    rotation = _build_rotation(agents)
    rotation_len = len(rotation)

    # Track how many tasks each agent has been assigned.
    counts: Dict[str, int] = {a.agent_id: 0 for a in agents}
    # Quick lookup for capacity limits.
    capacity: Dict[str, Optional[int]] = {a.agent_id: a.capacity for a in agents}

    decisions: List[AllocationDecision] = []
    unassigned: List[str] = []

    pointer = 0  # Current position in the rotation.

    for task in sorted_tasks:
        assigned = False
        # Try up to a full cycle of the rotation to find an eligible agent.
        for offset in range(rotation_len):
            idx = (pointer + offset) % rotation_len
            candidate = rotation[idx]
            cap = capacity[candidate.agent_id]
            if cap is None or counts[candidate.agent_id] < cap:
                decisions.append(
                    AllocationDecision(
                        task_id=task.task_id,
                        agent_id=candidate.agent_id,
                    )
                )
                counts[candidate.agent_id] += 1
                pointer = (idx + 1) % rotation_len
                assigned = True
                break
        if not assigned:
            unassigned.append(task.task_id)

    return decisions, unassigned
