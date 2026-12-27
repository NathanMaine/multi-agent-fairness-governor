# Plan

History: the checklist for the first slice, which is complete. Later work is in `AUDIT_AND_PLAN.md` and `docs/superpowers/`; current state is in `HANDOFF_STATE.md`. Two differences from the text below: the evidence log is JSONL only (no CSV), and there are more fairness labels than three.

- [x] Baseline documentation: README, DISCLAIMER, SPEC, constitution.
- [x] Define data shapes and validation for tasks, agents, policy configs, allocations, metrics, and evidence entries.
- [x] Implement input loaders for tasks/agents/policy (JSON/YAML) with clear errors.
- [x] Implement weighted round-robin allocator with optional priority handling and capacity checks.
- [x] Compute metrics (task counts, skew ratio) and derive fairness labels.
- [x] Implement evidence logging (append-only JSONL/CSV) with policy id/hash and metrics.
- [x] Provide CLI command (e.g., `allocate --tasks <path> --agents <path> --policy <path> [--log <path>] [--out <path>]`).
- [x] Add tests and fixtures for loaders, allocator, metrics, and evidence logging.
- [x] Add README usage examples once CLI exists.

## Near-Term Sequence

1. Define models/types and validation for `Task`, `Agent`, `PolicyConfig`, `AllocationDecision`, `AllocationMetrics`, `EvidenceEntry`.
2. Build loaders for JSON/YAML inputs with friendly validation messages.
3. Implement weighted round-robin allocator respecting priority ordering and optional capacity.
4. Compute metrics (counts, min/max, skew ratio) and fairness label (`balanced`, `mild_imbalance`, `strong_imbalance`).
5. Wire CLI: load inputs, allocate, compute metrics, write allocation/map output, append evidence log if provided.
6. Add fixtures (`fixtures/tasks.json`, `fixtures/agents.json`, `fixtures/policy.json`) and tests covering loader, allocator, metrics, and evidence logging.
7. Update README with CLI usage and examples.
