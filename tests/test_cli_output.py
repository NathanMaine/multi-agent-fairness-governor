"""What a run prints and records, compared value by value.

Expected values are worked out from the documented rules, not copied from a run.
Weights 1, 2 and 1 give agents the tasks in the order b, a, b, c, then repeat.
With priority on, the fixture tasks are taken as t2, t5, t1, t3, t6, t4.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_cli import run_module

WEIGHTED = (
    "--tasks", "fixtures/tasks.json",
    "--agents", "fixtures/agents.json",
    "--policy", "fixtures/policy.json",
)


def _pairs(*pairs):
    return [{"task_id": task, "agent_id": "agent-" + agent} for task, agent in pairs]


def _row(agent, weight, share, assigned, capacity=None, at_capacity=False, result="on_share"):
    return {
        "agent_id": agent, "weight": weight, "capacity": capacity, "weight_share": share,
        "assigned": assigned, "at_capacity": at_capacity, "result": result,
    }


ROWS = [
    _row("agent-a", 1, 1.5, 2),
    _row("agent-b", 2, 3.0, 3),
    _row("agent-c", 1, 1.5, 1),
]

# What the digest covers, written out by hand: keys sorted, no spaces.
CANONICAL = (
    b'{"agents":[["agent-a",1,null],["agent-b",2,null],["agent-c",1,null]],'
    b'"allocator_version":1,'
    b'"assignments":[["t2","agent-b"],["t5","agent-a"],["t1","agent-b"],'
    b'["t3","agent-c"],["t6","agent-b"],["t4","agent-a"]],'
    b'"policy":{"max_skew_ratio":2.0,"respect_priority":true,"strategy":"weighted_round_robin"},'
    b'"tasks":[["t1","normal"],["t2","high"],["t3","normal"],'
    b'["t4","low"],["t5","high"],["t6","normal"]]}'
)
DIGEST = "sha256:" + hashlib.sha256(CANONICAL).hexdigest()

# Six tasks: agent-a gets 2, agent-b 3, agent-c 1. Each rounds its share of 1.5, 3, 1.5.
EXPECTED = {
    "run_digest": DIGEST,
    "allocation": _pairs(
        ("t2", "b"), ("t5", "a"), ("t1", "b"), ("t3", "c"), ("t6", "b"), ("t4", "a")
    ),
    "metrics": {
        "task_count_per_agent": {"agent-a": 2, "agent-b": 3, "agent-c": 1},
        "max_tasks": 3,
        "min_tasks": 1,
        "skew_ratio": 3.0,
        "weighted_skew_ratio": 2.0,
        "excess_skew_ratio": 1.0,
        "fairness_label": "balanced",
        "agents": ROWS,
    },
}

SUMMARY = (
    "\nSummary: 6 of 6 tasks allocated to 3 agents "
    "(strategy=weighted_round_robin, fairness=balanced, "
    "skew=3.0, weighted_skew=2.0, excess_skew=1.0)\n"
)


def test_stdout_and_summary_for_the_fixture_run():
    proc = run_module("allocate", *WEIGHTED)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == EXPECTED
    assert proc.stderr == SUMMARY


def test_out_file_holds_the_same_result(tmp_path):
    out = tmp_path / "allocation.json"
    proc = run_module("allocate", *WEIGHTED, "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(out.read_text(encoding="utf-8")) == EXPECTED
    assert proc.stdout == "Allocation written to {}\n".format(out)


def test_policy_without_priority_keeps_file_order():
    proc = run_module(
        "allocate",
        "--tasks", "fixtures/tasks.json",
        "--agents", "fixtures/agents.json",
        "--policy", "fixtures/policy_no_priority.json",
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["allocation"] == _pairs(
        ("t1", "b"), ("t2", "a"), ("t3", "b"), ("t4", "c"), ("t5", "b"), ("t6", "a")
    )


def test_tasks_over_capacity_are_listed_and_warned(tmp_path):
    agents = tmp_path / "agents.json"
    agents.write_text(
        json.dumps([
            {"agent_id": "agent-a", "weight": 1, "capacity": 1},
            {"agent_id": "agent-b", "weight": 2, "capacity": 2},
            {"agent_id": "agent-c", "weight": 1, "capacity": 1},
        ]),
        encoding="utf-8",
    )
    proc = run_module(
        "allocate",
        "--tasks", "fixtures/tasks.json",
        "--agents", str(agents),
        "--policy", "fixtures/policy.json",
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result["allocation"] == _pairs(("t2", "b"), ("t5", "a"), ("t1", "b"), ("t3", "c"))
    assert result["metrics"]["unassigned_tasks"] == ["t6", "t4"]
    assert proc.stderr == (
        "\nSummary: 4 of 6 tasks allocated to 3 agents "
        "(strategy=weighted_round_robin, fairness=incomplete, "
        "skew=2.0, weighted_skew=1.0, excess_skew=1.0)\n"
        "At capacity: 'agent-a' (1), 'agent-b' (2), 'agent-c' (1)\n"
        "Warning: 2 task(s) could not be assigned: ['t6', 't4']\n"
    )


def test_evidence_record_matches_the_run(tmp_path):
    log = tmp_path / "evidence.jsonl"
    before = datetime.now(timezone.utc)
    proc = run_module("allocate", *WEIGHTED, "--log", str(log))
    after = datetime.now(timezone.utc)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == "Evidence appended to {}\n".format(log) + SUMMARY

    record = json.loads(log.read_text(encoding="utf-8"))
    stamp = datetime.fromisoformat(record.pop("timestamp"))
    assert stamp.utcoffset() == timedelta(0)
    assert before <= stamp <= after

    settings = b'{"max_skew_ratio": 2.0, "respect_priority": true, "strategy": "weighted_round_robin"}'
    assert record == {
        "policy_id": "weighted_round_robin",
        "task_count": 6,
        "agent_count": 3,
        "skew_ratio": 3.0,
        "weighted_skew_ratio": 2.0,
        "excess_skew_ratio": 1.0,
        "fairness_label": "balanced",
        "unassigned_count": 0,
        "policy_hash": "sha256:" + hashlib.sha256(settings).hexdigest(),
        "schema_version": 2,
        "allocator_version": 1,
        "run_digest": DIGEST,
        "policy": {
            "strategy": "weighted_round_robin", "respect_priority": True, "max_skew_ratio": 2.0,
        },
        "agents": ROWS,
        "tasks": [
            ["t1", "normal"], ["t2", "high"], ["t3", "normal"],
            ["t4", "low"], ["t5", "high"], ["t6", "normal"],
        ],
        "assignments": [
            ["t2", "agent-b"], ["t5", "agent-a"], ["t1", "agent-b"],
            ["t3", "agent-c"], ["t6", "agent-b"], ["t4", "agent-a"],
        ],
    }


def _run_with_agents(tmp_path, agents, *extra):
    path = tmp_path / "agents.json"
    path.write_text(json.dumps(agents), encoding="utf-8")
    proc = run_module(
        "allocate",
        "--tasks", "fixtures/tasks.json",
        "--agents", str(path),
        "--policy", "fixtures/policy.json",
        *extra,
    )
    assert proc.returncode == 0, proc.stderr
    return proc


def test_capped_agent_is_named_on_stderr(tmp_path):
    proc = _run_with_agents(tmp_path, [{"agent_id": "a", "capacity": 1}, {"agent_id": "b"}])
    assert json.loads(proc.stdout)["metrics"]["agents"] == [
        _row("a", 1, 3.0, 1, capacity=1, at_capacity=True, result="capped"),
        _row("b", 1, 3.0, 5, result="above_share"),
    ]
    assert proc.stderr == (
        "\nSummary: 6 of 6 tasks allocated to 2 agents "
        "(strategy=weighted_round_robin, fairness=constrained, "
        "skew=5.0, weighted_skew=5.0, excess_skew=1.0)\n"
        "Off share: 'b' got 5, share by weight 3; 'a' got 1, share by weight 3\n"
        "At capacity: 'a' (1)\n"
    )


def test_stderr_names_at_most_ten_agents(tmp_path):
    tasks = tmp_path / "tasks.json"
    tasks.write_text(json.dumps([{"task_id": i} for i in range(39)]), encoding="utf-8")
    agents = tmp_path / "agents.json"
    capped = [{"agent_id": "a{}".format(i), "capacity": 1} for i in range(12)]
    agents.write_text(json.dumps(capped + [{"agent_id": "open"}]), encoding="utf-8")
    proc = run_module(
        "allocate", "--tasks", str(tasks), "--agents", str(agents), "--policy", "fixtures/policy.json"
    )
    off_share, at_capacity = proc.stderr.splitlines()[-2:]
    # The agent that took the extra work is named even when the list is cut.
    assert off_share.startswith("Off share: 'open' got 27, share by weight 3; ")
    assert off_share.count(" got ") == 10
    assert off_share.endswith("; and 3 more")
    assert at_capacity.startswith("At capacity: ")
    assert at_capacity.count("(1)") == 10
    assert at_capacity.endswith(", and 2 more")


def test_newline_in_an_agent_id_stays_on_one_line(tmp_path):
    proc = _run_with_agents(tmp_path, [{"agent_id": "a\nb", "capacity": 1}, {"agent_id": "c"}])
    lines = proc.stderr.splitlines()
    assert len(lines) == 4, proc.stderr
    assert lines[3] == "At capacity: 'a\\nb' (1)"


def test_lone_surrogate_in_an_id_still_gets_a_digest(tmp_path):
    proc = _run_with_agents(tmp_path, [{"agent_id": "\ud800", "capacity": 1}, {"agent_id": "c"}])
    assert json.loads(proc.stdout)["run_digest"].startswith("sha256:")


def test_identical_inputs_print_identical_output():
    first = run_module("allocate", *WEIGHTED)
    second = run_module("allocate", *WEIGHTED)
    assert first.stdout == second.stdout


def _refuse(constant):
    raise AssertionError("not valid JSON: " + constant)


def test_infinite_skew_limit_still_gives_a_valid_line(tmp_path):
    policy = tmp_path / "policy.json"
    policy.write_text('{"max_skew_ratio": "inf"}', encoding="utf-8")
    log = tmp_path / "evidence.jsonl"
    proc = run_module(
        "allocate",
        "--tasks", "fixtures/tasks.json",
        "--agents", "fixtures/agents.json",
        "--policy", str(policy),
        "--log", str(log),
    )
    assert proc.returncode == 0, proc.stderr
    record = json.loads(log.read_text(encoding="utf-8"), parse_constant=_refuse)
    assert record["policy"]["max_skew_ratio"] == "inf"


def test_saved_allocation_matches_its_log_line(tmp_path):
    out, log = tmp_path / "allocation.json", tmp_path / "evidence.jsonl"
    proc = run_module("allocate", *WEIGHTED, "--out", str(out), "--log", str(log))
    assert proc.returncode == 0, proc.stderr
    saved = json.loads(out.read_text(encoding="utf-8"))
    record = json.loads(log.read_text(encoding="utf-8"))
    assert saved["run_digest"] == record["run_digest"] == DIGEST


def test_version_1_lines_are_left_as_they_are(tmp_path):
    log = tmp_path / "evidence.jsonl"
    old = '{"timestamp": "2026-01-01T00:00:00+00:00", "fairness_label": "balanced"}\n'
    log.write_text(old, encoding="utf-8")
    proc = run_module("allocate", *WEIGHTED, "--log", str(log))
    assert proc.returncode == 0, proc.stderr
    lines = log.read_text(encoding="utf-8").splitlines(True)
    assert lines[0] == old
    assert json.loads(lines[1])["schema_version"] == 2


def test_balanced_run_names_nobody_even_with_a_full_agent(tmp_path):
    proc = _run_with_agents(tmp_path, [{"agent_id": "a", "capacity": 3}, {"agent_id": "b"}])
    assert json.loads(proc.stdout)["metrics"]["fairness_label"] == "balanced"
    assert "At capacity" not in proc.stderr and "Off share" not in proc.stderr


def test_large_shares_are_printed_in_full(tmp_path):
    tasks = tmp_path / "tasks.json"
    tasks.write_text(json.dumps([{"task_id": i} for i in range(200001)]), encoding="utf-8")
    agents = tmp_path / "agents.json"
    agents.write_text('[{"agent_id": "a", "capacity": 1}, {"agent_id": "b"}]', encoding="utf-8")
    proc = run_module(
        "allocate", "--tasks", str(tasks), "--agents", str(agents), "--policy", "fixtures/policy.json"
    )
    assert "'a' got 1, share by weight 100000.5\n" in proc.stderr


@pytest.mark.parametrize("field", ["weight", "capacity"])
def test_absurdly_large_numbers_give_a_one_line_error(tmp_path, field):
    agents = tmp_path / "agents.yaml"
    agents.write_text("- agent_id: a\n  {}: 0x{}\n".format(field, "f" * 4000), encoding="utf-8")
    proc = run_module(
        "allocate",
        "--tasks", "fixtures/tasks.json",
        "--agents", str(agents),
        "--policy", "fixtures/policy.json",
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.splitlines() == ["Error: Agent 'a' {} is out of range".format(field)]
