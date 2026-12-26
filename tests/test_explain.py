"""The label and the per-agent rows that explain it."""

from src.allocator import allocate
from src.metrics import compute_metrics
from src.models import Agent, AllocationDecision, PolicyConfig, Task


def measure(agents, task_count):
    decisions, unassigned = allocate(
        [Task("t{}".format(i)) for i in range(task_count)], agents, PolicyConfig()
    )
    return compute_metrics(decisions, agents, PolicyConfig(), unassigned)


def split(agents, counts):
    """Metrics for a split made by other code."""
    decisions = []
    for agent, count in zip(agents, counts):
        decisions += [
            AllocationDecision("{}-{}".format(agent.agent_id, i), agent.agent_id) for i in range(count)
        ]
    return compute_metrics(decisions, agents, PolicyConfig())


def equal(*capacities):
    return [Agent("a{}".format(i), 1, capacity) for i, capacity in enumerate(capacities)]


def rows(metrics):
    return [(r.agent_id, r.weight_share, r.assigned, r.at_capacity, r.result) for r in metrics.agents]


class TestLabel:
    def test_cap_that_bends_the_weights(self):
        metrics = measure(equal(1, None), 101)
        assert metrics.fairness_label == "constrained"
        assert rows(metrics) == [
            ("a0", 50.5, 1, True, "capped"),
            ("a1", 50.5, 100, False, "above_share"),
        ]

    def test_rounding_is_not_flagged(self):
        metrics = measure(equal(1, None), 3)
        assert metrics.fairness_label == "balanced"
        assert [r.result for r in metrics.agents] == ["on_share", "on_share"]

    def test_small_losses_that_add_up_are_flagged(self):
        metrics = measure(equal(*([1] * 9 + [None])), 15)
        assert metrics.fairness_label == "constrained"
        assert [r.result for r in metrics.agents] == ["on_share"] * 9 + ["above_share"]
        assert [r.at_capacity for r in metrics.agents] == [True] * 9 + [False]

    def test_small_batch_with_unequal_weights(self):
        metrics = measure([Agent("small", 1), Agent("big", 10)], 4)
        assert metrics.fairness_label == "balanced"
        assert [r.assigned for r in metrics.agents] == [0, 4]

    def test_everyone_at_capacity_zero(self):
        metrics = measure(equal(0, 0), 101)
        assert metrics.fairness_label == "incomplete"
        assert rows(metrics) == [("a0", 0.0, 0, True, "on_share"), ("a1", 0.0, 0, True, "on_share")]

    def test_no_agents_with_tasks_waiting(self):
        metrics = measure([], 6)
        assert metrics.fairness_label == "incomplete"
        assert metrics.agents == []

    def test_no_tasks(self):
        assert measure(equal(None), 0).fairness_label == "balanced"
        assert measure([], 0).fairness_label == "balanced"

    def test_unfinished_work_outranks_a_bent_split(self):
        metrics = measure(equal(1, 5), 9)
        assert [r.assigned for r in metrics.agents] == [1, 5]
        assert metrics.fairness_label == "incomplete"

    def test_an_avoidable_imbalance_outranks_everything(self):
        metrics = split(equal(None, None), [0, 8])
        assert metrics.fairness_label == "strong_imbalance"
        assert [r.result for r in metrics.agents] == ["below_share", "above_share"]

    def test_small_departure_without_any_limit_is_not_constrained(self):
        metrics = split([Agent("a", 1), Agent("b", 1)], [4, 6])
        assert metrics.fairness_label == "balanced"
        assert [r.result for r in metrics.agents] == ["below_share", "above_share"]


def test_a_mild_imbalance_outranks_unfinished_work():
    agents = equal(None, None)
    decisions = [AllocationDecision("a{}".format(i), "a0") for i in range(3)]
    decisions += [AllocationDecision("b{}".format(i), "a1") for i in range(5)]
    metrics = compute_metrics(decisions, agents, PolicyConfig(), unassigned=["z"])
    assert metrics.fairness_label == "mild_imbalance"


def test_a_mild_imbalance_outranks_a_bent_split():
    # Best achievable is 1, 4 and 4, so 1, 3 and 5 is avoidably uneven and also bent.
    assert split(equal(1, None, None), [1, 3, 5]).fairness_label == "mild_imbalance"


def test_very_large_weights_give_plain_numbers():
    metrics = measure([Agent("a", 10**19), Agent("b", 10**19)], 4)
    assert [r.weight_share for r in metrics.agents] == [2.0, 2.0]
    assert all(isinstance(r.weight_share, float) for r in metrics.agents)
