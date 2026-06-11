"""Controllers for the EDA SDK Web Application."""

from __future__ import annotations

import dataclasses
import logging
import uuid
from enum import Enum
from typing import Any

import grpc

from eda_sdk.governance.governed_service import ApprovalRequired
from eda_sdk.models.connection import (
    ClockDriftInfo,
    ConnectionState,
    PlanStateProjection,
    RuntimeStatus,
    StreamStatus,
)
from eda_sdk.models.records import (
    DataQuery,
    EventQuery,
    ExceptionQuery,
    NotificationQuery,
    TimeRange,
    record_to_dict,
)
from eda_sdk.service import EdaService

logger = logging.getLogger(__name__)


def _friendly_error(exc: Exception) -> str:
    """Extract a readable error message from gRPC or generic exceptions."""
    if isinstance(exc, grpc.RpcError):
        code: grpc.StatusCode = exc.code()  # type: ignore[union-attr]
        details: str = exc.details() or ""  # type: ignore[union-attr]
        if code == grpc.StatusCode.UNAVAILABLE:
            return f"Simulator unreachable at the specified address. Make sure the simulator gRPC server is running. ({details.split(';')[0].strip()})"
        if code == grpc.StatusCode.PERMISSION_DENIED:
            return f"Authentication/authorization failed: {details}"
        if code == grpc.StatusCode.UNAUTHENTICATED:
            return f"Not authenticated: {details}"
        if code == grpc.StatusCode.NOT_FOUND:
            return f"Not found: {details}"
        return f"gRPC error [{code.name}]: {details}"
    return str(exc)


def json_safe(value: Any) -> Any:
    """Convert SDK model objects into JSON-serializable values."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        value = dataclasses.asdict(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    return value


def make_ok(data: Any, request_id: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"request_id": request_id or str(uuid.uuid4()), "status": "ok", "data": json_safe(data)}
    return result


def make_error(code: str, message: str, request_id: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "request_id": request_id or str(uuid.uuid4()),
        "status": "error",
        "error": {"code": code, "message": message},
    }
    return result


class ConnectionController:
    def __init__(self, get_sdk: Any) -> None:
        self._get_sdk = get_sdk

    async def list_connections(self, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_ok([], request_id)
        try:
            connections = await sdk.list_connections()
            return make_ok(connections, request_id)
        except Exception as exc:
            logger.exception("list_connections failed")
            return make_error("LIST_CONNECTIONS_FAILED", str(exc), request_id)

    async def connect(
        self,
        equipment_name: str,
        grpc_host: str,
        grpc_port: int,
        principal_id: str,
        password: str,
        consumer_host: str,
        consumer_port: int,
        compatibility_profile: str = "local_dev",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        from web.server import _sdk_registry  # type: ignore[import]

        endpoint = f"{grpc_host}:{grpc_port}"
        try:
            sdk = _sdk_registry.get_or_create(endpoint)
            _sdk_registry.set_compatibility_profile(compatibility_profile)
            # Close existing session before establishing a new one to avoid session leaks
            try:
                await sdk.disconnect(equipment_name)
            except Exception:
                pass
            await sdk.connect(equipment_name, principal_id, password)
            connections = await sdk.list_connections()
            return make_ok(
                {
                    "connected": True,
                    "connections": connections,
                    "compatibility_profile": compatibility_profile,
                    "governance_boundary": "GovernedEdaService",
                },
                request_id,
            )
        except Exception as exc:
            logger.exception("connect failed for equipment_name=%s", equipment_name)
            return make_error("CONNECT_FAILED", _friendly_error(exc), request_id)

    async def disconnect(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            await sdk.disconnect(equipment_name)
            return make_ok({"disconnected": True, "equipment_name": equipment_name}, request_id)
        except Exception as exc:
            logger.exception("disconnect failed for equipment_name=%s", equipment_name)
            return make_error("DISCONNECT_FAILED", _friendly_error(exc), request_id)

    async def health_check(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.health_check(equipment_name)
            return make_ok(result, request_id)
        except Exception as exc:
            logger.exception("health_check failed for equipment_name=%s", equipment_name)
            return make_error("HEALTH_CHECK_FAILED", _friendly_error(exc), request_id)

    async def get_metadata(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            metadata = await sdk.get_equipment_metadata(equipment_name)
            return make_ok(metadata, request_id)
        except Exception as exc:
            logger.exception("get_metadata failed for equipment_name=%s", equipment_name)
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_consumer_status(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            status = await sdk.get_consumer_status(equipment_name)
            return make_ok(record_to_dict(status), request_id)
        except Exception as exc:
            logger.exception("get_consumer_status failed for equipment_name=%s", equipment_name)
            return make_error("CONSUMER_STATUS_FAILED", _friendly_error(exc), request_id)

    # ------------------------------------------------------------------
    # Phase 4: Runtime status methods
    # ------------------------------------------------------------------

    async def get_runtime_status(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.get_runtime_status(equipment_name)
            if isinstance(result, list):
                data = [_runtime_status_to_dict(r) for r in result]
            else:
                data = _runtime_status_to_dict(result)
            return make_ok(data, request_id)
        except Exception as exc:
            logger.exception("get_runtime_status failed for equipment_name=%s", equipment_name)
            return make_error("RUNTIME_STATUS_FAILED", _friendly_error(exc), request_id)

    async def get_plan_projections(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.get_plan_projection(equipment_name)
            if isinstance(result, list):
                data = [_plan_projection_to_dict(p) for p in result]
            else:
                data = [_plan_projection_to_dict(result)]
            return make_ok(data, request_id)
        except Exception as exc:
            logger.exception("get_plan_projections failed for equipment_name=%s", equipment_name)
            return make_error("PLAN_PROJECTIONS_FAILED", _friendly_error(exc), request_id)

    async def get_stream_status(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.get_stream_status(equipment_name)
            if isinstance(result, list):
                data = [dataclasses.asdict(r) for r in result]
            else:
                data = dataclasses.asdict(result)
            return make_ok(data, request_id)
        except Exception as exc:
            logger.exception("get_stream_status failed for equipment_name=%s", equipment_name)
            return make_error("STREAM_STATUS_FAILED", _friendly_error(exc), request_id)

    async def get_clock_drift(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.get_clock_drift(equipment_name)
            if isinstance(result, list):
                data = [dataclasses.asdict(r) for r in result]
            else:
                data = dataclasses.asdict(result)
            return make_ok(data, request_id)
        except Exception as exc:
            logger.exception("get_clock_drift failed for equipment_name=%s", equipment_name)
            return make_error("CLOCK_DRIFT_FAILED", _friendly_error(exc), request_id)

    async def reconcile(self, equipment_name: str, scope: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        sdk = self._get_sdk()
        if sdk is None:
            return make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        try:
            result = await sdk.reconcile(equipment_name, scope=scope)
            return make_ok(result, request_id)
        except Exception as exc:
            logger.exception("reconcile failed for equipment_name=%s", equipment_name)
            return make_error("RECONCILE_FAILED", _friendly_error(exc), request_id)


# ---------------------------------------------------------------------------
# Phase 4 serialization helpers
# ---------------------------------------------------------------------------

def _runtime_status_to_dict(rs: RuntimeStatus) -> dict[str, Any]:
    """Serialize RuntimeStatus to a JSON-safe dict (enum → string value)."""
    return {
        "equipment_name": rs.equipment_name,
        "state": rs.state.value if isinstance(rs.state, ConnectionState) else str(rs.state),
        "session_id": rs.session_id,
        "connected_at": rs.connected_at,
        "degraded_at": rs.degraded_at,
        "last_error": rs.last_error,
        "local_only": rs.local_only,
    }


def _plan_projection_to_dict(pp: PlanStateProjection) -> dict[str, Any]:
    """Serialize PlanStateProjection to a JSON-safe dict."""
    return {
        "plan_id": pp.plan_id,
        "projected_state": pp.projected_state,
        "definition_revision": pp.definition_revision,
        "source": pp.source,
        "source_event_id": pp.source_event_id,
        "sequence_number": pp.sequence_number,
        "equipment_time": pp.equipment_time,
        "observed_at": pp.observed_at,
        "confidence": pp.confidence,
    }


class DcpController:
    def __init__(self, get_sdk: Any, get_governed: Any | None = None) -> None:
        self._get_sdk = get_sdk
        self._get_governed = get_governed
        self._pending_approvals: dict[str, dict[str, Any]] = {}

    def set_governed_service(self, governed_service: Any) -> None:
        self._get_governed = lambda: governed_service

    def _require_sdk(self, request_id: str | None = None) -> tuple[Any | None, dict[str, Any] | None]:
        sdk = self._get_sdk()
        if sdk is None:
            return None, make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        return sdk, None

    def _require_governed(self, request_id: str | None = None) -> tuple[Any | None, dict[str, Any] | None]:
        governed = self._get_governed() if self._get_governed is not None else None
        if governed is None:
            return None, make_error(
                "GOVERNANCE_UNAVAILABLE",
                "DCP write operations require GovernedEdaService",
                request_id,
            )
        return governed, None

    @staticmethod
    def _define_plan_args(
        plan_name: str,
        parameters: list[str],
        sampling_interval_seconds: float,
        events: list[str],
        exceptions: list[str],
    ) -> dict[str, Any]:
        return {
            "plan_name": plan_name,
            "parameters": list(parameters),
            "sampling_interval_seconds": sampling_interval_seconds or 1.0,
            "events": list(events),
            "exceptions": list(exceptions),
        }

    @staticmethod
    def _activation_result_payload(
        activation: Any,
        equipment_name: str,
        plan_id: str,
        *,
        approved: bool = False,
    ) -> dict[str, Any]:
        resolved_plan_id = (
            activation if isinstance(activation, str) else getattr(activation, "plan_id", None)
        )
        payload: dict[str, Any] = {
            "plan_id": resolved_plan_id or plan_id,
            "equipment_name": getattr(activation, "equipment_name", equipment_name),
            "active": True,
        }
        state = getattr(activation, "state", None)
        if state is not None:
            payload["state"] = state
        if approved:
            payload["approved"] = True
        return payload

    def _issue_approval_token(
        self,
        svc: Any,
        operation: str,
        equipment_name: str,
        args: dict[str, Any],
    ) -> str:
        token = svc.issue_approval_token(operation, equipment_name, args)
        return token.approval_id

    async def list_dcps(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            defined = await sdk.list_defined_plans(equipment_name)
            active = await sdk.list_active_plans(equipment_name)
            return make_ok({"defined": defined, "active": active}, request_id)
        except Exception as exc:
            logger.exception("list_dcps failed")
            return make_error("LIST_DCPS_FAILED", _friendly_error(exc), request_id)

    async def define_dcp(
        self,
        equipment_name: str,
        plan_name: str,
        parameters: list[str],
        sampling_interval_seconds: float,
        auto_activate: bool,
        events: list[str] | None = None,
        exceptions: list[str] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        events = events or []
        exceptions = exceptions or []
        sdk, err = self._require_governed(request_id)
        if err:
            return err
        assert sdk is not None
        define_args = self._define_plan_args(
            plan_name,
            parameters,
            sampling_interval_seconds,
            events,
            exceptions,
        )
        try:
            plan_or_approval = await sdk.define_plan(
                plan_name=plan_name,
                parameters=tuple(parameters),
                sampling_interval_seconds=sampling_interval_seconds,
                events=tuple(events),
                exceptions=tuple(exceptions),
                equipment_name=equipment_name,
            )
            if isinstance(plan_or_approval, ApprovalRequired):
                token = self._issue_approval_token(sdk, "define_plan", equipment_name, define_args)
                self._pending_approvals[token] = {
                    "operation": "define_plan",
                    "equipment_name": equipment_name,
                    "plan_name": plan_name,
                    "parameters": parameters,
                    "sampling_interval_seconds": sampling_interval_seconds,
                    "auto_activate": auto_activate,
                    "events": events,
                    "exceptions": exceptions,
                    "correlation_id": plan_or_approval.correlation_id,
                }
                return make_ok(
                    {
                        "approval_required": True,
                        "scope": plan_or_approval.message,
                        "approval_token": token,
                        "risk_summary": plan_or_approval.risk_summary,
                    },
                    request_id,
                )
            plan = plan_or_approval
            # plan may be a plan_id string (governed path) or a PlanDefinition.
            if isinstance(plan, str):
                plan_id_val: str | None = plan
                plan_name_val = plan_name
                plan_params = list(parameters)
                plan_events = list(events)
                plan_exceptions = list(exceptions)
                eq_name_val = equipment_name
            else:
                plan_id_val = plan.plan_id
                plan_name_val = plan.plan_name
                plan_params = list(plan.parameters)
                plan_events = list(getattr(plan, "events", ()) or events)
                plan_exceptions = list(getattr(plan, "exceptions", ()) or exceptions)
                eq_name_val = plan.equipment_name
            result = {
                "plan_id": plan_id_val,
                "plan_name": plan_name_val,
                "equipment_name": eq_name_val,
                "parameters": plan_params,
                "events": plan_events,
                "exceptions": plan_exceptions,
                "sampling_interval_seconds": sampling_interval_seconds,
                "active": False,
            }
            if auto_activate and plan_id_val:
                activate_result = await sdk.activate_plan(equipment_name, plan_id_val)
                if isinstance(activate_result, ApprovalRequired):
                    token = self._issue_approval_token(
                        sdk,
                        "activate_plan",
                        equipment_name,
                        {"plan_id": plan_id_val},
                    )
                    self._pending_approvals[token] = {
                        "operation": "activate_plan",
                        "equipment_name": equipment_name,
                        "plan_id": plan_id_val,
                        "correlation_id": activate_result.correlation_id,
                    }
                    result["activation_approval_required"] = True
                    result["activation_approval_token"] = token
                else:
                    result["active"] = True
            return make_ok(result, request_id)
        except Exception as exc:
            logger.exception("define_dcp failed")
            return make_error("DEFINE_DCP_FAILED", _friendly_error(exc), request_id)

    async def get_dcp(self, equipment_name: str, plan_id: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            plan = await sdk.get_plan_definition(equipment_name, plan_id)
            active_plans = await sdk.list_active_plans(equipment_name)
            return make_ok(
                {
                    "plan_id": plan.plan_id,
                    "plan_name": plan.plan_name,
                    "equipment_name": plan.equipment_name,
                    "parameters": list(plan.parameters),
                    "sampling_interval_seconds": plan.sampling_interval_seconds,
                    "active": plan.plan_id in active_plans,
                },
                request_id,
            )
        except Exception as exc:
            logger.exception("get_dcp failed for plan_id=%s", plan_id)
            return make_error("GET_DCP_FAILED", _friendly_error(exc), request_id)

    async def activate_dcp(self, equipment_name: str, plan_id: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_governed(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            result_or_approval = await sdk.activate_plan(equipment_name, plan_id)
            if isinstance(result_or_approval, ApprovalRequired):
                token = self._issue_approval_token(
                    sdk,
                    "activate_plan",
                    equipment_name,
                    {"plan_id": plan_id},
                )
                self._pending_approvals[token] = {
                    "operation": "activate_plan",
                    "equipment_name": equipment_name,
                    "plan_id": plan_id,
                    "correlation_id": result_or_approval.correlation_id,
                }
                return make_ok(
                    {
                        "approval_required": True,
                        "scope": result_or_approval.message,
                        "approval_token": token,
                    },
                    request_id,
                )
            return make_ok(
                self._activation_result_payload(result_or_approval, equipment_name, plan_id),
                request_id,
            )
        except Exception as exc:
            logger.exception("activate_dcp failed for plan_id=%s", plan_id)
            return make_error("ACTIVATE_DCP_FAILED", _friendly_error(exc), request_id)

    async def deactivate_dcp(
        self, equipment_name: str, plan_id: str, request_id: str | None = None
    ) -> dict[str, Any]:
        sdk, err = self._require_governed(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            result_or_approval = await sdk.deactivate_plan(equipment_name, plan_id)
            if isinstance(result_or_approval, ApprovalRequired):
                token = self._issue_approval_token(
                    sdk,
                    "deactivate_plan",
                    equipment_name,
                    {"plan_id": plan_id},
                )
                self._pending_approvals[token] = {
                    "operation": "deactivate_plan",
                    "equipment_name": equipment_name,
                    "plan_id": plan_id,
                    "correlation_id": result_or_approval.correlation_id,
                }
                return make_ok(
                    {
                        "approval_required": True,
                        "scope": result_or_approval.message,
                        "approval_token": token,
                    },
                    request_id,
                )
            return make_ok({"plan_id": plan_id, "active": False}, request_id)
        except Exception as exc:
            logger.exception("deactivate_dcp failed for plan_id=%s", plan_id)
            return make_error("DEACTIVATE_DCP_FAILED", _friendly_error(exc), request_id)

    async def delete_dcp(self, equipment_name: str, plan_id: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_governed(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            result_or_approval = await sdk.delete_plan(equipment_name, plan_id)
            if isinstance(result_or_approval, ApprovalRequired):
                token = self._issue_approval_token(
                    sdk,
                    "delete_plan",
                    equipment_name,
                    {"plan_id": plan_id},
                )
                self._pending_approvals[token] = {
                    "operation": "delete_plan",
                    "equipment_name": equipment_name,
                    "plan_id": plan_id,
                    "correlation_id": result_or_approval.correlation_id,
                }
                return make_ok(
                    {
                        "approval_required": True,
                        "scope": result_or_approval.message,
                        "approval_token": token,
                    },
                    request_id,
                )
            return make_ok({"plan_id": plan_id, "deleted": True}, request_id)
        except Exception as exc:
            logger.exception("delete_dcp failed for plan_id=%s", plan_id)
            return make_error("DELETE_DCP_FAILED", _friendly_error(exc), request_id)

    async def approve_dcp_write(
        self,
        approval_token: str,
        approved: bool,
        original_call_args: dict[str, Any],
        request_id: str | None = None,
    ) -> dict[str, Any]:
        pending = self._pending_approvals.pop(approval_token, None)
        if pending is None:
            return make_error("INVALID_TOKEN", "Approval token not found or already used", request_id)
        if not approved:
            return make_ok({"approved": False, "message": "Operation cancelled by user"}, request_id)

        svc, err = self._require_governed(request_id)
        if err:
            return err
        assert svc is not None

        operation = pending.get("operation", "")
        try:
            if operation == "define_plan":
                plan = await svc.define_plan(
                    plan_name=pending["plan_name"],
                    parameters=tuple(pending["parameters"]),
                    sampling_interval_seconds=pending["sampling_interval_seconds"],
                    events=tuple(pending.get("events", []) or []),
                    exceptions=tuple(pending.get("exceptions", []) or []),
                    equipment_name=pending.get("equipment_name"),
                    approval_token=approval_token,
                )
                plan_id_val = plan if isinstance(plan, str) else plan.plan_id
                plan_name_val = pending["plan_name"] if isinstance(plan, str) else plan.plan_name
                result: dict[str, Any] = {
                    "approved": True,
                    "plan_id": plan_id_val,
                    "plan_name": plan_name_val,
                    "active": False,
                }
                if pending.get("auto_activate") and plan_id_val:
                    activation = await svc.activate_plan(pending["equipment_name"], plan_id_val)
                    if isinstance(activation, ApprovalRequired):
                        token = self._issue_approval_token(
                            svc,
                            "activate_plan",
                            pending["equipment_name"],
                            {"plan_id": plan_id_val},
                        )
                        self._pending_approvals[token] = {
                            "operation": "activate_plan",
                            "equipment_name": pending["equipment_name"],
                            "plan_id": plan_id_val,
                            "correlation_id": activation.correlation_id,
                        }
                        result["activation_approval_required"] = True
                        result["activation_approval_token"] = token
                    else:
                        result["active"] = True
                return make_ok(result, request_id)
            elif operation == "activate_plan":
                activation = await svc.activate_plan(
                    pending["equipment_name"],
                    pending["plan_id"],
                    approval_token=approval_token,
                )
                return make_ok(
                    self._activation_result_payload(
                        activation,
                        pending["equipment_name"],
                        pending["plan_id"],
                        approved=True,
                    ),
                    request_id,
                )
            elif operation == "deactivate_plan":
                await svc.deactivate_plan(
                    pending["equipment_name"],
                    pending["plan_id"],
                    approval_token=approval_token,
                )
                return make_ok({"approved": True, "plan_id": pending["plan_id"], "active": False}, request_id)
            elif operation == "delete_plan":
                await svc.delete_plan(
                    pending["equipment_name"],
                    pending["plan_id"],
                    approval_token=approval_token,
                )
                return make_ok({"approved": True, "plan_id": pending["plan_id"], "deleted": True}, request_id)
            else:
                return make_error("UNKNOWN_OPERATION", f"Unknown pending operation: {operation}", request_id)
        except Exception as exc:
            logger.exception("approve_dcp_write failed for operation=%s", operation)
            return make_error("APPROVAL_EXECUTE_FAILED", _friendly_error(exc), request_id)


class MetadataController:
    def __init__(self, get_sdk: Any) -> None:
        self._get_sdk = get_sdk

    def _require_sdk(self, request_id: str | None = None) -> tuple[Any | None, dict[str, Any] | None]:
        sdk = self._get_sdk()
        if sdk is None:
            return None, make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        return sdk, None

    async def get_structure(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            node = await sdk.get_equipment_structure(equipment_name)
            return make_ok({"node_id": node.node_id, "name": node.name, "description": node.description, "node_type": node.node_type}, request_id)
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_parameters(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            params = await sdk.get_parameters_metadata(equipment_name)
            return make_ok(
                [{"parameter_id": p.parameter_id, "name": p.parameter_id, "unit_id": p.unit_id, "type_id": p.type_name, "description": p.description} for p in params],
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_units(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            units = await sdk.get_units(equipment_name)
            return make_ok(
                [{"unit_id": u.unit_id, "description": u.description} for u in units],
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_type_definitions(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            types = await sdk.get_type_definitions(equipment_name)
            return make_ok(
                [{"type_id": t.type_id, "category": t.base_type, "description": t.description} for t in types],
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_events(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            events = await sdk.get_events_metadata(equipment_name)
            return make_ok(
                [{"event_id": e.event_id, "name": e.event_id, "description": e.description, "node_id": e.node_id} for e in events],
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_exceptions(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            exceptions = await sdk.get_exceptions_metadata(equipment_name)
            return make_ok(
                [{"exception_id": e.exception_id, "name": e.exception_id, "description": e.description, "severity": e.severity, "node_id": e.node_id} for e in exceptions],
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)

    async def get_revision(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        try:
            rev = await sdk.get_latest_metadata_revision(equipment_name)
            return make_ok(
                {"revision": rev.revision, "confidence": rev.confidence, "source": rev.source, "equipment_name": rev.equipment_name},
                request_id,
            )
        except Exception as exc:
            return make_error("METADATA_FAILED", _friendly_error(exc), request_id)


class HistoryController:
    def __init__(self, get_sdk: Any) -> None:
        self._get_sdk = get_sdk

    def _require_sdk(self, request_id: str | None = None) -> tuple[EdaService | None, dict[str, Any] | None]:
        sdk = self._get_sdk()
        if sdk is None:
            return None, make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        return sdk, None

    async def query_data(
        self,
        equipment_name: str | None,
        plan_id: str | None,
        parameter_names: str | None,
        limit: int,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            param_tuple: tuple[str, ...] = ()
            if parameter_names:
                param_tuple = tuple(p.strip() for p in parameter_names.split(",") if p.strip())
            query = DataQuery(
                equipment_name=equipment_name,
                plan_id=plan_id,
                parameter_names=param_tuple,
                time_range=TimeRange(),
            )
            records = await sdk.query_collected_data(query)
            records = records[-limit:] if len(records) > limit else records
            return make_ok(
                {"records": [record_to_dict(r) for r in records], "count": len(records)},
                request_id,
            )
        except Exception as exc:
            logger.exception("query_data failed")
            return make_error("QUERY_DATA_FAILED", str(exc), request_id)

    async def query_events(
        self,
        equipment_name: str | None,
        event_name: str | None,
        limit: int,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            query = EventQuery(equipment_name=equipment_name, event_name=event_name, time_range=TimeRange())
            records = await sdk.query_events(query)
            records = records[-limit:] if len(records) > limit else records
            return make_ok(
                {"records": [record_to_dict(r) for r in records], "count": len(records)},
                request_id,
            )
        except Exception as exc:
            logger.exception("query_events failed")
            return make_error("QUERY_EVENTS_FAILED", str(exc), request_id)

    async def query_exceptions(
        self,
        equipment_name: str | None,
        severity: str | None,
        limit: int,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            query = ExceptionQuery(equipment_name=equipment_name, severity=severity, time_range=TimeRange())
            records = await sdk.query_exceptions(query)
            records = records[-limit:] if len(records) > limit else records
            return make_ok(
                {"records": [record_to_dict(r) for r in records], "count": len(records)},
                request_id,
            )
        except Exception as exc:
            logger.exception("query_exceptions failed")
            return make_error("QUERY_EXCEPTIONS_FAILED", str(exc), request_id)

    async def query_notifications(
        self,
        equipment_name: str | None,
        notification_type: str | None,
        limit: int,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            query = NotificationQuery(
                equipment_name=equipment_name,
                notification_type=notification_type,
                time_range=TimeRange(),
            )
            records = await sdk.query_notifications(query)
            records = records[-limit:] if len(records) > limit else records
            return make_ok(
                {"records": [record_to_dict(r) for r in records], "count": len(records)},
                request_id,
            )
        except Exception as exc:
            logger.exception("query_notifications failed")
            return make_error("QUERY_NOTIFICATIONS_FAILED", str(exc), request_id)
