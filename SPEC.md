# Specification: Multi-Agent Fairness Governor (Prototype)

## 1. Problem

When multiple agents (workers) compete for tasks, naive routing (e.g., “first available”) can lead to:

- **Starvation** of some agents
- Over-allocation to a few agents
- Difficulty explaining **why** certain agents received more work

This prototype explores a small **Multi-Agent Fairness Governor** that:

- Accepts a set of **tasks** and **agents**
- Applies simple, explicit **allocation policies** with fairness constraints
- Produces both an **allocation map** and **metrics** describing fairness
- Logs a minimal **evidence entry** for each allocation run

The goal is to highlight **governance and transparency** patterns, not to build a full scheduling engine.

---

## 2. Users and Use Cases

### Users

- **Developers / experimenters** working with multi-agent systems (e.g., LLM tools, worker pools).
- **Architects** exploring how to express simple fairness rules in task allocation.

### Primary use cases (first slice)

1. **Batch task allocation with fairness**
   - Input: a batch of tasks and a list of agents with capacities or weights.
   - Output:
     - Allocation decisions (task → agent)
     - Fairness metrics (e.g., task distribution, utilization, imbalance indicators).

2. **Evidence of allocation policy behavior**
   - Each run appends to an evidence log:
     - Timestamp
     - Policy configuration identifier
     - Number of tasks and agents
     - Simple fairness summary (e.g., “balanced”, “mild_imbalance”, “strong_imbalance”).

---

## 3. Inputs and Outputs

### 3.1 Tasks (Input)

For the first slice, tasks can be represented as a simple structured list, such as JSON:

- `task_id` (string or number)
- `priority` (e.g., `low`, `normal`, `high`)
- Optional `group` or `tenant_id` for fairness across tenants (for later extensions)

Example:

```json
[
  { "task_id": "t1", "priority": "normal" },
  { "task_id": "t2", "priority": "high" },
  { "task_id": "t3", "priority": "normal" },
  { "task_id": "t4", "priority": "low" }
]
```

### 3.2 Agents (Input)

Agents are the workers receiving tasks. For the first slice:

- `agent_id` (string)
- `weight` (numeric, for weighted fairness; default 1). Implemented as a whole number of at least 1.
- `capacity` (max tasks for this run; optional)

Example:

```json
[
  { "agent_id": "agent-a", "weight": 1 },
  { "agent_id": "agent-b", "weight": 2 },
  { "agent_id": "agent-c", "weight": 1 }
]
```

### 3.3 Policy Configuration (Input)

For the first slice, a simple JSON or YAML structure describing:

- `strategy`: e.g., `weighted_round_robin` or `fair_share` (`fair_share` is [NOT IMPLEMENTED] and is rejected)
- `respect_priority` (boolean)
- Optional `max_skew_ratio` (e.g., 2.0 meaning a split more than 2x away from the best achievable one is labelled `strong_imbalance`).

Example:

```json
{
  "strategy": "weighted_round_robin",
  "respect_priority": true,
  "max_skew_ratio": 2.0
}
```

### 3.4 Allocation Map (Output)

The governor produces an allocation list of task → agent assignments:

```json
[
  { "task_id": "t1", "agent_id": "agent-b" },
  { "task_id": "t2", "agent_id": "agent-a" },
  { "task_id": "t3", "agent_id": "agent-c" },
  { "task_id": "t4", "agent_id": "agent-b" }
]
```

or a structure keyed by agents ([NOT IMPLEMENTED]; only the list form is produced):

```json
{
  "agent-a": ["t2"],
  "agent-b": ["t1", "t4"],
  "agent-c": ["t3"]
}
```

The output also carries `run_digest`, a SHA-256 of the allocator version, policy, tasks, agents and assignments.

### 3.5 Metrics & Fairness Summary (Output)

The governor should compute simple metrics such as:

- `task_count_per_agent`: map of agent → count
- `max_tasks`: maximum number of tasks assigned to any agent
- `min_tasks`: minimum number of tasks assigned to any agent
- `skew_ratio`: `max_tasks / max(1, min_tasks)` (raw counts, ignores weight)
- `weighted_skew_ratio`: `max(count / weight) / max(min(count / weight), 1 / max_weight)` (load per unit of weight)
- `excess_skew_ratio`: distance from the best achievable split, where each agent's weighted share (within `capacity`) rounded up or down is on target (fairness indicator; 1.0 is best)

- `agents`: one row per agent with `agent_id`, `weight`, `capacity`, `weight_share` (share of the assigned tasks by weight, ignoring capacity), `assigned`, `at_capacity` and `result` (`on_share`, `above_share`, `capped` or `below_share`)

Based on these, the tool derives a fairness label. Without carry-over, the first that applies wins:

- `strong_imbalance` (excess_skew_ratio > 1.5 and > `max_skew_ratio`)
- `mild_imbalance` (excess_skew_ratio > 1.5 and <= `max_skew_ratio`)
- `incomplete` (at least one task is unassigned)
- `constrained` (an agent is outside its share by weight, rounded down or up, and some agent's capacity is below its share)
- `balanced` (none of the above)

**Carry-over (optional).** With `--carry-over` and `--log`, each agent has a balance, the number of tasks it is owed, read from the log and updated after the run as `old balance + share after limits - tasks assigned`. A configured `capacity` and unassigned tasks create no debt. Agent rows gain `share_after_limits`, `owed_before` and `owed_after`, metrics gain `runs_remembered`, and the label is the first of:

- `incomplete`
- `falling_behind` (over the last 20 carry-over runs an agent took part in, limits cut its share at least twice and by at least one task in total, and its share by weight is more than `max_skew_ratio` times its share after limits)
- `constrained` (a limit moved an agent's share after limits outside its share by weight, rounded down or up)
- `balanced`

The summary can be returned as JSON and/or a short human-readable paragraph.

### 3.6 Evidence Log (Output)

Each allocation run appends an entry to an evidence log in JSONL or CSV, e.g. (implemented as JSONL only, and only when `--log` is given):

- `timestamp`
- `policy_id` or hash of policy configuration
- `policy_hash`: digest of all policy settings
- `task_count`
- `agent_count`
- `unassigned_count`: tasks no agent could accept
- `skew_ratio`
- `weighted_skew_ratio`
- `excess_skew_ratio`
- `fairness_label`
- `schema_version` (2; lines without it are version 1)
- `allocator_version` and `run_digest`
- `policy`: all settings, with a non-finite `max_skew_ratio` written as a string
- `agents`: the rows from 3.5
- `tasks`: `[task_id, priority]` pairs in file order
- `assignments`: `[task_id, agent_id]` pairs in assignment order
- with carry-over only: `carry_over`, `balances_before` and `balances_after` (fractions as strings); `run_digest` then also covers `balances_before`

A carry-over run assigns nothing if the log's last line is cut off, a line cannot be read, or `<log>.lock` exists.

Example JSONL (`policy`, `agents`, `tasks` and `assignments` are left out here):

```json
{"timestamp":"2025-01-05T12:01:00Z","policy_id":"weighted-rr-v1","task_count":20,"agent_count":3,"skew_ratio":1.33,"weighted_skew_ratio":1.33,"excess_skew_ratio":1.0,"fairness_label":"balanced","unassigned_count":0,"policy_hash":"sha256:...","schema_version":2,"allocator_version":1,"run_digest":"sha256:..."}
```

---

## 4. Scope

In scope for the first slice:

- A CLI or simple HTTP endpoint that:
  - Accepts a tasks file, an agents file, and a policy configuration file
  - Applies a straightforward allocation algorithm
  - Returns an allocation map, metrics, and a fairness summary
- A simple evidence log for each run.

Out of scope for the first slice:

- Continuous/streaming task ingestion
- Complex preemption or rebalancing mid-run
- Integration with actual worker processes or queues

---

## 5. Constraints

- Implemented as a small service or CLI in a common language (Node/TypeScript or Python are good options).
- Must run locally with minimal setup.
- No employer-specific agent names, queues, or infrastructure details.
- Task, agent, and policy examples must remain generic.

---

## 6. Policy & Algorithm (First Slice)

The first slice uses an interleaved weighted round-robin (Balinski-Young quota method):

- Iterate tasks in priority order (if `respect_priority` is true).
- Among agents below capacity that are still short of their weighted share, give the task to the one with the smallest `(assigned + 1) / weight` (ties: listed order).
- A share never exceeds the agent's capacity, and every agent stays within one task of its share for any batch size.
- Track `task_count_per_agent` as tasks are assigned.
- If no agent can accept a task (capacity reached), mark it as unassigned.
- With carry-over, balances of agents that can take work are first shifted to sum to zero by weight; candidates are agents with room where `balance + share - assigned > 0`, the smallest `(assigned + 1 - balance) / weight` wins, and if limits leave no candidate the agent with room that is owed most wins. With all balances zero this is the rule above.

Policy behavior and constraints should be documented in code comments and/or the README.

---

## 7. Minimal Acceptable First Slice

This prototype is considered “working” when:

- A user can run a command or call an endpoint with a tasks file, an agents file, and a policy configuration file.
- The tool returns an allocation map, basic metrics (`task_count_per_agent`, `skew_ratio`, `weighted_skew_ratio`, `excess_skew_ratio`), and a fairness label (`balanced`, `constrained`, `incomplete`, `mild_imbalance`, or `strong_imbalance`, plus `falling_behind` with carry-over).
- An evidence log entry is appended for each run with timestamp, policy identifier, task and agent counts, and fairness label.
- There are basic run instructions in `README.md`.

Future enhancements might include:

- Fairness across task groups or tenants.
- Time-based fairness (e.g., maximum idle time per agent).
- Integration with a simple visualization (e.g., bar chart of tasks per agent).
