# Multi-Agent Fairness Governor (Prototype)

This repository contains a small, personal proof-of-concept for a **Multi-Agent Fairness Governor**.

The goal is to experiment with a lightweight component that can:

- Coordinate **multiple worker agents** competing for tasks
- Apply simple **fairness rules** (e.g., prevent starvation, enforce quotas)
- Provide basic **metrics and summaries** of how tasks were allocated
- Append a minimal **evidence record** of allocation runs

This is a personal R&D prototype, not a production scheduling or orchestration system.

## Goals

- Explore how a small "governor" can:
  - Receive a stream or batch of tasks
  - Route tasks to agents based on **policy** (priority + fairness rules)
  - Track simple **allocation metrics** (task counts, wait times)
- Keep the implementation small and understandable, focused on patterns rather than infrastructure.

## Non-goals

- Full workflow engine or job scheduler
- Distributed coordination across multiple machines
- Complex SLAs or real-time guarantees

## Status

- [x] Initial specification (`SPEC.md`)
- [x] Minimal flow: task set + agent set -> governed allocation
- [x] Basic metrics and summary output
- [x] Evidence log of allocation runs
- [x] Basic CLI
- [x] Run instructions in README

## How this repo is structured

- `SPEC.md` -- detailed specification for this prototype
- `DISCLAIMER.md` -- IP and usage disclaimer
- `memory/constitution.md` -- constraints/instructions for IDE agents
- `src/` -- Python implementation
  - `models.py` -- dataclasses for Task, Agent, PolicyConfig, AllocationDecision, AllocationMetrics, EvidenceEntry
  - `loader.py` -- JSON/YAML input loaders with validation
  - `allocator.py` -- deterministic weighted round-robin allocator
  - `metrics.py` -- fairness metrics computation and labeling
  - `evidence.py` -- append-only JSONL evidence logging
  - `cli.py` -- Click CLI entry point
- `fixtures/` -- sample input data (tasks, agents, policy configs)
- `tests/` -- pytest test suite

---

## Quick Start

### Prerequisites

- Python 3.8+
- Dependencies: `click`, `pyyaml`, `pytest`

### Install

```bash
pip install -r requirements.txt
```

### Run the CLI

```bash
python -m src allocate \
  --tasks fixtures/tasks.json \
  --agents fixtures/agents.json \
  --policy fixtures/policy.json
```

This outputs an allocation map and fairness metrics to stdout.

### Write output to a file

```bash
python -m src allocate \
  --tasks fixtures/tasks.json \
  --agents fixtures/agents.json \
  --policy fixtures/policy.json \
  --out allocation.json
```

### Append to an evidence log

```bash
python -m src allocate \
  --tasks fixtures/tasks.json \
  --agents fixtures/agents.json \
  --policy fixtures/policy.json \
  --log evidence.jsonl
```

Each run appends a single JSONL line containing the timestamp, policy identifier (`policy_id`, the strategy name), a SHA-256 digest of all policy settings (`policy_hash`), task and agent counts, the number of tasks left unassigned (`unassigned_count`), raw and weighted skew ratios, and fairness label. Records without `weighted_skew_ratio` were written by an earlier version that derived the label from the raw ratio. Read `fairness_label` together with `unassigned_count`: the label describes only the tasks that were assigned.

### Example output

```json
{
  "allocation": [
    { "task_id": "t2", "agent_id": "agent-a" },
    { "task_id": "t5", "agent_id": "agent-b" },
    { "task_id": "t1", "agent_id": "agent-b" },
    { "task_id": "t3", "agent_id": "agent-c" },
    { "task_id": "t6", "agent_id": "agent-a" },
    { "task_id": "t4", "agent_id": "agent-b" }
  ],
  "metrics": {
    "task_count_per_agent": {
      "agent-a": 2,
      "agent-b": 3,
      "agent-c": 1
    },
    "max_tasks": 3,
    "min_tasks": 1,
    "skew_ratio": 3.0,
    "weighted_skew_ratio": 2.0,
    "fairness_label": "mild_imbalance"
  }
}
```

### Run tests

```bash
python -m pytest tests/ -v
```

---

## Allocation Algorithm

The allocator uses a **weighted round-robin** strategy:

1. If `respect_priority` is enabled in the policy, tasks are sorted by priority (high > normal > low). Within the same priority level, original order is preserved (stable sort).
2. An agent rotation is built by expanding each agent by its weight. For example, agents `[A(w=1), B(w=2), C(w=1)]` produce the rotation `[A, B, B, C]`.
3. A round-robin pointer iterates over the rotation. For each task, the allocator picks the next agent that has not reached its capacity limit.
4. If no agent can accept a task (all at capacity), the task is marked as unassigned.

The allocator is **deterministic**: given the same inputs, it always produces the same output.

## Fairness Metrics

- `task_count_per_agent` -- number of tasks assigned to each agent
- `max_tasks` / `min_tasks` -- the highest and lowest task counts
- `skew_ratio` -- `max_tasks / max(1, min_tasks)`, on raw counts
- `weighted_skew_ratio` -- `max(count / weight) / max(min(count / weight), 1 / max_weight)`; equals `skew_ratio` when all weights are equal
- `fairness_label`, derived from `weighted_skew_ratio`:
  - `balanced` -- <= 1.5
  - `mild_imbalance` -- > 1.5 and <= max_skew_ratio (from policy)
  - `strong_imbalance` -- > max_skew_ratio

The allocator fills each agent's weight block in turn, so a batch that is not a whole multiple of the sum of the weights can read as imbalanced. For example, weights 10 and 10 with 10 tasks give all 10 to the first agent. Capacity limits are not adjusted for: an agent held below its share by `capacity` raises the skew.

## Input Formats

All inputs are JSON files. YAML is also supported if PyYAML is installed.

Task and agent ids must be non-blank and unique. `weight` and `capacity` must be whole numbers (omit `capacity` for no limit), and `respect_priority` must be `true` or `false`. Invalid input stops the run with a one-line error before anything is written. One known exception: very large weights are not yet bounded and can exhaust memory or print a traceback.

See the `fixtures/` directory for example files:

- `fixtures/tasks.json` -- sample tasks with priorities
- `fixtures/agents.json` -- sample agents with weights
- `fixtures/agents_with_capacity.json` -- agents with capacity limits
- `fixtures/policy.json` -- policy with priority ordering enabled
- `fixtures/policy_no_priority.json` -- policy with priority ordering disabled

See `SPEC.md` for detailed requirements.

---
