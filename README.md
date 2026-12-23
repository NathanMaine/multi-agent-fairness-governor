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
  - Track simple **allocation metrics** (task counts; wait times are not implemented)
- Keep the implementation small and understandable, focused on patterns rather than infrastructure.

## Non-goals

- Full workflow engine or job scheduler
- Distributed coordination across multiple machines
- Complex SLAs or real-time guarantees

## Status

Working prototype, last updated December 2026. The first slice in `SPEC.md` section 7 is implemented, with one difference: evidence is written only when `--log` is given.

- [x] CLI: tasks, agents and policy in, allocation and fairness metrics out
- [x] Interleaved weighted allocation with priority ordering and capacity limits
- [x] Raw, weight-adjusted and best-achievable skew ratios, with a fairness label
- [x] Input validation with one-line error messages
- [x] Evidence log with policy digest and unassigned count
- [x] 187 tests, plus a share-bound search in `scripts/check_shares.py`
- [ ] Continuous integration

### What changed in December 2026

An audit ([`AUDIT_AND_PLAN.md`](AUDIT_AND_PLAN.md)) led to fixes and three changes in how fairness works.

**Behavior you may notice if you used an earlier version:**

- The same input can be assigned to different agents when any `weight` is above 1. Earlier versions gave each agent its whole weight block in turn.
- `fairness_label` is now judged against the best achievable split, so results labelled imbalanced before can read `balanced`.
- Output has two new metrics, `weighted_skew_ratio` and `excess_skew_ratio`. Evidence records also gain `unassigned_count` and `policy_hash`.
- Some input that used to run is now rejected: non-boolean `respect_priority` (including `0` and `1`), fractional `capacity`, boolean `weight` or `capacity`, `NaN` as `max_skew_ratio`, blank, null or duplicate ids, and bare YAML `yes`, `no`, `on` or `off` as an id.
- With `--log`, standard output is now clean JSON; the confirmation message goes to standard error.

**Fixed:** `"respect_priority": "false"` no longer leaves priority ordering on, a duplicate agent id no longer overrides a capacity limit, bad input no longer prints a traceback, and very large weights no longer exhaust memory.

### Known limitations

- The built-in allocator always reads `balanced`, so `max_skew_ratio` does not change the label on CLI runs (see [Fairness Metrics](#fairness-metrics)).
- The label can miss an idle agent that is owed one task, when no agent is owed more than one. The built-in allocator does not produce such a split.
- Unknown keys are ignored, so a misspelled setting silently takes its default.
- `--out` is not written atomically and will overwrite an existing file, including an input file.
- `--log ""` (for example from an unset shell variable) records no evidence and gives no message.
- The evidence log has no locking for concurrent writers, and does not record which allocator version ran.
- Wait-time metrics (listed under Goals) and the `fair_share` strategy named in `SPEC.md` are not implemented.

Open decisions and the rest of the backlog are in [`AUDIT_AND_PLAN.md`](AUDIT_AND_PLAN.md).

## How this repo is structured

- `SPEC.md` -- detailed specification for this prototype
- `AUDIT_AND_PLAN.md` -- audit findings, fixes, backlog and open decisions
- `DISCLAIMER.md` -- IP and usage disclaimer
- `memory/constitution.md` -- constraints/instructions for IDE agents
- `src/` -- Python implementation
  - `models.py` -- dataclasses for Task, Agent, PolicyConfig, AllocationDecision, AllocationMetrics, EvidenceEntry
  - `loader.py` -- JSON/YAML input loaders with validation
  - `allocator.py` -- deterministic interleaved weighted round-robin allocator
  - `metrics.py` -- fairness metrics computation and labeling
  - `evidence.py` -- append-only JSONL evidence logging
  - `cli.py` -- Click CLI entry point
- `fixtures/` -- sample input data (tasks, agents, policy configs)
- `tests/` -- pytest test suite
- `scripts/check_shares.py` -- searches for allocations that stray from their share (`python3 -m scripts.check_shares`)

---

## Quick Start

### Prerequisites

- Python 3.8+ (tested on 3.8, 3.9, 3.12 and 3.13; click 8.0.0 and newer releases)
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

This outputs an allocation map and fairness metrics to stdout, and a one-line summary to stderr.

Exit codes: `0` for a completed run, including one that leaves tasks unassigned (a warning lists them); `1` for invalid input or a failed write; `2` for bad command-line arguments, including an input path that does not exist.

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

Each run appends a single JSONL line containing the timestamp, policy identifier (`policy_id`, the strategy name), a SHA-256 digest of all policy settings (`policy_hash`), task and agent counts, the number of tasks left unassigned (`unassigned_count`), raw, weighted, and excess skew ratios, and fairness label. The label comes from `excess_skew_ratio`; in older records without that field it came from `weighted_skew_ratio`, or from `skew_ratio` if that is absent too. Read `fairness_label` together with `unassigned_count`: the label describes only the tasks that were assigned.

### Example output

```json
{
  "allocation": [
    { "task_id": "t2", "agent_id": "agent-b" },
    { "task_id": "t5", "agent_id": "agent-a" },
    { "task_id": "t1", "agent_id": "agent-b" },
    { "task_id": "t3", "agent_id": "agent-c" },
    { "task_id": "t6", "agent_id": "agent-b" },
    { "task_id": "t4", "agent_id": "agent-a" }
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
    "excess_skew_ratio": 1.0,
    "fairness_label": "balanced"
  }
}
```

### Run tests

```bash
python -m pytest tests/ -v
```

---

## Allocation Algorithm

The allocator uses an interleaved **weighted round-robin** strategy (`weighted_round_robin`):

1. If `respect_priority` is enabled in the policy, tasks are sorted by priority (high > normal > low). Within the same priority level, original order is preserved (stable sort).
2. Each task is assigned by the Balinski-Young quota method. Only agents still short of their weighted share of the new total are candidates. A share never exceeds the agent's `capacity`; what a capped agent cannot take is spread over the others by weight. The one with the smallest `(assigned + 1) / weight` wins; ties go to the agent listed first. For example, agents `[A(w=1), B(w=2), C(w=1)]` receive tasks in the order `B, A, B, C`, then repeat.
3. If no agent can accept a task (all at capacity), the task is marked as unassigned.

Every agent stays within one task of its share for any batch size. Without capacity limits this follows from the method, and a batch that is a whole multiple of the sum of the weights is split exactly. With limits it has been checked by randomized testing, not proved. With equal weights the order is plain round-robin. Earlier versions filled each agent's whole weight block in turn, so the same input can now be assigned differently when a weight is above 1.

The allocator is **deterministic**: given the same inputs, it always produces the same output.

## Fairness Metrics

- `task_count_per_agent` -- number of tasks assigned to each agent
- `max_tasks` / `min_tasks` -- the highest and lowest task counts
- `skew_ratio` -- `max_tasks / max(1, min_tasks)`, on raw counts
- `weighted_skew_ratio` -- `max(count / weight) / max(min(count / weight), 1 / max_weight)`; equals `skew_ratio` when all weights are equal
- `excess_skew_ratio` -- how far the split is from the best achievable one; 1.0 is best
- `fairness_label`, derived from `excess_skew_ratio`:
  - `balanced` -- <= 1.5
  - `mild_imbalance` -- > 1.5 and <= max_skew_ratio (from policy)
  - `strong_imbalance` -- > max_skew_ratio

**Best achievable split.** Each agent's fair share is its weighted portion of the assigned tasks, with anything above an agent's `capacity` redistributed to the others. Tasks cannot be divided, so holding that share rounded up or down is on target. `excess_skew_ratio` gives every on-target agent a load of 1, gives any other agent its count divided by the nearest target (an agent with no share at all scores its count plus one), and takes highest over lowest. The lowest is never counted above 1 and is floored like the weighted ratio. When all shares are whole numbers, no capacity binds and at least one task is assigned, it equals `weighted_skew_ratio`.

A split with every agent on target scores 1.0. The reverse has one exception, caused by the floor: when no agent's target is above one task, an idle agent that is owed a task still passes. Weights 1, 1 and 2 with counts 1, 1 and 0 score 1.0 although the third agent's share is exactly 1.

Every rounding counts as equally good, which is lenient when many shares are below one task: 100 idle agents of weight 1000 beside 100 agents of weight 1 that take all 100 tasks still score 1.0, with a weighted skew of 1000. The ratio is also not a validator for capacity limits or agent ids.

**What this means for this CLI.** The built-in allocator keeps every agent within rounding of its share, so its runs report `balanced` and `max_skew_ratio` does not change their label. The label flags unfair allocations from other sources passed to `compute_metrics`. To see how uneven a batch is regardless of what was achievable, read `skew_ratio` and `weighted_skew_ratio`: weights 1 and 10 with 4 tasks give a weighted skew of 4 and the label `balanced`.

## Input Formats

All inputs are JSON files. YAML is also supported if PyYAML is installed.

Task and agent ids must be non-blank and unique. `weight` and `capacity` must be whole numbers (omit `capacity` for no limit), and `respect_priority` must be `true` or `false`. Invalid input stops the run with a one-line error before anything is written.

See the `fixtures/` directory for example files:

- `fixtures/tasks.json` -- sample tasks with priorities
- `fixtures/agents.json` -- sample agents with weights
- `fixtures/agents_with_capacity.json` -- agents with capacity limits
- `fixtures/policy.json` -- policy with priority ordering enabled
- `fixtures/policy_no_priority.json` -- policy with priority ordering disabled

See `SPEC.md` for detailed requirements.

---
