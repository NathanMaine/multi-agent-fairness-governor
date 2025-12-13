# Tasks

- [ ] Define data models and validation for tasks, agents, policy configs, allocations, metrics, evidence entries.
- [ ] Create sample fixtures under `fixtures/` for tasks, agents, and policy configs (JSON/YAML) plus expected outputs.
- [ ] Implement input loaders for tasks/agents/policy with validation and helpful error messages.
- [ ] Implement weighted round-robin allocator that can respect priority ordering and optional capacity.
- [ ] Compute metrics (task_count_per_agent, min/max, skew_ratio) and derive fairness labels.
- [ ] Implement evidence logging (append-only JSONL/CSV) with timestamp, policy id/hash, task/agent counts, skew ratio, fairness label.
- [ ] Provide CLI `allocate --tasks <path> --agents <path> --policy <path> [--log <path>] [--out <path>]`.
- [ ] Add tests for loaders, allocator, metrics, fairness labeling, and evidence logging using fixtures.
- [ ] Update README with usage examples once CLI exists.
