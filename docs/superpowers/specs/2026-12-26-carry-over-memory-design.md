# Design: remember across runs

Status: approved with the three decisions below as proposed, implemented, and on `main` at `95db47a`. Size: a small change with a delicate core, because it alters who gets which task and keeps state between runs.

## Why

`SPEC.md` puts starvation first among the problems to solve. Each run starts from zero, so 300 one-task runs over three equal agents give all 300 to the first one, and each run reads `balanced`. This is step 2 of 3, building on [explain each run](2026-12-26-explain-each-run-design.md).

## Goals

- An agent that got less than its share in earlier runs gets work first in later ones.
- A limit that keeps cutting one agent's share over many runs is flagged, using `max_skew_ratio`.
- Behavior without the new option is exactly as today.
- The same inputs and the same log give the same result.

## Not in step 2

A `verify` command (step 3), remembering priorities or task sizes, several runs writing one log at once, a database or a server.

## How to use it

`--carry-over`, only together with `--log` (otherwise a usage error, exit 2). The evidence log is the memory; there is no second file.

## Balances

Each agent has a balance: the number of tasks it is owed. A new agent starts at 0. After a carry-over run:

`new balance = old balance + share after limits - tasks assigned`

"Share after limits" is the best achievable share already used for `excess_skew_ratio`. So **a limit you set creates no debt**: an agent held at its own `capacity` is not owed the difference later. Only rounding and turn order are repaid. Unassigned tasks create no debt.

Balances are kept as exact fractions, with denominators capped at 10^12. An agent left out of a run, or at `capacity` 0, keeps its balance. A balance or share above 10^12 in a log is refused. The sum used to shift balances is approximated only when its denominator passes 10^24, to keep large runs fast.

## Assignment with balances

The quota method stays. Each balance shifts the agent's position:

1. Take the agents whose capacity is not 0, and shift their balances so that they sum to zero, in proportion to weight.
2. For each task, the candidates are agents with room where `balance + share after limits - assigned > 0`. The smallest `(assigned + 1 - balance) / weight` wins; ties go to the agent listed first.
3. If limits leave no candidate, the agent with room and the largest `balance + share after limits - assigned` wins.

With every balance at 0 this is today's rule.

A throwaway simulation of these rules showed:

| Check | Result |
|---|---|
| No history, compared with today's allocator, 5,000 random runs | no differences |
| Fixed weights, no limits: many small runs against one run of all the tasks, 3,000 cases | no differences |
| 300 one-task runs over three equal agents | 100 each |
| Largest balance over up to 4,000 runs, with weights, limits and membership changing | 2.23 tasks |
| Two teams taking turns in one log | 1.00 tasks |

The second row is the main promise: splitting work into runs does not change who gets it. The balance figures are observed, not proved, and are not a limit: if each one-task run is given two agents that are owed the same, the largest balance grows with the number of agents (2, 4 and 8 tasks with 8, 16 and 32 agents).

## The label

Imbalance rules cannot apply to carry-over runs: a run that repays an agent looks lopsided on its own (307 of 18,000 simulated runs would have been flagged). For carry-over runs the first of these applies:

| Label | When |
|---|---|
| `incomplete` | at least one task is unassigned |
| `falling_behind` (new) | some agent meets the rule below |
| `constrained` | a limit moved some agent's share outside its share by weight, rounded down or up |
| `balanced` | none of the above |

An agent is **falling behind** when, over the last 20 carry-over runs it took part in (including this one), all of these hold:

- limits cut its share in at least 2 of them,
- its total share after limits is at least 1 task below its total share by weight,
- its total share by weight is more than `max_skew_ratio` times its total share after limits.

It compares shares, not tasks received, so rounding can never trigger it. Runs without `--carry-over` keep the labels they have today. Because `constrained` compares shares here, not outcomes, a few inputs can read `constrained` with the option and `balanced` without it.

## Output and records

With `--carry-over` only:

- each agent row gains `share_after_limits`, `owed_before` and `owed_after`,
- `metrics` gains `runs_remembered`,
- the evidence line gains `carry_over: true`, `balances_before` and `balances_after` (fractions as strings, including agents not in this run),
- `run_digest` also covers `balances_before`,
- standard error names agents that are falling behind.

The record holds `balances_before`, so step 3 can replay one line's assignments and balances without reading the ones before it. The `falling_behind` label is the exception: it looks back over earlier runs, so checking it needs the earlier lines.

## When the log is not trustworthy

The run stops with a one-line error and assigns nothing if the log's last line is cut off, or a line it needs cannot be read. A missing or empty log starts from zero and says so on standard error, so a mistyped path does not pass silently.

While it runs, the tool holds `<log>.lock`. If the lock exists, it stops and says which file to remove if no run is active.

Output is written before the record, as today. If the record cannot be written, the error says so, and that run is not remembered.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| Balance per agent, shifting the quota method | Allocator changes; needs care around limits | **Chosen** |
| Count all past tasks per agent | A new agent takes everything until it catches up; wrong after a weight change | Rejected |
| A separate state file | A second file to keep in step with the log | Rejected |
| Only rotate who wins ties | Fixes equal weights and nothing else | Rejected |

## Decisions for the owner

These are proposals. Changing one changes the build.

1. A limit you set creates no debt.
2. The falling-behind window is 20 runs, fixed.
3. Memory counts tasks only, so a repaid agent may receive high-priority or low-priority work.

## Files touched

`src/allocator.py`, a new `src/memory.py` (reading the log, balances, lock), `src/metrics.py`, `src/models.py`, `src/evidence.py`, `src/cli.py`, their tests, `SPEC.md` and `README.md`.

## Done when

- Each rule and failure case above has a test that failed before the change.
- Without `--carry-over`, the existing tests in `tests/test_cli_output.py` pass unchanged, and a random comparison shows no difference from the current allocator.
- The second and third rows of the simulation table hold as tests on the real code.
- `scripts/check_shares.py` still reports no violations.

Rollback is reverting the branch. Logs written with `--carry-over` stay readable; the extra fields are ignored.

## Left to the builder

Helper names, how the log is read efficiently, and wording of messages.
