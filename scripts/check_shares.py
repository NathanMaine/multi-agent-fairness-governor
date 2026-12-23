"""Search for allocations and scores that break the documented guarantees.

Run from the repository root::

    python3 -m scripts.check_shares [--cases N] [--seed S] [--max-agents N]

It checks three things and exits 1 at the first violation:

1. Every small input: after each task, every agent holds its share rounded up
   or down and is within capacity.
2. Random shapes that stress capacity limits: the same property.
3. Every small split: ``excess_skew_ratio`` is 1.0 exactly when every agent is
   within rounding, apart from the documented exception.
"""

import argparse
import itertools
import math
import random
import sys
from typing import List

from src.allocator import allocate
from src.metrics import compute_metrics
from src.models import Agent, AllocationDecision, PolicyConfig, Task
from tests.reference import capped_shares

POLICY = PolicyConfig()


def check_prefixes(agents: List[Agent], task_count: int) -> int:
    """Allocate and verify the share bound after every task. Return the number checked."""
    decisions, _ = allocate([Task(f"t{i}") for i in range(task_count)], agents, POLICY)
    room = None if any(a.capacity is None for a in agents) else sum(a.capacity or 0 for a in agents)
    expected = task_count if room is None else min(task_count, room)
    if len(decisions) != expected:
        sys.exit(f"assigned {len(decisions)} of an expected {expected}: {agents}")

    weights = [a.weight for a in agents]
    capacities = [a.capacity for a in agents]
    counts = {a.agent_id: 0 for a in agents}
    for turn, decision in enumerate(decisions, 1):
        counts[decision.agent_id] += 1
        for agent, share in zip(agents, capped_shares(weights, capacities, turn)):
            held = counts[agent.agent_id]
            within_capacity = agent.capacity is None or held <= agent.capacity
            if not (within_capacity and math.floor(share) <= held <= math.ceil(share)):
                sys.exit(f"after task {turn}, {agent} holds {held}, share {share}: {agents}")
    return len(decisions)


def check_score(agents: List[Agent], counts: List[int]) -> bool:
    """Verify what a score of 1.0 means for one split. Return False if it cannot be shared out."""
    total = sum(counts)
    room = None if any(a.capacity is None for a in agents) else sum(a.capacity or 0 for a in agents)
    if total == 0 or (room is not None and total > room):
        return False
    shares = capped_shares([a.weight for a in agents], [a.capacity for a in agents], total)
    targets = [min(max(n, math.floor(s)), math.ceil(s)) for n, s in zip(counts, shares)]
    within = all(n == t for n, t in zip(counts, targets))
    # Exception: with no target above one task, an idle agent owed a task still passes.
    excused = max(targets) <= 1 and all(n <= t for n, t in zip(counts, targets))

    decisions = [
        AllocationDecision(f"{a.agent_id}-{k}", a.agent_id)
        for a, n in zip(agents, counts)
        for k in range(n)
    ]
    scored_best = compute_metrics(decisions, agents, POLICY).excess_skew_ratio == 1.0
    if scored_best != (within or excused):
        sys.exit(f"score 1.0 is {scored_best} for counts {counts}: {agents}")
    return True


def structured(rng: random.Random) -> List[Agent]:
    """Return one random agent list from a family where capacity limits bite."""
    kind = rng.randrange(3)
    if kind == 0:  # A few heavy agents beside many tightly capped ones.
        heavy = [
            Agent(f"h{i}", rng.randint(5, 200), rng.choice([None, rng.randint(10, 60)]))
            for i in range(rng.randint(1, 3))
        ]
        return heavy + [
            Agent(f"l{i}", rng.randint(1, 4), rng.randint(1, 3)) for i in range(rng.randint(5, 40))
        ]
    if kind == 1:  # Tiers that fill one after another.
        return [
            Agent(f"t{i}", rng.choice([1, 3, 10, 30]), rng.choice([1, 2, 5, 9, 20, None]))
            for i in range(rng.randint(2, 20))
        ]
    return [
        Agent(f"a{i}", rng.randint(1, 50), rng.choice([None, rng.randint(0, 15)]))
        for i in range(rng.randint(1, 8))
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=int, default=3000, help="random inputs to try")
    parser.add_argument("--seed", type=int, default=2024)
    parser.add_argument("--max-agents", type=int, default=4, help="largest exhaustive input")
    args = parser.parse_args()

    kinds = [(w, c) for w in (1, 2, 3) for c in (None, 0, 1, 2, 3)]
    inputs = prefixes = 0
    for size in range(1, args.max_agents + 1):
        for combo in itertools.product(kinds, repeat=size):
            agents = [Agent(f"a{i}", w, c) for i, (w, c) in enumerate(combo)]
            prefixes += check_prefixes(agents, 15)
            inputs += 1
    print(f"exhaustive: {inputs} inputs, {prefixes} prefixes, no violations")

    rng = random.Random(args.seed)
    prefixes = sum(check_prefixes(structured(rng), rng.randint(1, 90)) for _ in range(args.cases))
    print(f"random (seed {args.seed}): {args.cases} inputs, {prefixes} prefixes, no violations")

    splits = 0
    small = [(w, c) for w in (1, 2, 4) for c in (None, 0, 2)]
    for size in (1, 2, 3):
        for combo in itertools.product(small, repeat=size):
            agents = [Agent(f"a{i}", w, c) for i, (w, c) in enumerate(combo)]
            for counts in itertools.product(range(5), repeat=size):
                splits += check_score(agents, list(counts))
    print(f"scores: {splits} splits, a score of 1.0 matches its documented meaning")


if __name__ == "__main__":
    main()
