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
