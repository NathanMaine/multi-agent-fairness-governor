"""Tests for evidence logging."""

import json
import os
import tempfile

import pytest

from src.evidence import append_evidence, build_evidence_entry
from src.models import AllocationMetrics, PolicyConfig


class TestBuildEvidenceEntry:
    def test_fields_populated(self):
        policy = PolicyConfig(strategy="weighted_round_robin")
        metrics = AllocationMetrics(
            task_count_per_agent={"a": 3, "b": 2},
            max_tasks=3,
            min_tasks=2,
            skew_ratio=1.5,
            fairness_label="balanced",
        )
        entry = build_evidence_entry(policy, task_count=5, agent_count=2, metrics=metrics)

        assert entry.policy_id == "weighted_round_robin"
        assert entry.task_count == 5
        assert entry.agent_count == 2
        assert entry.skew_ratio == 1.5
        assert entry.fairness_label == "balanced"
        # Timestamp should be an ISO 8601 string.
        assert "T" in entry.timestamp


class TestAppendEvidence:
    def test_creates_file_and_writes_jsonl(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "evidence.jsonl")
            policy = PolicyConfig()
            metrics = AllocationMetrics(skew_ratio=1.0, fairness_label="balanced")
            entry = build_evidence_entry(policy, 10, 3, metrics)

            append_evidence(entry, log_path)

            with open(log_path) as f:
                lines = f.readlines()
            assert len(lines) == 1
            record = json.loads(lines[0])
            assert record["task_count"] == 10
            assert record["fairness_label"] == "balanced"

    def test_appends_multiple_entries(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "evidence.jsonl")
            policy = PolicyConfig()
            metrics = AllocationMetrics(skew_ratio=1.0, fairness_label="balanced")

            for i in range(3):
                entry = build_evidence_entry(policy, 10 + i, 3, metrics)
                append_evidence(entry, log_path)

            with open(log_path) as f:
                lines = f.readlines()
            assert len(lines) == 3

    def test_creates_parent_directories(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = os.path.join(tmpdir, "nested", "dir", "evidence.jsonl")
            policy = PolicyConfig()
            metrics = AllocationMetrics(skew_ratio=1.0, fairness_label="balanced")
            entry = build_evidence_entry(policy, 5, 2, metrics)

            append_evidence(entry, log_path)
            assert os.path.exists(log_path)


class TestEvidenceExplainsRun:
    """The record must show dropped work and which policy settings applied."""

    @staticmethod
    def _entry(policy=None, unassigned=()):
        metrics = AllocationMetrics(unassigned_tasks=list(unassigned))
        return build_evidence_entry(policy or PolicyConfig(), 3, 1, metrics)

    def test_unassigned_count_recorded(self, tmp_path):
        log = tmp_path / "evidence.jsonl"
        append_evidence(self._entry(unassigned=["t2", "t3"]), str(log))
        record = json.loads(log.read_text())
        assert record["unassigned_count"] == 2
        assert record["policy_hash"].startswith("sha256:")
        assert record["policy_id"] == "weighted_round_robin"

    @pytest.mark.parametrize(
        "changed", [{"respect_priority": False}, {"max_skew_ratio": 3.0}]
    )
    def test_policy_hash_changes_with_any_setting(self, changed):
        assert self._entry().policy_hash != self._entry(PolicyConfig(**changed)).policy_hash

    def test_policy_hash_is_stable_across_equivalent_spellings(self):
        hashes = {self._entry(PolicyConfig(max_skew_ratio=v)).policy_hash for v in (2, 2.0, "2.0")}
        assert len(hashes) == 1
