# Constitution for IDE / AI Assistants (Multi-Agent Fairness Governor)

This document describes how IDE-integrated AI assistants (e.g., Copilot Chat) should behave when working in this repository.

1. General Rules
- Treat this repository as a personal prototype, not a production orchestration or scheduling system.
- Avoid generating or suggesting:
  - Employer-specific queue names, topics, or orchestration services
  - Proprietary internal scheduling algorithms
  - Real identifiers for systems, clusters, or tenants
- Use generic terminology for tasks, agents, and policies.

2. Scope of Assistance
- AI assistants may help with:
  - Implementing:
    - CLI or HTTP endpoints
    - Input loaders for tasks, agents, and policies (JSON/YAML)
    - Allocation algorithms (e.g., weighted round-robin)
    - Metric computation and fairness labeling
    - Evidence logging (JSONL/CSV)
  - Designing:
    - Data models for tasks, agents, policies, allocations, metrics, evidence entries
  - Writing:
    - Small tests or validation scripts
    - Documentation as the system evolves
- AI assistants should not:
  - Introduce heavy distributed-systems frameworks without clear value
  - Embed any secrets or access tokens in code
  - Reproduce internal or proprietary orchestration designs from real organizations.

3. Design Preferences
- Clear models, for example:
  - `Task`
  - `Agent`
  - `PolicyConfig`
  - `AllocationDecision`
  - `AllocationMetrics`
  - `EvidenceEntry`
- Small, focused modules such as:
  - `inputLoader`
  - `allocator`
  - `metricsCalculator`
  - `summaryFormatter`
  - `evidenceLog`
- Simple, explicit error handling and logging (what inputs were loaded, which policy was applied, etc.).

4. Safety & IP
- Do not mention employer names, internal tool names, or proprietary algorithms.
- Keep examples and policies abstract and industry-generic.
- When in doubt, favor conservative, generic designs over detailed replicas of any real-world system.
