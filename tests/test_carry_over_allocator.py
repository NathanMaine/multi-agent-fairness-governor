"""The allocator when agents are owed tasks, or owe them."""

import random
from fractions import Fraction

from src.allocator import allocate
from src.models import Agent, PolicyConfig, Task


def order(agents, count, balances=None):
    decisions, _ = allocate(
        [Task("t{}".format(i)) for i in range(count)], agents, PolicyConfig(), balances
    )
    return [d.agent_id for d in decisions]


def owed(**balances):
    return {agent: Fraction(value) for agent, value in balances.items()}


def test_an_owed_agent_goes_first():
    agents = [Agent("a"), Agent("b"), Agent("c")]
    third = Fraction(1, 3)
    assert order(agents, 1, owed(a=-2 * third, b=third, c=third)) == ["b"]


def test_a_large_debt_is_repaid_before_taking_turns():
    agents = [Agent("a"), Agent("b")]
    assert order(agents, 6, owed(a=-2, b=2)) == ["b", "b", "b", "b", "a", "b"]


def test_no_balances_and_zero_balances_change_nothing():
    rng = random.Random(21)
    for _ in range(2000):
        agents = [
            Agent("a{}".format(i), rng.randint(1, 9), rng.choice([None, rng.randint(0, 6)]))
            for i in range(rng.randint(0, 6))
        ]
        count = rng.randint(0, 40)
        zero = {a.agent_id: Fraction(0) for a in agents}
        assert order(agents, count, zero) == order(agents, count)


def test_limits_that_leave_no_candidate_still_assign_the_task():
    # b is owed 2 but can take only one; a owes 2, so nobody is short of a second task.
    agents = [Agent("b", capacity=1), Agent("a")]
    assert order(agents, 2, owed(b=2, a=-2)) == ["b", "a"]


def test_an_agent_at_capacity_zero_keeps_out_of_the_way():
    agents = [Agent("off", capacity=0), Agent("a"), Agent("b")]
    assert order(agents, 4, owed(off=5)) == ["a", "b", "a", "b"]


def test_balances_of_absent_agents_are_ignored():
    assert order([Agent("a"), Agent("b")], 2, owed(gone=9)) == ["a", "b"]


def test_every_task_is_assigned_while_there_is_room():
    rng = random.Random(22)
    for _ in range(2000):
        agents = [
            Agent("a{}".format(i), rng.randint(1, 9), rng.choice([None, rng.randint(0, 6)]))
            for i in range(rng.randint(1, 6))
        ]
        balances = {a.agent_id: Fraction(rng.randint(-40, 40), 7) for a in agents}
        count = rng.randint(0, 40)
        got = order(agents, count, balances)
        room = None if any(a.capacity is None for a in agents) else sum(a.capacity for a in agents)
        assert len(got) == (count if room is None else min(count, room))
        for agent in agents:
            assert agent.capacity is None or got.count(agent.agent_id) <= agent.capacity
