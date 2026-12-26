"""The evidence log as memory: balances, the falling-behind rule, labels and the lock."""

import json
import os
import random
from fractions import Fraction

import pytest

from src.allocator import allocate
from src.memory import LockError, lock, lock_path, read_history, remember
from src.metrics import compute_metrics
from src.models import Agent, PolicyConfig, Task


def carry(log, agents, count, ratio=2.0):
    """One carry-over run against *log*, recorded the way the CLI records it."""
    history = read_history(str(log))
    policy = PolicyConfig(max_skew_ratio=ratio)
    tasks = [Task("t{}".format(i)) for i in range(count)]
    decisions, unassigned = allocate(tasks, agents, policy, history.balances)
    metrics = compute_metrics(decisions, agents, policy, unassigned)
    result = remember(history, agents, metrics, ratio)
    record = {
        "carry_over": True,
        "balances_after": {agent: str(value) for agent, value in result.balances_after.items()},
        "agents": [
            {"agent_id": row.agent_id, "weight_share": row.weight_share,
             "share_after_limits": extra["share_after_limits"]}
            for row, extra in zip(metrics.agents, result.rows)
        ],
    }
    with open(str(log), "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    return [d.agent_id for d in decisions], result


def three():
    return [Agent("a"), Agent("b"), Agent("c")]


class TestBalances:
    def test_one_task_runs_take_turns(self, tmp_path):
        got = [carry(tmp_path / "log", three(), 1)[0][0] for _ in range(6)]
        assert got == ["a", "b", "c", "a", "b", "c"]

    def test_splitting_work_into_runs_changes_nothing(self, tmp_path):
        rng = random.Random(31)
        for trial in range(150):
            agents = [Agent("a{}".format(i), rng.randint(1, 9)) for i in range(rng.randint(1, 6))]
            parts = [rng.randint(0, 5) for _ in range(rng.randint(1, 10))]
            log = tmp_path / "log{}".format(trial)
            got = []
            for part in parts:
                got += carry(log, agents, part)[0]
            whole, _ = allocate(
                [Task("t{}".format(i)) for i in range(sum(parts))], agents, PolicyConfig()
            )
            assert got == [d.agent_id for d in whole], (agents, parts)

    def test_balances_are_reported_before_and_after(self, tmp_path):
        _, result = carry(tmp_path / "log", three(), 1)
        third = Fraction(1, 3)
        assert result.balances_after == {"a": -2 * third, "b": third, "c": third}
        assert result.rows[0] == {
            "share_after_limits": float(third), "owed_before": 0.0, "owed_after": float(-2 * third),
        }

    def test_your_own_limit_creates_no_debt(self, tmp_path):
        agents = [Agent("a", capacity=1), Agent("b")]
        _, result = carry(tmp_path / "log", agents, 10)
        assert result.balances_after == {"a": 0, "b": 0}

    def test_balance_denominators_are_capped(self, tmp_path):
        _, result = carry(tmp_path / "log", [Agent("a", 10**13), Agent("b")], 1)
        assert all(value.denominator <= 10**12 for value in result.balances_after.values())

    def test_an_agent_left_out_keeps_its_balance(self, tmp_path):
        log = tmp_path / "log"
        carry(log, three(), 1)
        _, result = carry(log, [Agent("b"), Agent("c")], 2)
        assert result.balances_after["a"] == Fraction(-2, 3)


class TestLabel:
    def test_repaying_an_agent_is_not_an_imbalance(self, tmp_path):
        log = tmp_path / "log"
        log.write_text(
            '{"carry_over": true, "balances_after": {"a": "-2", "b": "2"}, "agents": []}\n',
            encoding="utf-8",
        )
        got, result = carry(log, [Agent("a"), Agent("b")], 4)
        assert got == ["b", "b", "b", "b"]
        assert result.label == "balanced"

    def test_a_limit_reads_constrained_the_first_time(self, tmp_path):
        _, result = carry(tmp_path / "log", [Agent("a", capacity=1), Agent("b")], 10)
        assert result.label == "constrained"
        assert result.behind == []

    def test_a_limit_that_keeps_cutting_reads_falling_behind(self, tmp_path):
        log = tmp_path / "log"
        agents = [Agent("a", capacity=1), Agent("b")]
        carry(log, agents, 10)
        _, result = carry(log, agents, 10)
        assert result.label == "falling_behind"
        assert result.behind == [("a", 10.0, 2.0, 2)]

    def test_a_share_moved_only_within_rounding_is_not_constrained(self, tmp_path):
        # By weight each is due 1.5; the limit gives a 1 and b 2.
        _, result = carry(tmp_path / "log", [Agent("a", capacity=1), Agent("b")], 3)
        assert result.label == "balanced"

    def test_unfinished_work_outranks_falling_behind(self, tmp_path):
        log = tmp_path / "log"
        agents = [Agent("a", capacity=1), Agent("b", capacity=8)]
        carry(log, agents, 10)
        _, result = carry(log, agents, 10)
        assert result.behind and result.label == "incomplete"

    def test_no_limits_never_reads_falling_behind(self, tmp_path):
        log = tmp_path / "log"
        agents = [Agent("a", 1), Agent("b", 7), Agent("c", 3)]
        rng = random.Random(32)
        for _ in range(100):
            _, result = carry(log, agents, rng.randint(0, 4), ratio=1.0)
            assert result.label == "balanced"

    def test_the_gap_must_be_a_whole_task(self, tmp_path):
        log = tmp_path / "log"
        agents = [Agent("a", 1, 0), Agent("b", 3)]  # a is cut by a quarter task a run
        for runs in range(1, 4):
            _, result = carry(log, agents, 1, ratio=1.0)
            assert result.behind == [], runs
        _, result = carry(log, agents, 1, ratio=1.0)
        assert result.behind == [("a", 1.0, 0.0, 4)]

    @pytest.mark.parametrize("ratio, behind", [(4.9, True), (5.0, False), (float("inf"), False)])
    def test_the_share_must_exceed_the_policy_ratio(self, tmp_path, ratio, behind):
        log = tmp_path / "log"
        agents = [Agent("a", capacity=1), Agent("b")]
        carry(log, agents, 10, ratio=ratio)
        _, result = carry(log, agents, 10, ratio=ratio)  # 10 by weight, 2 after limits
        assert bool(result.behind) is behind

    def test_only_the_last_twenty_runs_count(self, tmp_path):
        log = tmp_path / "log"
        limited = [Agent("a", capacity=0), Agent("b")]
        free = [Agent("a"), Agent("b")]
        for _ in range(2):
            carry(log, limited, 4, ratio=1.0)
        for _ in range(18):
            _, result = carry(log, free, 2, ratio=1.0)
        assert [name for name, *_ in result.behind] == ["a"]
        _, result = carry(log, free, 2, ratio=1.0)  # One limited run has now left the window.
        assert result.behind == []


class TestReadingTheLog:
    def test_a_missing_or_empty_log_starts_from_zero(self, tmp_path):
        for path in (tmp_path / "missing", tmp_path / "empty"):
            if path.name == "empty":
                path.write_text("", encoding="utf-8")
            history = read_history(str(path))
            assert (history.balances, history.runs) == ({}, 0)

    def test_lines_without_carry_over_are_skipped(self, tmp_path):
        log = tmp_path / "log"
        carry(log, three(), 1)
        with open(str(log), "a", encoding="utf-8") as f:
            f.write('{"fairness_label": "balanced"}\n')
        history = read_history(str(log))
        assert history.runs == 1
        assert history.balances["a"] == Fraction(-2, 3)

    @pytest.mark.parametrize("content, message", [
        ('{"carry_over": true', "cut off"),
        ('{}\n{"timestamp": "2026', "cut off"),
        ('not json\n{}\n', "Line 1"),
        ('[1]\n', "Line 1"),
        ('{"carry_over": true}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": "x", "agents": []}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {"a": "1e999999999"}, "agents": []}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {"a": "1/0"}, "agents": []}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {"a": 1}, "agents": []}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {}, "agents": [{"agent_id": "a", '
         '"weight_share": NaN, "share_after_limits": 1}]}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {}, "agents": [{"agent_id": "a", '
         '"weight_share": 1e308, "share_after_limits": 0}]}\n', "Line 1"),
        ('{"carry_over": true, "balances_after": {}, "agents": [{"agent_id": "a", '
         '"weight_share": 1, "share_after_limits": %d}]}\n' % 10**400, "Line 1"),
        ('{"carry_over": true, "balances_after": {"a": "%s"}, "agents": []}\n' % ("9" * 40),
         "Line 1"),
        ('{"carry_over": true, "balances_after": {"a": "-1000000000001"}, "agents": []}\n',
         "Line 1"),
    ])
    def test_a_log_that_cannot_be_trusted_is_refused(self, tmp_path, content, message):
        log = tmp_path / "log"
        log.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            read_history(str(log))

    def test_bytes_that_are_not_text_are_refused(self, tmp_path):
        log = tmp_path / "log"
        log.write_bytes(b"\xff\xfe\n")
        with pytest.raises(ValueError, match="cannot be read"):
            read_history(str(log))


class TestLock:
    def test_a_second_run_is_refused_while_the_first_holds_the_log(self, tmp_path):
        log = str(tmp_path / "log")
        with lock(log):
            with pytest.raises(LockError, match="log.lock"):
                with lock(log):
                    pass
        with lock(log):
            pass

    def test_a_lock_removed_by_hand_is_not_an_error(self, tmp_path):
        log = str(tmp_path / "log")
        with lock(log):
            os.remove(lock_path(log))

    def test_another_runs_lock_is_left_alone(self, tmp_path):
        log = str(tmp_path / "log")
        with lock(log):
            os.remove(lock_path(log))  # Removed by hand, then taken by a second run.
            (tmp_path / "log.lock").write_text("", encoding="utf-8")
        assert (tmp_path / "log.lock").exists()

    def test_a_log_reached_by_a_link_shares_its_lock(self, tmp_path):
        target, link = tmp_path / "log", tmp_path / "link"
        try:
            os.symlink(str(target), str(link))
        except (OSError, NotImplementedError):
            pytest.skip("no symbolic links here")
        with lock(str(target)):
            with pytest.raises(LockError):
                with lock(str(link)):
                    pass

    def test_a_folder_that_cannot_be_made_is_not_reported_as_in_use(self, tmp_path):
        (tmp_path / "plain").write_text("", encoding="utf-8")
        with pytest.raises(LockError, match="Could not lock"):
            with lock(str(tmp_path / "plain" / "log")):
                pass

    def test_the_lock_is_removed_when_the_run_fails(self, tmp_path):
        with pytest.raises(RuntimeError):
            with lock(str(tmp_path / "log")):
                raise RuntimeError("boom")
        assert not (tmp_path / "log.lock").exists()
