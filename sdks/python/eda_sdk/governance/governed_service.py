from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from eda_sdk.service import EdaService

logger = logging.getLogger(__name__)


class OperationClass(Enum):
    READ = "read"
    DIAGNOSTIC = "diagnostic"
    DATA_COLLECTION_WRITE = "data_collection_write"
    ADMIN = "admin"
    UNSAFE = "unsafe"


@dataclass
class ApprovalRequired:
    correlation_id: str
    operation: str
    risk_summary: dict[str, Any]
    message: str = "Operation requires approval"


@dataclass
class AuditEvent:
    correlation_id: str
    operation: str
    operation_class: OperationClass
    decision: str  # "allow" | "deny" | "approval_required" | "sdk_error"
    equipment_name: str | None
    details: dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class GovernancePolicy:
    max_time_range_hours: float = 24.0
    max_query_limit: int = 5000
    default_query_limit: int = 500
    max_parameters_per_query: int = 20
    min_dcp_sample_interval: float = 0.1
    require_approval_for_dcp_write: bool = False

    def __init__(self, config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        cfg = config or {}
        cfg.update(kwargs)
        self.max_time_range_hours = float(cfg.get("max_time_range_hours", 24.0))
        self.max_query_limit = int(cfg.get("max_query_limit", 5000))
        self.default_query_limit = int(cfg.get("default_query_limit", 500))
        self.max_parameters_per_query = int(cfg.get("max_parameters_per_query", 20))
        self.min_dcp_sample_interval = float(cfg.get("min_dcp_sample_interval", 0.1))
        self.require_approval_for_dcp_write = bool(cfg.get("require_approval_for_dcp_write", False))


_OPERATION_CLASSIFICATION: dict[str, OperationClass] = {
    "connect": OperationClass.DIAGNOSTIC,
    "disconnect": OperationClass.DIAGNOSTIC,
    "health_check": OperationClass.READ,
    "discover_interfaces": OperationClass.READ,
    "get_equipment_metadata": OperationClass.READ,
    "get_equipment_structure": OperationClass.READ,
    "get_node_descriptions": OperationClass.READ,
    "get_parameters_metadata": OperationClass.READ,
    "get_events_metadata": OperationClass.READ,
    "get_exceptions_metadata": OperationClass.READ,
    "get_type_definitions": OperationClass.READ,
    "get_units": OperationClass.READ,
    "get_latest_metadata_revision": OperationClass.READ,
    "get_metadata_status": OperationClass.READ,
    "get_full_metadata": OperationClass.READ,
    "list_connections": OperationClass.READ,
    "list_defined_plans": OperationClass.READ,
    "list_active_plans": OperationClass.READ,
    "get_plan_definition": OperationClass.READ,
    "query_collected_data": OperationClass.READ,
    "query_events": OperationClass.READ,
    "query_exceptions": OperationClass.READ,
    "query_notifications": OperationClass.READ,
    "get_consumer_status": OperationClass.DIAGNOSTIC,
    "wait_for_records": OperationClass.DIAGNOSTIC,
    "start_phase1_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "stop_phase1_default_collection": OperationClass.DATA_COLLECTION_WRITE,
    "define_plan": OperationClass.DATA_COLLECTION_WRITE,
    "activate_plan": OperationClass.DATA_COLLECTION_WRITE,
    "deactivate_plan": OperationClass.DATA_COLLECTION_WRITE,
    "delete_plan": OperationClass.DATA_COLLECTION_WRITE,
    # Phase 4
    "get_runtime_status": OperationClass.DIAGNOSTIC,
    "get_plan_projection": OperationClass.DIAGNOSTIC,
    "reconcile": OperationClass.DIAGNOSTIC,
    "get_stream_status": OperationClass.DIAGNOSTIC,
    "get_clock_drift": OperationClass.DIAGNOSTIC,
}


def _new_cid() -> str:
    return f"gov-{uuid.uuid4().hex[:16]}"


def _check_query_bounds(operation: str, args: dict[str, Any], policy: GovernancePolicy) -> str | None:
    """Check query argument bounds. Returns violation reason or None."""
    query = args.get("query")
    if query is None:
        return None
    time_range = getattr(query, "time_range", None)
    if time_range is not None:
        start = getattr(time_range, "start", None)
        end = getattr(time_range, "end", None)
        if start is not None and end is not None:
            if start.tzinfo is None:
                start = start.replace(tzinfo=UTC)
            if end.tzinfo is None:
                end = end.replace(tzinfo=UTC)
            delta_hours = (end - start).total_seconds() / 3600.0
            if delta_hours > policy.max_time_range_hours:
                return (
                    f"query time range {delta_hours:.1f}h exceeds maximum "
                    f"{policy.max_time_range_hours}h"
                )
    limit = getattr(query, "limit", None)
    if limit is not None and limit > policy.max_query_limit:
        return f"query limit {limit} exceeds maximum {policy.max_query_limit}"
    param_names = getattr(query, "parameter_names", None)
    if param_names and len(param_names) > policy.max_parameters_per_query:
        return (
            f"parameter_names count {len(param_names)} exceeds maximum "
            f"{policy.max_parameters_per_query}"
        )
    return None


class GovernedEdaService:
    """Phase 2 governance skeleton wrapping EdaService.

    Classifies operations, enforces query/DCP bounds, returns ApprovalRequired
    for gated write calls, and emits structured audit events.
    """

    OPERATION_CLASSIFICATION = _OPERATION_CLASSIFICATION

    def __init__(self, sdk: EdaService, policy: GovernancePolicy | None = None) -> None:
        self._sdk = sdk
        self._policy = policy or GovernancePolicy()
        self._audit_events: list[AuditEvent] = []

    # ------------------------------------------------------------------
    # Governance helpers
    # ------------------------------------------------------------------

    def _classify(self, operation: str) -> OperationClass:
        cls = _OPERATION_CLASSIFICATION.get(operation)
        if cls is None:
            logger.warning("Unknown operation %r; failing closed (UNSAFE)", operation)
            return OperationClass.UNSAFE
        return cls

    def _emit_audit(
        self,
        correlation_id: str,
        operation: str,
        op_class: OperationClass,
        decision: str,
        equipment_name: str | None,
        details: dict[str, Any],
    ) -> None:
        event = AuditEvent(
            correlation_id=correlation_id,
            operation=operation,
            operation_class=op_class,
            decision=decision,
            equipment_name=equipment_name,
            details=details,
        )
        self._audit_events.append(event)
        logger.debug(
            "audit cid=%s op=%s class=%s decision=%s",
            correlation_id,
            operation,
            op_class.value,
            decision,
        )

    def _governance_check(
        self,
        operation: str,
        correlation_id: str,
        equipment_name: str | None,
        args: dict[str, Any],
    ) -> ApprovalRequired | None:
        """Run classification and bounds checks. Returns ApprovalRequired or None."""
        op_class = self._classify(operation)

        if op_class == OperationClass.UNSAFE:
            self._emit_audit(correlation_id, operation, op_class, "deny", equipment_name, {})
            raise PermissionError(f"Operation {operation!r} is not permitted (classified UNSAFE)")

        # Query bounds check
        bound_violation = _check_query_bounds(operation, args, self._policy)
        if bound_violation:
            self._emit_audit(
                correlation_id, operation, op_class, "deny", equipment_name,
                {"reason": bound_violation},
            )
            raise ValueError(f"Query bound exceeded: {bound_violation}")

        # Approval check for data_collection_write operations
        if (
            op_class == OperationClass.DATA_COLLECTION_WRITE
            and self._policy.require_approval_for_dcp_write
        ):
            risk_summary: dict[str, Any] = {"operation": operation}
            if "plan_name" in args:
                risk_summary["plan_name"] = args["plan_name"]
            if "sampling_interval_seconds" in args:
                risk_summary["sampling_interval_seconds"] = args["sampling_interval_seconds"]
            if "parameters" in args:
                risk_summary["parameter_count"] = len(args.get("parameters") or [])
            self._emit_audit(
                correlation_id, operation, op_class, "approval_required",
                equipment_name, risk_summary,
            )
            return ApprovalRequired(
                correlation_id=correlation_id,
                operation=operation,
                risk_summary=risk_summary,
            )
        return None

    def get_audit_events(self) -> list[AuditEvent]:
        return list(self._audit_events)

    # ------------------------------------------------------------------
    # Pass-through wrappers (all EdaService public methods)
    # ------------------------------------------------------------------

    async def connect(
        self,
        equipment_name: str,
        principal_id: str,
        password: str,
    ) -> None:
        cid = _new_cid()
        op = "connect"
        op_class = self._classify(op)
        try:
            result = await self._sdk.connect(equipment_name, principal_id, password)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def disconnect(self, equipment_name: str) -> None:
        cid = _new_cid()
        op = "disconnect"
        op_class = self._classify(op)
        try:
            result = await self._sdk.disconnect(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def health_check(self, equipment_name: str | None = None) -> dict[str, Any]:
        cid = _new_cid()
        op = "health_check"
        op_class = self._classify(op)
        try:
            result = await self._sdk.health_check(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def discover_interfaces(self, equipment_name: str | None = None) -> list[str]:
        cid = _new_cid()
        op = "discover_interfaces"
        op_class = self._classify(op)
        try:
            result = await self._sdk.discover_interfaces(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def list_connections(self) -> list[dict[str, Any]]:
        cid = _new_cid()
        op = "list_connections"
        op_class = self._classify(op)
        try:
            result = await self._sdk.list_connections()
            self._emit_audit(cid, op, op_class, "allow", None, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def get_equipment_metadata(self, equipment_name: str) -> dict[str, Any]:
        cid = _new_cid()
        op = "get_equipment_metadata"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_equipment_metadata(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_equipment_structure(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_equipment_structure"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_equipment_structure(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_node_descriptions(self, equipment_name: str | None = None, node_ids: list[str] | None = None) -> Any:
        cid = _new_cid()
        op = "get_node_descriptions"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_node_descriptions(equipment_name, node_ids=node_ids)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_parameters_metadata(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_parameters_metadata"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_parameters_metadata(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_events_metadata(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_events_metadata"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_events_metadata(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_exceptions_metadata(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_exceptions_metadata"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_exceptions_metadata(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_type_definitions(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_type_definitions"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_type_definitions(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_units(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_units"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_units(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_latest_metadata_revision(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_latest_metadata_revision"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_latest_metadata_revision(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_full_metadata(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_full_metadata"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_full_metadata(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def get_metadata_status(self, equipment_name: str | None = None) -> Any:
        cid = _new_cid()
        op = "get_metadata_status"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_metadata_status(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def list_defined_plans(self) -> list[str]:
        cid = _new_cid()
        op = "list_defined_plans"
        op_class = self._classify(op)
        try:
            result = await self._sdk.list_defined_plans()
            self._emit_audit(cid, op, op_class, "allow", None, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def list_active_plans(self) -> list[str]:
        cid = _new_cid()
        op = "list_active_plans"
        op_class = self._classify(op)
        try:
            result = await self._sdk.list_active_plans()
            self._emit_audit(cid, op, op_class, "allow", None, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def get_plan_definition(self, plan_id: str) -> Any:
        cid = _new_cid()
        op = "get_plan_definition"
        op_class = self._classify(op)
        try:
            result = await self._sdk.get_plan_definition(plan_id)
            self._emit_audit(cid, op, op_class, "allow", None, {"plan_id": plan_id})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    def get_consumer_status(self, equipment_name: str | None = None) -> Any:
        return self._sdk.get_consumer_status(equipment_name)

    async def wait_for_records(
        self,
        equipment_name: str | None = None,
        min_records: int = 1,
        timeout_seconds: float = 10.0,
    ) -> Any:
        return await self._sdk.wait_for_records(equipment_name, min_records, timeout_seconds)

    async def query_collected_data(self, query: Any) -> list[Any]:
        cid = _new_cid()
        op = "query_collected_data"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, getattr(query, "equipment_name", None), {"query": query})
        if approval is not None:
            return approval  # type: ignore[return-value]
        try:
            result = await self._sdk.query_collected_data(query)
            self._emit_audit(cid, op, op_class, "allow", getattr(query, "equipment_name", None), {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def query_events(self, query: Any) -> list[Any]:
        cid = _new_cid()
        op = "query_events"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, getattr(query, "equipment_name", None), {"query": query})
        if approval is not None:
            return approval  # type: ignore[return-value]
        try:
            result = await self._sdk.query_events(query)
            self._emit_audit(cid, op, op_class, "allow", getattr(query, "equipment_name", None), {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def query_exceptions(self, query: Any) -> list[Any]:
        cid = _new_cid()
        op = "query_exceptions"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, getattr(query, "equipment_name", None), {"query": query})
        if approval is not None:
            return approval  # type: ignore[return-value]
        try:
            result = await self._sdk.query_exceptions(query)
            self._emit_audit(cid, op, op_class, "allow", getattr(query, "equipment_name", None), {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def query_notifications(self, query: Any) -> list[Any]:
        cid = _new_cid()
        op = "query_notifications"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, getattr(query, "equipment_name", None), {"query": query})
        if approval is not None:
            return approval  # type: ignore[return-value]
        try:
            result = await self._sdk.query_notifications(query)
            self._emit_audit(cid, op, op_class, "allow", getattr(query, "equipment_name", None), {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def define_plan(
        self,
        plan_name: str,
        parameters: tuple[str, ...] | list[str],
        sampling_interval_seconds: float,
    ) -> Any:
        cid = _new_cid()
        op = "define_plan"
        op_class = self._classify(op)
        args = {
            "plan_name": plan_name,
            "parameters": list(parameters),
            "sampling_interval_seconds": sampling_interval_seconds,
        }
        approval = self._governance_check(op, cid, None, args)
        if approval is not None:
            return approval
        try:
            result = await self._sdk.define_plan(plan_name, tuple(parameters), sampling_interval_seconds)
            self._emit_audit(cid, op, op_class, "allow", None, {"plan_name": plan_name})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def activate_plan(self, plan_id: str) -> Any:
        cid = _new_cid()
        op = "activate_plan"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, None, {"plan_id": plan_id})
        if approval is not None:
            return approval
        try:
            result = await self._sdk.activate_plan(plan_id)
            self._emit_audit(cid, op, op_class, "allow", None, {"plan_id": plan_id})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def deactivate_plan(self, plan_id: str) -> Any:
        cid = _new_cid()
        op = "deactivate_plan"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, None, {"plan_id": plan_id})
        if approval is not None:
            return approval
        try:
            result = await self._sdk.deactivate_plan(plan_id)
            self._emit_audit(cid, op, op_class, "allow", None, {"plan_id": plan_id})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    async def delete_plan(self, plan_id: str) -> Any:
        cid = _new_cid()
        op = "delete_plan"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, None, {"plan_id": plan_id})
        if approval is not None:
            return approval
        try:
            result = await self._sdk.delete_plan(plan_id)
            self._emit_audit(cid, op, op_class, "allow", None, {"plan_id": plan_id})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", None, {"error": str(exc)})
            raise

    # ------------------------------------------------------------------
    # Phase 4: Runtime status pass-throughs
    # ------------------------------------------------------------------

    async def get_runtime_status(self, equipment_name: str | None = None) -> Any:
        return await self._sdk.get_runtime_status(equipment_name)

    async def get_plan_projection(self, equipment_name: str, plan_id: str | None = None) -> Any:
        return await self._sdk.get_plan_projection(equipment_name, plan_id)

    async def reconcile(self, equipment_name: str, scope: str | None = None) -> Any:
        return await self._sdk.reconcile(equipment_name, scope)

    async def get_stream_status(self, equipment_name: str | None = None) -> Any:
        return await self._sdk.get_stream_status(equipment_name)

    async def get_clock_drift(self, equipment_name: str | None = None) -> Any:
        return await self._sdk.get_clock_drift(equipment_name)

    async def start_phase1_default_collection(
        self,
        equipment_name: str | None = None,
        sampling_interval_seconds: float = 1.0,
    ) -> Any:
        cid = _new_cid()
        op = "start_phase1_default_collection"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, equipment_name, {
            "sampling_interval_seconds": sampling_interval_seconds,
        })
        if approval is not None:
            return approval
        try:
            result = await self._sdk.start_phase1_default_collection(equipment_name, sampling_interval_seconds)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
            return result
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    async def stop_phase1_default_collection(self, equipment_name: str | None = None) -> None:
        cid = _new_cid()
        op = "stop_phase1_default_collection"
        op_class = self._classify(op)
        approval = self._governance_check(op, cid, equipment_name, {})
        if approval is not None:
            return approval  # type: ignore[return-value]
        try:
            await self._sdk.stop_phase1_default_collection(equipment_name)
            self._emit_audit(cid, op, op_class, "allow", equipment_name, {})
        except Exception as exc:
            self._emit_audit(cid, op, op_class, "sdk_error", equipment_name, {"error": str(exc)})
            raise

    def close(self) -> None:
        self._sdk.close()
