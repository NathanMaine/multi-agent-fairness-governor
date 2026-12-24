"""Input loaders for tasks, agents, and policy configuration.

Loads JSON or YAML files and validates them into typed dataclass instances.
"""

import json
from pathlib import Path
from typing import Dict, FrozenSet, List, Set, Tuple

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from src.models import Agent, PolicyConfig, Task

# "group" and "tenant_id" are reserved by SPEC.md 3.1: accepted on tasks, not used.
_TASK_KEYS = frozenset({"task_id", "priority", "group", "tenant_id"})
_AGENT_KEYS = frozenset({"agent_id", "weight", "capacity"})
_POLICY_KEYS = frozenset({"strategy", "respect_priority", "max_skew_ratio"})


def _unique_object(pairs: List[Tuple[str, object]]) -> Dict[str, object]:
    """Build a JSON object, rejecting a key that appears twice."""
    obj: Dict[str, object] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"repeated key {key!r}")
        obj[key] = value
    return obj


if yaml is not None:

    class _UniqueKeyLoader(yaml.SafeLoader):
        """SafeLoader that rejects a mapping with a repeated key."""

        def __init__(self, stream: str) -> None:
            super().__init__(stream)
            self._checked: Set[object] = set()

        def construct_scalar(self, node: yaml.Node) -> str:
            # SafeLoader reads a mapping with an "=" key as a scalar, which would
            # hide that mapping's other keys from the check below.
            return yaml.constructor.BaseConstructor.construct_scalar(self, node)

        def flatten_mapping(self, node: yaml.MappingNode) -> None:
            # Every mapping passes through here, merge sources included. Check it
            # once, before "<<" expansion adds keys that may legally be overridden.
            if node not in self._checked:
                self._checked.add(node)
                seen: Set[Tuple[str, str]] = set()
                for key_node, _ in node.value:
                    line = key_node.start_mark.line + 1
                    # PyYAML rewrites "=" and "<<" keys later, so an explicit tag
                    # could pass one key off as another.
                    if (
                        not isinstance(key_node, yaml.ScalarNode)
                        or key_node.tag == "tag:yaml.org,2002:value"
                        or (key_node.tag == "tag:yaml.org,2002:merge" and key_node.value != "<<")
                    ):
                        raise ValueError(f"unsupported key (line {line})")
                    key = (key_node.tag, key_node.value)
                    if key in seen:
                        raise ValueError(f"repeated key {key_node.value!r} (line {line})")
                    seen.add(key)
            super().flatten_mapping(node)


def _read_file(path: str) -> str:
    """Read file contents, raising a clear error if the file is missing."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"File {path} is not valid UTF-8: {exc}") from exc


def _parse(path: str, text: str) -> object:
    """Parse text as JSON or YAML based on file extension."""
    suffix = Path(path).suffix.lower()
    if suffix in (".yaml", ".yml"):
        if yaml is None:
            raise ImportError(
                "PyYAML is required to load YAML files. Install it with: pip install pyyaml"
            )
        try:
            return yaml.load(text, Loader=_UniqueKeyLoader)
        except Exception as exc:  # PyYAML also leaks KeyError, IndexError, and others.
            raise ValueError(
                f"Failed to parse YAML from {path}: {type(exc).__name__}: {exc}"
            ) from exc
    # Default to JSON for .json or any other extension.
    try:
        return json.loads(text, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"Failed to parse JSON from {path}: {exc}") from exc


def _check_keys(entry: Dict[str, object], allowed: FrozenSet[str], where: str) -> None:
    """Reject a key the loader would otherwise ignore, such as a misspelling."""
    for key in entry:
        if key not in allowed:
            names = ", ".join(sorted(allowed))
            raise ValueError(f"{where} has unknown key {key!r} (allowed: {names})")


def _read_id(entry: Dict[str, object], key: str, label: str, index: int, seen: Set[str]) -> str:
    """Return the entry's identifier as a string, rejecting blank or repeated ids."""
    if key not in entry:
        raise ValueError(f"{label} entry at index {index} is missing required field '{key}'")
    value = entry[key]
    if value is None or isinstance(value, (bool, list, dict)) or not str(value).strip():
        raise ValueError(
            f"{label} entry at index {index} has invalid '{key}': {value!r} "
            "(expected a non-empty string or a number)"
        )
    identifier = str(value)
    if identifier in seen:
        raise ValueError(f"{label} entry at index {index} repeats {key} '{identifier}'")
    seen.add(identifier)
    return identifier


def load_tasks(path: str) -> List[Task]:
    """Load and validate a list of tasks from a JSON or YAML file.

    Each entry must have at least a ``task_id``.  ``priority`` defaults to
    ``"normal"`` when omitted.
    """
    text = _read_file(path)
    data = _parse(path, text)
    if not isinstance(data, list):
        raise ValueError(f"Tasks file must contain a JSON array, got {type(data).__name__}")

    tasks: List[Task] = []
    seen: Set[str] = set()
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"Task entry at index {i} must be an object, got {type(entry).__name__}")
        _check_keys(entry, _TASK_KEYS, f"Task entry at index {i}")
        tasks.append(
            Task(
                task_id=_read_id(entry, "task_id", "Task", i, seen),
                priority=entry.get("priority", "normal"),
            )
        )
    return tasks


def load_agents(path: str) -> List[Agent]:
    """Load and validate a list of agents from a JSON or YAML file.

    Each entry must have at least an ``agent_id``.  ``weight`` defaults to 1
    and ``capacity`` defaults to ``None`` (unlimited) when omitted.
    """
    text = _read_file(path)
    data = _parse(path, text)
    if not isinstance(data, list):
        raise ValueError(f"Agents file must contain a JSON array, got {type(data).__name__}")

    agents: List[Agent] = []
    seen: Set[str] = set()
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"Agent entry at index {i} must be an object, got {type(entry).__name__}")
        _check_keys(entry, _AGENT_KEYS, f"Agent entry at index {i}")
        agents.append(
            Agent(
                agent_id=_read_id(entry, "agent_id", "Agent", i, seen),
                weight=entry.get("weight", 1),
                capacity=entry.get("capacity", None),
            )
        )
    return agents


def load_policy(path: str) -> PolicyConfig:
    """Load and validate a policy configuration from a JSON or YAML file."""
    text = _read_file(path)
    data = _parse(path, text)
    if not isinstance(data, dict):
        raise ValueError(
            f"Policy file must contain a JSON object, got {type(data).__name__}"
        )
    _check_keys(data, _POLICY_KEYS, "Policy file")
    return PolicyConfig(
        strategy=data.get("strategy", "weighted_round_robin"),
        respect_priority=data.get("respect_priority", True),
        max_skew_ratio=data.get("max_skew_ratio", 2.0),
    )
