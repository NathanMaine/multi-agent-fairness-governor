"""What a run prints and records, compared value by value.

Expected values are worked out from the documented rules, not copied from a run.
Weights 1, 2 and 1 give agents the tasks in the order b, a, b, c, then repeat.
With priority on, the fixture tasks are taken as t2, t5, t1, t3, t6, t4.
"""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from tests.test_cli import run_module

WEIGHTED = (
    "--tasks", "fixtures/tasks.json",
    "--agents", "fixtures/agents.json",
    "--policy", "fixtures/policy.json",
)


def _pairs(*pairs):
    return [{"task_id": task, "agent_id": "agent-" + agent} for task, agent in pairs]


# Six tasks: agent-a gets 2, agent-b 3, agent-c 1. Each rounds its share of 1.5, 3, 1.5.
EXPECTED = {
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
    }
