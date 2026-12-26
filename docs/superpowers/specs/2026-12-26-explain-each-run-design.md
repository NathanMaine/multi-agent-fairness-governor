# Design: explain each run

Status: proposed, awaiting approval. No code written yet. Size: a small change.

## Why

`SPEC.md` names three problems: starved agents, overloaded agents, and no way to explain why some agents got more work. Today the tool cannot do the third:

- From the command line, `fairness_label` always reads `balanced`, including when every task goes unassigned.
- Two runs with entirely different tasks and agents write the same evidence record apart from the timestamp.

This is step 1 of 3. Step 2 (memory across runs) and step 3 (a `verify` command) need the records defined here.

## Goals

- The output says what each agent's share by weight was, what it received, and whether it was at capacity.
- The label reports unfinished work and capacity limits that bent the weights.
- One evidence line is enough to reconstruct the run that wrote it.
- A saved allocation can be matched to its evidence line.

## Not in step 1

- Memory across runs. Repeated one-task runs still go to the same agent.
- Any change to who gets which task.
- A `verify` command, a non-zero exit code for bad labels, a server or a database.
- `max_skew_ratio` having an effect on command-line runs. It still only applies to splits built by other code. Step 2 gives it a job.

## The label

One field, `fairness_label`, as now. The first rule that matches wins:

| Label | When |
|---|---|
| `strong_imbalance`, `mild_imbalance` | as today, from `excess_skew_ratio` |
| `incomplete` | at least one task is unassigned |
| `constrained` | an agent is outside its share by weight (rounded down or up), and some agent's capacity is below its share |
| `balanced` | none of the above |

Share by weight is `assigned tasks * weight / sum of all weights`, ignoring capacity. Rounding in small batches is never flagged.

Expected results:

| Case | Label |
|---|---|
| Two equal agents, one capped at 1, 101 tasks (split 1 and 100) | `constrained` |
| Two equal agents, one capped at 1, 3 tasks (split 1 and 2) | `balanced` |
| Nine of ten equal agents capped at 1, 15 tasks | `constrained` |
| Weights 1 and 10, 4 tasks (split 0 and 4) | `balanced` |
| Every agent at capacity 0, or no agents, with tasks waiting | `incomplete` |
| No tasks | `balanced` |

A throwaway check of this rule on 20,000 uncapped random runs flagged none. On 20,000 capped runs, none that was outside its shares by weight came out `balanced`.

## Output

`metrics` gains `agents`, in the order of the agents file. The top level gains `run_digest`.

```json
{
  "run_digest": "sha256:...",
  "allocation": ["..."],
  "metrics": {
    "fairness_label": "constrained",
    "agents": [
      {"agent_id": "agent-a", "weight": 1, "capacity": 1, "weight_share": 50.5,
       "assigned": 1, "at_capacity": true, "result": "capped"},
      {"agent_id": "agent-b", "weight": 1, "capacity": null, "weight_share": 50.5,
       "assigned": 100, "at_capacity": false, "result": "above_share"}
    ]
  }
}
```

`result` is `on_share`, `above_share`, `capped` (below its share and at capacity) or `below_share` (below its share with room left, possible only for splits built by other code). Existing keys keep their names and meanings.

When the label is not `balanced`, standard error also names up to 10 agents that are off their share and up to 10 that are at capacity, with a count of any others.

## Evidence record, version 2

The ten current keys stay. Added:

- `schema_version` (2) and `allocator_version` (1)
- `run_digest`
- `policy`: all three settings. A non-finite `max_skew_ratio` is written as a string, so the line stays valid JSON.
- `agents`: the same rows as the output
- `tasks`: `[task_id, priority]` pairs in file order
- `assignments`: `[task_id, agent_id]` pairs in assignment order

A line without `schema_version` is version 1.

`run_digest` is a SHA-256 of the canonical JSON of allocator version, policy, tasks, agents (id, weight, capacity) and assignments. It contains no time or random value, so identical inputs still give identical output. It matches a saved allocation to its log line. It does not protect the log against someone who edits it and recomputes the digest.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| Full inputs and assignments in each line | Lines grow with the batch (hundreds of KB at 10,000 tasks); task ids are written to the log | **Chosen.** A line stands on its own |
| Digests only | Small lines, but they can only confirm files you still have | Rejected: cannot answer "why" later |
| A second `status` field beside `fairness_label` | Could read `balanced` and `constrained` at once | Rejected |
| Label every departure from the weights as an imbalance | Flags capacity limits set on purpose | Rejected |

## Files touched

`src/metrics.py`, `src/models.py`, `src/evidence.py`, `src/cli.py`, their tests, `SPEC.md` (sections 3.4 to 3.6 and 7) and `README.md`.

The demo screenshots and video will show the old output. Recording them again is a separate task.

## Done when

- Each row in the expected-results table has a test that failed before the change.
- `tests/test_cli_output.py` compares the new output and record value by value.
- The `run_digest` in an `--out` file equals the one in the matching log line.
- Running twice on the same inputs prints identical standard output.
- The allocator file is unchanged, and `scripts/check_shares.py` still reports no violations.

Rollback is reverting the branch. Version 1 log lines need no conversion.

## Left to the builder

Helper names and placement, the wording of the standard error lines, and how rows are passed between modules.
