# Audit and Remediation Plan

Audit date: 2026-12-23. Audited commit: `4558dce` (main). Work branch: `fix/audit-remediation`.
Status: all five selected P1 findings are fixed and verified (section 6). Follow-up changes are in sections 7 to 11; section 11 has the latest test count.

## 1. Platform Intent and Definition of Good and Successful Completion

**Intent** (from `README.md`, `SPEC.md`, `PLAN.md`): a local CLI prototype that takes a batch of tasks, a set of agents and a policy, produces a deterministic weighted round-robin allocation, scores its fairness, and appends an evidence record. The stated point is governance and transparency, not scheduling throughput.

**Primary workflow:** `python -m src allocate` (`src/__main__.py`, `src/cli.py`) -> loaders (`src/loader.py`) -> dataclass validation (`src/models.py`) -> allocator (`src/allocator.py`) -> metrics (`src/metrics.py`) -> JSON to stdout or `--out`, optional JSONL evidence via `--log` (`src/evidence.py`).

### a. Core outcome
1. Valid inputs produce exit code 0 and one JSON document with `allocation` and `metrics`.
2. Every input task appears exactly once: either in `allocation` or in `metrics.unassigned_tasks`.
3. No agent receives more tasks than its integer `capacity`.
4. Identical inputs produce identical allocation and metrics.
5. `respect_priority: true` orders high, normal, low with input order preserved inside a level; `false` preserves input order.

### b. Reliability and failure semantics
1. Invalid input fails before any output or evidence is written, with a non-zero exit code and a one-line plain-English message. No Python traceback. Bad command-line arguments, including a missing input path, use Click's standard usage error (exit 2).
2. A failed output or evidence write gives a non-zero exit code and says which artifact failed.
3. Partial completion (unassigned tasks) is visible in the output, the summary and the evidence record.
4. Retrying a run changes nothing except appending one more evidence line.

### c. Data, security and boundary guarantees
1. Field types are enforced, never coerced by truthiness (`"false"` is not `false`).
2. Task and agent identifiers are present, non-empty and unique.
3. YAML is loaded with `safe_load` only (holds today, `src/loader.py:34`).
4. No secrets, network access or code execution. File paths come from the local operator, who is trusted.

### d. Operational verification
1. `python3 -m pytest tests/` passes.
2. An end-to-end subprocess run parses all of stdout as JSON.
3. Each evidence line is a standalone JSON object that identifies the policy configuration used and how many tasks were left unassigned.

## 2. Baseline Health (commit `4558dce`)

Environment: Python 3.12.8, pytest 9.0.2, ruff 0.15.2, mypy 1.20.1, click 8.3.1, PyYAML 6.0.3. No CI workflows and no tool config files exist. All commands ran with default settings.

| Check | Command | Result |
|---|---|---|
| Tests | `python3 -m pytest tests/ -q` | 59 passed, 0 failed, 0 errors |
| Lint | `ruff check src tests` | 5 errors, all F401 unused import |
| Types | `python3 -m mypy src` | 1 error (`loader.py:11`, missing PyYAML stubs) |
| Types, strict | `python3 -m mypy --strict src` | 4 errors in 2 files |
| README example | compared to live CLI output | exact match |

## 3. Prioritized Findings

No P0: with well-formed input the allocator meets every core outcome. Each P1 below was reproduced against the real CLI before this file was written. Line numbers refer to commit `4558dce`.

| ID | Severity | Status | Category | Location | Gap / Failure Mode | Proposed Fix | Verification Method |
|---|---|---|---|---|---|---|---|
| F-01 | P1 | COMPLETED `04d4ecb`: `TestStdoutContract` | Correctness, silent failure | `src/cli.py:83` | With `--log` and no `--out`, `Evidence appended to ...` is printed to stdout after the JSON, so stdout is not parseable. The README evidence example hits this. Existing tests hide it by splitting output on a blank line (`tests/test_cli.py:31`). | Send the message to stderr. | Subprocess test parses all of stdout as JSON. |
| F-02 | P1 | COMPLETED `9c83be6`, `806efa6`: `TestFieldTypes`, `TestUnlimitedCapacity`, `TestPolicyTypesFromFile` | Contract validation | `src/models.py:38-67`, `src/loader.py:104-106` | `"respect_priority": "false"` is truthy, so priority ordering stays ON. `capacity: 1.5` lets an agent take 2 tasks. `weight: true` is accepted. `max_skew_ratio: NaN` is accepted. String or fractional `weight`, list `priority` and null `max_skew_ratio` crash with `TypeError`. | Enforce types in the dataclasses. | Unit tests per field, valid and invalid. |
| F-03 | P1 | COMPLETED `25c7dd9`: `TestIdentifiers` | Data integrity | `src/loader.py:61`, `src/loader.py:87`, `src/allocator.py:60-62` | Duplicate `agent_id` entries merge: a `capacity: 0` entry is silently overridden by a later `capacity: 5`. Duplicate `task_id` is assigned twice. `null` becomes the literal id `"None"`. | Reject null, boolean, container, blank and duplicate ids in the loaders. | Loader tests per case. |
| F-04 | P1 | COMPLETED `49eaece`, `806efa6`: `TestCliErrors`, `TestCliErrorEdges` | Failure semantics | `src/cli.py:38-41`, `src/cli.py:72-83`, `src/loader.py:34` | Bad input or unwritable paths print raw tracebacks. YAML syntax errors carry no file path. A failed `--log` after `--out` does not say that the output was already written. `PLAN.md:5` promises clear errors. | Catch expected errors in the CLI and raise `ClickException`. Wrap YAML and encoding errors with the path. | CLI tests assert exit 1, message text, no traceback. |
| F-05 | P1 | COMPLETED `d52304c`: `TestEvidenceExplainsRun`, `TestPartialCompletion` | Governance, silent failure | `src/evidence.py:25`, `src/evidence.py:44-51`, `src/cli.py:87` | With every task unassigned, evidence says `task_count: 2, fairness_label: balanced` and records no drop. `policy_id` is the strategy name, so different policy settings are indistinguishable. The summary says `2 tasks allocated` when 0 were. | Add `unassigned_count` and `policy_hash` to the record (additive). Report assigned of total in the summary. | Unit and CLI tests on record fields and summary text. |
| F-06 | P2 | COMPLETED: `TestInterleavedWeights`, section 8 | Resource limits | `src/allocator.py:37-39`, `src/allocator.py:72` | The rotation list is materialised as sum of weights, so a weight like `1000000000` exhausts memory. With all agents full, each remaining task scans the whole rotation. | Iterate (agent, remaining weight) pairs instead of expanding, preserving output order, or cap the weight. Review measured `weight: 1000000000` at about 16 GB peak memory, and `10^19` raises an uncaught `OverflowError`. Since `806efa6`, the float form `1000000000.0` takes the same path instead of failing with `TypeError`. | Golden-order test plus a large-weight test. |
| F-07 | P2 | DEFERRED | Contract validation | `src/loader.py:61-63`, `src/loader.py:87-89`, `src/loader.py:103-107` | Unknown keys are ignored, so typos such as `respect_priorty` or `wieght` silently apply defaults. | Warn on stderr. Rejecting is a contract change (see D-6). | CLI test for the warning. |
| F-08 | P2 | DEFERRED | Output safety | `src/cli.py:73-74` | `--out` is not written atomically and may overwrite an input file or collide with `--log`. | Write to a temp file then rename; reject path collisions. | Failure-injection and collision tests. |
| F-09 | P2 | DEFERRED | Verification blind spot | `TASKS.md:4`, `tests/test_cli.py:97-107`, `tests/test_allocator.py:58` | `TASKS.md` marks expected outputs and YAML fixtures done, but neither exists and no test loads YAML. The capacity CLI test asserts only that a key exists. The determinism test uses `zip` and would pass on empty results. | Add golden fixtures, a YAML fixture and stronger assertions. | The new tests. |
| F-10 | P3 | DEFERRED | Tooling | repo root | No CI, no pinned dependencies, `pytest` listed as a runtime requirement, the README "Python 3.8+" claim is untested (tested since on 3.8, 3.9 and 3.13 from a fresh clone of `eb5a770`), 5 unused imports, no `types-PyYAML`. | Add CI and dev requirements. | CI run. |
| F-11 | P3 | DEFERRED | Docs drift | `README.md:19`, `SPEC.md:89` | README lists wait-time metrics and SPEC names a `fair_share` strategy. Neither exists (`fair_share` is rejected with a clear error). | Mark both as future work. | Doc review. |
| F-12 | P3 | DEFERRED | Robustness | `src/evidence.py:52-53` | No locking for concurrent appends; a log left without a trailing newline corrupts the next record. | Check the trailing byte; document single-writer use. | Truncated-log test. |
| F-13 | P3 | DEFERRED | Repo hygiene | `.vscode/settings.json:9-12`, `.specify/memory/constitution.md` | Terminal auto-approval is enabled for repo scripts for anyone who opens the repo in VS Code. The speckit constitution is an unfilled template. | Owner decision. | Review. |
| F-14 | P2 | DEFERRED | Silent failure | `src/cli.py`, `if log:` and `if out:` | `--log ""` (for example an unset shell variable) exits 0 and records no evidence, with no message. Found in review. | Reject an empty path. It changes exit behavior for existing scripts, so confirm first. | CLI test for exit 1. |

## 4. Selected Remediation Batch

F-01, F-02, F-03, F-04, F-05, in that order. Each is done test-first and committed separately.

**Intended behavior changes** (inputs that ran before and are now rejected): non-boolean `respect_priority` (including `0` and `1`), fractional `capacity`, boolean `weight` or `capacity`, `NaN` `max_skew_ratio`, duplicate or blank or null ids, and YAML ids written as bare `yes`, `no`, `on` or `off` (quote them). Numeric strings for `max_skew_ratio`, integral floats such as `capacity: 2.0`, infinite `capacity`, numeric ids and unquoted YAML dates as ids are still accepted.

**Other visible changes:** the evidence record gains `unassigned_count` and `policy_hash`; the stderr summary now reads `N of M tasks allocated`; `Evidence appended to` moved to stderr.

## 5. Deferred Backlog and Open Product Questions

Backlog: F-06 to F-14 above.

Open decisions. None of these were changed, because the repo does not settle the intent or documents the current behavior.

| ID | Question | Current behavior and evidence | Recommendation |
|---|---|---|---|
| D-1 | Should fairness account for weights? | **Resolved 2026-12-23:** yes. `weighted_skew_ratio` was added; `skew_ratio` is unchanged. The label has since moved to `excess_skew_ratio` (D-10). | Done. See section 7. |
| D-2 | Should a starved agent ever read as `balanced`? | Counts `[1, 0, 0, 0]` on equal weights are within rounding of every share and read `balanced`, as does a run with every task unassigned. The count floor of 1 also hides an idle agent owed one task (D-13). Starvation is the first problem in `SPEC.md:7`. | Add `starved_agents` to metrics, or define a separate label. |
| D-3 | What if `max_skew_ratio` is below 1.5? | The `SPEC.md` label bands overlap: with a threshold of 1.0, a weighted skew of 1.33 is `balanced` although it exceeds the maximum (`_derive_label` in `src/metrics.py`). | Check the threshold first. |
| D-4 | Should unassigned tasks change the exit code? | Exit 0 with a stderr warning. | Keep 0 by default, add an opt-in `--strict`. |
| D-5 | Is evidence mandatory? | `SPEC.md:209` says every run appends a record; `PLAN.md:9` and the README make `--log` optional. | Decide which document is right. |
| D-6 | Reject unknown keys? | Ignored today. `SPEC.md:54` reserves `group` and `tenant_id` on tasks. | Warn first, reject later. |
| D-7 | Fractional weights? | `SPEC.md:72` says weight is "numeric"; only integers have ever worked. | Keep integers and update the SPEC. |
| D-8 | Should `max_skew_ratio` constrain allocation? | Used only for labelling; `SPEC.md` 3.3 says "if possible". | D-1 is settled, so this can now be decided. |
| D-9 | Should the allocator interleave weights? | **Resolved 2026-12-23:** yes. See section 8. | Done. |
| D-10 | Should the label compare with the best achievable split? | **Resolved 2026-12-23:** yes. See section 9. | Done. |
| D-11 | Should evidence name the allocation algorithm? | `policy_hash` covers policy settings only, so records written before and after section 8 look the same although assignments differ. | Add an `allocator_version` field. |
| D-12 | Should CLI runs carry a signal that can vary? | Since section 9 the built-in allocator always reads `balanced`, so `max_skew_ratio` has no effect on CLI output or evidence, and `strong_imbalance` has not occurred there in testing. | Either accept the label as a guard for other allocators, or add a separate field for unevenness forced by capacity or batch size. |
| D-13 | Is rounding up or down good enough to be "best achievable"? | An idle agent owed one task also passes when no target is above one (weights 1, 1, 2 with counts 1, 1, 0; same floor as D-2). Every rounding scores 1.0, so 100 idle agents of weight 1000 beside 100 agents of weight 1 holding all 100 tasks read `balanced`. The ratio also jumps on one task when a target is tiny: weights 100 and 1 split 101/0 score 101. | Keep it for now. A stricter rule (closest split to the shares) would need a different score than a max/min ratio, or one-task differences would read as `strong_imbalance`. |

## 6. Post-Remediation Health

| Check | Baseline (`4558dce`) | Final (`806efa6`) |
|---|---|---|
| Tests | 59 passed, 0 failed | 129 passed, 0 failed |
| `ruff check src tests` | 5 F401 | 3 F401 (remaining ones predate this work) |
| `mypy src` | 1 error (missing PyYAML stubs) | 1 error (same) |
| `mypy --strict src` | 4 errors | 4 errors (same set) |
| README example vs live output | match | match |
| Allocation output, 4 fixture combinations | reference | identical |

**Independent review:** a separate agent reviewed `4558dce..d52304c`. It found no high-severity defect, one regression (infinite `capacity` rejected) and gaps in the one-line error contract. Both were reproduced as failing tests and fixed in `806efa6`; that last commit was checked by tests and smoke runs, not re-reviewed. Its pre-existing findings are recorded in F-06 and F-14.

**Not verified at that time:** Python versions other than 3.12.8, click versions other than 8.3.1, Windows, and concurrent evidence appends. A fresh clone of `eb5a770` later passed all 187 tests on Python 3.8.2, 3.9.23 and 3.13.11, and with click 8.0.0. Windows and concurrent appends are still not verified.

## 7. Follow-up: Weighted Skew (D-1)

`weighted_skew_ratio = max(count / weight) / max(min(count / weight), 1 / max_weight)`. The floor is one task on the heaviest agent, so equal weights give exactly `skew_ratio`. The first version (`19548e3`) floored each idle agent at one task of its own weight, which labelled a 15/0 split on weights 10:1 `balanced`; review found it. It is computed with exact fractions so that a value on a label boundary is not moved by float rounding.

Effects:
- The shipped example changes from `strong_imbalance` to `mild_imbalance` (loads 2, 1.5 and 1 per unit of weight).
- Equal raw counts on unequal weights, which read as `balanced` before, can now be imbalanced.
- Output, stderr summary and evidence records gain the new value. Evidence lines without it used the raw ratio for their label.
- The allocator fills weight blocks in turn, so a batch that is not a whole multiple of the sum of the weights can read as imbalanced (see D-9). Capacity limits are not adjusted for.

Tests: `TestWeightedSkew`, `TestWeightedSkewIdleAgents`, `TestWeightedSkewOutput`. Suite: 149 passed.

## 8. Follow-up: Interleaved Weights (D-9, F-06)

Each task is assigned by the Balinski-Young quota method: among agents below capacity and still short of their weighted share, the smallest `(assigned + 1) / weight` wins, ties to list order. It replaces the expanded rotation. The first version (`20aedeb`) used Webster apportionment, which review showed can exceed a share badly: one agent of weight 100 among 100 of weight 1 received all of a 50-task batch. The quota method bounds the error at under one task.

Measured against the allocator at `4558dce` on random inputs:

| Measure | Before | After |
|---|---|---|
| Worst tasks above / below an agent's weighted share (20,000 cases, up to 8 agents, weights 1 to 20) | 17.01 / 16.49 | 0.99 / 0.99 |
| Allocation with all weights 1 (20,000 cases) | reference | identical |
| Allocation with equal weights above 1 (5,000 cases) | reference | 120 identical; blocks now alternate |

Assignments can change for the same input when a weight is above 1, as they do for the shipped example (counts are unchanged there). The under-one-task bound held only while no agent was full until section 10. 100,000 tasks over 100 agents run in 1.2 s. The large-weight memory problem (F-06) is gone, and `weighted_skew_ratio` is clamped to a finite number for extreme weight ratios.

Tests: `TestInterleavedWeights`. Suite: 163 passed. Review covered `20aedeb`, not the quota method that replaced it.

## 9. Follow-up: Label Against the Best Achievable Split (D-10)

`fairness_label` now comes from `excess_skew_ratio`. Fair shares are weighted portions of the assigned tasks within capacity. An agent holding its share rounded up or down has a load of 1; any other has its count over the nearest of those targets. The ratio is highest over lowest load, floored at one task on the largest target.

A plain "actual skew divided by the minimum possible skew" was rejected: with fewer tasks than the weights add up to, that minimum is reached by giving the heaviest agent everything.

Effects:
- The built-in allocator reads `balanced`. This follows from its one-task bound without capacity limits. With limits it was false when this section was first written; see section 10.
- `max_skew_ratio` no longer affects CLI results (D-12).
- D-2 is unchanged in outcome: counts `[1, 0, 0, 0]` are a best achievable split and read `balanced`.
- Unevenness forced by capacity now reads `balanced`; `weighted_skew_ratio` still shows it.
- Five earlier tests asserted the previous label rule and were updated. Three keep a case that is still unfair; the extreme-weight test and the CLI fixture test now assert only the balanced outcome.

Tests: `TestExcessSkew`, `test_allocator_output_is_always_a_best_achievable_split`. Suite: 179 passed.

## 10. Review Fix: Shares With Capacity Limits

Review found that the quota method as committed in `393f815` starved a heavy agent while capped agents filled: it left full agents' tasks out of the total, so one uncapped agent of weight 100 beside 1,000 agents of capacity 1 received 1 of 200 tasks (share 18). The earlier random tests did not produce that shape.

Shares are now `min(capacity, level * weight)` over all assigned tasks. `python3 -m scripts.check_shares` checks every agent against floor and ceiling of its share after each task: 606,942 prefixes over all small inputs and 127,121 over random shapes with capacity limits, with no violation. Uncapped assignments are unchanged. Candidates are kept in two heaps, so 20,000 tasks over 10,000 agents take 0.22 s (review measured 23 s before). A task on an agent with no share at all (capacity 0, or not listed) is scored as excess; for a lone such agent this holds only since section 11.

Tests: `TestSharesWithCapacity`, `TestTaskOnAZeroShareAgent`. Suite: 184 passed. Reviewed in section 11.

## 11. Review of the Capacity Share Fix (`d0d3be6`)

A reviewer with no earlier context found no defect in the allocator. Its own exhaustive search (about 254 million prefixes, up to 6 agents, not reproducible from this repo) found no agent outside floor or ceiling of its share.

It found one regression in the metric: giving a zero-share agent a load of count plus one could raise the lowest load and cancel the excess, so a capacity-0 agent with 1 task beside a capacity-1 agent with 2 scored 1.0 (previously 2.0). The lowest load is now never counted above 1. A split that respects capacity and lists every agent always has some agent at or below its share, so its score is unaffected.

Also from the review: the README's meaning of a 1.0 score was corrected (see D-13), the allocator tests now compare with exact shares, and the search is committed as `scripts/check_shares.py`.

Tests: `TestEveryAgentOverItsShare`. Suite: 187 passed.
