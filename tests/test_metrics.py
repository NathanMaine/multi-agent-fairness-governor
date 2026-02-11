"""Tests for fairness metrics computation and labeling."""

import pytest

from src.metrics import _derive_label, compute_metrics
from src.models import Agent, AllocationDecision, PolicyConfig


class TestDeriveLabel:
    def test_balanced(self):
        assert _derive_label(1.0, 2.0) == "balanced"
        assert _derive_label(1.5, 2.0) == "balanced"

    def test_mild_imbalance(self):
        assert _derive_label(1.6, 2.0) == "mild_imbalance"
        assert _derive_label(2.0, 2.0) == "mild_imbalance"

    def test_strong_imbalance(self):
        assert _derive_label(2.1, 2.0) == "strong_imbalance"
        assert _derive_label(5.0, 2.0) == "strong_imbalance"


class TestComputeMetrics:
    def test_balanced_distribution(self):
        agents = [Agent(agent_id="a"), Agent(agent_id="b")]
        decisions = [
            AllocationDecision(task_id="t1", agent_id="a"),
            AllocationDecision(task_id="t2", agent_id="b"),
        ]
        policy = PolicyConfig()
        metrics = compute_metrics(decisions, agents, policy)

        assert metrics.task_count_per_agent == {"a": 1, "b": 1}
        assert metrics.max_tasks == 1
        assert metrics.min_tasks == 1
        assert metrics.skew_ratio == 1.0
        assert metrics.fairness_label == "balanced"

    def test_imbalanced_distribution(self):
        agents = [Agent(agent_id="a"), Agent(agent_id="b")]
        decisions = [
            AllocationDecision(task_id="t1", agent_id="a"),
            AllocationDecision(task_id="t2", agent_id="a"),
            AllocationDecision(task_id="t3", agent_id="a"),
            AllocationDecision(task_id="t4", agent_id="b"),
        ]
        policy = PolicyConfig(max_skew_ratio=2.0)
        metrics = compute_metrics(decisions, agents, policy)

        assert metrics.task_count_per_agent == {"a": 3, "b": 1}
        assert metrics.max_tasks == 3
        assert metrics.min_tasks == 1
        assert metrics.skew_ratio == 3.0
        assert metrics.fairness_label == "strong_imbalance"

    def test_agent_with_zero_tasks(self):
        agents = [Agent(agent_id="a"), Agent(agent_id="b"), Agent(agent_id="c")]
        decisions = [
            AllocationDecision(task_id="t1", agent_id="a"),
            AllocationDecision(task_id="t2", agent_id="b"),
        ]
        policy = PolicyConfig()
        metrics = compute_metrics(decisions, agents, policy)

        # c has 0 tasks; max=1, min=0, skew = max / max(1, min) = 1/1 = 1.0
        assert metrics.task_count_per_agent["c"] == 0
        assert metrics.min_tasks == 0
        assert metrics.max_tasks == 1
        assert metrics.skew_ratio == 1.0

    def test_no_agents(self):
        metrics = compute_metrics([], [], PolicyConfig())
        assert metrics.task_count_per_agent == {}
        assert metrics.fairness_label == "balanced"

    def test_unassigned_tasks_tracked(self):
        agents = [Agent(agent_id="a")]
        decisions = [AllocationDecision(task_id="t1", agent_id="a")]
        policy = PolicyConfig()
        metrics = compute_metrics(decisions, agents, policy, unassigned=["t2", "t3"])

        assert metrics.unassigned_tasks == ["t2", "t3"]

    def test_mild_imbalance_label(self):
        agents = [Agent(agent_id="a"), Agent(agent_id="b")]
        # 2 tasks to a, 1 to b => skew = 2.0
        decisions = [
            AllocationDecision(task_id="t1", agent_id="a"),
            AllocationDecision(task_id="t2", agent_id="a"),
            AllocationDecision(task_id="t3", agent_id="b"),
        ]
        policy = PolicyConfig(max_skew_ratio=3.0)
        metrics = compute_metrics(decisions, agents, policy)

        assert metrics.skew_ratio == 2.0
        assert metrics.fairness_label == "mild_imbalance"
