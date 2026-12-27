# Audit and Remediation Plan

Audit date: 2026-12-23. Audited commit: `4558dce` (main). Work branch: `fix/audit-remediation`.
Status: all five selected P1 findings are fixed and verified (section 6). Follow-up changes are in sections 7 to 11. A second pass, with the latest test count, is in sections 12 to 17. A third pass, which found no P0 or P1, is in sections 19 to 24. Follow-ups after it are in sections 26 to 28, and the open items as of the pause are in section 29.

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
| F-07 | P2 | COMPLETED `aa092d4` (section 26) | Contract validation | `src/loader.py:61-63`, `src/loader.py:87-89`, `src/loader.py:103-107` | Unknown keys are ignored, so typos such as `respect_priorty` or `wieght` silently apply defaults. | Warn on stderr. Rejecting is a contract change (see D-6). | CLI test for the warning. |
| F-08 | P2 | DEFERRED | Output safety | `src/cli.py:73-74` | `--out` is not written atomically and may overwrite an input file or collide with `--log`. | Write to a temp file then rename; reject path collisions. | Failure-injection and collision tests. |
| F-09 | P2 | DEFERRED | Verification blind spot | `TASKS.md:4`, `tests/test_cli.py:97-107`, `tests/test_allocator.py:58` | `TASKS.md` marks expected outputs and YAML fixtures done, but neither exists and no test loads YAML. The capacity CLI test asserts only that a key exists. The determinism test uses `zip` and would pass on empty results. | Add golden fixtures, a YAML fixture and stronger assertions. | The new tests. |
| F-10 | P3 | DEFERRED | Tooling | repo root | No CI, no pinned dependencies, `pytest` listed as a runtime requirement, the README "Python 3.8+" claim is untested (tested since on 3.8, 3.9 and 3.13 from a fresh clone of `eb5a770`), 5 unused imports, no `types-PyYAML`. | Add CI and dev requirements. | CI run. |
| F-11 | P3 | DEFERRED | Docs drift | `README.md:19`, `SPEC.md:89` | README lists wait-time metrics and SPEC names a `fair_share` strategy. Neither exists (`fair_share` is rejected with a clear error). | Mark both as future work. | Doc review. |
| F-12 | P3 | DEFERRED | Robustness | `src/evidence.py:52-53` | No locking for concurrent appends; a log left without a trailing newline corrupts the next record. | Check the trailing byte; document single-writer use. | Truncated-log test. |
| F-13 | P3 | COMPLETED `2a761fc` (section 26) | Repo hygiene | `.vscode/settings.json:9-12`, `.specify/memory/constitution.md` | Terminal auto-approval is enabled for repo scripts for anyone who opens the repo in VS Code. The speckit constitution is an unfilled template. | Owner decision. | Review. |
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
| D-6 | Reject unknown keys? | Ignored today. `SPEC.md:54` reserves `group` and `tenant_id` on tasks. | Warn first, reject later. Decided: reject now (section 26). |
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

## 12. Second Pass: Intent and Definition of Good and Successful Completion

Audited commit: `00c89c1`. The changes were committed as `09d096e` and pushed to `main`. The record above (sections 1 to 11) is the first pass and is unchanged apart from the status line.

The intent and criteria in section 1 still apply. Since then the demo capture pipeline under `scripts/demo/` was added, and runs can write an output file and an evidence log. This pass adds:

| Dimension | Criterion |
|---|---|
| Core outcome | A run that exits 0 leaves its output and its evidence record readable, and its inputs as they were. |
| Reliability | The evidence log only ever grows. No option of the same run can overwrite it. |
| Boundaries | The leak gate (`python3 -m scripts.demo.verify`) reports "passed" only for the scope that was asked for, and catches a private address wherever it sits in a sentence. |
| Operational verification | `python3 -m pytest tests/ -q`, `python3 -m scripts.check_shares` and the leak gate all pass. |

## 13. Second Pass: Baseline Health (commit `00c89c1`, clean tree)

Environment: Python 3.12.8, pytest 9.0.2, ruff 0.15.2, mypy 1.20.1, click 8.3.1, PyYAML 6.0.3. No CI and no tool config files.

| Check | Command | Result |
|---|---|---|
| Tests | `python3 -m pytest tests/ -q` | 256 passed, 0 failed, 0 errors |
| Lint | `ruff check src tests scripts` | 1 error, F401 unused `sys` in `src/cli.py:14` |
| Types | `python3 -m mypy src` | 1 error (missing PyYAML stubs) |
| Types, strict | `python3 -m mypy --strict src` | 4 errors in 2 files |
| Types, scripts | `python3 -m mypy --explicit-package-bases scripts` | no issues in 5 files |
| Leak gate | `python3 -m scripts.demo.verify` | passed, 11 of 11 media read by OCR |

## 14. Second Pass: Prioritized Findings

No P0. A fresh randomized check of 20,000 inputs (up to 10 agents, weights up to 10^18, capacity limits) found no agent outside floor or ceiling of its share and no allocator run scored above 1.0. Each P1 was reproduced before this table was written. Line numbers refer to commit `00c89c1`.

| ID | Severity | Status | Category | Location | Gap / Failure Mode | Proposed Fix | Verification Method |
|---|---|---|---|---|---|---|---|
| S-01 | P1 | COMPLETED: `tests/test_cli_shared_paths.py` | Data loss, silent failure | `src/cli.py:82-101` | No check that `--out` and `--log` differ from each other or from the inputs. With the same file for `--out` and `--log`, the whole evidence history is replaced and the run exits 0. `--out` naming an input replaces it; `--log` naming an input appends a record to it, so the next run cannot parse it. Raised from the collision half of F-08. | Reject before loading, as a usage error (exit 2). | CLI tests assert exit 2 and unchanged files. |
| S-02 | P1 | COMPLETED: `tests/test_demo_leakscan_addresses.py` | Leak gate false negative | `scripts/demo/leakscan.py:31-33` | A private IPv4 address followed by a full stop, or preceded by one, is not reported. An upper-case IPv6 local address is not reported. | Exclude only a neighbouring digit or dotted digit; ignore case for IPv6. | Scanner tests with planted addresses. |
| S-03 | P1 | COMPLETED: `tests/test_demo_verify_base.py` | Leak gate fails open | `scripts/demo/verify.py:166-170` | A mistyped or unfetched `--base` silently becomes `HEAD`. A repository with a committed leak outside `docs/` then reports "verification: passed", exit 0. | Fall back only for the default base; reject a named one that does not exist. | Gate test on a temporary repository. |
| S-04 | P2 | DEFERRED | Data integrity | `src/loader.py:38`, `src/loader.py:60` | Unquoted YAML ids are rewritten by YAML 1.1 rules: `007` is output as `7`, `1:30` as `90`, `0x1A` as `26`. The output then names tasks that were not in the input. | Keep the source text of ids, or reject non-string YAML ids (D-14). | Loader tests per form. |
| S-05 | P2 | DEFERRED | Silent failure | `src/evidence.py:69-70` | Same as F-12, rated higher now: after an interrupted write, the next successful run is glued to the partial line, so its record cannot be parsed. Exit 0. | Start on a new line when the log does not end with one. | Truncated-log test. |
| S-06 | P2 | DEFERRED | Leak gate coverage | `scripts/demo/verify.py:75-76` | Without `ffprobe`, the GIF and MP4 metadata tag check is skipped and nothing says so. Identifiers and patterns are still searched in the file bytes. | List the files as not checked, or fail. | Test with `ffprobe` hidden. |
| S-07 | P2 | DEFERRED | Leak gate false negative | `scripts/demo/leakscan.py:94-97` | A `.env` value followed by an inline comment is stored together with the comment, so the value alone is not found. The repository has no `.env` file today. | Parse quoting and comments. | Blocklist test. |
| S-08 | P3 | DEFERRED | Robustness | `scripts/demo/leakscan.py:186`, `scripts/demo/verify.py:72` | A PNG with a few bytes after `IEND` crashes the gate with `struct.error`. It exits non-zero, so it fails closed. | Report it as an unreadable PNG. | Gate test. |
| S-09 | P3 | DEFERRED | Contract validation | `src/loader.py:38`, `src/loader.py:45` | A key repeated inside one object keeps the last value: `"capacity": 0, "capacity": 5` gives 5. | Reject repeated keys. | Loader test. |
| S-10 | P3 | DEFERRED | Repo hygiene | `.gitignore:1-8` | `.env*` and `.DS_Store` are not ignored. A `.DS_Store` under `docs/` also fails the leak gate. | Ignore both. | Review. |
| S-11 | P3 | DEFERRED | Demo output | `scripts/demo/run_demo_capture.py:315-327` | Without `ffmpeg`, new screenshots are published beside the old GIFs and MP4. | Remove or flag the stale files. | Runner test. |

## 15. Second Pass: Selected Remediation Batch

S-01, S-02, S-03, in that order, each test-first. These are the only findings rated P1, so the batch was not padded.

What changed:

- **S-01:** `allocate` now exits 2, before reading or writing anything, when `--out` or `--log` names the same regular file as an input or as each other, including through another path or a hard link. Devices and pipes are not compared, so both can still go to the null device. 10 tests.
- **S-02:** a private address next to a full stop, and an upper-case IPv6 local address, are reported. Longer dotted numbers still are not. 8 tests.
- **S-03:** a named `--base` that does not exist exits 2. Only the default still falls back to `HEAD`. 4 tests.

All 22 new tests failed on `00c89c1`, first in the working tree before each fix and again in a `git archive` export of that commit.

## 16. Second Pass: Deferred Backlog and Open Product Decisions

Backlog: S-04 to S-11. Still open from the first pass: F-07, F-08 (the output is still not written atomically), F-09, F-10, F-11, F-12 (see S-05), F-13 and F-14.

Open decisions D-2, D-3, D-4, D-5, D-6, D-7, D-8, D-11, D-12 and D-13 are unchanged. New:

| ID | Question | Current behavior and evidence | Recommendation |
|---|---|---|---|
| D-14 | Should an unquoted YAML id keep its source text? | Ids follow YAML 1.1 number rules before they become strings (S-04). Numeric ids are accepted on purpose (section 4). | Keep the source text. It changes the ids some existing inputs produce, so confirm first. |

Documentation items for the demo and README pass (`README.md` and `docs/demo/` were not changed here):

- `README.md:40` says 255 tests. Use the final count in section 17.
- `README.md:315` says `--out` will overwrite an input file. After S-01 it cannot, though it still overwrites other existing files.
- `README.md:180` should list an option naming the same file as another under exit `2`.
- `README.md:255-259` can mention that a named `--base` must exist.
- The verification screenshot, GIF and video show the old test count until they are recorded again.
- `SPEC.md:89` still names a `fair_share` strategy (F-11).

## 17. Second Pass: Final Health

| Check | Baseline (`00c89c1`) | Final (working tree) |
|---|---|---|
| Tests | 256 passed, 0 failed | 278 passed, 0 failed |
| `ruff check src tests scripts` | 1 F401 | 1 F401 (same, predates this pass) |
| `mypy src` | 1 error (missing PyYAML stubs) | 1 error (same) |
| `mypy --strict src` | 4 errors | 4 errors (same set) |
| `mypy --explicit-package-bases scripts` | no issues | no issues |
| `python3 -m scripts.check_shares` | not run at baseline | no violations |
| `python3 -m scripts.demo.verify` | passed | passed |
| README example vs live output | match | match |

Tests ran on Python 3.12.8 and 3.8.2, 278 passed on each. Not verified in this pass: other Python versions (3.9 and 3.13 lack the dependencies here), Windows, concurrent evidence appends, and a new demo capture (`docs/demo/` is unchanged). A separate recheck then reran the suite (278 passed), confirmed that all 22 new tests fail on `00c89c1`, and read the three source diffs.

Known limit of S-01: two files that do not exist yet and differ only in letter case are not detected on a case-insensitive file system. No existing data is lost in that case, but the new file is unreadable. `--out` can still replace an unrelated existing file, such as a log from an earlier run that this run does not name.

## 18. Second Pass: Demo and README

The documentation items in section 16 are done in `README.md`, except `SPEC.md:89` (F-11), which is still open. The demo was recorded again: the guardrail scene now includes one file named for both `--out` and `--log`, and the verification scene shows the current suite. This replaces the "docs/demo/ is unchanged" note in section 17. The suite (278 passed) was also run on Python 3.9 and 3.13 in throwaway environments.


## 19. Third Pass: Intent and Definition of Good and Successful Completion

Audited commit: `da1fe53` (`main` and `docs/demo-showcase`, clean tree). The intent and criteria in sections 1 and 12 apply unchanged. No P0 or P1 was found, so no code or test changed. The audit itself edited only this file; `README.md` was updated afterwards (section 25).

## 20. Third Pass: Baseline Health (commit `da1fe53`)

Environment: Python 3.12.8, pytest 9.0.2, ruff 0.15.2, mypy 1.20.1, click 8.3.1, PyYAML 6.0.3. No CI and no tool config files. Commands ran with `CI=1`; caches and pytest's temporary folder were kept outside the repository.

| Check | Command | Result |
|---|---|---|
| Tests | `python3 -m pytest tests/ -q` | 278 passed, 0 failed, 0 errors |
| Lint | `ruff check src tests scripts` | 1 error, F401 unused `sys` in `src/cli.py:15` |
| Types | `python3 -m mypy src` | 1 error (missing PyYAML stubs) |
| Types, strict | `python3 -m mypy --strict src` | 4 errors in 2 files |
| Types, scripts | `python3 -m mypy --explicit-package-bases scripts` | no issues in 5 files |
| Share search | `python3 -m scripts.check_shares` | no violations (606,942 and 127,121 prefixes, 70,326 splits) |
| Leak gate | `python3 -m scripts.demo.verify` | passed, 18 files, 11 of 11 media read by OCR |
| README example | compared with live CLI output | match |

## 21. Third Pass: Findings

No P0 and no P1. Line numbers refer to commit `da1fe53`.

| ID | Severity | Status | Category | Location | Gap / Failure Mode | Proposed Fix | Verification Method |
|---|---|---|---|---|---|---|---|
| T-01 | P3 | DEFERRED | Robustness | `src/loader.py:24` | A JSON input saved with a UTF-8 byte order mark is rejected (`Unexpected UTF-8 BOM`), while a YAML input with one loads. The error is one clear line and nothing is written. | Read inputs as `utf-8-sig`. | Loader test with a marked file. |
| T-02 | P3 | DEFERRED | Failure semantics | `src/cli.py:111` | When the reader of stdout closes early (a 20,000-task run piped to `head -1`), the run exits 1 with no message and, with `--log`, records no evidence. | Say which artifact failed. Whether evidence should still be written is a product choice. | Subprocess test with a closed pipe. |

Checked and not raised:

- **Allocator rule.** 20,000 random inputs (up to 7 agents and 45 tasks, with and without capacities) gave exactly the same assignment order as a direct implementation of the rule as `README.md` words it.
- **Input boundary.** 6,000 CLI runs with random and mutated JSON inputs raised no unhandled exception.
- **Size.** 100,000 tasks over 10,000 capped agents took about 1.2 s to allocate and 0.03 s to measure.
- **Second pass fixes (S-01 to S-03).** Reading `_same_file` (`src/cli.py:31`), the address patterns and the `--base` handling found no defect beyond the limits already recorded in section 17.
- **S-04.** A zero-padded series shows it sharply: unquoted YAML ids `008` and `010` come out as `"008"` and `"8"`. This is the same defect and the same open decision (D-14), so its rating is unchanged.

The probes behind the first three points were throwaway scripts and are not in the repository.

## 22. Third Pass: Selected Remediation Batch

Empty. Nothing was rated P0 or P1, and no deferred item has new evidence that would raise it. No tests were added.

## 23. Third Pass: Deferred Backlog and Open Product Decisions

Backlog: T-01, T-02, S-04 to S-11, F-07 to F-14 (F-08 now covers only the non-atomic write).

Open decisions D-2, D-3, D-4, D-5, D-6, D-7, D-8, D-11, D-12, D-13 and D-14 are unchanged. No new ones.

Documentation items for the demo and README pass (`README.md` and `docs/demo/` were not changed here):

- `README.md:61` says two audit passes. There are now three, and the third changed no behavior.
- `README.md` "Known limitations" could list T-01 and T-02.
- `SPEC.md:89` still names a `fair_share` strategy (F-11).

## 24. Third Pass: Final Health

| Check | Baseline (`da1fe53`) | Final (working tree) |
|---|---|---|
| Tests | 278 passed, 0 failed | 278 passed, 0 failed |
| `ruff check src tests scripts` | 1 F401 | 1 F401 (same) |
| `mypy src` | 1 error | 1 error (same) |
| `mypy --strict src` | 4 errors | 4 errors (same set) |
| `mypy --explicit-package-bases scripts` | no issues | no issues |
| `python3 -m scripts.check_shares` | no violations | no violations |
| `python3 -m scripts.demo.verify` | passed, 18 files | passed, 19 files (this file is now in scope) |

Not verified in this pass: Python versions other than 3.12.8, click versions other than 8.3.1, Windows, Linux, concurrent evidence appends, and a new demo capture (run afterwards, section 25).

## 25. Third Pass: Demo and README

The `README.md` items in section 23 are done: the audit count, T-01 and T-02. `SPEC.md:89` (F-11) is still open. The demo capture was run again in a throwaway clone. Screenshots 01 to 06 were byte-identical to the ones in the repository and 07 differed only in the test run time, so the media in `docs/demo/` was left as it was.


## 26. Follow-up: Strict Keys and Spec-kit Removal

Both changes were approved by the owner after a read-only readiness audit at `29e3933`. That audit's report is not tracked in this repository.

- **Unknown and repeated keys (`aa092d4`, D-6, F-07).** `{"agent_id": "a", "capacty": 0}` ran with exit 0 and gave that agent work, and so did a repeated `capacity` key. Both now exit 1 with one line and write nothing, in JSON and YAML. `group` and `tenant_id` stay accepted on tasks. This breaks input files that carry extra keys, such as a name or a comment field.
- **Review fix (`6c86261`).** An independent review found that explicit YAML tags (`!!value`, `!!merge` and a mapping tagged `!!str`) still let a repeated or unknown key through. Those forms are now rejected. One intended change: two `<<` keys in one mapping are a repeat, so merge a list instead.
- **Spec-kit removal (`2a761fc`, F-13).** `.specify/scripts/bash/common.sh` wrote the git branch name into a quoted string that three scripts passed to `eval`, and `.vscode/settings.json` auto-approved those scripts. A crafted branch name ran a command in a throwaway repository. Nothing in `src/`, `tests/` or `scripts/` used the scaffolding, so it was deleted: `.specify/`, `.github/agents/`, `.github/prompts/`, `.vscode/settings.json` and `.gitattributes`. Branches and history from before this commit still contain the scripts.

Tests: 278 before, 304 after, on Python 3.12.8 and 3.8.2.

Not done: the media in `docs/demo/` was recorded at 278 tests and was not captured again.

## 27. Follow-up: Explain Each Run

Approved by the owner after a second readiness audit at `1779037`, whose report is not tracked in this repository. Design: `docs/superpowers/specs/2026-12-26-explain-each-run-design.md`.

- **The label can flag a CLI run (D-12, and part of D-2).** It reads `incomplete` when a task is unassigned and `constrained` when a capacity limit bent the weights. `max_skew_ratio` still has no effect on CLI runs.
- **Runs explain themselves.** Output gained `run_digest` and a row per agent. Standard error names the agents when the label is not `balanced`.
- **Evidence schema 2.** A line holds the settings, tasks, agents and assignments, so it describes its run without the input files. Task ids are now written to the log and lines grow with the batch.
- **Output tests.** `tests/test_cli_output.py` compares printed and recorded values, after eight deliberate faults in the CLI left the earlier suite green.

Still open: nothing is carried between runs, there is no command that checks a logged run, and the media in `docs/demo/` shows the earlier output.

## 28. Follow-up: Remember Across Runs

Approved by the owner. Design: `docs/superpowers/specs/2026-12-26-carry-over-memory-design.md`.

- **Balances (starvation across runs).** With `--carry-over`, what each agent is owed is read from the evidence log and repaid. Without it, assignments, output and records are unchanged.
- **`max_skew_ratio` now has a CLI effect (the rest of D-12), with `--carry-over` only.** It sets when limits that keep cutting an agent's share read `falling_behind`.
- **Locking.** Carry-over runs hold `<log>.lock`. Runs without the option still write unlocked.

Still open: there is no command that checks a logged run, a carry-over run reads the whole log, and the media in `docs/demo/` shows the earlier output.

## 29. Pause State: Open Items at `95db47a`

Earlier sections are a dated record and are not rewritten. This is their state when work paused. No code changed in this pass.

| Item | State | How it was checked |
|---|---|---|
| F-07, S-09 (unknown and repeated keys) | Resolved by `aa092d4` | A repeated `capacity` exits with one line |
| D-11, D-12 | Resolved in sections 27 and 28 | Records carry `allocator_version`; `max_skew_ratio` acts through `--carry-over` |
| T-01 (byte order mark) | Open | Reproduced |
| T-02 (closed output pipe) | Open | Reproduced: exit 1, no message, no record |
| S-04 (YAML ids `007`, `1:30`) | Open | Reproduced: `7`, `90` |
| S-05, F-12 (record glued to a cut line; no lock without `--carry-over`) | Open | Reproduced the glued line, exit 0 |
| F-14 (`--log ""`) | Open | Reproduced: exit 0, no message |
| S-08 (PNG with trailing bytes) | Open | Reproduced `struct.error` |
| S-06, S-07, S-11 (privacy check and demo capture) | Open | Read in the code, not run |
| S-10 (`.DS_Store` and `.env*` not ignored) | Open | `.gitignore`; `.DS_Store` fails the privacy check now |
| F-08 (`--out` not atomic) | Open | Read in `src/cli.py` |
| F-09 (fixtures) | Partly: YAML loading is tested, no YAML or expected-output fixtures | `fixtures/`, `tests/` |
| F-10 (CI), F-11 (`fair_share` in `SPEC.md`) | Open; `SPEC.md` now says it is not implemented | No `.github/`; `SPEC.md` 3.3 |
