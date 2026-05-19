from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class QueryDefaults:
    max_time_range_hours: float = 24.0
    default_limit: int = 500
    max_limit: int = 5000
    default_time_basis: str = "equipment_time"
    max_parameters_per_call: int = 20


@dataclass
class McpServerConfig:
    enabled_tool_groups: list[str] = field(
        default_factory=lambda: ["read_queries", "connection", "metadata", "dcp_read"]
    )
    operator_profile_required_for_writes: bool = True
    query_defaults: QueryDefaults = field(default_factory=QueryDefaults)
    operator_profile_active: bool = False
    require_approval_for_dcp_write: bool = False


DEFAULT_CONFIG = McpServerConfig()

OPERATOR_CONFIG = McpServerConfig(
    enabled_tool_groups=["read_queries", "connection", "metadata", "dcp_read", "dcp_write"],
    operator_profile_active=True,
)
