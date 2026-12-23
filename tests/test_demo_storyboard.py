"""Tests for the display transforms the demo capture applies to real output."""

import json

from scripts.demo import storyboard


def test_normalize_replaces_longest_paths_first_and_strips_colour():
    text = "\x1b[32mok\x1b[0m /srv/a/tmp/run/file.json from /srv/a"
    result = storyboard.normalize(text, {"/srv/a": "~", "/srv/a/tmp/run": "/workspace"})
    assert result == "ok /workspace/file.json from ~"


def test_normalize_pins_evidence_timestamps():
    record = '{"timestamp": "2031-07-04T12:34:56.789012+00:00", "task_count": 1}'
    assert json.loads(storyboard.normalize(record, {}))["timestamp"] == storyboard.DEMO_TIME


def test_compact_allocation_changes_layout_not_data():
    data = {"allocation": [{"task_id": "a", "agent_id": "b"}], "metrics": {"max_tasks": 1}}
    result = storyboard.compact_allocation(json.dumps(data, indent=2))
    assert '{ "task_id": "a", "agent_id": "b" }' in result
    assert json.loads(result) == data


def test_compact_allocation_puts_per_agent_counts_on_one_line():
    data = {"metrics": {"task_count_per_agent": {"a": 1, "b": 2}, "max_tasks": 2}}
    result = storyboard.compact_allocation(json.dumps(data, indent=2))
    assert '"task_count_per_agent": { "a": 1, "b": 2 },' in result
    assert json.loads(result) == data


def test_demo_personas_and_domains_are_synthetic():
    text = "".join(storyboard.FIXTURES.values())
    assert "alex-rivera" in text and "jordan-taylor" in text
    assert "http" not in text and "@" not in text
