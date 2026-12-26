"""Data models for the Multi-Agent Fairness Governor.

Defines dataclasses for tasks, agents, policy configuration,
allocation decisions, metrics, and evidence entries.
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# Valid priority levels, ordered from highest to lowest.
PRIORITY_ORDER = {"high": 0, "normal": 1, "low": 2}


# Python refuses to print integers of a few thousand digits, so output would fail.
_INT_LIMIT = 10**1000


def _as_int(value: object, label: str) -> int:
    """Return *value* as an int. Integral floats pass; bools and strings do not."""
    if isinstance(value, int) and not isinstance(value, bool):
        if abs(value) >= _INT_LIMIT:
            raise ValueError(f"{label} is out of range")
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise ValueError(f"{label} must be an integer, got {value!r}")


@dataclass
class Task:
    """A unit of work to be assigned to an agent."""

    task_id: str
    priority: str = "normal"

    def __post_init__(self) -> None:
        if not isinstance(self.priority, str) or self.priority not in PRIORITY_ORDER:
            raise ValueError(
                f"Invalid priority '{self.priority}' for task '{self.task_id}'. "
                f"Must be one of: {', '.join(PRIORITY_ORDER)}"
            )


@dataclass
class Agent:
    """A worker that receives task assignments."""

    agent_id: str
    weight: int = 1
    capacity: Optional[int] = None

    def __post_init__(self) -> None:
        self.weight = _as_int(self.weight, f"Agent '{self.agent_id}' weight")
        if self.capacity == math.inf:
            self.capacity = None  # JSON Infinity / YAML .inf mean unlimited.
        if self.capacity is not None:
            self.capacity = _as_int(self.capacity, f"Agent '{self.agent_id}' capacity")
        if self.weight < 1:
            raise ValueError(
                f"Agent '{self.agent_id}' weight must be >= 1, got {self.weight}"
            )
        if self.capacity is not None and self.capacity < 0:
            raise ValueError(
                f"Agent '{self.agent_id}' capacity must be >= 0, got {self.capacity}"
            )


@dataclass
class PolicyConfig:
    """Configuration for the allocation policy."""

    strategy: str = "weighted_round_robin"
    respect_priority: bool = True
    max_skew_ratio: float = 2.0

    def __post_init__(self) -> None:
        valid_strategies = ("weighted_round_robin",)
        if self.strategy not in valid_strategies:
            raise ValueError(
                f"Unknown strategy '{self.strategy}'. "
                f"Must be one of: {', '.join(valid_strategies)}"
            )
        if not isinstance(self.respect_priority, bool):
            raise ValueError(
                f"respect_priority must be true or false, got {self.respect_priority!r}"
            )
        try:
            ratio = float(self.max_skew_ratio)
        except (TypeError, ValueError, OverflowError):
            ratio = math.nan
        if isinstance(self.max_skew_ratio, bool) or math.isnan(ratio):
            raise ValueError(f"max_skew_ratio must be a number, got {self.max_skew_ratio!r}")
        self.max_skew_ratio = ratio
        if self.max_skew_ratio < 1.0:
            raise ValueError(
                f"max_skew_ratio must be >= 1.0, got {self.max_skew_ratio}"
            )


@dataclass
class AllocationDecision:
    """A single task-to-agent assignment."""

    task_id: str
    agent_id: str


@dataclass
class AgentShare:
    """What one agent was due by weight, what it got, and whether it was full."""

    agent_id: str
    weight: int
    capacity: Optional[int]
    weight_share: float
    assigned: int
    at_capacity: bool
    result: str  # on_share, above_share, capped or below_share


@dataclass
class AllocationMetrics:
    """Fairness metrics for a completed allocation run."""

    task_count_per_agent: dict = field(default_factory=dict)
    max_tasks: int = 0
    min_tasks: int = 0
    skew_ratio: float = 1.0
    fairness_label: str = "balanced"
    unassigned_tasks: list = field(default_factory=list)
    weighted_skew_ratio: float = 1.0
    excess_skew_ratio: float = 1.0
    agents: List[AgentShare] = field(default_factory=list)  # In agent order.


@dataclass
class EvidenceEntry:
    """A single evidence log record for an allocation run."""

    timestamp: str
    policy_id: str
    task_count: int
    agent_count: int
    skew_ratio: float
    fairness_label: str
    unassigned_count: int = 0
    policy_hash: str = ""
    weighted_skew_ratio: float = 1.0
    excess_skew_ratio: float = 1.0
    run_digest: str = ""
    policy: Dict[str, object] = field(default_factory=dict)
    agents: List[Dict[str, object]] = field(default_factory=list)  # One per AgentShare.
    tasks: List[List[str]] = field(default_factory=list)  # [task_id, priority], in file order.
    assignments: List[List[str]] = field(default_factory=list)  # [task_id, agent_id], as assigned.
    balances_before: Optional[Dict[str, str]] = None  # Set on carry-over runs only.
    balances_after: Optional[Dict[str, str]] = None
