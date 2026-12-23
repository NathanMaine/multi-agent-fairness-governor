"""Tests for data models and their validation."""

import pytest

from src.models import Agent, AllocationDecision, AllocationMetrics, EvidenceEntry, PolicyConfig, Task


class TestTask:
    def test_default_priority(self):
        t = Task(task_id="t1")
        assert t.priority == "normal"

    def test_valid_priorities(self):
        for priority in ("low", "normal", "high"):
            t = Task(task_id="t1", priority=priority)
            assert t.priority == priority

    def test_invalid_priority_raises(self):
        with pytest.raises(ValueError, match="Invalid priority"):
            Task(task_id="t1", priority="urgent")


class TestAgent:
    def test_defaults(self):
        a = Agent(agent_id="a1")
        assert a.weight == 1
        assert a.capacity is None

    def test_custom_weight_and_capacity(self):
        a = Agent(agent_id="a1", weight=3, capacity=10)
        assert a.weight == 3
        assert a.capacity == 10

    def test_zero_weight_raises(self):
        with pytest.raises(ValueError, match="weight must be >= 1"):
            Agent(agent_id="a1", weight=0)

    def test_negative_capacity_raises(self):
        with pytest.raises(ValueError, match="capacity must be >= 0"):
            Agent(agent_id="a1", capacity=-1)


class TestPolicyConfig:
    def test_defaults(self):
        p = PolicyConfig()
        assert p.strategy == "weighted_round_robin"
        assert p.respect_priority is True
        assert p.max_skew_ratio == 2.0

    def test_invalid_strategy_raises(self):
        with pytest.raises(ValueError, match="Unknown strategy"):
            PolicyConfig(strategy="random")

    def test_low_max_skew_ratio_raises(self):
        with pytest.raises(ValueError, match="max_skew_ratio must be >= 1.0"):
            PolicyConfig(max_skew_ratio=0.5)


class TestAllocationDecision:
    def test_fields(self):
        d = AllocationDecision(task_id="t1", agent_id="a1")
        assert d.task_id == "t1"
        assert d.agent_id == "a1"


class TestAllocationMetrics:
    def test_defaults(self):
        m = AllocationMetrics()
        assert m.task_count_per_agent == {}
        assert m.max_tasks == 0
        assert m.min_tasks == 0
        assert m.skew_ratio == 1.0
        assert m.fairness_label == "balanced"
        assert m.unassigned_tasks == []


class TestEvidenceEntry:
    def test_fields(self):
        e = EvidenceEntry(
            timestamp="2025-01-05T12:00:00Z",
            policy_id="weighted_round_robin",
            task_count=10,
            agent_count=3,
            skew_ratio=1.33,
            fairness_label="balanced",
        )
        assert e.timestamp == "2025-01-05T12:00:00Z"
        assert e.policy_id == "weighted_round_robin"
        assert e.task_count == 10
        assert e.agent_count == 3


class TestFieldTypes:
    """Wrong types must be rejected, never coerced by truthiness or crash later."""

    @pytest.mark.parametrize("value", ["false", "true", 0, 1, None])
    def test_respect_priority_must_be_boolean(self, value):
        with pytest.raises(ValueError, match="respect_priority must be true or false"):
            PolicyConfig(respect_priority=value)

    @pytest.mark.parametrize("value", [1.5, "2", True, None, float("nan"), float("inf")])
    def test_weight_must_be_integer(self, value):
        with pytest.raises(ValueError, match="weight must be an integer"):
            Agent(agent_id="a1", weight=value)

    @pytest.mark.parametrize("value", [1.5, "3", False, float("nan")])
    def test_capacity_must_be_integer(self, value):
        with pytest.raises(ValueError, match="capacity must be an integer"):
            Agent(agent_id="a1", capacity=value)

    def test_integral_floats_are_converted_to_int(self):
        a = Agent(agent_id="a1", weight=2.0, capacity=3.0)
        assert (a.weight, a.capacity) == (2, 3)
        assert type(a.weight) is int and type(a.capacity) is int

    @pytest.mark.parametrize("value", [None, "abc", True, [], float("nan")])
    def test_max_skew_ratio_must_be_a_number(self, value):
        with pytest.raises(ValueError, match="max_skew_ratio must be a number"):
            PolicyConfig(max_skew_ratio=value)

    def test_numeric_string_max_skew_ratio_still_accepted(self):
        assert PolicyConfig(max_skew_ratio="2.5").max_skew_ratio == 2.5

    @pytest.mark.parametrize("value", [["high"], {"p": 1}, None, 1])
    def test_non_string_priority_raises_value_error(self, value):
        with pytest.raises(ValueError, match="Invalid priority"):
            Task(task_id="t1", priority=value)


class TestUnlimitedCapacity:
    def test_infinite_capacity_means_unlimited(self):
        assert Agent(agent_id="a1", capacity=float("inf")).capacity is None

    def test_negative_infinite_capacity_rejected(self):
        with pytest.raises(ValueError, match="capacity must be an integer"):
            Agent(agent_id="a1", capacity=float("-inf"))

    def test_oversized_max_skew_ratio_rejected(self):
        with pytest.raises(ValueError, match="max_skew_ratio must be a number"):
            PolicyConfig(max_skew_ratio=10**400)
