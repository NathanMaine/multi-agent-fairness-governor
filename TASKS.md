# Tasks

History: the task list for the first slice. Current state is in `HANDOFF_STATE.md`.

- [x] Define data models and validation for tasks, agents, policy configs, allocations, metrics, evidence entries.
- [ ] [PARTIAL] Create sample fixtures under `fixtures/` for tasks, agents, and policy configs (JSON/YAML) plus expected outputs. Only JSON inputs exist there; YAML loading is tested with temporary files.
- [x] Implement input loaders for tasks/agents/policy with validation and helpful error messages.
- [x] Implement weighted round-robin allocator that can respect priority ordering and optional capacity.
- [x] Compute metrics (task_count_per_agent, min/max, skew_ratio) and derive fairness labels.
- [x] Implement evidence logging (append-only JSONL; CSV was not built) with timestamp, policy id/hash, task/agent counts, skew ratio, fairness label.
- [x] Provide CLI `allocate --tasks <path> --agents <path> --policy <path> [--log <path>] [--out <path>]`.
- [x] Add tests for loaders, allocator, metrics, fairness labeling, and evidence logging using fixtures.
- [x] Update README with usage examples once CLI exists.
