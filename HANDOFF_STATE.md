# Handoff State

All paths are relative to the repository root.

## 1. Snapshot Metadata

- **Timestamp (UTC):** 2026-12-27T18:15Z. End of the working day.
- **`main`:** documentation commits on top of `95db47a` "fix: address the review of carry-over memory". All code on `main` is as at `95db47a`.
- **`feat/verify-command`:** step 3 in progress, ahead of `main`. On `forgejo` only, not on GitHub.
- **Remotes:** `forgejo` is the private self-hosted server and the source of truth. Local branches track it and `remote.pushDefault` is `forgejo`. `origin` is GitHub, a downstream public copy of `main`.
- **Other refs:** `docs/demo-showcase` is at `95db47a` on both remotes. `docs/pause-handoff` is on `forgejo` only. No stashes, no tags.
- **Working tree:** dirty only because of `.DS_Store`, a macOS Finder file that git does not ignore. It is not project work.

## 2. Executive State (Where We Left Off)

The plan after the audits has three steps. Steps 1 and 2 are done. Step 3, a `verify` command, is designed and approved, and about a quarter built: the refactor is done, the tests for the checker are written, the checker is not.

### Completed and verified

- **Allocator** (`src/allocator.py`): quota method with priority, capacity and optional balances. Proof: `tests/test_allocator.py`, `tests/test_carry_over_allocator.py`, `python3 -m scripts.check_shares`.
- **Step 1, explain each run** (`src/metrics.py`, `src/evidence.py`, `src/cli.py`): agent rows, `constrained` and `incomplete` labels, `run_digest`, evidence schema 2. Proof: `tests/test_explain.py`, `tests/test_cli_output.py`, `tests/test_evidence.py`.
- **Step 2, memory across runs** (`src/memory.py`, `--carry-over`): balances, `falling_behind`, log lock. Proof: `tests/test_memory.py`, `tests/test_carry_over_cli.py`. Three equal agents over four one-task runs were served `a b c a` at the pause.
- **Input validation and output safety** (`src/loader.py`, `src/models.py`): `tests/test_loader.py`, `tests/test_models.py`, `tests/test_cli_shared_paths.py`.
- **Demo capture and privacy check** (`scripts/demo/`): `tests/test_demo_*.py`.
- **README example output** matched the live command exactly.

### In flight: step 3, on `feat/verify-command`

The design and plan are on that branch, not on `main`:

- `docs/superpowers/specs/2026-12-27-verify-command-design.md`: approved by the owner on 2026-12-27, with its three decisions as proposed (exit 3 for lines that cannot be checked, fail a log that starts with balances, include `--digest`).
- `docs/superpowers/plans/2026-12-27-verify-command.md`: four tasks, with notes for the next one.

| Plan task | State |
|---|---|
| 1. One path from inputs to a record (`src/run.py`) | Done. 408 tests pass with no test edited, and 5,292 random runs gave output and records identical to the code before it |
| 2. Checker (`src/verify.py`) | `tests/test_verify.py` and the two released-log fixtures in `tests/data/` are written. `src/verify.py` does not exist, so that test file fails at import |
| 3. `verify` command (`src/cli.py`) | Not started |
| 4. Documentation and independent review | Not started |

No `verify` command exists yet on any branch. Nothing is stubbed or faked.

## 3. Environment and Verification Baseline

### Bootstrap

```bash
python3 -m venv "$HOME/.venvs/fairness-governor"   # outside the repository, see section 4
source "$HOME/.venvs/fairness-governor/bin/activate"
pip install -r requirements.txt
```

This bootstrap was not run at the pause; the checks used the system interpreters. For demo capture only, also: `pip install -r scripts/demo/requirements.txt` and `python -m playwright install chromium`, with `ffmpeg` and `tesseract`.

Versions used: Python 3.12.8 (click 8.3.1, PyYAML 6.0.3, pytest 9.0.2), Python 3.8.2 (click 8.1.8, PyYAML 6.0.2, pytest 8.3.5), ruff 0.15.2, mypy 1.20.1.

### Results on `main`

| Command | Result |
|---|---|
| `python3 -m pytest tests/ -q` | `408 passed` (3.12.8) |
| `python3.8 -m pytest tests/ -q` | `408 passed` (3.8.2) |
| `python3 -m scripts.check_shares` | `exhaustive: 54240 inputs, 606942 prefixes, no violations` / `random (seed 2024): 3000 inputs, 127121 prefixes, no violations` / `scores: 70326 splits, a score of 1.0 matches its documented meaning` |
| `ruff check src tests scripts` | `Found 1 error.` F401, unused `sys`, `src/cli.py:16` |
| `mypy src` | `Found 1 error in 1 file` (missing PyYAML stubs, `src/loader.py:11`) |
| `mypy --strict src` | `Found 6 errors in 2 files` (`src/models.py`, `src/loader.py`) |
| `mypy --explicit-package-bases scripts` | `Success: no issues found in 5 source files` |
| `python3 -m scripts.demo.verify` | **FAILED**, exit 1: `FAIL .DS_Store: cannot inspect this binary format`. That was the only failure. The same commit passed on a fresh clone |

The ruff and mypy findings predate the three steps and are not regressions. There is no CI and no build step.

### Env vars and services

None. The CLI needs no environment variables, `.env` keys, ports, databases, network or model endpoints.

## 4. Known Blockers, Risks and Traps

No blockers. `main` has no failing tests. `feat/verify-command` has one test file that fails at import on purpose (section 2), and pytest then runs nothing, so use `--ignore=tests/test_verify.py` for the rest.

### Remote sync and publication (2026-12-27)

- **Order of publication.** `forgejo` is the source of truth and GitHub is downstream only. Nothing may be pushed to GitHub before it is on `forgejo`, and never pull from GitHub into this repository unattended. Push with `git push forgejo main` first, then `git push origin main`.
- **Publication to GitHub:** approved by the owner on 2026-12-27 for `main`, after a leak audit of all history, and again at the end of that day. Each later push needs its own approval.
- **Audit result:** no tokens, keys, passwords, webhooks, private IP addresses, home paths, mount paths or secret files. The one point raised, commit author metadata, was already public. `gitleaks` and `trufflehog` were not installed.
- **Expected, not findings:** the owner's name in `LICENSE` and `DISCLAIMER.md`; a made-up hostname in `tests/test_demo_leakscan.py`; an automated co-author address in commit messages.
- **Clutter in history:** commit `bb69d99` added 15 `.pyc` files that embed only a temporary build path.
- **`.gitignore` gaps:** `.env*`, `*.pem`, `*.key`, `*.sqlite*`, `*.db`, `.vscode/`, `.idea/` and `.DS_Store` are not ignored.

### Open defects (details: `AUDIT_AND_PLAN.md` section 29)

- A run appended after a cut log line is glued to it and cannot be parsed, exit 0 (S-05). `verify` will report such a line as failed.
- `--log ""` records nothing and says nothing (F-14).
- Stdout closed early: exit 1, no message, no record (T-02).
- Unquoted YAML ids are rewritten: `007` becomes `7` (S-04).
- A JSON input with a byte order mark is rejected (T-01).
- `--out` is not atomic (F-08). Only `--carry-over` runs lock the log (F-12).
- Privacy check and demo capture: S-06, S-07, S-08, S-10, S-11.
- Large fleets: 5,000 agents and 10,000 tasks took 45 s with `--carry-over` (measured before the pause, not rerun).

### Do not touch / watch out for

- **Without `--carry-over`, assignments, output and records must not change.** `tests/test_cli_output.py` pins them value by value.
- **`_SUM_PRECISION` in `src/allocator.py:35`** prevents a large slowdown with many fractional balances. Do not remove it.
- **`_PRECISION` and `_LARGEST` in `src/memory.py:23-24`** bound what a log may make the tool compute. Keep the bounds on any new log reader.
- **`read_history` refuses a cut or unreadable line on purpose.** Carrying on would forget what agents are owed.
- **Stdout is pure JSON.** Messages go to stderr.
- **`.DS_Store` is not ignored.** Stage files by name, not with `git add -A`.
- **The privacy check reads untracked files.** A virtual environment or scratch file inside the repository can fail it.
- **`docs/demo/` is written only by `python -m scripts.demo.run_demo_capture`.** Its media shows older output than the current tool.
- **The parent directory of this repository is a separate, older clone.** Check `git rev-parse --show-toplevel` before committing.
- **The GitHub repository is public.** A commit pushed there is published. Keep names, local paths, host names and addresses out of tracked files.
- **Ask before anything leaves the machine** (push, pull request, branch deletion). One approval covers one action.
- **House style:** test first, small diffs, no em dashes in prose, comments or strings. Get a design approved before building a feature.

## 5. Ordered Next Actions (Resume Queue)

First: `git switch feat/verify-command`.

- [ ] **P0, Task #1: write `src/verify.py`** (plan task 2).
  - **Goal:** `verify_log(path, digest=None)` as the plan describes it. Do not edit the tests to fit the code.
  - **Proof:** `python3 -m pytest tests/test_verify.py -q` passes, then the whole suite on Python 3.12 and 3.8.
- [ ] **P0:** plan tasks 3 and 4: the command line, documentation, independent review.
- [ ] **P1:** settle one change to the approved design. It says that after an unreadable line, later carry-over lines are replayed for assignments only. Proposed: compare every field except the label, and skip the chain check. Those lines still count as not checked.
- [ ] **P1:** ask whether later commits should use GitHub's private email address.
- [ ] **P1:** ask whether to fix S-05 (start a new line when the log does not end with one). Proof: a truncated-log test that fails first.
- [ ] **P2:** record the demo media again; then `python3 -m scripts.demo.verify`.
- [ ] **P2:** add the `.gitignore` patterns listed in section 4, fix F-14, add CI.
- [ ] **P2:** the rest of `AUDIT_AND_PLAN.md` section 29.

## 6. Cold-Start Prompt for the Next Agent

```text
Read HANDOFF_STATE.md and README.md in this repository.

Then verify the baseline before changing anything:
  git rev-parse --show-toplevel
  git status --short
  git fetch forgejo
  git switch feat/verify-command
  git log -n 5 --oneline
  python3 -m pytest tests/ -q --ignore=tests/test_verify.py
Expect 408 passed. Compare with HANDOFF_STATE.md and tell me about any difference.
The forgejo remote is the source of truth and origin (GitHub) is a downstream
copy: see section 4.

Then read the verify command design and plan under docs/superpowers/ and continue
at plan task 2. The design is approved: build test first.
Do not push unless I ask. Do not use em dashes.
```
