# Multi-Agent Fairness Governor (Prototype)

A small command-line tool that hands a batch of tasks to a set of worker agents and shows how fair the result is. You give it tasks with priorities, agents with weights and optional capacity limits, and a policy. A successful run exits `0` and delivers:

- an allocation map saying which agent got which task, plus any task that did not fit,
- fairness metrics, what each agent was due and received, and a label that says when work was left undone or a limit bent the weights,
- optionally, one appended evidence record that describes the whole run,
- optionally, memory of earlier runs, so an agent that got less than its share is served first next time.

This is a personal R&D prototype, not a production scheduling or orchestration system.

![End-to-end demo: seven scenes from configuration through allocation, guardrails and verification](docs/demo/gifs/01-hero-walkthrough.gif)

[Download the full-resolution video (MP4)](docs/demo/videos/01-hero-walkthrough.mp4?raw=true) | [Run the demo yourself](#one-command-demo)

Every command in the demo was run on synthetic data, and what it printed is shown in full. For display only: each allocation entry and the per-agent counts are put on one line, evidence timestamps are pinned to a fixed date, colour codes are removed, the temporary folder appears as `/workspace`, `python` stands for the interpreter that ran the capture, and the exit code is added after rejected runs. The checks in the last scene run from the repository root.

The screenshots and video were recorded before the output gained `run_digest` and `agents`, and before the label could read `incomplete` or `constrained`, and before `--carry-over` was added.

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
- [x] A row per agent showing its share, what it got and whether it was full
- [x] Optional memory across runs (`--carry-over`)
- [x] Input validation with one-line error messages
- [x] Evidence log that records each run in full
- [x] 408 tests, plus a share-bound search in `scripts/check_shares.py`
- [x] One-command demo on synthetic data with a privacy check
- [ ] A command that checks a logged run (designed, not yet available)
- [ ] Continuous integration

Work is paused. [`HANDOFF_STATE.md`](HANDOFF_STATE.md) says where to resume.

## What's new

- **It can remember across runs.** With `--carry-over`, what an agent is owed is carried to the next run, and a limit that keeps cutting one agent's share reads `falling_behind`. Without the option, assignments, output and records are as before. See [Remember across runs](#remember-across-runs).
- **The label can now flag a command-line run.** It reads `incomplete` when tasks are left over and `constrained` when a capacity limit bent the weights. It used to read `balanced` every time.
- **Each run explains itself.** Output lists every agent's share by weight, what it got and whether it was full, and standard error names the agents when the label is not `balanced`.
- **Evidence that stands on its own.** A log line holds the settings, tasks, agents and assignments, with a digest that also appears in the output.
- **Misspelled and repeated keys are rejected.** `"capacty": 0` used to leave an agent in rotation. It now stops the run.
- **Unused spec-kit scaffolding removed.** Its shell scripts could run a git branch name as a command.
- **Outputs cannot destroy inputs or history.** A run that names one file for `--out` and `--log`, or points either at an input, now stops with exit `2` before anything is read or written.
- **A stricter privacy check.** It now finds private addresses next to a full stop or in capitals, and stops when a named `--base` revision does not exist.
- **Fairer interleaving.** Agents are served by the Balinski-Young quota method, so a heavy agent no longer takes its whole block in one go.
- **Capacity handled correctly.** What a full agent cannot take is spread over the others by weight.
- **A label that means something.** `fairness_label` compares the result with the best achievable split instead of raw task counts.
- **Strict input validation.** Bad ids, types and values stop the run with one line, before anything is written.
- **Better evidence.** Records carry the unassigned count and a SHA-256 digest of the policy.
- **A reproducible demo.** `scripts/demo/` records the media on this page and checks it for leaked local details.

Rejected runs in action, ending with the shared-file case:

![Clip of four rejected runs](docs/demo/gifs/03-input-guardrails.gif)

### What changed in December 2026

There have been three audit passes and three follow-ups ([`AUDIT_AND_PLAN.md`](AUDIT_AND_PLAN.md)). The first two passes led to fixes and three changes in how fairness works. The third found nothing serious and changed no behavior. The follow-ups added the key checks and removed the spec-kit files, then made each run explain itself, then added memory across runs.

**Behavior you may notice if you used an earlier version:**

- The same input can be assigned to different agents when any `weight` is above 1. Earlier versions gave each agent its whole weight block in turn.
- `fairness_label` is judged against the best achievable split, so results labelled imbalanced before can read `balanced`. It can also read `incomplete`, `constrained` or, with `--carry-over`, `falling_behind`, so code that expects three values needs updating.
- Output has `run_digest` and `metrics.agents`, and evidence lines are much longer (`schema_version` 2).
- Output has two new metrics, `weighted_skew_ratio` and `excess_skew_ratio`. Evidence records also gain `unassigned_count` and `policy_hash`.
- Some input that used to run is now rejected: non-boolean `respect_priority` (including `0` and `1`), fractional `capacity`, boolean `weight` or `capacity`, `NaN` as `max_skew_ratio`, blank, null or duplicate ids, bare YAML `yes`, `no`, `on` or `off` as an id, and unknown or repeated keys.
- With `--log`, standard output is now clean JSON; the confirmation message goes to standard error.
- `--out` and `--log` can no longer name an input file or each other.

**Fixed:** `"respect_priority": "false"` no longer leaves priority ordering on, a duplicate agent id no longer overrides a capacity limit, bad input no longer prints a traceback, very large weights no longer exhaust memory, and one file named for both `--out` and `--log` no longer erases the evidence history.

Open decisions and the backlog are in [`AUDIT_AND_PLAN.md`](AUDIT_AND_PLAN.md).

## Architecture and lifecycle

Everything happens in one short-lived process. There is no server, database or network call.

```mermaid
flowchart TD
    subgraph files["Input files (JSON or YAML)"]
        T["tasks"]
        A["agents"]
        P["policy"]
    end
    subgraph process["One process: python -m src allocate"]
        C["Check options<br/>cli.py"]
        L["1 Load and validate<br/>loader.py, models.py"]
        AL["2 Allocate<br/>allocator.py"]
        M["3 Measure<br/>metrics.py"]
        R["4 Record<br/>evidence.py"]
        MEM["Remember<br/>memory.py"]
    end
    T --> C
    A --> C
    P --> C
    C -->|bad option, missing input or one file used twice| X(["exit 2, nothing written"])
    C --> L
    L -->|invalid input| E(["exit 1, one-line error, nothing written"])
    L -->|all three valid| AL
    AL -->|assigned and unassigned tasks| M
    M --> O(["allocation and metrics JSON<br/>stdout, or the --out file"])
    M -->|summary and warnings| S(["stderr"])
    O -->|only with --log| R
    R --> J[("evidence log, append only")]
    J -.->|only with --carry-over| MEM
    MEM -.->|balances| AL
    M -.->|only with --carry-over| MEM
    MEM -.->|label and balance fields| O
```

| Subsystem | Takes in | Does | Hands on |
|---|---|---|---|
| `cli.py` | Command-line options | Rejects a file used twice, runs the four stages in order and turns failures into errors | Exit code, stdout, stderr |
| `loader.py` and `models.py` | The three files | Parses, type-checks and rejects blank or repeated ids | Typed tasks, agents and policy |
| `allocator.py` | Those objects | Orders tasks by priority, then picks an agent for each | Decisions and unassigned task ids |
| `metrics.py` | Decisions and agents | Counts tasks, computes three skew ratios, a row per agent and a label | Metrics |
| `evidence.py` | Policy, inputs, decisions and metrics | Digests the run, builds a record of it and appends it | Run digest, one JSON line |
| `memory.py` (only with `--carry-over`) | The log, agents and metrics | Locks the log, reads what agents are owed, works out new balances and the label | Balances, label, extra row fields |

### One run from start to finish

```mermaid
sequenceDiagram
    actor U as Caller
    participant C as cli.py
    participant L as loader.py
    participant A as allocator.py
    participant M as metrics.py
    participant E as evidence.py
    participant F as Files
    U->>C: allocate with inputs and optional outputs
    alt bad option, missing input or one file used twice
        C-->>U: usage error, exit 2
    else options accepted
        C->>L: load tasks, agents and policy
        L->>F: read the three files
        alt any file is invalid
            L-->>C: error
            C-->>U: one-line error, exit 1
        else all valid
            L-->>C: typed objects
            opt --carry-over
                C->>F: take the lock and read the log (memory.py)
            end
            C->>A: run_allocation
            A-->>C: decisions and unassigned ids
            C->>M: compute_metrics
            M-->>C: ratios, agent rows and label
            opt --carry-over
                C->>C: new balances and label (memory.py)
            end
            C->>E: run_digest
            alt --out given
                C->>F: write the result file
            else no --out
                C-->>U: result JSON on stdout
            end
            opt --log given
                C->>E: build and append the record
                E->>F: one JSON line
            end
            C-->>U: summary on stderr, exit 0
        end
    end
```

A failed write ends the run with exit `1`. If `--out` cannot be written, no evidence is recorded. If the log cannot be written, the allocation has already been produced and the error says that no evidence was recorded; with `--carry-over` it also says the run is not remembered. Nothing is retried.

### States of a run

```mermaid
stateDiagram-v2
    [*] --> Started
    Started --> UsageError: bad option, missing input or shared file
    Started --> Loaded: all three files valid
    Started --> Failed: invalid input
    Loaded --> Failed: log locked or unreadable (--carry-over)
    Loaded --> Allocated: each task assigned or listed as unassigned
    Allocated --> Measured: ratios and label
    Measured --> Reported: stdout or --out
    Measured --> Failed: output not writable
    Reported --> Recorded: --log given
    Reported --> Failed: log not writable
    Reported --> [*]: no --log, exit 0
    Recorded --> [*]: exit 0
    Failed --> [*]: exit 1
    UsageError --> [*]: exit 2
```

Unassigned tasks are not a failure state: the run still exits `0` and lists them.

## Visual walkthrough

### 1. One command, three inputs

![Help text of the allocate command beside the policy and agent files](docs/demo/screenshots/01-overview.png)

**In:** `--tasks`, `--agents` and `--policy` files, with optional `--out` and `--log`. **Guarantee:** all three required options must be given and the input paths must exist, or the run exits `2`.

### 2. Priority-aware weighted allocation

![Six tasks allocated across three agents, with metrics](docs/demo/screenshots/02-weighted-allocation.png)

**In:** six tasks with priorities and three agents weighted 1, 2 and 1. **What happens:** tasks are ordered high, normal, low, then assigned by the quota method. **Guarantee:** the same input always gives the same output, and without capacity limits every agent stays within one task of its weighted share. **Out:** the allocation and metrics on stdout, a summary on stderr.

### 3. Capacity limits

![Four tasks assigned and two listed as unassigned because agents are full](docs/demo/screenshots/03-capacity-limits.png)

**In:** the same tasks with capacities of 1, 2 and 1. **Guarantee:** no agent exceeds its capacity. **Out:** four assignments, two ids under `unassigned_tasks`, and a warning. The run still exits `0`, so check that field.

![Clip of the capacity scene](docs/demo/gifs/02-capacity-limits.gif)

### 4. Saved output and evidence

![The saved allocation file and two evidence records with different policy digests](docs/demo/screenshots/04-evidence-log.png)

**In:** `--out allocation.json` and `--log evidence.jsonl`, then a second logged run with capacity limits and a policy that ignores priority. **Out:** a saved allocation and one appended line per run. **Guarantee:** different policy settings produce a different `policy_hash`. Without `--carry-over` the log has no locking for concurrent writers.

### 5. Input guardrails

![Three invalid inputs rejected with exit code 1, and one file named for both outputs rejected with exit code 2](docs/demo/screenshots/05-input-guardrails.png)

**In:** a duplicate agent id, `"respect_priority": "false"` as a string, a capacity of 1.5, and `evidence.jsonl` named for both `--out` and `--log`. **Guarantee:** nothing is written and the existing log is unchanged. Bad input stops the run with one line and exit `1`; the shared file is a usage error, exit `2`.

### 6. What the fairness label means

![A lopsided but unavoidable split labelled balanced beside an avoidable one labelled strong imbalance](docs/demo/screenshots/06-fairness-label.png)

**Left:** weights 1 and 10 with four tasks give counts of 0 and 4. Both round the exact shares, so the label is `balanced` although the weighted skew is 4. **Right:** a split built by other code and passed to `compute_metrics` is flagged `strong_imbalance`. The built-in allocator does not produce such splits.

### 7. Verification

![Test suite result and share-bound search output](docs/demo/screenshots/07-verification.png)

The test suite and a shorter run of the share-bound search, executed during the capture, beside the allocation saved by the first logged run.

## Quick Start

### Prerequisites

- Python 3.8+. The current 408 tests were run on 3.8 and 3.12. Versions 3.9 and 3.13, and click 8.0.0, were last run with a smaller suite, before the label and memory changes.
- Dependencies: `click`, `pyyaml`, `pytest`

### Install

```bash
pip install -r requirements.txt
```

The CLI needs no environment variables, services or network. If you use a virtual environment, create it outside the repository: the privacy check below also reads untracked files.

### Run the CLI

```bash
python -m src allocate \
  --tasks fixtures/tasks.json \
  --agents fixtures/agents.json \
  --policy fixtures/policy.json
```

This outputs an allocation map and fairness metrics to stdout, and a one-line summary to stderr.

Exit codes: `0` for a completed run, including one that leaves tasks unassigned (a warning lists them); `1` for invalid input, a failed write, or a `--carry-over` log that is locked or cannot be read; `2` for bad command-line arguments, including an input path that does not exist, `--out` or `--log` naming the same file as an input or as each other, `--carry-over` without a regular-file `--log`, or an input or `--out` naming its lock file.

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

Each run appends a single JSONL line. It contains:

- `timestamp`, `policy_id` (the strategy name) and `policy_hash` (a SHA-256 digest of all policy settings),
- `task_count`, `agent_count`, `unassigned_count`, the three skew ratios and `fairness_label`,
- `schema_version` (2), `allocator_version` and `run_digest`,
- `policy`, `tasks` (`[task_id, priority]`), `agents` (the rows shown in the output) and `assignments` (`[task_id, agent_id]`).

A line describes its run without the input files, so task and agent ids are written to the log and a line grows with the batch. Lines without `schema_version` come from earlier versions; their label came from `excess_skew_ratio`, or from a skew ratio in still older ones.

`run_digest` is a SHA-256 of the allocator version, policy, tasks, agents and assignments. It holds no time or random value, and it matches a saved allocation to its log line. It does not protect the log: someone who edits a line can recompute it.

### Remember across runs

Each run starts from zero unless you pass `--carry-over` with `--log`:

```bash
python -m src allocate \
  --tasks fixtures/tasks.json \
  --agents fixtures/agents.json \
  --policy fixtures/policy.json \
  --log evidence.jsonl \
  --carry-over
```

The log is the memory; there is no second file. Every agent has a **balance**, the number of tasks it is owed:

`new balance = old balance + share after limits - tasks assigned`

- Three equal agents given one task per run are served `a`, `b`, `c`, `a`. Without the option `a` gets it every time.
- With fixed weights and no limits, many small runs assign the same way as one run of all the tasks.
- "Share after limits" is the best achievable share under each agent's `capacity`. A limit you set creates no debt, and neither does an unassigned task; only rounding and turn order are repaid.
- An agent left out of a run, or at `capacity` 0, keeps its balance. A new agent starts at 0.

An agent is **falling behind** when, over the last 20 carry-over runs it took part in, limits cut its share at least twice, by at least one task in total, and its share by weight is more than `max_skew_ratio` times its share after limits. For example, ten tasks a run between `a` (capacity 1) and `b` read `constrained` on the first run and `falling_behind` on the second:

```text
Falling behind: 'a' share by weight 10, after limits 2 over 2 runs
```

With the option, each agent row also has `share_after_limits`, `owed_before` and `owed_after`, `metrics` has `runs_remembered`, and the log line has `carry_over`, `balances_before`, `balances_after` (exact fractions such as `"-2/3"`, for every agent ever seen) and a `run_digest` that also covers `balances_before`. The imbalance labels are not applied, because a run that repays an agent looks lopsided on its own.

While it runs, the tool holds `evidence.jsonl.lock`. If the log's last line is cut off, a line cannot be read or holds a balance or share above 10^12, or the lock already exists, it assigns nothing and says why in one line. A missing or empty log starts from zero and says so on standard error.

### Example output

```json
{
  "run_digest": "sha256:8cbac7927bcc58cc6567ec260be160e6eaa74b2b7bcb4beb22897e45dd0dafdd",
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
    "fairness_label": "balanced",
    "agents": [
      { "agent_id": "agent-a", "weight": 1, "capacity": null, "weight_share": 1.5, "assigned": 2, "at_capacity": false, "result": "on_share" },
      { "agent_id": "agent-b", "weight": 2, "capacity": null, "weight_share": 3.0, "assigned": 3, "at_capacity": false, "result": "on_share" },
      { "agent_id": "agent-c", "weight": 1, "capacity": null, "weight_share": 1.5, "assigned": 1, "at_capacity": false, "result": "on_share" }
    ]
  }
}
```

### Run tests

```bash
python -m pytest tests/ -v
python -m scripts.check_shares
```

### One-command demo

Regenerates the screenshots, GIFs and video above from synthetic data. It runs the CLI in a temporary directory, opens no port, and blocks network access in the headless browser.

```bash
pip install -r requirements.txt -r scripts/demo/requirements.txt
python -m playwright install chromium
python -m scripts.demo.run_demo_capture
```

- Run it from a git clone. It rewrites the files under `docs/demo/`.
- `ffmpeg` is needed for the GIFs and MP4, either on `PATH` or through the `imageio-ffmpeg` package. Without it, only the screenshots are regenerated.
- The main privacy guard is that all text is scanned before it is rendered. With `tesseract` installed, the check also reads text back from each screenshot and from two frames a second of each GIF and video. That second check is best effort, and the run lists any file it could not read.
- The check looks for this machine's identifiers and common key, address and path formats. It cannot recognize every kind of secret.
- The capture has been run on macOS with Python 3.12 only.

To run only the privacy, link and size check:

```bash
python -m scripts.demo.verify
```

It reads this page, `docs/`, `scripts/demo/`, and every changed or untracked file that git does not ignore, so a stray binary such as `.DS_Store` fails it. It compares with `origin/main` unless `--base` names another revision, which must exist. Without `ffprobe` it skips the GIF and video metadata tags and does not say so.

## Allocation Algorithm

The allocator uses an interleaved **weighted round-robin** strategy (`weighted_round_robin`). The steps below describe a run without `--carry-over`; with it, each balance shifts the agent's place in the order (see [Remember across runs](#remember-across-runs)).

1. If `respect_priority` is enabled in the policy, tasks are sorted by priority (high > normal > low). Within the same priority level, original order is preserved (stable sort).
2. Each task is assigned by the Balinski-Young quota method. Only agents still short of their weighted share of the new total are candidates. A share never exceeds the agent's `capacity`; what a capped agent cannot take is spread over the others by weight. The one with the smallest `(assigned + 1) / weight` wins; ties go to the agent listed first. For example, agents `[A(w=1), B(w=2), C(w=1)]` receive tasks in the order `B, A, B, C`, then repeat.
3. If no agent can accept a task (all at capacity), the task is marked as unassigned.

Without `--carry-over`, every agent stays within one task of its share for any batch size. Without capacity limits this follows from the method, and a batch that is a whole multiple of the sum of the weights is split exactly. With limits it has been checked by randomized testing, not proved. With equal weights the order is plain round-robin. Earlier versions filled each agent's whole weight block in turn, so the same input can now be assigned differently when a weight is above 1.

The allocator is **deterministic**: given the same inputs (and, with `--carry-over`, the same log), it always produces the same output.

## Fairness Metrics

- `task_count_per_agent` -- number of tasks assigned to each agent
- `max_tasks` / `min_tasks` -- the highest and lowest task counts
- `skew_ratio` -- `max_tasks / max(1, min_tasks)`, on raw counts
- `weighted_skew_ratio` -- `max(count / weight) / max(min(count / weight), 1 / max_weight)`; equals `skew_ratio` when all weights are equal
- `excess_skew_ratio` -- how far the split is from the best achievable one; 1.0 is best
- `agents` -- one row per agent: `weight`, `capacity`, `weight_share` (its share of the assigned tasks by weight, ignoring capacity), `assigned`, `at_capacity` and `result`
- `result` -- `on_share` (the share rounded down or up), `above_share`, `capped` (below its share and full) or `below_share` (below its share with room left, which only other code can produce)
- `fairness_label` -- the first of these that applies:
  - `strong_imbalance` -- `excess_skew_ratio` > 1.5 and > `max_skew_ratio` (from policy)
  - `mild_imbalance` -- `excess_skew_ratio` > 1.5 and <= `max_skew_ratio`
  - `incomplete` -- at least one task is unassigned
  - `constrained` -- an agent is off its share by weight and some agent's capacity is below its share
  - `balanced` -- none of the above

  With `--carry-over` the list is `incomplete`, `falling_behind`, `constrained` (a limit moved an agent's share after limits outside its share by weight, rounded down or up) and `balanced`.

**Best achievable split.** Each agent's fair share is its weighted portion of the assigned tasks, with anything above an agent's `capacity` redistributed to the others. Tasks cannot be divided, so holding that share rounded up or down is on target. `excess_skew_ratio` gives every on-target agent a load of 1, gives any other agent its count divided by the nearest target (an agent with no share at all scores its count plus one), and takes highest over lowest. The lowest is never counted above 1 and is floored like the weighted ratio. When all shares are whole numbers, no capacity binds and at least one task is assigned, it equals `weighted_skew_ratio`.

A split with every agent on target scores 1.0. The reverse has one exception, caused by the floor: when no agent's target is above one task, an idle agent that is owed a task still passes. Weights 1, 1 and 2 with counts 1, 1 and 0 score 1.0 although the third agent's share is exactly 1.

Every rounding counts as equally good, which is lenient when many shares are below one task: 100 idle agents of weight 1000 beside 100 agents of weight 1 that take all 100 tasks still score 1.0, with a weighted skew of 1000. The ratio is also not a validator for capacity limits or agent ids.

**What this means for this CLI.** The built-in allocator keeps every agent within rounding of the best achievable split, so its runs never read `mild_imbalance` or `strong_imbalance`. `max_skew_ratio` changes a CLI label only with `--carry-over`, through `falling_behind`. Those two flag allocations from other sources passed to `compute_metrics`. Command-line runs without `--carry-over` read `balanced`, `incomplete` or `constrained`. `constrained` is not a failure: it also appears when you cap an agent on purpose. Rounding is never flagged, so weights 1 and 10 with 4 tasks give a weighted skew of 4 and the label `balanced`.

## Input Formats

All inputs are JSON files. YAML is also supported if PyYAML is installed.

Each file accepts only these keys, each at most once:

| File | Keys |
|---|---|
| Tasks | `task_id`, `priority`, `group`, `tenant_id` (the last two are reserved and not used) |
| Agents | `agent_id`, `weight`, `capacity` |
| Policy | `strategy`, `respect_priority`, `max_skew_ratio` |

Task and agent ids must be non-blank and unique. `weight` and `capacity` must be whole numbers (omit `capacity` for no limit), and `respect_priority` must be `true` or `false`. Invalid input stops the run with a one-line error before anything is written.

See the `fixtures/` directory for example files:

- `fixtures/tasks.json` -- sample tasks with priorities
- `fixtures/agents.json` -- sample agents with weights
- `fixtures/agents_with_capacity.json` -- agents with capacity limits
- `fixtures/policy.json` -- policy with priority ordering enabled
- `fixtures/policy_no_priority.json` -- policy with priority ordering disabled

See `SPEC.md` for detailed requirements.

## Known limitations

- No command checks a logged run against its own record.
- Without `--carry-over`, `max_skew_ratio` does not change the label on CLI runs, and each run stands alone, so repeated one-task runs go to the same agent.
- `--carry-over` counts tasks only, not priorities or sizes, so a repaid agent may get low-priority work.
- Balances follow agent ids. A renamed agent starts at zero and its old balance stays in the log. Runs without the option are not counted.
- The balances are trusted as written. Someone who edits the log can change who gets work.
- A carry-over run reads the whole log, so it slows as the log grows.
- With `--carry-over`, when limits leave no agent short of its share, every agent with room is compared for that task. Very large fleets can be slow: 5,000 agents and 10,000 tasks took 45 s in one test on a laptop.
- A run that is killed can leave the `.lock` file behind. Remove it when no run is active.
- Evidence lines hold every task id and grow with the batch.
- The label can miss an idle agent that is owed one task, when no agent is owed more than one. The built-in allocator does not produce such a split.
- `--out` is not written atomically and will overwrite an existing file that is not named elsewhere in the same run, such as an older log.
- On a file system that ignores letter case, two new output files whose names differ only in case are not detected as one.
- Unquoted YAML ids are read by YAML number rules, so `007` comes out as `7` and `1:30` as `90`. Quote them.
- After an interrupted write, the next evidence record lands on the same line as the partial one and cannot be parsed.
- A JSON input saved with a UTF-8 byte order mark is rejected. Save it without one.
- If whatever reads standard output stops early, for example `head` on a large result, the run exits `1` with no message and records no evidence. A `--carry-over` run is then not remembered.
- `--log ""` (for example from an unset shell variable) records no evidence and gives no message.
- Only `--carry-over` runs take the lock. Other runs writing the same log at the same time are not held back.
- Wait-time metrics (listed under Goals) and the `fair_share` strategy named in `SPEC.md` are not implemented.

Open decisions and the rest of the backlog are in [`AUDIT_AND_PLAN.md`](AUDIT_AND_PLAN.md).

## How this repo is structured

- `HANDOFF_STATE.md` -- where work paused and what to do next
- `SPEC.md` -- detailed specification for this prototype
- `AUDIT_AND_PLAN.md` -- audit findings, fixes, backlog and open decisions
- `DISCLAIMER.md` -- IP and usage disclaimer
- `memory/constitution.md` -- constraints/instructions for IDE agents
- `PLAN.md` and `TASKS.md` -- checklists for the first slice, kept as history
- `docs/superpowers/` -- designs (`specs/`) and implementation plans (`plans/`) for later changes
- `requirements.txt` and `scripts/demo/requirements.txt` -- dependencies for the CLI and for the demo
- `src/` -- Python implementation
  - `models.py` -- dataclasses for Task, Agent, PolicyConfig, AllocationDecision, AllocationMetrics, EvidenceEntry
  - `loader.py` -- JSON/YAML input loaders with validation
  - `allocator.py` -- deterministic interleaved weighted round-robin allocator
  - `metrics.py` -- fairness metrics computation and labeling
  - `evidence.py` -- append-only JSONL evidence logging
  - `memory.py` -- balances across runs, the falling-behind rule and the log lock
  - `cli.py` -- Click CLI entry point
- `fixtures/` -- sample input data (tasks, agents, policy configs)
- `tests/` -- pytest test suite
- `scripts/check_shares.py` -- searches for allocations that stray from their share
- `scripts/demo/` -- demo capture, leak scanner and media checks
- `docs/demo/` -- screenshots, GIFs and video used on this page

## License

MIT, see [`LICENSE`](LICENSE). Use is also subject to the notes in [`DISCLAIMER.md`](DISCLAIMER.md).
