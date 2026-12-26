"""Tests for the weighted round-robin allocator."""

import math
import os
import random

import pytest

from src.allocator import allocate
from src.loader import load_agents, load_policy, load_tasks
from src.metrics import compute_metrics
from src.models import Agent, PolicyConfig, Task
from tests.reference import capped_shares


FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "..", "fixtures")


class TestAllocateBasic:
    """Basic allocation behavior with default fixtures."""

    def test_all_tasks_assigned(self):
        tasks = load_tasks(os.path.join(FIXTURES_DIR, "tasks.json"))
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents.json"))
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy.json"))

        decisions, unassigned = allocate(tasks, agents, policy)
        assert len(decisions) == 6
        assert len(unassigned) == 0

    def test_each_task_assigned_once(self):
        tasks = load_tasks(os.path.join(FIXTURES_DIR, "tasks.json"))
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents.json"))
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy.json"))

        decisions, _ = allocate(tasks, agents, policy)
        assigned_ids = [d.task_id for d in decisions]
        assert len(set(assigned_ids)) == len(assigned_ids)

    def test_only_known_agents_used(self):
        tasks = load_tasks(os.path.join(FIXTURES_DIR, "tasks.json"))
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents.json"))
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy.json"))

        decisions, _ = allocate(tasks, agents, policy)
        agent_ids = {a.agent_id for a in agents}
        for d in decisions:
            assert d.agent_id in agent_ids


class TestAllocateDeterminism:
    """The allocator must produce identical results for the same inputs."""

    def test_deterministic(self):
        tasks = load_tasks(os.path.join(FIXTURES_DIR, "tasks.json"))
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents.json"))
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy.json"))

        result1, _ = allocate(tasks, agents, policy)
        result2, _ = allocate(tasks, agents, policy)

        for d1, d2 in zip(result1, result2):
            assert d1.task_id == d2.task_id
            assert d1.agent_id == d2.agent_id


class TestAllocatePriority:
    """Priority ordering behavior."""

    def test_high_priority_first_when_enabled(self):
        tasks = [
            Task(task_id="low1", priority="low"),
            Task(task_id="high1", priority="high"),
            Task(task_id="normal1", priority="normal"),
        ]
        agents = [Agent(agent_id="a1")]
        policy = PolicyConfig(respect_priority=True)

        decisions, _ = allocate(tasks, agents, policy)
        task_order = [d.task_id for d in decisions]
        assert task_order == ["high1", "normal1", "low1"]

    def test_original_order_when_priority_disabled(self):
        tasks = [
            Task(task_id="low1", priority="low"),
            Task(task_id="high1", priority="high"),
            Task(task_id="normal1", priority="normal"),
        ]
        agents = [Agent(agent_id="a1")]
        policy = PolicyConfig(respect_priority=False)

        decisions, _ = allocate(tasks, agents, policy)
        task_order = [d.task_id for d in decisions]
        assert task_order == ["low1", "high1", "normal1"]


class TestAllocateWeights:
    """Weighted distribution behavior."""

    def test_weight_proportional_distribution(self):
        # Agent B has weight 2, so it should receive roughly twice as many
        # tasks as agents A and C (weight 1 each).
        tasks = [Task(task_id=f"t{i}") for i in range(8)]
        agents = [
            Agent(agent_id="a", weight=1),
            Agent(agent_id="b", weight=2),
            Agent(agent_id="c", weight=1),
        ]
        policy = PolicyConfig(respect_priority=False)

        decisions, _ = allocate(tasks, agents, policy)
        counts = {}
        for d in decisions:
            counts[d.agent_id] = counts.get(d.agent_id, 0) + 1

        # With rotation [a, b, b, c] and 8 tasks, each rotation slot gets
        # exactly 2 tasks: a=2, b=4, c=2.
        assert counts["a"] == 2
        assert counts["b"] == 4
        assert counts["c"] == 2


class TestAllocateCapacity:
    """Capacity-constrained allocation."""

    def test_respects_capacity(self):
        tasks = [Task(task_id=f"t{i}") for i in range(10)]
        agents = [
            Agent(agent_id="a", weight=1, capacity=3),
            Agent(agent_id="b", weight=1, capacity=3),
        ]
        policy = PolicyConfig(respect_priority=False)

        decisions, unassigned = allocate(tasks, agents, policy)
        assert len(decisions) == 6
        assert len(unassigned) == 4

        counts = {}
        for d in decisions:
            counts[d.agent_id] = counts.get(d.agent_id, 0) + 1
        assert counts["a"] <= 3
        assert counts["b"] <= 3

    def test_all_capacity_zero_yields_all_unassigned(self):
        tasks = [Task(task_id="t1"), Task(task_id="t2")]
        agents = [Agent(agent_id="a", capacity=0)]
        policy = PolicyConfig(respect_priority=False)

        decisions, unassigned = allocate(tasks, agents, policy)
        assert len(decisions) == 0
        assert unassigned == ["t1", "t2"]


class TestAllocateEdgeCases:
    """Edge cases."""

    def test_no_agents(self):
        tasks = [Task(task_id="t1")]
        decisions, unassigned = allocate(tasks, [], PolicyConfig())
        assert len(decisions) == 0
        assert unassigned == ["t1"]

    def test_no_tasks(self):
        agents = [Agent(agent_id="a")]
        decisions, unassigned = allocate([], agents, PolicyConfig())
        assert len(decisions) == 0
        assert len(unassigned) == 0

    def test_single_task_single_agent(self):
        tasks = [Task(task_id="t1")]
        agents = [Agent(agent_id="a")]
        decisions, unassigned = allocate(tasks, agents, PolicyConfig())
        assert len(decisions) == 1
        assert decisions[0].task_id == "t1"
        assert decisions[0].agent_id == "a"
        assert len(unassigned) == 0


def _sequence(weights, task_count, capacities=None):
    """Return the agent index chosen for each task, in task order."""
    capacities = capacities or [None] * len(weights)
    agents = [
        Agent(agent_id=str(i), weight=w, capacity=c)
        for i, (w, c) in enumerate(zip(weights, capacities))
    ]
    tasks = [Task(task_id=f"t{n}") for n in range(task_count)]
    decisions, _ = allocate(tasks, agents, PolicyConfig())
    return [int(d.agent_id) for d in decisions]


class TestInterleavedWeights:
    """Every batch size is split in proportion to weight, not block by block."""

    def test_batch_smaller_than_weight_sum_is_split_evenly(self):
        seq = _sequence([10, 10], 10)
        assert (seq.count(0), seq.count(1)) == (5, 5)

    def test_heavier_agent_is_interleaved_in_a_fixed_order(self):
        assert _sequence([1, 3], 8) == [1, 1, 0, 1, 1, 1, 0, 1]

    def test_heavy_agent_among_many_light_ones_gets_only_its_share(self):
        assert _sequence([100] + [1] * 100, 50).count(0) == 25

    @pytest.mark.parametrize(
        "weights",
        [[1, 3], [7, 9], [3, 1, 5, 2], [20] + [1] * 7, [1] + [10] * 9, [40] + [1] * 30],
    )
    def test_every_agent_stays_within_one_task_of_its_share(self, weights):
        seq = _sequence(weights, 2 * sum(weights))
        counts = [0] * len(weights)
        for n, chosen in enumerate(seq, 1):
            counts[chosen] += 1
            for count, weight in zip(counts, weights):
                assert abs(count - n * weight / sum(weights)) < 1, (n, counts)

    def test_multiple_of_weight_sum_is_exact(self):
        seq = _sequence([3, 1, 5, 2], 22)
        assert [seq.count(i) for i in range(4)] == [6, 2, 10, 4]

    def test_remaining_agents_stay_proportional_when_one_is_full(self):
        seq = _sequence([5, 2, 1], 12, capacities=[0, None, None])
        assert [seq.count(i) for i in range(3)] == [0, 8, 4]

    def test_agent_filling_mid_batch_leaves_the_rest_proportional(self):
        seq = _sequence([5, 2, 1], 15, capacities=[3, None, None])
        assert [seq.count(i) for i in range(3)] == [3, 8, 4]

    def test_very_large_weights_do_not_exhaust_memory(self):
        seq = _sequence([10**19, 10**19], 4)
        assert seq == [0, 1, 0, 1]


def test_allocator_output_is_always_a_best_achievable_split():
    """Holds with and without capacity limits, so the CLI never reports an imbalance."""
    rng = random.Random(9)
    for _ in range(2000):
        agents = [
            Agent(agent_id=f"a{i}", weight=rng.randint(1, 30), capacity=rng.choice([None, rng.randint(0, 12)]))
            for i in range(rng.randint(1, 8))
        ]
        tasks = [Task(task_id=f"t{i}") for i in range(rng.randint(0, 80))]
        decisions, unassigned = allocate(tasks, agents, PolicyConfig())
        metrics = compute_metrics(decisions, agents, PolicyConfig(), unassigned)
        assert metrics.excess_skew_ratio == 1.0, (agents, len(tasks))
        if decisions:  # A score of 1.0 alone does not show that every agent is within rounding.
            shares = capped_shares(
                [a.weight for a in agents], [a.capacity for a in agents], len(decisions)
            )
            for agent, share in zip(agents, shares):
                held = metrics.task_count_per_agent[agent.agent_id]
                assert math.floor(share) <= held <= math.ceil(share), (agents, len(tasks))


class TestSharesWithCapacity:
    """Full agents keep the tasks they hold when the others' shares are worked out."""

    @pytest.mark.parametrize(
        "heavy_weight, light_agents, tasks, allowed",
        [(10, 14, 12, {5}), (100, 1000, 200, {18, 19})],
    )
    def test_heavy_agent_is_not_starved_while_capped_agents_fill(
        self, heavy_weight, light_agents, tasks, allowed
    ):
        weights = [heavy_weight] + [1] * light_agents
        seq = _sequence(weights, tasks, capacities=[None] + [1] * light_agents)
        assert seq.count(0) in allowed

    def test_every_prefix_is_within_one_task_of_the_capped_share(self):
        rng = random.Random(1)
        for _ in range(300):
            light = rng.randint(1, 25)
            weights = [rng.randint(5, 60)] + [rng.randint(1, 3) for _ in range(light)]
            capacities = [rng.choice([None, rng.randint(5, 40)])] + [
                rng.choice([1, 1, 2, 3, None]) for _ in range(light)
            ]
            seq = _sequence(weights, 50, capacities=capacities)
            counts = [0] * len(weights)
            for n, chosen in enumerate(seq, 1):
                counts[chosen] += 1
                shares = capped_shares(weights, capacities, n)
                for count, share in zip(counts, shares):
                    assert math.floor(share) <= count <= math.ceil(share), (weights, capacities, n, counts)
