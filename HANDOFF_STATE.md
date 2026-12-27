# Handoff State

All paths are relative to the repository root.

## 1. Snapshot Metadata

- **Timestamp (UTC) and branch:** 2026-12-27T17:35Z, local branch `docs/pause-handoff` (no upstream, not pushed)
- **HEAD:** one documentation commit on top of `95db47a` "fix: address the review of carry-over memory". `git log -1` shows it. All code is as at `95db47a`.
- **Refs:** `main`, `docs/demo-showcase` and both of them on GitHub are at `95db47a`. No stashes, no tags.
- **Working tree:** dirty only because of `.DS_Store`, a macOS Finder file that git does not ignore. It is not project work.

The documentation commit holds `HANDOFF_STATE.md` and the pause-time corrections to `README.md`, `SPEC.md`, `PLAN.md`, `TASKS.md`, `AUDIT_AND_PLAN.md` and the four files under `docs/superpowers/`. It is on its own branch so that `main` stays identical to GitHub.

## 2. Executive State (Where We Left Off)

The plan after the audits has three steps. Steps 1 and 2 are done. Step 3 has not started as a file.

### Completed and verified

- **Allocator** (`src/allocator.py`): quota method with priority, capacity and optional balances. Proof: `tests/test_allocator.py`, `tests/test_carry_over_allocator.py`, `python3 -m scripts.check_shares`.
- **Step 1, explain each run** (`src/metrics.py`, `src/evidence.py`, `src/cli.py`): agent rows, `constrained` and `incomplete` labels, `run_digest`, evidence schema 2. Proof: `tests/test_explain.py`, `tests/test_cli_output.py`, `tests/test_evidence.py`.
- **Step 2, memory across runs** (`src/memory.py`, `--carry-over`): balances, `falling_behind`, log lock. Proof: `tests/test_memory.py`, `tests/test_carry_over_cli.py`. Three equal agents over four one-task runs were served `a b c a` at the pause.
- **Input validation and output safety** (`src/loader.py`, `src/models.py`): `tests/test_loader.py`, `tests/test_models.py`, `tests/test_cli_shared_paths.py`.
- **Demo capture and privacy check** (`scripts/demo/`): `tests/test_demo_*.py`.
- **README example output** matched the live command exactly.

### In flight / paused mid-stream

No code is half-built. Nothing is stubbed.

**Step 3, a `verify` command:** the owner asked for its design. No design file exists yet. Only research was done. The findings below are inputs to the design, not approved decisions.

What the research established (throwaway script, not in the repository):

| Question | Result |
|---|---|
| 1,500 log lines written by the code at `077f8f9`, replayed by `95db47a` | Every field except `timestamp` identical |
| 1,500 `--carry-over` lines written and replayed by `95db47a` | Every field except `timestamp` identical; each `balances_before` equalled the previous line's `balances_after` |
| Can one carry-over line be checked alone? | Assignments and balances, yes. The label, no: all 394 `falling_behind` lines came out differently without the earlier lines |

Proposals for the design (none approved):

1. Replay each line: rebuild `Task`, `Agent`, `PolicyConfig` from it, run the same path as `_run` (`src/cli.py:108-159`), rebuild the record with `build_evidence_entry` (`src/evidence.py:68`), compare every key except `timestamp`. Move the shared path into one function so `allocate` and `verify` cannot drift.
2. Read the log in order and build `History` as `read_history` does (`src/memory.py:72-105`), so the `falling_behind` window is right. Also check that each `balances_before` matches the previous carry-over line.
3. Write nothing and take no lock. A cut last line is a failure to report.
4. Be stricter than the writer on input: reject repeated JSON keys (`_unique_object`, `src/loader.py:23`) and duplicate ids.
5. State the limits plainly: an edit that also recomputes every derived value passes, and allocator bugs are reproduced, not found. `run_digest` covers policy, tasks, agents, assignments and `balances_before`, so an optional `--digest` value kept from the original output would catch edits to those.
6. Keep log lines written by released versions as test fixtures. Raise `ALLOCATOR_VERSION` (`src/evidence.py:21`) when recorded values change, not only assignments.

Decisions the owner has to make, with the suggestion from research:

- **Lines that cannot be checked** (schema 1, or another `allocator_version`): exit 0, or a separate non-zero code? Suggested: exit 0 only if everything was checked and matched, 1 for a mismatch or unreadable line, 3 if nothing is wrong but something could not be checked. Exit 0 would let a deleted field pass quietly.
- **First carry-over line with a non-empty `balances_before`** (earlier lines removed or log rotated): suggested: fail.
- **`--digest` option:** suggested: include it.

What the chain check cannot see: removal of a non-carry-over line, or of a carry-over line that left every balance unchanged.

## 3. Environment and Verification Baseline

### Bootstrap

```bash
python3 -m venv "$HOME/.venvs/fairness-governor"   # outside the repository, see section 4
source "$HOME/.venvs/fairness-governor/bin/activate"
pip install -r requirements.txt
```

This bootstrap was not run at the pause; the checks used the system interpreters. For demo capture only, also: `pip install -r scripts/demo/requirements.txt` and `python -m playwright install chromium`, with `ffmpeg` and `tesseract`.

Versions used: Python 3.12.8 (click 8.3.1, PyYAML 6.0.3, pytest 9.0.2), Python 3.8.2 (click 8.1.8, PyYAML 6.0.2, pytest 8.3.5), ruff 0.15.2, mypy 1.20.1.

### Results at the pause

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

No failing tests. Publishing is blocked:

### Remote sync and publication gate (2026-12-27)

- **The canonical remote does not exist.** The owner's rule is that the self-hosted Git server is the source of truth and GitHub is downstream only. That server answered "cannot find repository" for this project, and no remote for it is configured. `origin` is GitHub, and `main` and `docs/demo-showcase` track it, so a plain `git push` or `git pull` goes to GitHub. Nothing may be pushed to GitHub before it has landed on the canonical server.
- **Leak gate: blocked.** Commit author and committer headers carry a personal email address: all 45 commits on GitHub, where the repository is public, and the new local documentation commit. Removing it means rewriting history and force pushing, which was not done.
- **Otherwise clean** across 228 text versions and 32 binary versions of files, 45 commit messages and the uncommitted files: no tokens, keys, passwords, webhooks, private IP addresses, home paths, mount paths or secret files. The 21 media versions that exist only in history passed OCR or were compiled Python caches (below). `gitleaks` and `trufflehog` were not installed.
- **Expected, not findings:** the owner's name in `LICENSE` and `DISCLAIMER.md`; a made-up hostname in `tests/test_demo_leakscan.py`; an automated co-author address in commit messages.
- **Clutter in history:** commit `bb69d99` added 15 `.pyc` files that embed only a temporary build path.
- **`.gitignore` gaps:** `.env*`, `*.pem`, `*.key`, `*.sqlite*`, `*.db`, `.vscode/`, `.idea/` and `.DS_Store` are not ignored.
- **The instructions for this pass arrived cut off** during the third phase, so any later phase (including the GitHub push) was not followed.

### Open defects (details: `AUDIT_AND_PLAN.md` section 29)

- A run appended after a cut log line is glued to it and cannot be parsed, exit 0 (S-05). This will affect `verify`.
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
- **The repository is public.** A commit is published when pushed. Keep names, local paths, host names and addresses out of tracked files.
- **Ask before anything leaves the machine** (push, pull request, branch deletion). One approval covers one action.
- **House style:** test first, small diffs, no em dashes in prose, comments or strings. Get a design approved before building a feature.

## 5. Ordered Next Actions (Resume Queue)

- [ ] **P0, Task #1: write the step 3 design and get it approved.**
  - **Goal:** a design for `python -m src verify --log <file>` that the owner can approve or change. No product code.
  - **Files to edit:** new `docs/superpowers/specs/<today>-verify-command-design.md`, following the shape of `docs/superpowers/specs/2026-12-26-carry-over-memory-design.md`. Start from section 2 above.
  - **Acceptance:** the command below exits 0, and the owner approves the three decisions. Approval is the real gate.

    ```bash
    f=$(ls docs/superpowers/specs/*-verify-command-design.md) &&
    grep -q '^## Approaches' "$f" && grep -q '^## Decisions for the owner' "$f" &&
    grep -q '^## Done when' "$f" && python3 -m pytest tests/ -q
    ```

- [ ] **P1:** once approved, build `verify` test first on a new local branch. Update `README.md`, `SPEC.md` and `AUDIT_AND_PLAN.md`. Proof: `python3 -m pytest tests/ -q` and `python3 -m scripts.check_shares`.
- [ ] **P1:** ask the owner to create a private repository for this project on the canonical server. Then add it as a remote, push `main`, `docs/demo-showcase` and `docs/pause-handoff` with approval, and make it the upstream. Proof: `git rev-list --left-right --count main...<remote>/main` prints `0 0`.
- [ ] **P1:** ask whether the personal email in public history is acceptable, and whether later commits should use GitHub's private address.
- [ ] **P1:** ask whether `docs/pause-handoff` should be merged into `main`. `HANDOFF_STATE.md` becomes public if it reaches GitHub.
- [ ] **P1:** ask whether to fix S-05 (start a new line when the log does not end with one) before or with `verify`. Proof: a truncated-log test that fails first.
- [ ] **P2:** record the demo media again; then `python3 -m scripts.demo.verify`.
- [ ] **P2:** add the `.gitignore` patterns listed in section 4, fix F-14, add CI.
- [ ] **P2:** the rest of `AUDIT_AND_PLAN.md` section 29.

## 6. Cold-Start Prompt for the Next Agent

```text
Read HANDOFF_STATE.md and README.md in this repository.

Then verify the baseline before changing anything:
  git rev-parse --show-toplevel
  git status --short
  git log -n 3 --oneline
  python3 -m pytest tests/ -q
Compare with sections 1 and 3 of HANDOFF_STATE.md and tell me about any difference.
You should be on branch docs/pause-handoff. Do not push anything: see the
publication gate in section 4.

Then start Task #1 in section 5: write the design for the verify command.
Stop for my approval of the design before writing product code.
Do not commit or push unless I ask. Do not use em dashes.
```
