"""Controllers for the EDA SDK Web Application."""

from __future__ import annotations

import logging
import uuid
from typing import Any

import grpc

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


def make_ok(data: Any, request_id: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"request_id": request_id or str(uuid.uuid4()), "status": "ok", "data": data}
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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        from web.server import _sdk_registry  # type: ignore[import]

        endpoint = f"{grpc_host}:{grpc_port}"
        try:
            sdk = _sdk_registry.get_or_create(endpoint)
            # Close existing session before establishing a new one to avoid session leaks
            try:
                await sdk.disconnect(equipment_name)
            except Exception:
                pass
            await sdk.connect(equipment_name, principal_id, password)
            connections = await sdk.list_connections()
            return make_ok({"connected": True, "connections": connections}, request_id)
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
            status = sdk.get_consumer_status(equipment_name)
            return make_ok(record_to_dict(status), request_id)
        except Exception as exc:
            logger.exception("get_consumer_status failed for equipment_name=%s", equipment_name)
            return make_error("CONSUMER_STATUS_FAILED", _friendly_error(exc), request_id)


class DcpController:
    def __init__(self, get_sdk: Any) -> None:
        self._get_sdk = get_sdk

    def _require_sdk(self, request_id: str | None = None) -> tuple[EdaService | None, dict[str, Any] | None]:
        sdk = self._get_sdk()
        if sdk is None:
            return None, make_error("NOT_CONNECTED", "No active SDK instance", request_id)
        return sdk, None

    async def list_dcps(self, equipment_name: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            defined = await sdk.list_defined_plans()
            active = await sdk.list_active_plans()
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
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            plan = await sdk.define_plan(plan_name, tuple(parameters), sampling_interval_seconds)
            result = {
                "plan_id": plan.plan_id,
                "plan_name": plan.plan_name,
                "equipment_name": plan.equipment_name,
                "parameters": list(plan.parameters),
                "sampling_interval_seconds": plan.sampling_interval_seconds,
                "active": False,
            }
            if auto_activate and plan.plan_id:
                await sdk.activate_plan(plan.plan_id)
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
            plan = await sdk.get_plan_definition(plan_id)
            active_plans = await sdk.list_active_plans()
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
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            plan = await sdk.activate_plan(plan_id)
            return make_ok(
                {
                    "plan_id": plan.plan_id,
                    "plan_name": plan.plan_name,
                    "active": True,
                },
                request_id,
            )
        except Exception as exc:
            logger.exception("activate_dcp failed for plan_id=%s", plan_id)
            return make_error("ACTIVATE_DCP_FAILED", _friendly_error(exc), request_id)

    async def deactivate_dcp(
        self, equipment_name: str, plan_id: str, request_id: str | None = None
    ) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            await sdk.deactivate_plan(plan_id)
            return make_ok({"plan_id": plan_id, "active": False}, request_id)
        except Exception as exc:
            logger.exception("deactivate_dcp failed for plan_id=%s", plan_id)
            return make_error("DEACTIVATE_DCP_FAILED", _friendly_error(exc), request_id)

    async def delete_dcp(self, equipment_name: str, plan_id: str, request_id: str | None = None) -> dict[str, Any]:
        sdk, err = self._require_sdk(request_id)
        if err:
            return err
        assert sdk is not None
        try:
            await sdk.delete_plan(plan_id)
            return make_ok({"plan_id": plan_id, "deleted": True}, request_id)
        except Exception as exc:
            logger.exception("delete_dcp failed for plan_id=%s", plan_id)
            return make_error("DELETE_DCP_FAILED", _friendly_error(exc), request_id)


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
                [{"parameter_id": p.parameter_id, "name": p.name, "unit_id": p.unit_id, "type_id": p.type_id, "description": p.description} for p in params],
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
                [{"type_id": t.type_id, "category": t.category, "description": t.description} for t in types],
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
