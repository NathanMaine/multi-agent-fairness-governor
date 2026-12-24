"""Tests for input loaders."""

import json
import os
import tempfile

import pytest

from src.loader import load_agents, load_policy, load_tasks


FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "..", "fixtures")


class TestLoadTasks:
    def test_load_fixture(self):
        tasks = load_tasks(os.path.join(FIXTURES_DIR, "tasks.json"))
        assert len(tasks) == 6
        assert tasks[0].task_id == "t1"
        assert tasks[1].priority == "high"

    def test_missing_file_raises(self):
        with pytest.raises(FileNotFoundError):
            load_tasks("/nonexistent/path/tasks.json")

    def test_invalid_json_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write("not json")
            f.flush()
            try:
                with pytest.raises(ValueError, match="Failed to parse JSON"):
                    load_tasks(f.name)
            finally:
                os.unlink(f.name)

    def test_non_array_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({"task_id": "t1"}, f)
            f.flush()
            try:
                with pytest.raises(ValueError, match="must contain a JSON array"):
                    load_tasks(f.name)
            finally:
                os.unlink(f.name)

    def test_missing_task_id_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"priority": "high"}], f)
            f.flush()
            try:
                with pytest.raises(ValueError, match="missing required field 'task_id'"):
                    load_tasks(f.name)
            finally:
                os.unlink(f.name)

    def test_invalid_priority_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"task_id": "t1", "priority": "critical"}], f)
            f.flush()
            try:
                with pytest.raises(ValueError, match="Invalid priority"):
                    load_tasks(f.name)
            finally:
                os.unlink(f.name)

    def test_default_priority(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"task_id": "t1"}], f)
            f.flush()
            try:
                tasks = load_tasks(f.name)
                assert tasks[0].priority == "normal"
            finally:
                os.unlink(f.name)


class TestLoadAgents:
    def test_load_fixture(self):
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents.json"))
        assert len(agents) == 3
        assert agents[0].agent_id == "agent-a"
        assert agents[1].weight == 2

    def test_load_fixture_with_capacity(self):
        agents = load_agents(os.path.join(FIXTURES_DIR, "agents_with_capacity.json"))
        assert agents[0].capacity == 2
        assert agents[2].capacity == 1

    def test_missing_agent_id_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"weight": 1}], f)
            f.flush()
            try:
                with pytest.raises(ValueError, match="missing required field 'agent_id'"):
                    load_agents(f.name)
            finally:
                os.unlink(f.name)

    def test_default_weight(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([{"agent_id": "a1"}], f)
            f.flush()
            try:
                agents = load_agents(f.name)
                assert agents[0].weight == 1
                assert agents[0].capacity is None
            finally:
                os.unlink(f.name)


class TestLoadPolicy:
    def test_load_fixture(self):
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy.json"))
        assert policy.strategy == "weighted_round_robin"
        assert policy.respect_priority is True
        assert policy.max_skew_ratio == 2.0

    def test_load_no_priority(self):
        policy = load_policy(os.path.join(FIXTURES_DIR, "policy_no_priority.json"))
        assert policy.respect_priority is False

    def test_non_object_raises(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump([1, 2, 3], f)
            f.flush()
            try:
                with pytest.raises(ValueError, match="must contain a JSON object"):
                    load_policy(f.name)
            finally:
                os.unlink(f.name)

    def test_defaults_when_empty(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump({}, f)
            f.flush()
            try:
                policy = load_policy(f.name)
                assert policy.strategy == "weighted_round_robin"
                assert policy.respect_priority is True
                assert policy.max_skew_ratio == 2.0
            finally:
                os.unlink(f.name)


class TestPolicyTypesFromFile:
    @pytest.mark.parametrize(
        "body, message",
        [
            ({"respect_priority": "false"}, "respect_priority must be true or false"),
            ({"max_skew_ratio": None}, "max_skew_ratio must be a number"),
            ({"max_skew_ratio": True}, "max_skew_ratio must be a number"),
        ],
    )
    def test_wrong_type_raises(self, tmp_path, body, message):
        path = tmp_path / "policy.json"
        path.write_text(json.dumps(body))
        with pytest.raises(ValueError, match=message):
            load_policy(str(path))


class TestIdentifiers:
    """Ids must be present, non-blank, scalar, and unique."""

    @staticmethod
    def _write(tmp_path, entries):
        path = tmp_path / "input.json"
        path.write_text(json.dumps(entries))
        return str(path)

    @pytest.mark.parametrize("loader, key", [(load_tasks, "task_id"), (load_agents, "agent_id")])
    @pytest.mark.parametrize("value", [None, True, "", "   ", [], {"a": 1}])
    def test_invalid_id_raises(self, tmp_path, loader, key, value):
        with pytest.raises(ValueError, match=f"invalid '{key}'"):
            loader(self._write(tmp_path, [{key: value}]))

    @pytest.mark.parametrize("loader, key", [(load_tasks, "task_id"), (load_agents, "agent_id")])
    @pytest.mark.parametrize("pair", [("x", "x"), (1, "1")])
    def test_duplicate_id_raises(self, tmp_path, loader, key, pair):
        with pytest.raises(ValueError, match=f"index 1 repeats {key}"):
            loader(self._write(tmp_path, [{key: pair[0]}, {key: pair[1]}]))

    def test_numeric_ids_still_accepted(self, tmp_path):
        tasks = load_tasks(self._write(tmp_path, [{"task_id": 0}, {"task_id": 7}]))
        assert [t.task_id for t in tasks] == ["0", "7"]

    def test_unquoted_yaml_date_id_still_accepted(self, tmp_path):
        path = tmp_path / "tasks.yaml"
        path.write_text("- task_id: 2026-01-01\n")
        assert load_tasks(str(path))[0].task_id == "2026-01-01"


def _load(tmp_path, loader, name, text):
    path = tmp_path / name
    path.write_text(text)
    return loader(str(path))


class TestUnknownKeys:
    """A misspelled key must not silently fall back to a default."""

    @pytest.mark.parametrize(
        "loader, text, key",
        [
            (load_tasks, '[{"task_id": "t1", "prioirty": "high"}]', "prioirty"),
            (load_agents, '[{"agent_id": "a", "capacty": 0}]', "capacty"),
            (load_agents, '[{"agent_id": "a", "Weight": 2}]', "Weight"),
            (load_policy, '{"max_skew_ration": 1.5}', "max_skew_ration"),
        ],
    )
    def test_unknown_json_key_raises(self, tmp_path, loader, text, key):
        with pytest.raises(ValueError, match=f"unknown key '{key}'"):
            _load(tmp_path, loader, "input.json", text)

    def test_unknown_yaml_key_raises(self, tmp_path):
        with pytest.raises(ValueError, match="unknown key 'capacty'"):
            _load(tmp_path, load_agents, "agents.yaml", "- agent_id: a\n  capacty: 0\n")

    def test_message_names_the_entry_and_the_allowed_keys(self, tmp_path):
        with pytest.raises(ValueError) as exc:
            _load(tmp_path, load_agents, "agents.json", '[{"agent_id": "a"}, {"agent_id": "b", "cap": 1}]')
        assert str(exc.value) == (
            "Agent entry at index 1 has unknown key 'cap' (allowed: agent_id, capacity, weight)"
        )

    def test_reserved_task_keys_are_accepted(self, tmp_path):
        tasks = _load(tmp_path, load_tasks, "tasks.json", '[{"task_id": "t1", "group": "g", "tenant_id": "x"}]')
        assert tasks[0].task_id == "t1"


class TestRepeatedKeys:
    """Parsers keep the last of a repeated key, which can undo a limit."""

    @pytest.mark.parametrize(
        "loader, name, text, key",
        [
            (load_agents, "a.json", '[{"agent_id": "a", "capacity": 0, "capacity": 9}]', "capacity"),
            (load_tasks, "t.json", '[{"task_id": "t1", "priority": "high", "priority": "low"}]', "priority"),
            (load_policy, "p.json", '{"respect_priority": true, "respect_priority": false}', "respect_priority"),
            (load_agents, "a.yaml", "- agent_id: a\n  capacity: 0\n  capacity: 9\n", "capacity"),
            (load_agents, "a.yml", '- {agent_id: a, capacity: 0, "capacity": 9}\n', "capacity"),
            (load_policy, "p.yaml", "respect_priority: true\nrespect_priority: false\n", "respect_priority"),
        ],
    )
    def test_repeated_key_raises(self, tmp_path, loader, name, text, key):
        with pytest.raises(ValueError, match=f"repeated key '{key}'"):
            _load(tmp_path, loader, name, text)

    def test_repeated_yaml_merge_key_raises(self, tmp_path):
        text = (
            "- &one {agent_id: a, capacity: 0}\n"
            "- &two {agent_id: b, capacity: 9}\n"
            "- {<<: *one, <<: *two, agent_id: c}\n"
        )
        with pytest.raises(ValueError, match="repeated key '<<'"):
            _load(tmp_path, load_agents, "a.yaml", text)

    def test_repeated_key_inside_a_merge_source_raises(self, tmp_path):
        text = "- {<<: {capacity: 0, capacity: 9}, agent_id: a}\n"
        with pytest.raises(ValueError, match="repeated key 'capacity'"):
            _load(tmp_path, load_agents, "a.yaml", text)

    def test_yaml_merge_override_is_not_a_repeat(self, tmp_path):
        text = (
            "- &base {agent_id: a, weight: 2, capacity: 1}\n"
            "- &mid {<<: *base, agent_id: b, capacity: 2}\n"
            "- {<<: *mid, agent_id: c}\n"
        )
        agents = _load(tmp_path, load_agents, "a.yaml", text)
        assert [(a.agent_id, a.weight, a.capacity) for a in agents] == [("a", 2, 1), ("b", 2, 2), ("c", 2, 2)]

    def test_nested_merge_source_is_not_a_repeat(self, tmp_path):
        """A merge source can be flattened before it is built on its own."""
        text = (
            "- &base {agent_id: a, capacity: 1}\n"
            "- {<<: &mid {<<: *base, capacity: 2}, agent_id: b}\n"
            "- {<<: *mid, agent_id: c}\n"
        )
        agents = _load(tmp_path, load_agents, "a.yaml", text)
        assert [a.capacity for a in agents] == [1, 2, 2]


class TestYamlStaysSafe:
    def test_python_tags_are_rejected(self, tmp_path):
        with pytest.raises(ValueError, match="Failed to parse YAML"):
            _load(tmp_path, load_tasks, "t.yaml", '- !!python/object/apply:os.getcwd []\n')


class TestDisguisedKeys:
    """YAML tags that PyYAML rewrites must not hide a repeated or unknown key."""

    @pytest.mark.parametrize(
        "loader, text",
        [
            (load_agents, "- agent_id: a\n  capacity: 0\n  !!value capacity: 9\n"),
            (load_policy, "{respect_priority: true, !!value respect_priority: false}\n"),
            (load_agents, "- {agent_id: a, capacity: 0, ? !!str {=: capacity} : 9}\n"),
            (load_tasks, "- {task_id: t, priority: !!str {=: low, =: high, prioirty: x}}\n"),
            (load_agents, "- {agent_id: a, !!merge capacty: {}}\n"),
            (load_agents, "- {agent_id: a, <<: {capacity: 0}, !!merge x: {capacity: 9}}\n"),
            (load_agents, "- {agent_id: a, ? !!merge {} : {capacity: 0}, ? !!merge {} : {capacity: 9}}\n"),
        ],
    )
    def test_disguised_key_raises(self, tmp_path, loader, text):
        with pytest.raises(ValueError, match="Failed to parse YAML"):
            _load(tmp_path, loader, "input.yaml", text)

    def test_merge_of_a_list_still_loads(self, tmp_path):
        text = (
            "- &one {agent_id: a, capacity: 1}\n"
            "- &two {agent_id: b, weight: 3}\n"
            "- {<<: [*one, *two], agent_id: c}\n"
        )
        agent = _load(tmp_path, load_agents, "a.yaml", text)[2]
        assert (agent.agent_id, agent.weight, agent.capacity) == ("c", 3, 1)
