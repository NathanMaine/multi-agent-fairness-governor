"""Tests for the CLI entry point."""

import json
import os
import subprocess
import sys
import tempfile

import pytest
from click.testing import CliRunner

from src.cli import cli


FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "..", "fixtures")
REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


def run_module(*args):
    """Run ``python -m src`` in a subprocess so stdout and stderr stay separate."""
    return subprocess.run(
        [sys.executable, "-m", "src", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )


class TestAllocateCommand:
    def setup_method(self):
        self.runner = CliRunner()
        self.tasks_path = os.path.join(FIXTURES_DIR, "tasks.json")
        self.agents_path = os.path.join(FIXTURES_DIR, "agents.json")
        self.policy_path = os.path.join(FIXTURES_DIR, "policy.json")

    def test_basic_allocation_to_stdout(self):
        result = self.runner.invoke(cli, [
            "allocate",
            "--tasks", self.tasks_path,
            "--agents", self.agents_path,
            "--policy", self.policy_path,
        ])
        assert result.exit_code == 0
        output = json.loads(result.output.split("\n\n")[0])  # Before the summary
        assert "allocation" in output
        assert "metrics" in output
        assert len(output["allocation"]) == 6

    def test_output_to_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "result.json")
            result = self.runner.invoke(cli, [
                "allocate",
                "--tasks", self.tasks_path,
                "--agents", self.agents_path,
                "--policy", self.policy_path,
                "--out", out_path,
            ])
            assert result.exit_code == 0
            assert os.path.exists(out_path)
            with open(out_path) as f:
                data = json.load(f)
            assert "allocation" in data
            assert "metrics" in data

    def test_evidence_log_created(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "evidence.jsonl")
            result = self.runner.invoke(cli, [
                "allocate",
                "--tasks", self.tasks_path,
                "--agents", self.agents_path,
                "--policy", self.policy_path,
                "--log", log_path,
            ])
            assert result.exit_code == 0
            assert os.path.exists(log_path)
            with open(log_path) as f:
                lines = f.readlines()
            assert len(lines) == 1
            record = json.loads(lines[0])
            assert "timestamp" in record
            assert "fairness_label" in record

    def test_metrics_contain_expected_fields(self):
        result = self.runner.invoke(cli, [
            "allocate",
            "--tasks", self.tasks_path,
            "--agents", self.agents_path,
            "--policy", self.policy_path,
        ])
        assert result.exit_code == 0
        output = json.loads(result.output.split("\n\n")[0])
        metrics = output["metrics"]
        assert "task_count_per_agent" in metrics
        assert "max_tasks" in metrics
        assert "min_tasks" in metrics
        assert "skew_ratio" in metrics
        assert "fairness_label" in metrics

    def test_missing_tasks_file_errors(self):
        result = self.runner.invoke(cli, [
            "allocate",
            "--tasks", "/nonexistent/tasks.json",
            "--agents", self.agents_path,
            "--policy", self.policy_path,
        ])
        assert result.exit_code != 0

    def test_capacity_constrained_allocation(self):
        agents_path = os.path.join(FIXTURES_DIR, "agents_with_capacity.json")
        result = self.runner.invoke(cli, [
            "allocate",
            "--tasks", self.tasks_path,
            "--agents", agents_path,
            "--policy", self.policy_path,
        ])
        assert result.exit_code == 0
        output = json.loads(result.output.split("\n\n")[0])
        assert "allocation" in output


class TestStdoutContract:
    def test_stdout_is_pure_json_when_logging_evidence(self, tmp_path):
        proc = run_module(
            "allocate",
            "--tasks", "fixtures/tasks.json",
            "--agents", "fixtures/agents.json",
            "--policy", "fixtures/policy.json",
            "--log", str(tmp_path / "evidence.jsonl"),
        )
        assert proc.returncode == 0
        output = json.loads(proc.stdout)
        assert len(output["allocation"]) == 6
        assert "Evidence appended to" in proc.stderr


class TestCliErrors:
    """Expected failures give one plain message, exit 1, and no traceback."""

    @staticmethod
    def _allocate(tasks="fixtures/tasks.json", agents="fixtures/agents.json", extra=()):
        return run_module(
            "allocate",
            "--tasks", str(tasks),
            "--agents", str(agents),
            "--policy", "fixtures/policy.json",
            *extra,
        )

    @staticmethod
    def _assert_clean_error(proc, *fragments):
        assert proc.returncode == 1
        assert "Traceback" not in proc.stderr
        lines = proc.stderr.strip().splitlines()
        assert len(lines) == 1, proc.stderr
        assert lines[0].startswith("Error: ")
        for fragment in fragments:
            assert fragment in lines[0]

    @pytest.mark.parametrize(
        "name, content, fragment",
        [
            ("t.json", b'[{"priority": "high"}]', "missing required field 'task_id'"),
            ("t.json", b"not json", "Failed to parse JSON"),
            ("t.yaml", b"- task_id: [unclosed\n", "Failed to parse YAML"),
            ("t.yaml", b"- task_id: 2026-13-45\n", "Failed to parse YAML"),
            ("t.json", b"\xff\xfe\x00", "is not valid UTF-8"),
        ],
    )
    def test_bad_tasks_file(self, tmp_path, name, content, fragment):
        path = tmp_path / name
        path.write_bytes(content)
        log = tmp_path / "evidence.jsonl"
        proc = self._allocate(tasks=path, extra=["--log", str(log)])
        self._assert_clean_error(proc, fragment)
        assert proc.stdout == ""
        assert not log.exists()

    def test_bad_agent_field(self, tmp_path):
        path = tmp_path / "agents.json"
        path.write_text('[{"agent_id": "a", "weight": "2"}]')
        self._assert_clean_error(self._allocate(agents=path), "weight must be an integer")

    def test_input_path_is_a_directory(self, tmp_path):
        self._assert_clean_error(self._allocate(tasks=tmp_path), str(tmp_path))

    def test_unwritable_out(self, tmp_path):
        out = tmp_path / "missing" / "out.json"
        proc = self._allocate(extra=["--out", str(out)])
        self._assert_clean_error(proc, "Could not write allocation output", str(out))

    def test_failed_evidence_says_output_was_already_produced(self, tmp_path):
        out = tmp_path / "out.json"
        proc = self._allocate(extra=["--out", str(out), "--log", str(tmp_path)])
        self._assert_clean_error(proc, "evidence was not recorded", str(tmp_path))
        assert out.exists()


class TestPartialCompletion:
    def test_dropped_tasks_show_in_summary_and_evidence(self, tmp_path):
        agents = tmp_path / "agents.json"
        agents.write_text('[{"agent_id": "a", "capacity": 0}]')
        log = tmp_path / "evidence.jsonl"
        proc = run_module(
            "allocate",
            "--tasks", "fixtures/tasks.json",
            "--agents", str(agents),
            "--policy", "fixtures/policy.json",
            "--log", str(log),
        )
        assert proc.returncode == 0
        assert "Summary: 0 of 6 tasks allocated" in proc.stderr
        assert json.loads(log.read_text())["unassigned_count"] == 6


class TestCliErrorEdges:
    @pytest.mark.parametrize(
        "content, fragment",
        [
            ("- task_id: a\n  priority: |\n    high\n", "Invalid priority"),
            ("- task_id: !!bool abc\n", "Failed to parse YAML"),
            ('- task_id: !!int ""\n', "Failed to parse YAML"),
        ],
    )
    def test_awkward_yaml_gives_one_line_error(self, tmp_path, content, fragment):
        path = tmp_path / "tasks.yaml"
        path.write_text(content)
        proc = TestCliErrors._allocate(tasks=path)
        TestCliErrors._assert_clean_error(proc, fragment)

    def test_deeply_nested_json_gives_one_line_error(self, tmp_path):
        path = tmp_path / "tasks.json"
        path.write_text("[" * 100_000 + "]" * 100_000)
        proc = TestCliErrors._allocate(tasks=path)
        TestCliErrors._assert_clean_error(proc, "Failed to parse JSON")

    def test_missing_pyyaml_is_reported(self, tmp_path, monkeypatch):
        monkeypatch.setattr("src.loader.yaml", None)
        path = tmp_path / "tasks.yaml"
        path.write_text("- task_id: t1\n")
        result = CliRunner().invoke(cli, [
            "allocate",
            "--tasks", str(path),
            "--agents", os.path.join(FIXTURES_DIR, "agents.json"),
            "--policy", os.path.join(FIXTURES_DIR, "policy.json"),
        ])
        assert result.exit_code == 1
        assert "Error: PyYAML is required" in result.output


class TestWeightedSkewOutput:
    def test_fixture_run_reports_weighted_skew_everywhere(self, tmp_path):
        log = tmp_path / "evidence.jsonl"
        proc = run_module(
            "allocate",
            "--tasks", "fixtures/tasks.json",
            "--agents", "fixtures/agents.json",
            "--policy", "fixtures/policy.json",
            "--log", str(log),
        )
        metrics = json.loads(proc.stdout)["metrics"]
        # Weights 1:2:1 with counts 2:3:1 give loads of 2, 1.5, and 1 per unit of weight,
        # but every count is its share (1.5, 3, 1.5) rounded up or down.
        assert metrics["skew_ratio"] == 3.0
        assert metrics["weighted_skew_ratio"] == 2.0
        assert metrics["excess_skew_ratio"] == 1.0
        assert metrics["fairness_label"] == "balanced"
        assert "skew=3.0, weighted_skew=2.0, excess_skew=1.0" in proc.stderr
        record = json.loads(log.read_text())
        assert record["weighted_skew_ratio"] == 2.0
        assert record["excess_skew_ratio"] == 1.0
        assert record["fairness_label"] == "balanced"


def test_error_message_keeps_repeated_spaces_in_paths(tmp_path):
    path = tmp_path / "two  spaces.json"
    path.write_text("not json")
    proc = TestCliErrors._allocate(tasks=path)
    TestCliErrors._assert_clean_error(proc, "two  spaces.json")
