"""Tests for the weighted round-robin allocator."""

import os

import pytest

from src.allocator import allocate
from src.loader import load_agents, load_policy, load_tasks
from src.models import Agent, PolicyConfig, Task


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
