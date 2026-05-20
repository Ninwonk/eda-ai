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
class RateLimitConfig:
    requests_per_minute: int = 60
    burst_size: int = 10


@dataclass
class TransportConfig:
    mode: str = "stdio"  # "stdio" | "http"
    http_host: str = "127.0.0.1"
    http_port: int = 53080
    trusted_proxy: bool = False  # whether to trust X-Client-Id/X-User-Id headers


@dataclass
class McpServerConfig:
    enabled_tool_groups: list[str] = field(
        default_factory=lambda: ["read_queries", "connection", "metadata", "dcp_read", "notifications"]
    )
    operator_profile_required_for_writes: bool = True
    query_defaults: QueryDefaults = field(default_factory=QueryDefaults)
    operator_profile_active: bool = False
    require_approval_for_dcp_write: bool = False
    transport: TransportConfig = field(default_factory=TransportConfig)  # Phase 3
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)  # Phase 3


DEFAULT_CONFIG = McpServerConfig()

OPERATOR_CONFIG = McpServerConfig(
    enabled_tool_groups=["read_queries", "connection", "metadata", "dcp_read", "dcp_write", "notifications"],
    operator_profile_active=True,
)
