"""Synthetic fixtures, scenes and display transforms for the demo capture."""

import re
from typing import Dict

DEMO_TIME = "2030-01-15T09:00:00+00:00"

FIXTURES = {
    "tasks.json": """[
  { "task_id": "tls-renewal", "priority": "high" },
  { "task_id": "log-rotation", "priority": "low" },
  { "task_id": "access-review", "priority": "normal" },
  { "task_id": "patch-gateway", "priority": "high" },
  { "task_id": "docs-refresh", "priority": "low" },
  { "task_id": "backup-check", "priority": "normal" }
]
""",
    "agents.json": """[
  { "agent_id": "alex-rivera", "weight": 1 },
  { "agent_id": "jordan-taylor", "weight": 2 },
  { "agent_id": "casey-morgan", "weight": 1 }
]
""",
    "agents_capped.json": """[
  { "agent_id": "alex-rivera", "weight": 1, "capacity": 1 },
  { "agent_id": "jordan-taylor", "weight": 2, "capacity": 2 },
  { "agent_id": "casey-morgan", "weight": 1, "capacity": 1 }
]
""",
    "policy.json": """{
  "strategy": "weighted_round_robin",
  "respect_priority": true,
  "max_skew_ratio": 2.0
}
""",
    "policy_fifo.json": """{ "respect_priority": false }
""",
    "agents_duplicate.json": """[
  { "agent_id": "alex-rivera", "capacity": 0 },
  { "agent_id": "alex-rivera", "capacity": 5 }
]
""",
    "policy_string.json": """{ "respect_priority": "false" }
""",
    "agents_fraction.json": """[
  { "agent_id": "alex-rivera", "capacity": 1.5 }
]
""",
    "uneven.json": """[{ "agent_id": "alex-rivera", "weight": 1 },
 { "agent_id": "jordan-taylor", "weight": 10 }]
""",
    "four_tasks.json": """[
  { "task_id": "task-1" }, { "task_id": "task-2" },
  { "task_id": "task-3" }, { "task_id": "task-4" }
]
""",
    "judge.py": """from src.metrics import compute_metrics
from src.models import Agent, AllocationDecision, PolicyConfig

# A split made elsewhere: one of three equal agents got all six tasks.
agents = [Agent("alex-rivera"), Agent("jordan-taylor"), Agent("casey-morgan")]
split = [AllocationDecision(f"task-{n}", "alex-rivera") for n in range(6)]

result = compute_metrics(split, agents, PolicyConfig())
print("counts:", result.task_count_per_agent)
print("excess_skew_ratio:", result.excess_skew_ratio)
print("fairness_label:", result.fairness_label)
""",
}

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
TIMESTAMP = re.compile(r'("timestamp": ")[^"]*(")')
ENTRY = re.compile(r'\{\n\s+"task_id": ("[^"]*"),\n\s+"agent_id": ("[^"]*")\n\s+\}')

COUNTS = re.compile(r'("task_count_per_agent": )\{([^{}]*)\}')


def normalize(text: str, paths: Dict[str, str]) -> str:
    """Remove colour codes, replace local paths and pin evidence timestamps."""
    text = ANSI.sub("", text)
    for path in sorted(paths, key=len, reverse=True):
        text = text.replace(path, paths[path])
    return TIMESTAMP.sub(lambda m: m.group(1) + DEMO_TIME + m.group(2), text)


def compact_allocation(text: str) -> str:
    """Show each allocation entry, and the per-agent counts, on one line."""
    text = ENTRY.sub(r'{ "task_id": \1, "agent_id": \2 }', text)
    return COUNTS.sub(lambda m: m.group(1) + "{ " + " ".join(m.group(2).split()) + " }", text)
