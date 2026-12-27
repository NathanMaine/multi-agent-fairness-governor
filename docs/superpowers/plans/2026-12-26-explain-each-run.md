# Explain Each Run Implementation Plan

Status: all four tasks are done and on `main`. The boxes below were never ticked. This is history; where it differs from the code, the code is right.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Output and evidence that say what each agent's share was, what it got and why the label is what it is.

**Architecture:** `metrics.py` computes one row per agent and the label. `evidence.py` computes the run digest and writes version 2 records. `cli.py` prints what they produce.

**Tech Stack:** Python 3.8+, click, PyYAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-26-explain-each-run-design.md`

## Global Constraints

- `src/allocator.py` does not change.
- Existing output keys and the ten version 1 record keys keep their names and meanings.
- Identical inputs give identical standard output: no time or random value in it.
- Python 3.8 and 3.12 both pass. No new dependency.

## Review Focus

- `max_skew_ratio` of infinity: the evidence line stays strict JSON.
- An agent id containing a newline: each standard error line stays one line.
- Weights near 10**19: shares still serialize as numbers.
- A log that already holds version 1 lines: they are left as they are.
- A lone surrogate in an id: the digest is computed without an encoding error.

---

### Task 1: Agent rows and the label

**Files:** Modify `src/models.py`, `src/metrics.py`. Test: `tests/test_explain.py` (new).

**Interfaces produced:**
- `AgentShare(agent_id: str, weight: int, capacity: Optional[int], weight_share: float, assigned: int, at_capacity: bool, result: str)`
- `AllocationMetrics.agents: list` of `AgentShare`, in agents-file order
- `result` is `on_share`, `above_share`, `capped` or `below_share`

- [ ] Write one test per row of the spec's expected-results table, plus the four `result` values and `weight_share` for 10**19 weights.
- [ ] Run `python3 -m pytest tests/test_explain.py -q`. Expected: FAIL on `constrained`, `incomplete` and missing `agents`.
- [ ] Implement in `compute_metrics`: label order is imbalance, `incomplete`, `constrained`, `balanced`, as in the spec.
- [ ] Run the whole suite. Expected: PASS.
- [ ] Commit.

### Task 2: Output, run digest and standard error

**Files:** Modify `src/evidence.py`, `src/cli.py`. Test: `tests/test_cli_output.py`.

**Interfaces produced:**
- `ALLOCATOR_VERSION = 1`
- `policy_record(policy: PolicyConfig) -> dict`: the three settings, non-finite ratio as a string
- `run_digest(policy, tasks: List[Task], agents: List[Agent], decisions: List[AllocationDecision]) -> str`: `"sha256:..."` over compact JSON with sorted keys of `allocator_version`, `policy`, `tasks` (`[id, priority]`), `agents` (`[id, weight, capacity]`), `assignments` (`[task_id, agent_id]`)

- [ ] Extend the exact expected output with `run_digest` (computed in the test from a literal) and `metrics.agents`. Add tests for the capped-agent stderr lines, the 10-name cap, an id with a newline, a lone surrogate and identical output across two runs.
- [ ] Run `python3 -m pytest tests/test_cli_output.py -q`. Expected: FAIL.
- [ ] Implement. Standard error, only when the label is not `balanced`, between the summary and the warning: `Off share: 'a' got 1, share by weight 50.5; ...` and `At capacity: 'a' (1), ...`, at most 10 names each, then `and N more`.
- [ ] Run the whole suite. Expected: PASS.
- [ ] Commit.

### Task 3: Evidence record version 2

**Files:** Modify `src/models.py`, `src/evidence.py`, `src/cli.py`. Test: `tests/test_cli_output.py`, `tests/test_evidence.py`.

**Interfaces:**
- Consumes: `AllocationMetrics.agents`, `run_digest`, `policy_record`
- Produces: `build_evidence_entry(policy, task_count, agent_count, metrics, run_digest="", tasks=(), decisions=())`; `EvidenceEntry` gains `run_digest`, `policy`, `agents`, `tasks`, `assignments`

- [ ] Extend the exact expected record with `schema_version` 2, `allocator_version` 1, `run_digest`, `policy`, `agents`, `tasks`, `assignments`. Add tests: infinite ratio gives strict JSON; `--out` digest equals the log line's; a version 1 line survives an append.
- [ ] Run those tests. Expected: FAIL.
- [ ] Implement.
- [ ] Run the whole suite. Expected: PASS.
- [ ] Commit.

### Task 4: Documentation

**Files:** Modify `SPEC.md` (3.4 to 3.6 and 7), `README.md`.

- [ ] Describe the labels, `metrics.agents`, `run_digest` and the version 2 record. Remove statements that are no longer true. Say that the demo media predates the change. Update the test count.
- [ ] Run the suite, `python3 -m scripts.check_shares`, `ruff check src tests scripts` and `python3 -m scripts.demo.verify --base origin/main`.
- [ ] Commit.
