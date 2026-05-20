from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timezone
from typing import Any

from eda_sdk.models.records import (
    DataQuery,
    EventQuery,
    ExceptionQuery,
    NotificationQuery,
    TimeRange,
    record_to_dict,
)
from eda_sdk.service import EdaService

from mcp_server.config import DEFAULT_CONFIG, McpServerConfig
from mcp_server.notification_manager import NotificationManager, NotificationPayload

try:
    from eda_sdk.governance.governed_service import (
        ApprovalRequired,
        GovernancePolicy,
        GovernedEdaService,
    )

    _GOVERNANCE_AVAILABLE = True
except ImportError:
    _GOVERNANCE_AVAILABLE = False
    GovernedEdaService = None  # type: ignore[assignment,misc]
    GovernancePolicy = None  # type: ignore[assignment,misc]
    ApprovalRequired = None  # type: ignore[assignment,misc]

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
        "eda_get_parameters",
        "eda_get_events",
        "eda_get_exceptions_metadata",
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

        self._audit_log: list[AuditEvent] = []
        self._notification_manager = notification_manager or NotificationManager()
        # Track whether SDK is in recovery/degraded mode
        self._sdk_in_recovery: bool = False

    # ------------------------------------------------------------------
    # Audit helpers
    # ------------------------------------------------------------------

    def get_audit_events(self) -> list[AuditEvent]:
        return list(self._audit_log)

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
            details=details or {},
        )
        self._audit_log.append(event)

    async def call_tool_with_audit(self, tool_name: str, identity: Any = None, **kwargs: Any) -> dict:
        """Call a tool method and record audit event."""
        tool_method = getattr(self, tool_name, None)
        if tool_method is None:
            raise McpAdapterError(f"no tool: {tool_name}", "unknown_tool")
        try:
            result = await tool_method(**kwargs)
            outcome = "approval_required" if result.get("approval_required") else "allowed"
            self._record_audit(tool_name, outcome, identity)
            return result
        except McpAdapterError as e:
            outcome = "denied" if "denied" in e.kind else "error"
            self._record_audit(tool_name, outcome, identity, {"error": str(e)})
            raise
        except Exception as e:
            self._record_audit(tool_name, "error", identity, {"error": type(e).__name__})
            raise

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
        if delta_hours > max_hours:
            raise McpAdapterError(
                f"time range {delta_hours:.1f}h exceeds maximum {max_hours}h",
                "bound_exceeded",
            )

    def _validate_limit(self, limit: int | None) -> tuple[int | None, bool]:
        """Return (resolved_limit, truncated_flag)."""
        max_limit = self._config.query_defaults.max_limit
        if limit is None:
            return self._config.query_defaults.default_limit, False
        if limit > max_limit:
            return max_limit, True
        return limit, False

    # ------------------------------------------------------------------
    # Phase 1 read_queries (preserved + enhanced)
    # ------------------------------------------------------------------

    async def eda_list_connections(self) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            return {"connections": await self._sdk.list_connections(), "correlation_id": cid}
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_consumer_status(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            return {
                "status": record_to_dict(self._sdk.get_consumer_status(equipment_name)),
                "correlation_id": cid,
            }
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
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
            records = await self._sdk.query_collected_data(
                DataQuery(
                    equipment_name=equipment_name,
                    plan_id=plan_id,
                    parameter_names=tuple(parameter_names or ()),
                    time_range=_time_range(start_time, end_time),
                )
            )
            if resolved_limit is not None:
                records = records[:resolved_limit]
            return {
                "equipment_name": equipment_name,
                "records": [record_to_dict(record) for record in records],
                "summary": _summarize_data(records),
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": time_basis or self._config.query_defaults.default_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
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
            records = await self._sdk.query_events(
                EventQuery(
                    equipment_name=equipment_name,
                    event_name=event_name,
                    time_range=_time_range(start_time, end_time),
                )
            )
            if resolved_limit is not None:
                records = records[:resolved_limit]
            return {
                "equipment_name": equipment_name,
                "records": [record_to_dict(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": time_basis or self._config.query_defaults.default_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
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
            records = await self._sdk.query_exceptions(
                ExceptionQuery(
                    equipment_name=equipment_name,
                    severity=severity,
                    time_range=_time_range(start_time, end_time),
                )
            )
            if state is not None:
                records = [r for r in records if r.state == state]
            if resolved_limit is not None:
                records = records[:resolved_limit]
            return {
                "equipment_name": equipment_name,
                "records": [record_to_dict(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": time_basis or self._config.query_defaults.default_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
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
            records = await self._sdk.query_notifications(
                NotificationQuery(
                    equipment_name=equipment_name,
                    notification_type=notification_type,
                    time_range=_time_range(start_time, end_time),
                )
            )
            if plan_id is not None:
                records = [r for r in records if r.plan_id == plan_id]
            if resolved_limit is not None:
                records = records[:resolved_limit]
            return {
                "equipment_name": equipment_name,
                "records": [record_to_dict(record) for record in records],
                "retention_limited": False,
                "correlation_id": cid,
                "time_basis": time_basis or self._config.query_defaults.default_time_basis,
                "truncated": truncated,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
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
            await self._sdk.connect(equipment_name, principal_id, password)
            return {"success": True, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_disconnect(self, equipment_name: str) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            await self._sdk.disconnect(equipment_name)
            return {"success": True, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_health_check(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            result = await self._sdk.health_check(equipment_name)
            return {"health": result, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_equipment_info(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            connections = await self._sdk.list_connections()
            health = await self._sdk.health_check(equipment_name)
            return {
                "connections": connections,
                "health": health,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_discover_interfaces(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            interfaces = await self._sdk.discover_interfaces(equipment_name)
            return {"interfaces": interfaces, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # Metadata tool group
    # ------------------------------------------------------------------

    async def eda_get_equipment_structure(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            structure = await self._sdk.get_equipment_structure(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": metadata_to_dict(structure),
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_parameters(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            params = await self._sdk.get_parameters_metadata(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(p) for p in params],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_events(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            events = await self._sdk.get_events_metadata(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(e) for e in events],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_exceptions_metadata(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            exceptions = await self._sdk.get_exceptions_metadata(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(ex) for ex in exceptions],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_type_definitions(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            types = await self._sdk.get_type_definitions(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(t) for t in types],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_units(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            units = await self._sdk.get_units(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": [metadata_to_dict(u) for u in units],
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_metadata_revision(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            revision = await self._sdk.get_latest_metadata_revision(equipment_name)
            return {
                "equipment_name": equipment_name,
                "data": metadata_to_dict(revision),
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    # ------------------------------------------------------------------
    # DCP read tool group
    # ------------------------------------------------------------------

    async def eda_list_defined_plans(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            plans = await self._sdk.list_defined_plans()
            return {"plans": plans, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_list_active_plans(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            plans = await self._sdk.list_active_plans()
            return {"plans": plans, "equipment_name": equipment_name, "correlation_id": cid}
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_plan_definition(
        self,
        plan_id: str,
        equipment_name: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            plan = await self._sdk.get_plan_definition(plan_id)
            return {
                "plan": record_to_dict(plan),
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_get_current_performance_status(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            status = record_to_dict(self._sdk.get_consumer_status(equipment_name))
            active_plans = await self._sdk.list_active_plans()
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
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            result = await self._sdk.define_plan(plan_name, parameters, sampling_interval_seconds)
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
                "plan_id": result.plan_id,
                "equipment_name": equipment_name,
                "correlation_id": cid,
            }
        except McpAdapterError:
            raise
        except RuntimeError as exc:
            raise McpAdapterError(str(exc), "sdk_unavailable") from exc
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_activate_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            result = await self._sdk.activate_plan(plan_id)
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
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_deactivate_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            result = await self._sdk.deactivate_plan(plan_id)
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
        except Exception as exc:
            raise McpAdapterError(f"unexpected error: {type(exc).__name__}", "internal_error") from exc

    async def eda_delete_plan(
        self,
        plan_id: str,
        equipment_name: str | None = None,
    ) -> dict[str, Any]:
        cid = _new_correlation_id()
        try:
            result = await self._sdk.delete_plan(plan_id)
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
            "eda_get_parameters": self.eda_get_parameters,
            "eda_get_events": self.eda_get_events,
            "eda_get_exceptions_metadata": self.eda_get_exceptions_metadata,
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
