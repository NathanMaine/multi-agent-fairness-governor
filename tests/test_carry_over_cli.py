"""``allocate --carry-over`` from the command line."""

import json
import os

import pytest

from tests.test_cli import run_module

AGENTS = [{"agent_id": "a"}, {"agent_id": "b"}, {"agent_id": "c"}]


@pytest.fixture
def work(tmp_path):
    """A one-task batch for three equal agents, with no log yet."""
    (tmp_path / "tasks.json").write_text('[{"task_id": "t"}]', encoding="utf-8")
    (tmp_path / "agents.json").write_text(json.dumps(AGENTS), encoding="utf-8")
    return tmp_path


def allocate(work, *extra, log="log.jsonl"):
    args = [
        "allocate",
        "--tasks", str(work / "tasks.json"),
        "--agents", str(work / "agents.json"),
        "--policy", "fixtures/policy.json",
    ]
    if log is not None:
        args += ["--log", str(work / log)]
    return run_module(*args, *extra)


def carry(work, *extra, **kwargs):
    proc = allocate(work, "--carry-over", *extra, **kwargs)
    assert proc.returncode == 0, proc.stderr
    return proc


def records(work):
    return [json.loads(line) for line in (work / "log.jsonl").read_text(encoding="utf-8").splitlines()]


def assert_refused(proc, *fragments):
    assert proc.returncode == 1, proc.stderr
    assert proc.stdout == ""
    lines = proc.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith("Error: "), proc.stderr
    for fragment in fragments:
        assert fragment in lines[0]


class TestMemory:
    def test_runs_take_turns_through_the_log(self, work):
        got = [json.loads(carry(work).stdout)["allocation"][0]["agent_id"] for _ in range(4)]
        assert got == ["a", "b", "c", "a"]

    def test_first_run_output_and_record(self, work):
        proc = carry(work)
        output = json.loads(proc.stdout)
        third = 1 / 3
        assert output["metrics"]["runs_remembered"] == 0
        assert output["metrics"]["agents"][0] == {
            "agent_id": "a", "weight": 1, "capacity": None, "weight_share": third,
            "assigned": 1, "at_capacity": False, "result": "on_share",
            "share_after_limits": third, "owed_before": 0.0, "owed_after": -2 / 3,
        }
        record = records(work)[0]
        assert record["carry_over"] is True
        assert record["balances_before"] == {}
        assert record["balances_after"] == {"a": "-2/3", "b": "1/3", "c": "1/3"}
        assert record["agents"] == output["metrics"]["agents"]
        assert record["run_digest"] == output["run_digest"]
        assert "no earlier carry-over runs" in proc.stderr

    def test_second_run_reports_what_it_remembered(self, work):
        first = json.loads(carry(work).stdout)
        second = carry(work)
        output = json.loads(second.stdout)
        assert output["metrics"]["runs_remembered"] == 1
        assert records(work)[1]["balances_before"] == {"a": "-2/3", "b": "1/3", "c": "1/3"}
        assert output["run_digest"] != first["run_digest"]
        assert "no earlier" not in second.stderr

    def test_without_the_option_nothing_new_appears(self, work):
        carry(work)
        proc = allocate(work)
        output = json.loads(proc.stdout)
        assert output["allocation"][0]["agent_id"] == "a"  # Memory is not consulted.
        assert "runs_remembered" not in output["metrics"]
        assert "owed_after" not in output["metrics"]["agents"][0]
        assert "carry_over" not in records(work)[1]
        assert "balances_after" not in records(work)[1]

    def test_falling_behind_agents_are_named(self, work):
        (work / "tasks.json").write_text(
            json.dumps([{"task_id": i} for i in range(10)]), encoding="utf-8"
        )
        (work / "agents.json").write_text(
            '[{"agent_id": "a", "capacity": 1}, {"agent_id": "b"}]', encoding="utf-8"
        )
        carry(work)
        proc = carry(work)
        assert json.loads(proc.stdout)["metrics"]["fairness_label"] == "falling_behind"
        assert records(work)[1]["fairness_label"] == "falling_behind"
        assert "Falling behind: 'a' share by weight 10, after limits 2 over 2 runs\n" in proc.stderr

    def test_saved_output_matches_its_line(self, work):
        out = work / "out.json"
        carry(work, "--out", str(out))
        assert json.loads(out.read_text(encoding="utf-8"))["run_digest"] == records(work)[0]["run_digest"]


class TestUsage:
    @pytest.mark.parametrize("log", [None, ""])
    def test_a_log_is_required(self, work, log):
        args = ["--carry-over"] if log is None else ["--carry-over", "--log", ""]
        proc = allocate(work, *args, log=None)
        assert proc.returncode == 2
        assert "--carry-over needs --log" in proc.stderr
        assert proc.stdout == ""

    @pytest.mark.parametrize("target", [os.devnull, "folder"])
    def test_the_log_must_be_a_file(self, work, target):
        if target == "folder":
            target = str(work)
        proc = allocate(work, "--carry-over", "--log", target, log=None)
        assert proc.returncode == 2
        assert "regular file" in proc.stderr
        assert proc.stdout == ""

    def test_out_must_not_be_the_lock_file(self, work):
        proc = allocate(work, "--carry-over", "--out", str(work / "log.jsonl.lock"))
        assert proc.returncode == 2
        assert "lock" in proc.stderr
        assert not (work / "log.jsonl").exists()


class TestUntrustworthyLog:
    @pytest.mark.parametrize("content, fragment", [
        ('{"carry_over": true', "cut off"),
        ('nonsense\n', "Line 1"),
    ])
    def test_nothing_is_assigned_or_changed(self, work, content, fragment):
        (work / "log.jsonl").write_text(content, encoding="utf-8")
        out = work / "out.json"
        assert_refused(allocate(work, "--carry-over", "--out", str(out)), fragment)
        assert (work / "log.jsonl").read_text(encoding="utf-8") == content
        assert not out.exists()
        assert not (work / "log.jsonl.lock").exists()

    def test_an_existing_lock_stops_the_run_and_stays(self, work):
        lock = work / "log.jsonl.lock"
        lock.write_text("", encoding="utf-8")
        assert_refused(allocate(work, "--carry-over"), "log.jsonl.lock")
        assert lock.exists()
        assert not (work / "log.jsonl").exists()

    def test_the_lock_is_gone_after_success_and_failure(self, work):
        carry(work)
        assert not (work / "log.jsonl.lock").exists()
        proc = allocate(work, "--carry-over", "--out", str(work / "missing" / "out.json"))
        assert_refused(proc, "Could not write allocation output")
        assert not (work / "log.jsonl.lock").exists()
        assert len(records(work)) == 1  # A run that delivered nothing is not remembered.
