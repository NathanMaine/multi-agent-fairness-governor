"""Tests for fairness metrics computation and labeling."""

import sys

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
        # 4 tasks to a, 2 to b when 3 and 3 was possible => skew = 2.0
        decisions = [
            AllocationDecision(task_id=f"a{n}", agent_id="a") for n in range(4)
        ] + [AllocationDecision(task_id=f"b{n}", agent_id="b") for n in range(2)]
        policy = PolicyConfig(max_skew_ratio=3.0)
        metrics = compute_metrics(decisions, agents, policy)

        assert metrics.skew_ratio == 2.0
        assert metrics.fairness_label == "mild_imbalance"


def _metrics(weights_and_counts, max_skew_ratio=2.0):
    """Compute metrics for agents given as (weight, assigned_task_count) pairs."""
    agents = [Agent(agent_id=f"a{i}", weight=w) for i, (w, _) in enumerate(weights_and_counts)]
    decisions = [
        AllocationDecision(task_id=f"t{i}-{n}", agent_id=f"a{i}")
        for i, (_, count) in enumerate(weights_and_counts)
        for n in range(count)
    ]
    return compute_metrics(decisions, agents, PolicyConfig(max_skew_ratio=max_skew_ratio))


class TestWeightedSkew:
    """The label follows load per unit of weight; raw skew_ratio is unchanged."""

    def test_allocation_proportional_to_weight_is_balanced(self):
        m = _metrics([(1, 2), (3, 6)])
        assert (m.skew_ratio, m.weighted_skew_ratio) == (3.0, 1.0)
        assert m.fairness_label == "balanced"

    def test_equal_counts_on_unequal_weights_is_imbalanced(self):
        m = _metrics([(1, 4), (3, 4)])
        assert (m.skew_ratio, m.weighted_skew_ratio) == (1.0, 3.0)
        assert m.fairness_label == "strong_imbalance"

    @pytest.mark.parametrize("weight", [1, 5])
    @pytest.mark.parametrize("counts", [(4, 3), (3, 1), (2, 0), (1, 0, 0), (0, 0)])
    def test_equal_weights_reduce_to_raw_skew(self, weight, counts):
        m = _metrics([(weight, c) for c in counts])
        assert m.weighted_skew_ratio == m.skew_ratio

    def test_starved_heavy_agent_is_flagged(self):
        m = _metrics([(1, 11), (10, 0)])
        assert m.weighted_skew_ratio == 110.0
        assert m.fairness_label == "strong_imbalance"

    def test_boundary_is_not_pushed_over_by_float_rounding(self):
        # Naive (9 / 7) / (6 / 7) is 1.5000000000000002.
        m = _metrics([(7, 9), (7, 6)])
        assert m.weighted_skew_ratio == 1.5
        assert m.fairness_label == "balanced"

    def test_no_agents_defaults_to_one(self):
        assert compute_metrics([], [], PolicyConfig()).weighted_skew_ratio == 1.0


class TestWeightedSkewIdleAgents:
    @pytest.mark.parametrize("tasks, expected", [(15, 15.0), (20, 20.0)])
    def test_idle_light_agent_is_not_reported_balanced(self, tasks, expected):
        m = _metrics([(10, tasks), (1, 0)])
        assert m.weighted_skew_ratio == expected
        assert m.fairness_label == "strong_imbalance"

    def test_one_task_on_the_heaviest_agent_is_balanced(self):
        m = _metrics([(10, 1), (1, 0)])
        assert m.weighted_skew_ratio == 1.0


def test_extreme_weight_ratio_stays_a_finite_number():
    m = _metrics([(1, 1), (10**400, 0)])
    assert m.weighted_skew_ratio == sys.float_info.max
    assert m.excess_skew_ratio == 1.0


def _capped(agent_specs):
    """Compute metrics for (weight, capacity, assigned_task_count) triples."""
    agents = [Agent(agent_id=f"a{i}", weight=w, capacity=c) for i, (w, c, _) in enumerate(agent_specs)]
    decisions = [
        AllocationDecision(task_id=f"t{i}-{n}", agent_id=f"a{i}")
        for i, (_, _, count) in enumerate(agent_specs)
        for n in range(count)
    ]
    return compute_metrics(decisions, agents, PolicyConfig())


class TestExcessSkew:
    """The label measures distance from the best achievable split, not from the ideal one."""

    @pytest.mark.parametrize(
        "split",
        [
            [(1, 0), (10, 4)],
            [(1, 2), (2, 3), (1, 1)],
            [(1, 1), (1, 0), (1, 0), (1, 0)],
            [(100, 25)] + [(1, 1)] * 25 + [(1, 0)] * 75,
        ],
    )
    def test_share_rounded_up_or_down_is_balanced(self, split):
        m = _metrics(split)
        assert m.excess_skew_ratio == 1.0
        assert m.fairness_label == "balanced"

    def test_weighted_skew_is_still_reported_unforgiven(self):
        m = _metrics([(1, 0), (10, 4)])
        assert m.weighted_skew_ratio == 4.0

    @pytest.mark.parametrize("split", [[(1, 2), (3, 6)], [(1, 8), (1, 2)], [(1, 10), (1, 0)], [(2, 9), (1, 0)]])
    def test_equals_weighted_skew_when_shares_are_whole_numbers(self, split):
        m = _metrics(split)
        assert m.excess_skew_ratio == m.weighted_skew_ratio

    def test_heavy_agent_taking_twice_its_share_is_flagged(self):
        m = _metrics([(100, 50)] + [(1, 0)] * 100)
        assert m.excess_skew_ratio == 2.0
        assert m.fairness_label == "mild_imbalance"

    def test_heavy_agent_left_idle_is_flagged(self):
        m = _metrics([(100, 0)] + [(1, 1)] * 50 + [(1, 0)] * 50)
        assert m.excess_skew_ratio == 25.0
        assert m.fairness_label == "strong_imbalance"

    def test_imbalance_forced_by_capacity_is_balanced(self):
        m = _capped([(1, 0, 0), (1, 1, 1), (1, None, 9)])
        assert m.excess_skew_ratio == 1.0
        assert m.weighted_skew_ratio == 9.0

    def test_unfair_split_is_flagged_even_when_another_agent_is_capped(self):
        m = _capped([(1, 0, 0), (1, None, 7), (1, None, 3)])
        assert m.excess_skew_ratio == 2.3333
        assert m.fairness_label == "strong_imbalance"

    def test_assignment_beyond_capacity_is_flagged_without_crashing(self):
        m = _capped([(1, 0, 3), (1, None, 0)])
        assert m.fairness_label == "strong_imbalance"

    def test_nothing_assigned_is_balanced(self):
        m = _metrics([(1, 0), (3, 0)])
        assert m.excess_skew_ratio == 1.0


class TestTaskOnAZeroShareAgent:
    """A task on an agent that should hold nothing is never on target."""

    def test_task_given_to_a_zero_capacity_agent(self):
        m = _capped([(1, 0, 1), (1, None, 0)])
        assert m.excess_skew_ratio == 2.0

    def test_task_given_to_an_agent_that_is_not_listed(self):
        decisions = [AllocationDecision(task_id="t1", agent_id="ghost")]
        m = compute_metrics(decisions, [Agent(agent_id="a")], PolicyConfig())
        assert m.excess_skew_ratio == 2.0


class TestEveryAgentOverItsShare:
    """The lowest load is never counted above 1, so shared excess cannot cancel out."""

    def test_breaking_capacity_is_not_hidden_by_a_second_overloaded_agent(self):
        m = _capped([(1, 0, 1), (1, 1, 2)])
        assert m.excess_skew_ratio == 2.0
        assert m.fairness_label == "mild_imbalance"

    def test_lone_zero_capacity_agent_holding_tasks(self):
        m = _capped([(1, 0, 100)])
        assert m.excess_skew_ratio == 101.0
        assert m.fairness_label == "strong_imbalance"

    def test_task_for_an_unlisted_agent_when_none_are_listed(self):
        decisions = [AllocationDecision(task_id="t1", agent_id="ghost")]
        assert compute_metrics(decisions, [], PolicyConfig()).excess_skew_ratio == 2.0
