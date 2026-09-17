from __future__ import annotations

import contextvars
import inspect
import secrets
from dataclasses import asdict, dataclass, field, is_dataclass
import re
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo
from enum import Enum
from typing import Any

from eda_sdk.errors import (
    EdaApprovalRequiredError,
    EdaGovernanceConfigurationError,
    EdaPolicyDeniedError,
    EdaRateLimitedError,
)
from eda_sdk import get_alpha_api_surface
from eda_sdk.version import SDK_CONTRACT_VERSION

# Governance exception types that must propagate to call_tool_with_audit
# rather than being swallowed by the broad Exception handler in tool methods.
_GOVERNANCE_EXCEPTIONS = (
    EdaPolicyDeniedError,
    EdaRateLimitedError,
    EdaApprovalRequiredError,
    EdaGovernanceConfigurationError,
)
from eda_sdk.alerting.models import (
    decision_from_dict,
    decision_to_dict,
    policy_from_dict,
    policy_to_dict,
    trigger_to_dict,
)
from eda_sdk.models.records import (
    DataQuery,
    EventQuery,
    ExceptionQuery,
    NotificationQuery,
    TimeRange,
    record_to_dict,
)
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.service import EdaService

from mcp_server.config import DEFAULT_CONFIG, McpServerConfig
from mcp_server.notification_manager import NotificationManager, NotificationPayload

try:
    from eda_sdk.governance.governed_service import (
        ApprovalRequired,
        CallerIdentity,
        GovernancePolicy,
        GovernedEdaService,
    )

    _GOVERNANCE_AVAILABLE = True
except ImportError:
    _GOVERNANCE_AVAILABLE = False
    GovernedEdaService = None  # type: ignore[assignment,misc]
    GovernancePolicy = None  # type: ignore[assignment,misc]
    ApprovalRequired = None  # type: ignore[assignment,misc]
    CallerIdentity = None  # type: ignore[assignment,misc]

# Per-call CallerIdentity propagated via async context so tool methods can read it
# without needing it threaded through every argument.
_caller_context: contextvars.ContextVar[Any] = contextvars.ContextVar("_eda_mcp_caller", default=None)


def _resolve_equipment_name(equipment_name: str | None) -> str:
    """Fall back to the default equipment when the caller omits the name.

    SDK methods such as ``health_check`` declare a non-None default, so passing
    an explicit ``None`` through silently looks up an equipment that is not in
    the connection table and reports "not connected".
    """
    return equipment_name or DEFAULT_EQUIPMENT_NAME


def resolve_display_timezone(spec: str | None) -> tzinfo | None:
    """Turn a configured timezone spec into a ``tzinfo``.

    Accepts a fixed UTC offset (``"+08:00"``, ``"-0530"``, ``"+8"``), an IANA
    zone name (``"Asia/Shanghai"``), ``"local"`` for the host's own zone, or
    ``"UTC"``. Returns None when unset, meaning "leave timestamps as stored".
    An unusable spec raises, so a typo fails at startup rather than silently
    shifting nothing.
    """
    if spec is None:
        return None
    text = spec.strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered == "local":
        return datetime.now().astimezone().tzinfo
    if lowered in ("utc", "z"):
        return UTC

    match = re.fullmatch(r"(?:UTC)?([+-])(\d{1,2})(?::?(\d{2}))?", text, re.IGNORECASE)
    if match:
        sign, hours, minutes = match.group(1), int(match.group(2)), int(match.group(3) or 0)
        delta = timedelta(hours=hours, minutes=minutes)
        if delta > timedelta(hours=24):
            raise ValueError(f"display timezone offset out of range: {spec!r}")
        return timezone(-delta if sign == "-" else delta)

    try:
        return ZoneInfo(text)
    except Exception as exc:
        # Windows ships no system tz database, so IANA names need the `tzdata`
        # package. Point at the forms that always work rather than failing blank.
        raise ValueError(
            f"unusable display timezone: {spec!r}. Use a fixed offset "
            '("+08:00"), "local", or "UTC" — IANA zone names additionally '
            "require the `tzdata` package on this platform."
        ) from exc


def _jsonable(value: Any, tz: tzinfo | None = None) -> Any:
    """Recursively convert SDK domain objects into JSON-serializable values.

    ``record_to_dict`` only flattens the top level of a dataclass, so nested
    enums and datetimes survive and break ``json.dumps`` in the stdio/HTTP
    transports. Tool results must always be JSON-encodable.

    *tz* re-renders aware datetimes in that timezone (same instant, different
    offset); None leaves them as they are.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if tz is not None and value.tzinfo is not None:
            value = value.astimezone(tz)
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {k: _jsonable(v, tz) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _jsonable(v, tz) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v, tz) for v in value]
    if hasattr(value, "__dict__"):
        return {k: _jsonable(v, tz) for k, v in vars(value).items() if not k.startswith("_")}
    return str(value)


def _identity_to_caller(identity: Any) -> Any:
    """Convert a CallIdentity (MCP layer) to CallerIdentity (governance layer)."""
    if not _GOVERNANCE_AVAILABLE or CallerIdentity is None or identity is None:
        return None
    return CallerIdentity(
        caller_id=getattr(identity, "client_id", "anonymous"),
        caller_type="mcp_client",
        user_id=getattr(identity, "user_id", None),
    )

try:
    from eda_sdk.models.metadata import metadata_to_dict
except ImportError:
    def metadata_to_dict(obj: Any) -> Any:  # type: ignore[misc]
        if hasattr(obj, "__dict__"):
            return {k: metadata_to_dict(v) for k, v in obj.__dict__.items()}
        if isinstance(obj, list):
            return [metadata_to_dict(i) for i in obj]
        return obj


# ---------------------------------------------------------------------------
# Tool group membership
# ---------------------------------------------------------------------------

_TOOL_GROUPS: dict[str, list[str]] = {
    "read_queries": [
        "eda_list_connections",
        "eda_get_consumer_status",
        "eda_query_collected_data",
        "eda_query_events",
        "eda_query_exceptions",
        "eda_query_notifications",
    ],
    "notifications": [
        "eda_subscribe_notifications",
        "eda_get_notifications",
        "eda_unsubscribe_notifications",
    ],
    "connection": [
        "eda_connect",
        "eda_disconnect",
        "eda_health_check",
        "eda_get_equipment_info",
        "eda_discover_interfaces",
    ],
    "metadata": [
        "eda_get_equipment_structure",
        "eda_get_node_descriptions",
        "eda_get_parameters",
        "eda_get_state_machines",
        "eda_get_events",
        "eda_get_exceptions",
        "eda_get_type_definitions",
        "eda_get_units",
        "eda_get_metadata_revision",
    ],
    "dcp_read": [
        "eda_list_defined_plans",
        "eda_list_active_plans",
        "eda_get_plan_definition",
        "eda_get_current_performance_status",
    ],
    "dcp_write": [
        "eda_define_collection_plan",
        "eda_activate_plan",
        "eda_deactivate_plan",
        "eda_delete_plan",
    ],
    "alert_policies": [
        "eda_create_alert_policy",
        "eda_update_alert_policy",
        "eda_delete_alert_policy",
        "eda_set_alert_policy_enabled",
        "eda_get_alert_policy",
        "eda_list_alert_policies",
        "eda_test_alert_policy",
        "eda_poll_alert_triggers",
        "eda_ack_alert_triggers",
        "eda_record_alert_decision",
        "eda_query_alert_decisions",
    ],
}

_SECRET_KEYS = {
    "password",
    "secret",
    "token",
    "approval_token",
    "bearer",
    "authorization",
    "certificate",
    "private_key",
    "client_key",
    "credential",
    "credential_ref",
}


@dataclass
class AuditEvent:
    event_id: str
    tool_name: str
    outcome: str  # "allowed", "denied", "approval_required", "rate_limited", "error"
    client_id: str | None = None
    user_id: str | None = None
    correlation_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    details: dict = field(default_factory=dict)


class McpAdapterError(Exception):
    def __init__(self, message: str, kind: str = "internal_error") -> None:
        super().__init__(message)
        self.kind = kind


def _new_correlation_id() -> str:
    return f"mcp-{secrets.token_hex(6)}"


class EdaMcpAdapter:
    def __init__(
        self,
        sdk: EdaService,
        config: McpServerConfig | None = None,
        notification_manager: NotificationManager | None = None,
    ) -> None:
        self._config = config or DEFAULT_CONFIG
        # If sdk is already a GovernedEdaService use it directly;
        # otherwise wrap it if governance is available.
        if _GOVERNANCE_AVAILABLE and GovernedEdaService is not None and isinstance(sdk, GovernedEdaService):
            self._sdk = sdk
        elif _GOVERNANCE_AVAILABLE and GovernedEdaService is not None:
            policy = None
            if GovernancePolicy is not None:
                policy = GovernancePolicy(
                    max_time_range_hours=self._config.query_defaults.max_time_range_hours,
                    max_query_limit=self._config.query_defaults.max_limit,
                    default_query_limit=self._config.query_defaults.default_limit,
                    max_parameters_per_query=self._config.query_defaults.max_parameters_per_call,
                    require_approval_for_dcp_write=self._config.require_approval_for_dcp_write,
                )
            self._sdk = GovernedEdaService(sdk, policy=policy)
        else:
            self._sdk = sdk  # type: ignore[assignment]

        # Timezone tool results render timestamps in (None = as stored, UTC).
        self._display_tz = resolve_display_timezone(self._config.query_defaults.display_timezone)

        self._audit_log: list[AuditEvent] = []
        self._notification_manager = notification_manager or NotificationManager()
        # Track whether SDK is in recovery/degraded mode
        self._sdk_in_recovery: bool = False
        self._metrics: dict[str, Any] = {
            "tool_calls_total": 0,
            "tool_failures_total": 0,
            "tool_calls_by_name": {},
            "failures_by_kind": {},
            "governance_decisions": {
                "allowed": 0,
                "denied": 0,
                "approval_required": 0,
                "rate_limited": 0,
                "error": 0,
            },
        }

    # ------------------------------------------------------------------
    # Audit helpers
    # ------------------------------------------------------------------

    def get_audit_events(self) -> list[AuditEvent]:
        return list(self._audit_log)

    def get_audit_snapshot(self, limit: int = 50) -> list[dict[str, Any]]:
        return [
            {
                "event_id": e.event_id,
                "tool_name": e.tool_name,
                "outcome": e.outcome,
                "client_id": _redact_value(e.client_id),
                "user_id": _redact_value(e.user_id),
                "correlation_id": e.correlation_id,
                "created_at": e.created_at,
                "details": _redact_value(e.details),
            }
            for e in self._audit_log[-limit:]
        ]

    def get_metrics(self) -> dict[str, Any]:
        return {
            "compatibility_profile": self._config.compatibility_profile,
            "deployment_profile": self._config.deployment_profile,
            "tool_count": len(self.tool_registry()),
            "tool_calls_total": self._metrics["tool_calls_total"],
            "tool_failures_total": self._metrics["tool_failures_total"],
            "tool_calls_by_name": dict(self._metrics["tool_calls_by_name"]),
            "failures_by_kind": dict(self._metrics["failures_by_kind"]),
            "governance_decisions": dict(self._metrics["governance_decisions"]),
            "notifications": self._notification_manager.get_subscription_stats(),
        }

    async def readiness(self) -> dict[str, Any]:
        checks = {
            "startup_config": "ok",
            "sdk": "ok",
            "governance": "ok" if self._is_governed() else "unavailable",
            "tool_registry": "ok" if self.tool_registry() else "empty",
            "query_bounds": "ok",
        }
        try:
            self._config.validate_startup()
        except Exception as exc:
            checks["startup_config"] = f"error:{type(exc).__name__}"
        try:
            await self._sdk.list_connections()
        except Exception:
            checks["sdk"] = "degraded"
        status = "ready" if all(v == "ok" for v in checks.values()) else "not_ready"
        if self._config.deployment_profile != "production" and checks["governance"] == "unavailable":
            checks["governance"] = "local_dev_optional"
            if checks["startup_config"] == "ok" and checks["tool_registry"] == "ok":
                status = "ready"
        return {
            "status": status,
            "deployment_profile": self._config.deployment_profile,
            "compatibility_profile": self._config.compatibility_profile,
            "checks": checks,
        }

    def tool_schema_snapshot(self) -> dict[str, Any]:
        return {
            "schema_version": SDK_CONTRACT_VERSION,
            "deployment_profile": self._config.deployment_profile,
            "compatibility_profile": self._config.compatibility_profile,
            "tools": {
                name: {
                    "operation_class": _operation_class_for_tool(name),
                    "alpha_status": _alpha_status_for_tool(name),
                    "arguments": _schema_for_callable(fn),
                    "response": {"type": "object"},
                }
                for name, fn in sorted(self.tool_registry().items())
            },
            "resources": [
                "eda://connections",
                "eda://{equipment_name}/structure",
                "eda://{equipment_name}/parameters",
                "eda://{equipment_name}/parameters/{name}/value",
                "eda://{equipment_name}/state-machines",
                "eda://{equipment_name}/exceptions/current",
                "eda://{equipment_name}/plans/defined",
                "eda://{equipment_name}/plans/active",
                "eda://{equipment_name}/consumer/status",
            ],
        }

    def _is_governed(self) -> bool:
        return _GOVERNANCE_AVAILABLE and GovernedEdaService is not None and isinstance(self._sdk, GovernedEdaService)

    def _resolve_equipment_name(self, equipment_name: str | None) -> str | None:
        """Resolve None equipment_name to the actual connected equipment name."""
        if equipment_name is not None:
            return equipment_name
        inner_sdk = getattr(self._sdk, '_sdk', self._sdk)
        if hasattr(inner_sdk, '_require_single_equipment'):
            try:
                return inner_sdk._require_single_equipment(None) # type: ignore
            except Exception:
                return None
        return None

    # ------------------------------------------------------------------
    # MCP Resource support
    # ------------------------------------------------------------------

    def resource_templates(self) -> list[dict[str, Any]]:
        """Return the list of MCP resource templates (with URI patterns)."""
        return [
            {"uri": "eda://connections", "name": "EDA Connections", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/structure", "name": "Equipment Structure", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/parameters", "name": "Equipment Parameters", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/state-machines", "name": "Equipment State Machines", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/exceptions/current", "name": "Current Exceptions", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/plans/defined", "name": "Defined Plans", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/plans/active", "name": "Active Plans", "mimeType": "application/json"},
            {"uriTemplate": "eda://{equipment_name}/consumer/status", "name": "Consumer Status", "mimeType": "application/json"},
        ]

    async def read_resource(self, uri: str) -> dict[str, Any]:
        """Read an MCP resource by URI. Returns JSON-serializable content."""
        import json as _json
        import re

        # eda://connections
        if uri == "eda://connections":
            connections = await self._sdk.list_connections(**self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps({"connections": connections})}

        # Parse equipment_name from URI: eda://{equipment_name}/...
        m = re.match(r"^eda://([^/]+)/(.+)$", uri)
        if not m:
            raise McpAdapterError(f"unknown resource URI: {uri}", "invalid_request")
        equipment_name = m.group(1)
        path = m.group(2)

        if path == "structure":
            structure = await self._sdk.get_equipment_structure(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps(metadata_to_dict(structure))}
        elif path == "parameters":
            params = await self._sdk.get_parameters_metadata(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps([metadata_to_dict(p) for p in params])}
        elif path == "state-machines":
            sms = await self._sdk.get_state_machines(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps([metadata_to_dict(sm) for sm in sms])}
        elif path == "exceptions/current":
            exceptions = await self._sdk.query_exceptions(
                ExceptionQuery(equipment_name=equipment_name, state="set"), # type: ignore
                **self._caller_kwargs(),
            )
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps([self._record(e) for e in exceptions])}
        elif path == "plans/defined":
            plans = await self._sdk.list_defined_plans(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps({"plans": plans})}
        elif path == "plans/active":
            plans = await self._sdk.list_active_plans(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps({"plans": plans})}
        elif path == "consumer/status":
            status = await self._sdk.get_consumer_status(equipment_name, **self._caller_kwargs())
            return {"uri": uri, "mimeType": "application/json", "text": _json.dumps(self._record(status))}
        else:
            raise McpAdapterError(f"unknown resource path: {path}", "invalid_request")

    def _caller_kwargs(self) -> dict[str, Any]:
        """Return {'caller': identity} for SDK calls when governance is active, else empty dict.

        Prevents passing caller= to raw EdaService which doesn't accept it.
        """
        if not self._is_governed():
            return {}
        c = _caller_context.get()
        return {"caller": c} if c is not None else {}

    def _increment_metric(self, name: str, key: str | None = None) -> None:
        if key is None:
            self._metrics[name] = int(self._metrics.get(name, 0)) + 1
            return
        bucket = self._metrics.setdefault(name, {})
        bucket[key] = int(bucket.get(key, 0)) + 1

    def _record_audit(
        self,
        tool_name: str,
        outcome: str,
        identity: Any = None,
        details: dict | None = None,
    ) -> None:
        event = AuditEvent(
            event_id=secrets.token_hex(8),
            tool_name=tool_name,
            outcome=outcome,
            client_id=getattr(identity, "client_id", None),
            user_id=getattr(identity, "user_id", None),
            correlation_id=getattr(identity, "correlation_id", None),
            details=_redact_value(details or {}),
        )
        self._audit_log.append(event)

    def _to_json(self, value: Any) -> Any:
        """Serialize SDK objects, rendering timestamps in the display timezone."""
        return _jsonable(value, self._display_tz)

    def _record(self, record: object) -> dict[str, Any]:
        """Flatten a record, rendering timestamps in the display timezone."""
        return record_to_dict(record, tz=self._display_tz)

    async def call_tool_with_audit(self, tool_name: str, identity: Any = None, **kwargs: Any) -> dict:
        """Call a tool method and record audit event.

        Only tools present in tool_registry() (i.e. enabled for the current
        profile) may be invoked. Attempting to call a disabled tool — such as
        dcp_write tools when operator_profile_active=False — raises
        McpAdapterError with kind="tool_disabled".

        Propagates CallerIdentity into the async context so every SDK call
        inside the tool method can pass it to GovernedEdaService.
        """
        registry = self.tool_registry()
        if tool_name not in registry:
            # Distinguish "unknown name" from "known but disabled" for clearer client errors.
            all_known = {n for group in _TOOL_GROUPS.values() for n in group}
            if tool_name not in all_known:
                raise McpAdapterError(f"unknown tool: {tool_name}", "unknown_tool")
            raise McpAdapterError(f"tool not enabled: {tool_name}", "tool_disabled")
        tool_method = registry[tool_name]
        self._increment_metric("tool_calls_total")
        self._increment_metric("tool_calls_by_name", tool_name)
        caller = _identity_to_caller(identity)
        token = _caller_context.set(caller)
        try:
            result = await tool_method(**kwargs)
            result.setdefault("compatibility_profile", self._config.compatibility_profile)
            if self._display_tz is not None:
                # The offset is already on every timestamp, but saying it once
                # spares the caller from inferring it from the records.
                result.setdefault("timezone", self._config.query_defaults.display_timezone)
            outcome = "approval_required" if result.get("approval_required") else "allowed"
            self._increment_metric("governance_decisions", outcome)
            self._record_audit(tool_name, outcome, identity, {"arguments": _safe_argument_summary(kwargs)})
            return result
        except McpAdapterError as e:
            outcome = "denied" if "denied" in e.kind else "error"
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", e.kind)
            self._increment_metric("governance_decisions", outcome)
            self._record_audit(
                tool_name,
                outcome,
                identity,
                {"arguments": _safe_argument_summary(kwargs), "error": str(e)},
            )
            raise
        except EdaPolicyDeniedError as e:
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", "policy_denied")
            self._increment_metric("governance_decisions", "denied")
            self._record_audit(
                tool_name,
                "denied",
                identity,
                {"arguments": _safe_argument_summary(kwargs), "error": str(e), "reason": e.reason},
            )
            raise McpAdapterError(
                f"policy denied: {e.reason}", "policy_denied"
            ) from e
        except EdaApprovalRequiredError as e:
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", "approval_required")
            self._increment_metric("governance_decisions", "approval_required")
            self._record_audit(
                tool_name,
                "approval_required",
                identity,
                {"arguments": _safe_argument_summary(kwargs), "correlation_id": e.correlation_id},
            )
            raise McpAdapterError(
                f"approval required: correlation_id={e.correlation_id}", "approval_required"
            ) from e
        except EdaRateLimitedError as e:
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", "rate_limited")
            self._increment_metric("governance_decisions", "rate_limited")
            self._record_audit(
                tool_name,
                "rate_limited",
                identity,
                {"arguments": _safe_argument_summary(kwargs), "retry_after": e.retry_after_seconds},
            )
            raise McpAdapterError(
                f"rate limited: retry after {e.retry_after_seconds}s", "rate_limited"
            ) from e
        except EdaGovernanceConfigurationError as e:
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", "governance_config")
            self._increment_metric("governance_decisions", "error")
            self._record_audit(
                tool_name,
                "error",
                identity,
                {"arguments": _safe_argument_summary(kwargs), "error": str(e)},
            )
            raise McpAdapterError(str(e), "governance_config") from e
        except Exception as e:
            self._increment_metric("tool_failures_total")
            self._increment_metric("failures_by_kind", type(e).__name__)
            self._increment_metric("governance_decisions", "error")
            self._record_audit(
                tool_name,
                "error",
                identity,
                {"arguments": _safe_argument_summary(kwargs), "error": type(e).__name__},
            )
            raise
        finally:
            _caller_context.reset(token)

    # ------------------------------------------------------------------
    # Validation helpers
    # ------------------------------------------------------------------

    def _validate_time_bounds(
        self,
        start_time: str | None,
        end_time: str | None,
    ) -> None:
        if start_time is None or end_time is None:
            return
        start_dt = _parse_time(start_time)
        end_dt = _parse_time(end_time)
        if start_dt is None or end_dt is None:
            return
        # Make both offset-aware for comparison
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)
        delta_hours = (end_dt - start_dt).total_seconds() / 3600.0
        max_hours = self._config.query_defaults.max_time_range_hours
        if delta_hours > max_hours: # type: ignore
            raise McpAdapterError(
                f"time range {delta_hours:.1f}h exceeds maximum {max_hours}h",
                "bound_exceeded",
            )

    def _validate_limit(self, limit: int | None) -> tuple[int | None, bool]:
        """Return (resolved_limit, truncated_flag)."""
        max_limit = self._config.query_defaults.max_limit
        if limit is None:
            return self._config.query_defaults.default_limit, False
        if max_limit is None:
            raise McpAdapterError("query max_limit is not configured", "invalid_config")
        if limit > max_limit:
            return max_limit, True
        return limit, False

    # ------------------------------------------------------------------
    # Phase 1 read_queries (preserved + enhanced)
    # ------------------------------------------------------------------

    async def eda_list_connections(self) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            connections = await self._sdk.list_connections(**self._caller_kwargs())
            return {"connections": self._to_json(connections), "correlation_id": cid}
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_consumer_status(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            return {
                "status": self._record(await self._sdk.get_consumer_status(equipment_name, **self._caller_kwargs())),
                "correlation_id": cid,
            }
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_query_collected_data(
        self,
        equipment_name: str | None = None,
        plan_id: str | None = None,
        parameter_names: list[str] | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        time_basis: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            self._validate_time_bounds(start_time, end_time)
            resolved_limit, truncated = self._validate_limit(limit)
            resolved_time_basis = time_basis or self._config.query_defaults.default_time_basis
            records = await self._sdk.query_collected_data(
                DataQuery(
                    equipment_name=equipment_name,
                    plan_id=plan_id,
                    parameter_names=tuple(parameter_names or ()),
                    time_range=_time_range(start_time, end_time),
                    time_basis=resolved_time_basis,
                    limit=resolved_limit,
                ),
                **self._caller_kwargs(),
            )
            if resolved_limit is not None and len(records) > resolved_limit:
                records = records[-resolved_limit:]
            return {
                "equipment_name": equipment_name,
                "records": [self._record(record) for record in records],
                "summary": _summarize_data(records),
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": resolved_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_query_events(
        self,
        equipment_name: str | None = None,
        event_name: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        time_basis: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            self._validate_time_bounds(start_time, end_time)
            resolved_limit, truncated = self._validate_limit(limit)
            resolved_time_basis = time_basis or self._config.query_defaults.default_time_basis
            records = await self._sdk.query_events(
                EventQuery(
                    equipment_name=equipment_name,
                    event_name=event_name,
                    time_range=_time_range(start_time, end_time),
                    time_basis=resolved_time_basis,
                    limit=resolved_limit,
                ), # type: ignore
                **self._caller_kwargs(),
            )
            if resolved_limit is not None and len(records) > resolved_limit:
                records = records[-resolved_limit:]
            return {
                "equipment_name": equipment_name,
                "records": [self._record(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": resolved_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_query_exceptions(
        self,
        equipment_name: str | None = None,
        severity: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        state: str | None = None,
        time_basis: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            self._validate_time_bounds(start_time, end_time)
            resolved_limit, truncated = self._validate_limit(limit)
            resolved_time_basis = time_basis or self._config.query_defaults.default_time_basis
            records = await self._sdk.query_exceptions(
                ExceptionQuery(
                    equipment_name=equipment_name,
                    severity=severity,
                    time_range=_time_range(start_time, end_time),
                    time_basis=resolved_time_basis,
                    limit=resolved_limit,
                ), # type: ignore
                **self._caller_kwargs(),
            )
            if state is not None:
                records = [r for r in records if r.state == state]
            if resolved_limit is not None and len(records) > resolved_limit:
                records = records[-resolved_limit:]
            return {
                "equipment_name": equipment_name,
                "records": [self._record(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": resolved_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_query_notifications(
        self,
        equipment_name: str | None = None,
        notification_type: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        plan_id: str | None = None,
        time_basis: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            self._validate_time_bounds(start_time, end_time)
            resolved_limit, truncated = self._validate_limit(limit)
            resolved_time_basis = time_basis or self._config.query_defaults.default_time_basis
            records = await self._sdk.query_notifications(
                NotificationQuery(
                    equipment_name=equipment_name,
                    notification_type=notification_type,
                    time_range=_time_range(start_time, end_time),
                    time_basis=resolved_time_basis,
                    limit=resolved_limit,
                ),# type: ignore
                **self._caller_kwargs(),
            )
            if plan_id is not None:
                records = [r for r in records if r.plan_id == plan_id]
            if resolved_limit is not None and len(records) > resolved_limit:
                records = records[-resolved_limit:]
            return {
                "equipment_name": equipment_name,
                "records": [self._record(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": resolved_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # Connection tool group
    # ------------------------------------------------------------------

    async def eda_connect(
        self,
        equipment_name: str,
        principal_id: str,
        password: str,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            await self._sdk.connect(equipment_name, principal_id, password, **self._caller_kwargs())
            return {"success": True, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_disconnect(self, equipment_name: str) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            await self._sdk.disconnect(equipment_name, **self._caller_kwargs())
            return {"success": True, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_health_check(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            resolved = _resolve_equipment_name(equipment_name)
            result = await self._sdk.health_check(resolved, **self._caller_kwargs())# type: ignore
            return {"health": self._to_json(result), "equipment_name": resolved, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_equipment_info(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            resolved = _resolve_equipment_name(equipment_name)
            connections = await self._sdk.list_connections(**self._caller_kwargs())
            health = await self._sdk.health_check(resolved, **self._caller_kwargs())# type: ignore
            return {
                "connections": self._to_json(connections),
                "health": self._to_json(health),
                "equipment_name": resolved,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_discover_interfaces(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            resolved = _resolve_equipment_name(equipment_name)
            interfaces = await self._sdk.discover_interfaces(resolved, **self._caller_kwargs())# type: ignore
            return {"interfaces": self._to_json(interfaces), "equipment_name": resolved, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # Metadata tool group
    # ------------------------------------------------------------------

    async def eda_get_equipment_structure(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            structure = await self._sdk.get_equipment_structure(equipment_name, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "data": metadata_to_dict(structure),
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            descriptions = await self._sdk.get_node_descriptions(
                equipment_name, node_ids=node_ids, **self._caller_kwargs()
            )
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(d) for d in descriptions],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_parameters(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            params = await self._sdk.get_parameters(equipment_name, locator=locator, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "locator": locator,
                "data": [metadata_to_dict(p) for p in params],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_state_machines(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            state_machines = await self._sdk.get_state_machines(equipment_name, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(sm) for sm in state_machines],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_events(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            events = await self._sdk.get_events(equipment_name, locator=locator, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "locator": locator,
                "data": [metadata_to_dict(e) for e in events],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_exceptions(
        self,
        equipment_name: str | None = None,
        locator: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            exceptions = await self._sdk.get_exceptions(equipment_name, locator=locator, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "locator": locator,
                "data": [metadata_to_dict(ex) for ex in exceptions],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_type_definitions(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            types = await self._sdk.get_type_definitions(equipment_name, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(t) for t in types],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_units(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            units = await self._sdk.get_units(equipment_name, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(u) for u in units],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_metadata_revision(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            revision = await self._sdk.get_latest_metadata_revision(equipment_name, **self._caller_kwargs())
            return {
                "equipment_name": equipment_name,
                "data": metadata_to_dict(revision),
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # DCP read tool group
    # ------------------------------------------------------------------

    async def eda_list_defined_plans(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            plans = await self._sdk.list_defined_plans(equipment_name, **self._caller_kwargs())
            return {"plans": plans, "equipment_name": self._resolve_equipment_name(equipment_name), "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_list_active_plans(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            plans = await self._sdk.list_active_plans(equipment_name, **self._caller_kwargs())
            return {"plans": plans, "equipment_name": self._resolve_equipment_name(equipment_name), "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_plan_definition(
        self,
        plan_id: str,
        equipment_name: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            # SDK signature: get_plan_definition(equipment_name, plan_id)
            # _require_single_equipment resolves None to the default single equipment
            plan = await self._sdk.get_plan_definition(equipment_name, plan_id, **self._caller_kwargs())# type: ignore
            return {
                "plan": self._record(plan),
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_current_performance_status(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            status = self._record(await self._sdk.get_consumer_status(equipment_name, **self._caller_kwargs()))
            active_plans = await self._sdk.list_active_plans(equipment_name, **self._caller_kwargs())
            return {
                "consumer_status": status,
                "active_plans": active_plans,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # DCP write tool group (operator profile required)
    # ------------------------------------------------------------------

    async def eda_define_collection_plan(
        self,
        plan_name: str,
        parameters: list[str],
        sampling_interval_seconds: float,
        equipment_name: str | None = None,
        approval_token: str | None = None,
        events: list[str] | None = None,
        exceptions: list[str] | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            call_kwargs = self._caller_kwargs()
            if approval_token is not None:
                call_kwargs["approval_token"] = approval_token
            result = await self._sdk.define_plan(
                plan_name=plan_name,
                parameters=tuple(parameters),
                sampling_interval_seconds=sampling_interval_seconds,
                equipment_name=equipment_name,
                events=tuple(events) if events else (),
                exceptions=tuple(exceptions) if exceptions else (),
                **call_kwargs,
            )
            if _GOVERNANCE_AVAILABLE and ApprovalRequired is not None and isinstance(result, ApprovalRequired):
                return {
                    "approval_required": True,
                    "correlation_id": result.correlation_id or cid,
                    "operation": result.operation,
                    "message": result.message,
                    "risk_summary": result.risk_summary,
                }
            plan_id = result if isinstance(result, str) else result.plan_id
            return {
                "success": True,
                "plan_id": plan_id,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_activate_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            call_kwargs = self._caller_kwargs()
            if approval_token is not None:
                call_kwargs["approval_token"] = approval_token
            # GovernedEdaService.activate_plan(equipment_name, plan_id, ...)
            # When equipment_name is None, pass only plan_id so SDK resolves the default equipment
            if equipment_name is not None:
                result = await self._sdk.activate_plan(equipment_name, plan_id, **call_kwargs)
            else:
                result = await self._sdk.activate_plan(plan_id, **call_kwargs)
            if _GOVERNANCE_AVAILABLE and ApprovalRequired is not None and isinstance(result, ApprovalRequired):
                return {
                    "approval_required": True,
                    "correlation_id": result.correlation_id or cid,
                    "operation": result.operation,
                    "message": result.message,
                    "risk_summary": result.risk_summary,
                }
            return {
                "success": True,
                "plan_id": plan_id,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_deactivate_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            call_kwargs = self._caller_kwargs()
            if approval_token is not None:
                call_kwargs["approval_token"] = approval_token
            if equipment_name is not None:
                result = await self._sdk.deactivate_plan(equipment_name, plan_id, **call_kwargs)
            else:
                result = await self._sdk.deactivate_plan(plan_id, **call_kwargs)
            if _GOVERNANCE_AVAILABLE and ApprovalRequired is not None and isinstance(result, ApprovalRequired):
                return {
                    "approval_required": True,
                    "correlation_id": result.correlation_id or cid,
                    "operation": result.operation,
                    "message": result.message,
                    "risk_summary": result.risk_summary,
                }
            return {
                "success": True,
                "plan_id": plan_id,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_delete_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
        approval_token: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            call_kwargs = self._caller_kwargs()
            if approval_token is not None:
                call_kwargs["approval_token"] = approval_token
            if equipment_name is not None:
                result = await self._sdk.delete_plan(equipment_name, plan_id, **call_kwargs)
            else:
                result = await self._sdk.delete_plan(plan_id, **call_kwargs)
            if _GOVERNANCE_AVAILABLE and ApprovalRequired is not None and isinstance(result, ApprovalRequired):
                return {
                    "approval_required": True,
                    "correlation_id": result.correlation_id or cid,
                    "operation": result.operation,
                    "message": result.message,
                    "risk_summary": result.risk_summary,
                }
            return {
                "success": True,
                "plan_id": plan_id,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # Notification helpers
    # ------------------------------------------------------------------

    @property
    def notification_manager(self) -> NotificationManager:
        return self._notification_manager

    async def _maybe_publish_notification(
        self,
        equipment_name: str | None,
        record_class: str,
        records: list[Any],
    ) -> None:
        """Publish a lightweight notification hint after data is ingested/queried.

        This never blocks SDK ingestion — errors are silently suppressed.
        """
        if not records:
            return
        eq_name = equipment_name or "unknown"
        now_str = datetime.now(UTC).isoformat()
        try:
            payload = NotificationPayload(
                equipment_name=eq_name,
                record_class=record_class,
                resource_uri=f"eda://{eq_name}/{record_class}s/current",
                time_basis="received_at",
                start_time=now_str,
                end_time=now_str,
                count_hint=len(records),
                quality_hints=["simulated"],
            )
            await self._notification_manager.publish(payload)
        except Exception:
            pass  # Notification delivery must never block or raise

    # ------------------------------------------------------------------
    # Phase 4 notification tool group
    # ------------------------------------------------------------------

    async def eda_subscribe_notifications(
        self,
        client_id: str,
        equipment_name: str | None = None,
        record_classes: list[str] | None = None,
    ) -> dict[str, Any]:
        """Subscribe to lightweight EDA notifications. Returns subscription_id."""
        cid = _new_correlation_id()
        try:
            sub_id = self._notification_manager.subscribe(
                client_id=client_id,
                equipment_name=equipment_name,
                record_classes=record_classes or [],
            )
            return {
                "subscription_id": sub_id,
                "client_id": client_id,
                "equipment_name": equipment_name,
                "record_classes": record_classes or [],
                "correlation_id": cid,
            }
        except Exception as exc:
            raise McpAdapterError(f"subscribe failed: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_notifications(
        self,
        client_id: str,
        max_count: int = 10,
    ) -> dict[str, Any]:
        """Retrieve pending notifications for a client. Never returns full record payloads."""
        cid = _new_correlation_id()
        try:
            notifications = await self._notification_manager.get_pending_notifications(
                client_id=client_id,
                max_count=max_count,
            )
            return {
                "client_id": client_id,
                "notifications": notifications,
                "count": len(notifications),
                "correlation_id": cid,
            }
        except Exception as exc:
            raise McpAdapterError(f"get_notifications failed: {type(exc).__name__}", "internal_error") from exc

    async def eda_unsubscribe_notifications(
        self,
        subscription_id: str,
    ) -> dict[str, Any]:
        """Cancel a notification subscription."""
        cid = _new_correlation_id()
        try:
            self._notification_manager.unsubscribe(subscription_id)
            return {
                "success": True,
                "subscription_id": subscription_id,
                "correlation_id": cid,
            }
        except Exception as exc:
            raise McpAdapterError(f"unsubscribe failed: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # Alert policies
    # ------------------------------------------------------------------

    def _policy_from_args(
        self,
        *,
        name: str | None,
        equipment_name: str | None,
        trigger: dict[str, Any],
        decision: dict[str, Any] | None,
        action: dict[str, Any] | None,
        description: str | None,
        natural_language_source: str | None,
        enabled: bool = True,
    ) -> Any:
        eq = self._resolve_equipment_name(equipment_name) or DEFAULT_EQUIPMENT_NAME
        try:
            return policy_from_dict(
                {
                    "name": name or "unnamed policy",
                    "equipment_name": eq,
                    "trigger": trigger,
                    "decision": decision,
                    "action": action,
                    "description": description or "",
                    "natural_language_source": natural_language_source or "",
                    "enabled": enabled,
                }
            )
        except (ValueError, TypeError) as exc:
            raise McpAdapterError(f"invalid alert policy: {exc}", "invalid_request") from exc

    @staticmethod
    def _alert_error(exc: Exception) -> McpAdapterError:
        if isinstance(exc, KeyError):
            return McpAdapterError(f"alert policy not found: {exc.args[0] if exc.args else ''}", "not_found")
        if isinstance(exc, (ValueError, TypeError)):
            return McpAdapterError(str(exc), "invalid_request")
        if isinstance(exc, RuntimeError):
            return McpAdapterError(str(exc), "sdk_unavailable")
        return McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error")

    def _trigger_dict(self, trigger: Any) -> dict[str, Any]:
        data = trigger_to_dict(trigger)
        if self._display_tz is not None:
            for key in ("matched_at", "equipment_time"):
                value = getattr(trigger, key, None)
                if isinstance(value, datetime) and value.tzinfo is not None:
                    data[key] = value.astimezone(self._display_tz).isoformat()
        return data

    async def eda_create_alert_policy(
        self,
        name: str,
        trigger: dict[str, Any],
        equipment_name: str | None = None,
        decision: dict[str, Any] | None = None,
        action: dict[str, Any] | None = None,
        description: str | None = None,
        natural_language_source: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        policy = self._policy_from_args(
            name=name, equipment_name=equipment_name, trigger=trigger, decision=decision,
            action=action, description=description, natural_language_source=natural_language_source,
        )
        try:
            stored, validation = await self._sdk.create_alert_policy(policy, **self._caller_kwargs())
        except McpAdapterError:
            raise
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {
            "success": True,
            "policy": policy_to_dict(stored),
            "warnings": list(validation.warnings),
            "correlation_id": cid,
        }

    async def eda_update_alert_policy(
        self, policy_id: str, changes: dict[str, Any]
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        if not isinstance(changes, dict) or not changes:
            raise McpAdapterError("changes must be a non-empty object", "invalid_request")
        try:
            stored, validation = await self._sdk.update_alert_policy(policy_id, changes, **self._caller_kwargs())
        except McpAdapterError:
            raise
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {
            "success": True,
            "policy": policy_to_dict(stored),
            "warnings": list(validation.warnings),
            "correlation_id": cid,
        }

    async def eda_set_alert_policy_enabled(self, policy_id: str, enabled: bool) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            stored = await self._sdk.set_alert_policy_enabled(policy_id, bool(enabled), **self._caller_kwargs())
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {"success": True, "policy": policy_to_dict(stored), "correlation_id": cid}

    async def eda_delete_alert_policy(self, policy_id: str) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            deleted = await self._sdk.delete_alert_policy(policy_id, **self._caller_kwargs())
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        if not deleted:
            raise McpAdapterError(f"alert policy not found: {policy_id}", "not_found")
        return {"success": True, "policy_id": policy_id, "correlation_id": cid}

    async def eda_get_alert_policy(self, policy_id: str) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            policy = await self._sdk.get_alert_policy(policy_id, **self._caller_kwargs())
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        if policy is None:
            raise McpAdapterError(f"alert policy not found: {policy_id}", "not_found")
        return {"policy": policy_to_dict(policy), "correlation_id": cid}

    async def eda_list_alert_policies(
        self, equipment_name: str | None = None, enabled_only: bool = False
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            policies = await self._sdk.list_alert_policies(
                equipment_name, bool(enabled_only), **self._caller_kwargs()
            )
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {
            "policies": [policy_to_dict(p) for p in policies],
            "count": len(policies),
            "correlation_id": cid,
        }

    async def eda_test_alert_policy(
        self,
        trigger: dict[str, Any],
        equipment_name: str | None = None,
        name: str | None = None,
        decision: dict[str, Any] | None = None,
        action: dict[str, Any] | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        policy = self._policy_from_args(
            name=name or "dry-run", equipment_name=equipment_name, trigger=trigger,
            decision=decision, action=action, description=None, natural_language_source=None,
        )
        self._validate_time_bounds(start_time, end_time)
        if start_time is None and end_time is None:
            end = datetime.now(UTC)
            window = TimeRange(start=end - timedelta(hours=1), end=end)
        else:
            window = _time_range(start_time, end_time)
        resolved_limit, _ = self._validate_limit(limit)
        try:
            triggers, validation = await self._sdk.test_alert_policy(
                policy, window, limit=resolved_limit, **self._caller_kwargs()
            )
        except McpAdapterError:
            raise
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {
            "equipment_name": policy.equipment_name,
            "would_trigger_count": len(triggers),
            "sample_triggers": [self._trigger_dict(t) for t in triggers[-20:]],
            "warnings": list(validation.warnings),
            "window": {
                "start": window.start.isoformat() if window.start else None,
                "end": window.end.isoformat() if window.end else None,
            },
            "records_scanned_limit": resolved_limit,
            "correlation_id": cid,
        }

    async def eda_poll_alert_triggers(
        self, after_sequence: int = 0, limit: int = 100, equipment_name: str | None = None
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            after = int(after_sequence)
            size = max(1, min(int(limit), 500))
        except (TypeError, ValueError) as exc:
            raise McpAdapterError("after_sequence and limit must be integers", "invalid_request") from exc
        try:
            triggers = await self._sdk.poll_alert_triggers(
                after, size + 1, equipment_name, **self._caller_kwargs()
            )
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        has_more = len(triggers) > size
        triggers = triggers[:size]
        next_sequence = triggers[-1].sequence if triggers else after
        return {
            "triggers": [self._trigger_dict(t) for t in triggers],
            "count": len(triggers),
            "next_sequence": next_sequence,
            "has_more": has_more,
            "correlation_id": cid,
        }

    async def eda_ack_alert_triggers(self, trigger_ids: list[str]) -> dict[str, Any]:
        cid = _new_correlation_id()
        if not isinstance(trigger_ids, list):
            raise McpAdapterError("trigger_ids must be an array", "invalid_request")
        try:
            acked = await self._sdk.ack_alert_triggers([str(t) for t in trigger_ids], **self._caller_kwargs())
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {"acked": int(acked), "correlation_id": cid}

    async def eda_record_alert_decision(self, decision: dict[str, Any]) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            record = decision_from_dict(decision)
        except (ValueError, TypeError, KeyError) as exc:
            raise McpAdapterError(f"invalid alert decision: {exc}", "invalid_request") from exc
        try:
            stored = await self._sdk.record_alert_decision(record, **self._caller_kwargs())
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {"success": True, "decision_id": stored.decision_id, "correlation_id": cid}

    async def eda_query_alert_decisions(
        self,
        equipment_name: str | None = None,
        policy_id: str | None = None,
        start_time: str | None = None,
        end_time: str | None = None,
        notify_only: bool = False,
        limit: int | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        self._validate_time_bounds(start_time, end_time)
        resolved_limit, truncated = self._validate_limit(limit)
        try:
            decisions = await self._sdk.query_alert_decisions(
                equipment_name,
                policy_id,
                _time_range(start_time, end_time),
                bool(notify_only),
                resolved_limit,
                **self._caller_kwargs(),
            )
        except McpAdapterError:
            raise
        except _GOVERNANCE_EXCEPTIONS:
            raise
        except Exception as exc:
            raise self._alert_error(exc) from exc
        return {
            "decisions": [self._to_json(decision_to_dict(d)) for d in decisions],
            "count": len(decisions),
            "truncated": truncated,
            "correlation_id": cid,
        }

    # ------------------------------------------------------------------
    # Tool registry
    # ------------------------------------------------------------------

    def tool_registry(self) -> dict[str, Any]:
        all_methods: dict[str, Any] = {
            # read_queries
            "eda_list_connections": self.eda_list_connections,
            "eda_get_consumer_status": self.eda_get_consumer_status,
            "eda_query_collected_data": self.eda_query_collected_data,
            "eda_query_events": self.eda_query_events,
            "eda_query_exceptions": self.eda_query_exceptions,
            "eda_query_notifications": self.eda_query_notifications,
            # connection
            "eda_connect": self.eda_connect,
            "eda_disconnect": self.eda_disconnect,
            "eda_health_check": self.eda_health_check,
            "eda_get_equipment_info": self.eda_get_equipment_info,
            "eda_discover_interfaces": self.eda_discover_interfaces,
            # metadata
            "eda_get_equipment_structure": self.eda_get_equipment_structure,
            "eda_get_node_descriptions": self.eda_get_node_descriptions,
            "eda_get_parameters": self.eda_get_parameters,
            "eda_get_state_machines": self.eda_get_state_machines,
            "eda_get_events": self.eda_get_events,
            "eda_get_exceptions": self.eda_get_exceptions,
            "eda_get_type_definitions": self.eda_get_type_definitions,
            "eda_get_units": self.eda_get_units,
            "eda_get_metadata_revision": self.eda_get_metadata_revision,
            # dcp_read
            "eda_list_defined_plans": self.eda_list_defined_plans,
            "eda_list_active_plans": self.eda_list_active_plans,
            "eda_get_plan_definition": self.eda_get_plan_definition,
            "eda_get_current_performance_status": self.eda_get_current_performance_status,
            # dcp_write
            "eda_define_collection_plan": self.eda_define_collection_plan,
            "eda_activate_plan": self.eda_activate_plan,
            "eda_deactivate_plan": self.eda_deactivate_plan,
            "eda_delete_plan": self.eda_delete_plan,
            # notifications (Phase 4)
            "eda_subscribe_notifications": self.eda_subscribe_notifications,
            "eda_get_notifications": self.eda_get_notifications,
            "eda_unsubscribe_notifications": self.eda_unsubscribe_notifications,
            # alert_policies
            "eda_create_alert_policy": self.eda_create_alert_policy,
            "eda_update_alert_policy": self.eda_update_alert_policy,
            "eda_delete_alert_policy": self.eda_delete_alert_policy,
            "eda_set_alert_policy_enabled": self.eda_set_alert_policy_enabled,
            "eda_get_alert_policy": self.eda_get_alert_policy,
            "eda_list_alert_policies": self.eda_list_alert_policies,
            "eda_test_alert_policy": self.eda_test_alert_policy,
            "eda_poll_alert_triggers": self.eda_poll_alert_triggers,
            "eda_ack_alert_triggers": self.eda_ack_alert_triggers,
            "eda_record_alert_decision": self.eda_record_alert_decision,
            "eda_query_alert_decisions": self.eda_query_alert_decisions,
        }

        enabled: set[str] = set()
        for group in self._config.enabled_tool_groups:
            if group == "dcp_write" and not self._config.operator_profile_active:
                continue
            enabled.update(_TOOL_GROUPS.get(group, []))

        return {name: fn for name, fn in all_methods.items() if name in enabled}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _time_range(start_time: str | None, end_time: str | None) -> TimeRange:
    return TimeRange(start=_parse_time(start_time), end=_parse_time(end_time))


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise McpAdapterError(f"invalid ISO 8601 timestamp: {value!r}", "invalid_request") from exc


def _summarize_data(records: list[Any]) -> dict[str, Any]:
    by_parameter: dict[str, list[float]] = {}
    for record in records:
        by_parameter.setdefault(record.parameter_name, []).append(record.value)
    return {
        parameter_name: {
            "count": len(values),
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "latest": values[-1] if values else None,
        }
        for parameter_name, values in by_parameter.items()
        if values
    }


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if any(secret in str(key).lower() for secret in _SECRET_KEYS):
                redacted[key] = "<redacted>"
            else:
                redacted[key] = _redact_value(item)
        return redacted
    if isinstance(value, (list, tuple)):
        return [_redact_value(item) for item in value[:20]]
    if isinstance(value, str):
        lower = value.lower()
        if any(secret in lower for secret in ("bearer ", "password=", "secret=", "token=")):
            return "<redacted>"
        if len(value) > 96:
            return value[:48] + "...<truncated>"
    return value


def _safe_argument_summary(arguments: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for key, value in arguments.items():
        if any(secret in key.lower() for secret in _SECRET_KEYS):
            summary[key] = "<redacted>"
        elif isinstance(value, (list, tuple)):
            summary[key] = {"count": len(value), "sample": _redact_value(list(value[:3]))}
        elif isinstance(value, dict):
            summary[key] = _redact_value(value)
        else:
            summary[key] = _redact_value(value)
    return summary


def _schema_for_callable(fn: Any) -> dict[str, Any]:
    signature = inspect.signature(fn)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for name, param in signature.parameters.items():
        if name == "self":
            continue
        properties[name] = {
            "type": _json_type_from_annotation(param.annotation),
            "required": param.default is inspect.Signature.empty,
        }
        if param.default is not inspect.Signature.empty:
            properties[name]["default"] = param.default
        else:
            required.append(name)
    return {"type": "object", "properties": properties, "required": required}


def _json_type_from_annotation(annotation: Any) -> str:
    text = str(annotation)
    if "int" in text:
        return "integer"
    if "float" in text:
        return "number"
    if "list" in text or "tuple" in text:
        return "array"
    if "dict" in text:
        return "object"
    if "bool" in text:
        return "boolean"
    return "string"


def _operation_class_for_tool(tool_name: str) -> str:
    if tool_name in {
        "eda_create_alert_policy",
        "eda_update_alert_policy",
        "eda_delete_alert_policy",
        "eda_set_alert_policy_enabled",
        "eda_record_alert_decision",
        "eda_ack_alert_triggers",
    }:
        return "alert_policy_write"
    if tool_name in {"eda_get_alert_policy", "eda_list_alert_policies", "eda_test_alert_policy", "eda_poll_alert_triggers"}:
        return "alert_policy_read"
    if tool_name.startswith("eda_query_") or tool_name in {"eda_get_consumer_status", "eda_get_notifications"}:
        return "read_query"
    if tool_name.startswith("eda_get_") or tool_name.startswith("eda_list_") or tool_name == "eda_discover_interfaces":
        return "read"
    if tool_name in {"eda_connect", "eda_disconnect"}:
        return "connection_admin"
    if tool_name in {
        "eda_define_collection_plan",
        "eda_activate_plan",
        "eda_deactivate_plan",
        "eda_delete_plan",
    }:
        return "dcp_write"
    if tool_name.startswith("eda_subscribe") or tool_name.startswith("eda_unsubscribe"):
        return "notification_control"
    if tool_name == "eda_health_check":
        return "diagnostic"
    return "unknown"


def _alpha_status_for_tool(tool_name: str) -> str:
    surface = get_alpha_api_surface()["classification"]["mcp"]
    for status in ("stable", "experimental", "internal"):
        if tool_name in surface[status]:
            return status
    return "internal"


def _json_safe(obj: Any) -> Any:
    """Recursively convert a value to a JSON-serializable form.

    Handles dataclasses (via asdict), Enum values, datetime, and nested structures.
    """
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _json_safe(v) for k, v in asdict(obj).items()}
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(item) for item in obj]
    return str(obj)
