from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any, TYPE_CHECKING

import grpc

from eda_sdk.models.records import PlanDefinition
from eda_sdk.security.hashing import build_session_metadata


logger = logging.getLogger(__name__)

GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e134_02_1225_pb2 as e134_pb2  # noqa: E402
import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402


class _SemiStructuredRpcError(grpc.RpcError):
    """Raised when a SEMI gRPC response carries a structured error field instead of a transport error."""

    def __init__(self, status_code: grpc.StatusCode, details: str) -> None:
        super().__init__(details)
        self._code = status_code
        self._details = details

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


def _raise_if_response_error(response: Any, response_name: str = "") -> None:
    """Check a SEMI E134 response for structured error fields and raise if present."""
    which = response.WhichOneof("error_information")
    if which is None:
        return
    if which == "unauthorized_operation_error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.PERMISSION_DENIED,
            response.unauthorized_operation_error.description or "unauthorized operation",
        )
    if which == "error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            response.error.description or f"error in {response_name}",
        )
    if which == "no_such_plan_error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.NOT_FOUND,
            response.no_such_plan_error or "plan not found",
        )
    if which == "invalid_plan_error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.INVALID_ARGUMENT,
            f"invalid plan in {response_name}",
        )
    if which == "dcp_not_active_error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.FAILED_PRECONDITION,
            response.dcp_not_active_error or "DCP is not active",
        )
    if which == "dcp_is_active_error":
        raise _SemiStructuredRpcError(
            grpc.StatusCode.FAILED_PRECONDITION,
            response.dcp_is_active_error or "DCP is still active",
        )


def _parameter_value_item(parameter_value: Any) -> Any:
    which = parameter_value.WhichOneof("value")
    if which is None:
        return None
    if which in {
        "float_item",
        "double_item",
        "sint32_item",
        "sint64_item",
        "uint32_item",
        "uint64_item",
        "string_item",
        "boolean_item",
        "bytes_item",
        "fixed32_item",
        "fixed64_item",
        "sfixed32_item",
        "sfixed64_item",
    }:
        return getattr(parameter_value, which)
    if which == "date_time_item":
        return parameter_value.date_time_item.ToDatetime(tzinfo=timezone.utc)
    if which == "no_value_item":
        return None
    return getattr(parameter_value, which)


@dataclass
class E134GrpcClient:
    endpoint: str
    session_id: str
    client_id: str = ""
    tls_enabled: bool = False
    tls_mtls: bool = False
    tls_ca_cert: str | None = None
    tls_client_cert: str | None = None
    tls_client_key: str | None = None
    tls_server_name: str | None = None
    include_legacy_session_id_metadata: bool = False

    def __post_init__(self) -> None:
        from eda_sdk.client.e132_grpc_client import _make_channel
        self._channel = _make_channel(
            self.endpoint,
            tls_enabled=self.tls_enabled,
            tls_mtls=self.tls_mtls,
            ca_cert=self.tls_ca_cert,
            client_cert=self.tls_client_cert,
            client_key=self.tls_client_key,
            server_name=self.tls_server_name,
        )
        self._stub = e134_grpc.E134DataCollectionManagementStub(self._channel)

    def define_plan(
        self,
        equipment_name: str,
        plan_name: str,
        parameters: tuple[str, ...],
        sampling_interval_seconds: float,
        events: tuple[str, ...] = (),
        exceptions: tuple[str, ...] = (),
    ) -> PlanDefinition:
        requests: list[Any] = []
        if parameters:
            requests.append(
                e134_pb2.RequestType(
                    cached_data_request=e134_pb2.CachedDataRequestType(
                        cached_data_request_id=1,
                        collection_interval=float(sampling_interval_seconds),
                        collection_count=1,
                        reporting_interval=1,
                        is_cyclical=True,
                        parameter_requests=[
                            e134_pb2.ParameterRequestType(
                                source_id=equipment_name,
                                parameter_name=parameter,
                            )
                            for parameter in parameters
                        ],
                    )
                )
            )
        for idx, event_name in enumerate(events, start=1):
            requests.append(
                e134_pb2.RequestType(
                    event_request=e134_pb2.EventRequestType(
                        event_request_id=idx,
                        source_id=equipment_name,
                        event_name=event_name,
                    )
                )
            )
        for idx, exception_name in enumerate(exceptions, start=1):
            requests.append(
                e134_pb2.RequestType(
                    exception_request=e134_pb2.ExceptionRequestType(
                        exception_request_id=idx,
                        source_id=equipment_name,
                        exception_name=exception_name,
                    )
                )
            )
        response = self._stub.DefinePlan(
            e134_pb2.DefinePlanRequestType(
                new_plan=e134_pb2.DataCollectionPlanType(
                    plan_name=plan_name,
                    buffer_time_in_seconds=max(int(sampling_interval_seconds), 1),
                    requests=requests,
                )
            ),
            metadata=self._metadata(),
        )
        _raise_if_response_error(response, "DefinePlan")
        return PlanDefinition(
            plan_id=response.plan_defined.plan_id,
            plan_name=response.plan_defined.plan_name,
            equipment_name=equipment_name,
            parameters=parameters,
            sampling_interval_seconds=sampling_interval_seconds,
            events=events,
            exceptions=exceptions,
        )

    def activate_plan(
        self,
        plan_id: str,
        equipment_name: str,
        plan_name: str,
        parameters: tuple[str, ...],
        events: tuple[str, ...] = (),
        exceptions: tuple[str, ...] = (),
    ) -> PlanDefinition:
        response = self._stub.ActivatePlan(
            e134_pb2.ActivatePlanRequestType(plan_id=plan_id),
            metadata=self._metadata(),
        )
        _raise_if_response_error(response, "ActivatePlan")
        return PlanDefinition(
            plan_id=response.activated_plan.plan_id,
            plan_name=response.activated_plan.plan_name or plan_name,
            equipment_name=equipment_name,
            parameters=parameters,
            sampling_interval_seconds=1.0,
            events=events,
            exceptions=exceptions,
        )

    def deactivate_plan(self, plan_id: str) -> None:
        response = self._stub.DeactivatePlan(
            e134_pb2.DeactivatePlanRequestType(plan_id=plan_id), metadata=self._metadata()
        )
        _raise_if_response_error(response, "DeactivatePlan")

    def delete_plan(self, plan_id: str) -> None:
        response = self._stub.DeletePlan(
            e134_pb2.DeletePlanRequestType(plan_id=plan_id), metadata=self._metadata()
        )
        _raise_if_response_error(response, "DeletePlan")

    def list_defined_plans(self) -> list[str]:
        response = self._stub.GetDefinedPlanIds(e134_pb2.GetDefinedPlanIdsRequestType(), metadata=self._metadata())
        return [plan.plan_id for plan in response.defined_plans]

    def list_active_plans(self) -> list[str]:
        response = self._stub.GetActivePlanIds(e134_pb2.GetActivePlanIdsRequestType(), metadata=self._metadata())
        return [plan.plan_id for plan in response.activated_plans]

    def get_plan_definition(self, plan_id: str, equipment_name: str) -> PlanDefinition:
        response = self._stub.GetPlanDefinition(
            e134_pb2.GetPlanDefinitionRequestType(plan_id=plan_id),
            metadata=self._metadata(),
        )
        plan = response.plan_definition
        parameters: list[str] = []
        events: list[str] = []
        exceptions: list[str] = []
        for request in plan.requests:
            if request.HasField("cached_data_request"):
                parameters.extend(parameter.parameter_name for parameter in request.cached_data_request.parameter_requests)
            elif request.HasField("event_request"):
                if request.event_request.event_name:
                    events.append(request.event_request.event_name)
            elif request.HasField("exception_request"):
                if request.exception_request.exception_name:
                    exceptions.append(request.exception_request.exception_name)
        return PlanDefinition(
            plan_id=plan.plan_id,
            plan_name=plan.plan_name,
            equipment_name=equipment_name,
            parameters=tuple(parameters),
            sampling_interval_seconds=float(plan.buffer_time_in_seconds or 1),
            events=tuple(events),
            exceptions=tuple(exceptions),
        )

    def close(self) -> None:
        self._channel.close()

    def _metadata(self) -> tuple[tuple[str, str], ...]:
        return build_session_metadata(
            self.session_id,
            self.client_id,
            include_legacy_session_id=self.include_legacy_session_id_metadata,
        )

    # ------------------------------------------------------------------
    # Live equipment state RPCs (E134 §7.x)
    # ------------------------------------------------------------------

    def get_parameter_values(
        self,
        equipment_name: str,
        param_names: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Call ``GetParameterValues`` and return a list of ``{name, value, unit}`` dicts.

        Returns an empty list when the RPC is unimplemented or fails, so callers
        can fall back to the history store gracefully.
        """
        requests = []
        if param_names:
            requests = [
                e134_pb2.ParameterRequestType(
                    source_id=equipment_name,
                    parameter_name=name,
                )
                for name in param_names
            ]
        else:
            requests = [
                e134_pb2.ParameterRequestType(source_id=equipment_name, parameter_name="")
            ]
        try:
            response = self._stub.GetParameterValues(
                e134_pb2.GetParameterValuesRequestType(parameter_requests=requests),
                metadata=self._metadata(),
            )
        except grpc.RpcError as exc:
            if exc.code() in (grpc.StatusCode.UNIMPLEMENTED, grpc.StatusCode.UNAVAILABLE):
                logger.debug("GetParameterValues not available for %s: %s", equipment_name, exc.details())
                return []
            raise
        response_names = param_names or ["" for _ in response.parameter_values]
        results: list[dict[str, Any]] = []
        for name, pv in zip(response_names, response.parameter_values):
            results.append(
                {
                    "name": name,
                    "value": _parameter_value_item(pv),
                    "unit": "",
                }
            )
        return results

    def get_current_performance_status(self) -> dict[str, Any] | None:
        """Call ``GetCurrentPerformanceStatus`` and return a parsed dict.

        Returns ``None`` when the RPC is unimplemented (e.g. simulator stub).
        """
        try:
            response = self._stub.GetCurrentPerformanceStatus(
                e134_pb2.GetCurrentPerformanceStatusRequestType(),
                metadata=self._metadata(),
            )
        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.UNIMPLEMENTED:
                logger.debug("GetCurrentPerformanceStatus not implemented on equipment")
                return None
            raise
        status = response.status
        active_plans = [p.plan_id for p in status.active_plans]
        active_jobs = [{"job_id": j.job_id, "job_type": j.job_type} for j in status.active_jobs]
        affected_systems = [
            {"component": s.equipment_component, "description": s.description}
            for s in status.affected_systems
        ]
        return {
            "is_below_threshold": status.is_below_threshold,
            "description": status.description,
            "active_plans": active_plans,
            "active_jobs": active_jobs,
            "affected_systems": affected_systems,
        }

    def get_current_datetime(self) -> datetime | None:
        """Call ``GetCurrentDateTime`` and return the equipment clock as a UTC datetime.

        Returns ``None`` when the RPC is unimplemented.
        """
        try:
            response = self._stub.GetCurrentDateTime(
                e134_pb2.GetCurrentDateTimeRequestType(),
                metadata=self._metadata(),
            )
        except grpc.RpcError as exc:
            if exc.code() == grpc.StatusCode.UNIMPLEMENTED:
                logger.debug("GetCurrentDateTime not implemented on equipment")
                return None
            raise
        ts = response.current_time
        if ts is None or (ts.seconds == 0 and ts.nanos == 0):
            return None
        return ts.ToDatetime(tzinfo=timezone.utc)
