# Carry-over Memory Implementation Plan

Status: all four tasks are done and on `main` at `95db47a`. The boxes below were never ticked. This is history; where it differs from the code, the code is right (for example, the lock error is `LockError`).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `--carry-over` remembers what each agent is owed, using the evidence log.

**Architecture:** `allocator.py` accepts balances. A new `memory.py` owns everything about the log as memory: reading it, the lock, new balances, the falling-behind rule and the carry-over label. `cli.py` joins them. `metrics.py` keeps its rules.

**Tech Stack:** Python 3.8+, `fractions`, click, pytest.

**Spec:** `docs/superpowers/specs/2026-12-26-carry-over-memory-design.md`

## Global Constraints

- Without `--carry-over`, output, records and assignments are exactly as before.
- A limit creates no debt. Window of 20 runs. Memory counts tasks only.
- Balances are fractions with denominators at most 10^12.
- Python 3.8 and 3.12 both pass. No new dependency.

## Review Focus

- A log edited by hand (wrong types, huge or non-numeric fractions): one-line error, no traceback.
- `--out` naming the lock file: refused before anything is written.
- `--log` naming a device or a folder: refused.
- A run that fails after taking the lock: the lock is removed.
- `max_skew_ratio` of infinity: nothing is ever falling behind, no arithmetic error.

---

### Task 1: Balances in the allocator

**Files:** Modify `src/allocator.py`. Test: `tests/test_carry_over_allocator.py` (new).

**Produces:** `allocate(tasks, agents, policy, balances: Optional[Dict[str, Fraction]] = None)`, same return value.

- [ ] Tests: owed agent goes first; zero balances equal none on random inputs; capped case with no candidate; agent at capacity 0 does not distort.
- [ ] Run them; expected FAIL (unexpected argument).
- [ ] Implement the spec's three assignment rules on the existing heaps.
- [ ] Run the suite and `scripts.check_shares`; commit.

### Task 2: The memory module

**Files:** Create `src/memory.py`. Modify `src/metrics.py` (make `fair_shares` public). Test: `tests/test_memory.py` (new).

**Produces:**
- `History(balances: Dict[str, Fraction], rows: Dict[str, List[Tuple[Fraction, Fraction]]], runs: int)`, rows holding (share by weight, share after limits) per run, oldest first
- `read_history(path: str) -> History`, raising `ValueError` on a cut or unreadable line
- `remember(history, agents, metrics, max_skew_ratio) -> Remembered(label, rows, behind, balances_after)`
- `lock(path: str)`: context manager raising `LockHeld`

- [ ] Tests: split runs equal one run; each label rule; falling-behind thresholds and window; infinity; agents left out keep balances; every bad-log case; lock.
- [ ] Run them; expected FAIL.
- [ ] Implement; run the suite; commit.

### Task 3: Command line and records

**Files:** Modify `src/cli.py`, `src/evidence.py`, `src/models.py`. Test: `tests/test_carry_over_cli.py` (new).

- [ ] Tests from the spec's "How to use it", "Output and records" and "When the log is not trustworthy".
- [ ] Run them; expected FAIL (no such option).
- [ ] Implement; run the suite; commit.

### Task 4: Documentation

- [ ] `SPEC.md`, `README.md`, `AUDIT_AND_PLAN.md`, design status.
- [ ] Full checks on a fresh clone; independent review; commit.
