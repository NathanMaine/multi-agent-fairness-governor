"""Input loaders for tasks, agents, and policy configuration.

Loads JSON or YAML files and validates them into typed dataclass instances.
"""

import json
from pathlib import Path
from typing import List

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore[assignment]

from src.models import Agent, PolicyConfig, Task


def _read_file(path: str) -> str:
    """Read file contents, raising a clear error if the file is missing."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    return p.read_text(encoding="utf-8")


def _parse(path: str, text: str) -> object:
    """Parse text as JSON or YAML based on file extension."""
    suffix = Path(path).suffix.lower()
    if suffix in (".yaml", ".yml"):
        if yaml is None:
            raise ImportError(
                "PyYAML is required to load YAML files. Install it with: pip install pyyaml"
            )
        return yaml.safe_load(text)
    # Default to JSON for .json or any other extension.
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to parse JSON from {path}: {exc}") from exc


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
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"Task entry at index {i} must be an object, got {type(entry).__name__}")
        if "task_id" not in entry:
            raise ValueError(f"Task entry at index {i} is missing required field 'task_id'")
        tasks.append(
            Task(
                task_id=str(entry["task_id"]),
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
    for i, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"Agent entry at index {i} must be an object, got {type(entry).__name__}")
        if "agent_id" not in entry:
            raise ValueError(f"Agent entry at index {i} is missing required field 'agent_id'")
        agents.append(
            Agent(
                agent_id=str(entry["agent_id"]),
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
    return PolicyConfig(
        strategy=data.get("strategy", "weighted_round_robin"),
        respect_priority=data.get("respect_priority", True),
        max_skew_ratio=float(data.get("max_skew_ratio", 2.0)),
    )
