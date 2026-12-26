"""The allocator when agents are owed tasks, or owe them."""

import random
import time
from fractions import Fraction

import pytest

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


@pytest.mark.parametrize("agents, balances, first", [
    # The shift decides: without it the other agent is picked.
    ([Agent("x", 3, 1), Agent("y", 1, 1)], {"x": -1}, "x"),
    # The shift follows weight: shared equally, x would win.
    ([Agent("x", 4, 3), Agent("y", 1, 3)], {"x": 2, "y": 2}, "y"),
    # An agent at capacity 0 is left out of the shift.
    ([Agent("off", 1, 0), Agent("x", 3, 1), Agent("y", 1, 1)],
     {"off": 2, "x": Fraction(-1, 2)}, "x"),
])
def test_balances_are_shifted_by_weight_over_usable_agents(agents, balances, first):
    assert order(agents, 1, owed(**balances)) == [first]


def test_with_no_candidate_the_agent_owed_most_wins():
    agents = [Agent("x", capacity=1), Agent("a"), Agent("b")]
    assert order(agents, 2, owed(x=10, a=-6, b=-4)) == ["x", "b"]


def test_many_fractional_balances_do_not_slow_allocation():
    rng = random.Random(1)
    agents = [Agent(str(i), rng.randint(1, 9)) for i in range(300)]
    balances = {
        a.agent_id: Fraction(rng.randint(-10**11, 10**11), rng.randint(10**11, 10**12))
        for a in agents
    }
    started = time.process_time()
    order(agents, 1000, balances)
    assert time.process_time() - started < 1.0  # An exact sum of the balances took several seconds.


def test_the_scan_for_the_agent_owed_most_stays_fast():
    # Half can take one task each and are owed one; the rest owe one, so most
    # tasks find no candidate and every agent with room is compared.
    rng = random.Random(1)
    agents = [Agent("c{}".format(i), 1, 1) for i in range(100)]
    agents += [Agent("u{}".format(i), rng.randint(1, 9)) for i in range(100)]
    balances = {
        a.agent_id: (1 if a.capacity else -1)
        * (1 + Fraction(rng.randint(0, 10**11), rng.randint(10**11, 10**12)))
        for a in agents
    }
    started = time.process_time()
    order(agents, 400, balances)
    assert time.process_time() - started < 0.6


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
