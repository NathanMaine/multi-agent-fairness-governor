# Plan

- [x] Baseline documentation: README, DISCLAIMER, SPEC, constitution.
- [ ] Define data shapes and validation for tasks, agents, policy configs, allocations, metrics, and evidence entries.
- [ ] Implement input loaders for tasks/agents/policy (JSON/YAML) with clear errors.
- [ ] Implement weighted round-robin allocator with optional priority handling and capacity checks.
- [ ] Compute metrics (task counts, skew ratio) and derive fairness labels.
- [ ] Implement evidence logging (append-only JSONL/CSV) with policy id/hash and metrics.
- [ ] Provide CLI command (e.g., `allocate --tasks <path> --agents <path> --policy <path> [--log <path>] [--out <path>]`).
- [ ] Add tests and fixtures for loaders, allocator, metrics, and evidence logging.
- [ ] Add README usage examples once CLI exists.

## Near-Term Sequence
1. Define models/types and validation for `Task`, `Agent`, `PolicyConfig`, `AllocationDecision`, `AllocationMetrics`, `EvidenceEntry`.
2. Build loaders for JSON/YAML inputs with friendly validation messages.
3. Implement weighted round-robin allocator respecting priority ordering and optional capacity.
4. Compute metrics (counts, min/max, skew ratio) and fairness label (`balanced`, `mild_imbalance`, `strong_imbalance`).
5. Wire CLI: load inputs, allocate, compute metrics, write allocation/map output, append evidence log if provided.
6. Add fixtures (`fixtures/tasks.json`, `fixtures/agents.json`, `fixtures/policy.json`) and tests covering loader, allocator, metrics, and evidence logging.
7. Update README with CLI usage and examples.
