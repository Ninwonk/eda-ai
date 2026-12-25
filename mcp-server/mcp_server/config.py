from __future__ import annotations

from dataclasses import dataclass, field


VALID_DEPLOYMENT_PROFILES = {"local_dev", "production"}
VALID_COMPATIBILITY_PROFILES = {"strict_standard", "simulator_extended", "vendor_compat", "local_dev"}
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class McpConfigError(ValueError):
    """Raised when MCP startup configuration is not safe for the selected profile."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass
class QueryDefaults:
    max_time_range_hours: float | None = 24.0
    default_limit: int | None = 500
    max_limit: int | None = 5000
    default_time_basis: str = "equipment_time"
    max_parameters_per_call: int | None = 20
    # Timezone the tool results render timestamps in. None keeps them exactly
    # as stored (UTC). Accepts a fixed offset ("+08:00"), an IANA zone
    # ("Asia/Shanghai"), "local" for the server host's zone, or "UTC".
    # Only the presentation changes: same instant, ISO 8601 either way.
    display_timezone: str | None = None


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
class AuthConfig:
    required: bool = False
    mode: str = "none"  # "none" | "static_bearer" | "trusted_header"
    bearer_token: str | None = None
    trusted_proxy_configured: bool = False
    # Explicit opt-out for a trusted-LAN demo: lets a local_dev service leave
    # loopback without a token. Anyone who can reach the port can then use it.
    allow_anonymous_lan: bool = False


@dataclass
class AuditConfig:
    required: bool = False
    sink_available: bool = True


@dataclass
class McpServerConfig:
    deployment_profile: str = "local_dev"
    compatibility_profile: str = "local_dev"
    enabled_tool_groups: list[str] = field(
        default_factory=lambda: ["read_queries", "connection", "metadata", "dcp_read", "notifications"]
    )
    operator_profile_required_for_writes: bool = True
    query_defaults: QueryDefaults = field(default_factory=QueryDefaults)
    operator_profile_active: bool = False
    require_approval_for_dcp_write: bool = False
    governance_policy_configured: bool = True
    transport: TransportConfig = field(default_factory=TransportConfig)  # Phase 3
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)  # Phase 3
    auth: AuthConfig = field(default_factory=AuthConfig)  # Phase 5
    audit: AuditConfig = field(default_factory=AuditConfig)  # Phase 5

    def validate_startup(self) -> None:
        errors: list[str] = []
        if self.deployment_profile not in VALID_DEPLOYMENT_PROFILES:
            errors.append(f"invalid deployment_profile: {self.deployment_profile}")
        if self.compatibility_profile not in VALID_COMPATIBILITY_PROFILES:
            errors.append(f"invalid compatibility_profile: {self.compatibility_profile}")

        if self.transport.mode not in {"stdio", "http", "sse", "streamable-http"}:
            errors.append(f"invalid transport mode: {self.transport.mode}")

        if self.compatibility_profile == "local_dev" and self.transport.mode == "http":
            # A local_dev service carries the seeded demo credentials and no TLS,
            # so leaving the loopback interface is only safe once a caller has to
            # present a token. Authentication is therefore the opt-in for a LAN
            # bind rather than a separate flag that could be set on its own.
            if (
                self.transport.http_host not in _LOCAL_HOSTS
                and not self.auth.required
                and not self.auth.allow_anonymous_lan
            ):
                errors.append(
                    "local_dev HTTP transport must bind to a local host "
                    "unless authentication is enabled (set EDA_MCP_BEARER_TOKEN) "
                    "or anonymous access is explicitly allowed (EDA_MCP_ALLOW_ANONYMOUS=1)"
                )

        q = self.query_defaults
        if (
            q.max_time_range_hours is None
            or q.default_limit is None
            or q.max_limit is None
            or q.max_parameters_per_call is None
            or q.max_time_range_hours <= 0
            or q.default_limit <= 0
            or q.max_limit <= 0
            or q.max_parameters_per_call <= 0
            or q.default_limit > q.max_limit
        ):
            errors.append("query bounds must be configured with positive limits")

        exposes_writes = "dcp_write" in self.enabled_tool_groups and self.operator_profile_active
        if self.deployment_profile == "production":
            if self.transport.mode != "http":
                errors.append("production deployment requires authenticated HTTP transport")
            if not self.auth.required or self.auth.mode == "none":
                errors.append("production HTTP transport requires authentication")
            if self.auth.mode == "static_bearer" and not self.auth.bearer_token:
                errors.append("static bearer authentication requires bearer_token")
            if self.transport.trusted_proxy and not self.auth.trusted_proxy_configured:
                errors.append("trusted header identity requires trusted proxy configuration")
            if not self.governance_policy_configured:
                errors.append("production deployment requires governance policy configuration")
            if exposes_writes and not self.require_approval_for_dcp_write:
                errors.append("production DCP write tools require approval governance")
            if self.audit.required and not self.audit.sink_available:
                errors.append("required audit sink is unavailable")
            if self.compatibility_profile == "local_dev":
                errors.append("production deployment cannot use local_dev compatibility profile")

        if exposes_writes and not self.governance_policy_configured:
            errors.append("write/admin tools require governance policy")

        if errors:
            raise McpConfigError(errors)


DEFAULT_CONFIG = McpServerConfig()

OPERATOR_CONFIG = McpServerConfig(
    enabled_tool_groups=["read_queries", "connection", "metadata", "dcp_read", "dcp_write", "notifications"],
    operator_profile_active=True,
    require_approval_for_dcp_write=True,
)
