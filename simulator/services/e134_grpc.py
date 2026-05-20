from __future__ import annotations

import queue
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import asyncio

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from simulator.config.defaults import DEFAULT_PARAMETERS
from simulator.persistence.ports import GeneratedRecord
from simulator.services.phase1 import Phase1Simulator, PlanRecord


GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e134_02_1225_pb2 as e134_pb2  # noqa: E402
import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402
import semi_e179_1225_pb2 as e179_pb2  # noqa: E402


class E134DataCollectionManagementServicer(e134_grpc.E134DataCollectionManagementServicer):
    def __init__(
        self,
        simulator: Phase1Simulator,
        run_coro: Callable,
    ) -> None:
        self._simulator = simulator
        self._run_coro = run_coro

    def DefinePlan(self, request, context):
        session_id = self._require_session(context)
        try:
            plan = self._run_coro(
                self._simulator.define_plan(
                    session_id=session_id,
                    plan_name=request.new_plan.plan_name,
                    parameters=_parameters_from_plan(request.new_plan),
                    sampling_interval_seconds=_sampling_interval_from_plan(request.new_plan),
                )
            )
            return e134_pb2.DefinePlanResponseType(plan_defined=_plan_defined(plan))
        except Exception as exc:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))

    def ActivatePlan(self, request, context):
        session_id = self._require_session(context)
        try:
            plan = self._run_coro(self._simulator.activate_plan(session_id, request.plan_id))
            consumer_endpoint = self._simulator.get_session(session_id).consumer_endpoint
            if consumer_endpoint:
                client = E134ConsumerPushClient(consumer_endpoint)
                self._run_coro(
                    self._simulator.register_consumer(
                        f"endpoint:{consumer_endpoint}", client.push, client.close
                    )
                )
            return e134_pb2.ActivatePlanResponseType(activated_plan=_plan_activated(plan))
        except KeyError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))
        except Exception as exc:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))

    def DeactivatePlan(self, request, context):
        session_id = self._require_session(context)
        self._run_coro(self._simulator.deactivate_plan(session_id, request.plan_id))
        return e134_pb2.DeactivatePlanResponseType()

    def DeletePlan(self, request, context):
        session_id = self._require_session(context)
        self._run_coro(self._simulator.delete_plan(session_id, request.plan_id))
        return e134_pb2.DeletePlanResponseType()

    def GetDefinedPlanIds(self, request, context):
        session_id = self._require_session(context)
        plan_ids = self._run_coro(self._simulator.list_defined_plans(session_id))
        return e134_pb2.GetDefinedPlanIdsResponseType(
            defined_plans=[_plan_defined(self._run_coro(self._simulator.get_plan_definition(session_id, plan_id))) for plan_id in plan_ids]
        )

    def GetActivePlanIds(self, request, context):
        session_id = self._require_session(context)
        plan_ids = self._run_coro(self._simulator.list_active_plans(session_id))
        return e134_pb2.GetActivePlanIdsResponseType(
            activated_plans=[_plan_activated(self._run_coro(self._simulator.get_plan_definition(session_id, plan_id))) for plan_id in plan_ids]
        )

    def GetPlanDefinition(self, request, context):
        session_id = self._require_session(context)
        try:
            plan = self._run_coro(self._simulator.get_plan_definition(session_id, request.plan_id))
            return e134_pb2.GetPlanDefinitionResponseType(plan_definition=_plan_definition(plan))
        except KeyError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, str(exc))

    def GetParameterValues(self, request, context):
        session_id = self._require_session(context)
        try:
            values = self._run_coro(self._simulator.get_parameter_values(session_id))
            timestamp = Timestamp()
            timestamp.GetCurrentTime()
            return e134_pb2.GetParameterValuesResponseType(
                report_time=timestamp,
                parameter_values=[_parameter_value(v, name) for name, v in values.items()],
            )
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def GetCurrentSetExceptions(self, request, context):
        session_id = self._require_session(context)
        try:
            exceptions = self._run_coro(self._simulator.get_current_set_exceptions(session_id))
            timestamp = Timestamp()
            timestamp.GetCurrentTime()
            return e134_pb2.GetCurrentSetExceptionsResponseType(
                set_exceptions=[
                    e134_pb2.SetExceptionReportType(
                        source_id=exc.get("exception_name", ""),
                        exception_name=exc.get("exception_name", ""),
                        description=exc.get("severity", "warning"),
                        exception_time=timestamp,
                        severity=3,
                    )
                    for exc in exceptions
                ]
            )
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    # ------------------------------------------------------------------
    # Stub RPCs — not yet fully implemented
    # ------------------------------------------------------------------

    def DataCollectionUsageStream(self, request_iterator, context):
        """Server-side streaming data collection — not yet implemented."""
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "DataCollectionUsageStream not implemented")

    def DataCollectionNotificationUsageStream(self, request_iterator, context):
        """Notification usage stream — not yet implemented."""
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "DataCollectionNotificationUsageStream not implemented")

    def GetCurrentDateTime(self, request, context):
        """Return equipment wall-clock time."""
        timestamp = Timestamp()
        timestamp.GetCurrentTime()
        return e134_pb2.GetCurrentDateTimeResponseType(current_date_time=timestamp)

    def GetCurrentPerformanceStatus(self, request, context):
        """Return current performance status — stub."""
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetCurrentPerformanceStatus not implemented")

    def GetObjTypeInstanceIds(self, request, context):
        """Return object type instance IDs — stub."""
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetObjTypeInstanceIds not implemented")

    def GetObjTypeAttributes(self, request, context):
        """Return object type attributes — stub."""
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetObjTypeAttributes not implemented")

    def _require_session(self, context) -> str:
        session_id = _metadata_value(context.invocation_metadata(), "session-id")
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        return session_id  # type: ignore


class E134ConsumerPushClient:
    """Push-side client that maintains a persistent gRPC stream with reconnect/backoff."""

    _SENTINEL = object()

    def __init__(self, endpoint: str) -> None:
        self._endpoint = endpoint
        self._channel = grpc.insecure_channel(endpoint)
        self._stub = e134_grpc.E134DataCollectionConsumerStub(self._channel)
        self._queue: queue.Queue = queue.Queue(maxsize=500)
        self._closed = False
        self._thread = threading.Thread(
            target=self._stream_loop, daemon=True, name="e134-consumer-push"
        )
        self._thread.start()

    def _request_generator(self):
        """Yield ConsumerDataCollectionUsageStreamRequest items from the queue."""
        while not self._closed:
            try:
                item = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue
            if item is self._SENTINEL:
                return
            record: GeneratedRecord = item
            if record.kind != "notification":
                yield _new_data_request(record)

    def _run_stream(self) -> None:
        for _ in self._stub.ConsumerDataCollectionUsageStream(self._request_generator()):
            pass

    def _stream_loop(self) -> None:
        backoff = 1.0
        max_backoff = 30.0
        while not self._closed:
            try:
                self._run_stream()
                backoff = 1.0
            except grpc.RpcError:
                if self._closed:
                    return
                time.sleep(min(backoff, max_backoff))
                backoff = min(backoff * 2, max_backoff)
            except Exception:
                if self._closed:
                    return
                time.sleep(min(backoff, max_backoff))
                backoff = min(backoff * 2, max_backoff)

    async def push(self, record: GeneratedRecord) -> None:
        if self._closed:
            return
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            pass  # drop on overflow; buffered replay handles reconnect scenarios

    def close(self) -> None:
        self._closed = True
        try:
            self._queue.put_nowait(self._SENTINEL)
        except queue.Full:
            pass
        self._channel.close()


def add_e134_management_servicer(
    server: grpc.Server,
    simulator: Phase1Simulator,
    run_coro: Callable,
) -> E134DataCollectionManagementServicer:
    servicer = E134DataCollectionManagementServicer(simulator, run_coro)
    e134_grpc.add_E134DataCollectionManagementServicer_to_server(servicer, server)
    return servicer


def _parameters_from_plan(plan) -> tuple[str, ...]:
    parameters: list[str] = []
    for request in plan.requests:
        if request.HasField("cached_data_request"):
            parameters.extend(parameter.parameter_name for parameter in request.cached_data_request.parameter_requests)
        elif request.HasField("event_request"):
            parameters.extend(parameter.parameter_name for parameter in request.event_request.parameter_requests)
    return tuple(parameters or DEFAULT_PARAMETERS)


def _sampling_interval_from_plan(plan) -> float:
    for request in plan.requests:
        if request.HasField("cached_data_request") and request.cached_data_request.collection_interval:
            return max(float(request.cached_data_request.collection_interval), 0.001)
    return max(float(plan.buffer_time_in_seconds or 1), 0.001)


def _plan_definition(plan: PlanRecord):
    return e134_pb2.DataCollectionPlanType(
        plan_name=plan.plan_name,
        plan_id=plan.plan_id,
        buffer_time_in_seconds=int(plan.sampling_interval_seconds),
        description="Phase 1 generated from SDK",
        requests=[
            e134_pb2.RequestType(
                cached_data_request=e134_pb2.CachedDataRequestType(
                    reporting_interval=1,
                    parameter_requests=[
                        e134_pb2.ParameterRequestType(source_id=plan.equipment_name, parameter_name=parameter)
                        for parameter in plan.parameters
                    ],
                )
            )
        ],
    )


def _plan_defined(plan: PlanRecord):
    timestamp = Timestamp()
    timestamp.GetCurrentTime()
    return e134_pb2.DCPDefinedType(
        plan_id=plan.plan_id,
        plan_name=plan.plan_name,
        time_defined=timestamp,
        client_id=plan.owner_session_id,
        description="Phase 1 DCP defined",
    )


def _plan_activated(plan: PlanRecord):
    timestamp = Timestamp()
    timestamp.GetCurrentTime()
    return e134_pb2.DCPActivatedType(
        plan_id=plan.plan_id,
        plan_name=plan.plan_name,
        time_activated=timestamp,
        client_id=plan.owner_session_id,
        description="Phase 1 DCP activated",
    )


def _new_data_request(record: GeneratedRecord):
    timestamp = Timestamp()
    timestamp.FromJsonString(record.equipment_time)
    new_data = e134_pb2.NewDataType(
        report_time=timestamp,
        plan_id=record.plan_id or "",
        reports=[_report(record, timestamp)],
    )
    return e134_pb2.ConsumerDataCollectionUsageStreamRequest(new_data=new_data)


def _report(record: GeneratedRecord, timestamp: Timestamp):
    if record.kind == "event":
        return e134_pb2.ReportType(
            event_report=e134_pb2.EventReportType(
                event_request_id=1,
                source_id=record.equipment_name,
                event_name=record.name,
                event_time=timestamp,
                parameter_values=[_parameter_value(record.value)],
            )
        )
    if record.kind == "exception":
        return e134_pb2.ReportType(
            exception_report=e134_pb2.ExceptionReportType(
                exception_request_id=1,
                source_id=record.equipment_name,
                exception_name=record.name,
                description=str(record.attributes.get("description", record.name)),
                exception_time=timestamp,
                severity=3,
                state=e134_pb2.SET_STATE if record.value else e134_pb2.CLEAR_STATE,
                parameter_values=[_parameter_value(record.value)],
            )
        )
    # Phase 1 convention: second element carries the parameter name as a string so
    # the consumer can identify which parameter this report corresponds to without
    # a request-ID-to-parameter mapping table.
    return e134_pb2.ReportType(
        cached_data_report=e134_pb2.CachedDataReportType(
            cached_data_request_id=record.sequence,
            report_time=timestamp,
            collection_time=timestamp,
            collection_interval=1.0,
            parameter_array_values=[
                _array_parameter_value(record.value),
                _array_parameter_value(record.name),
            ],
        )
    )


def _parameter_value(value, parameter_name: str | None = None):
    parameter_value = e179_pb2.ParameterValueType()
    if isinstance(value, bool):
        parameter_value.item_type = e179_pb2.BOOLEAN
        parameter_value.boolean_item = value
    elif isinstance(value, (int, float)):
        parameter_value.item_type = e179_pb2.F8
        parameter_value.double_item = float(value)
    else:
        parameter_value.item_type = e179_pb2.STRING
        parameter_value.string_item = str(value)
    return parameter_value


def _array_parameter_value(value):
    array_value = e179_pb2.ArrayParameterValue()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        array_value.item_type = e179_pb2.F8
        array_value.array_double_item.array_elements.append(float(value))
    elif isinstance(value, bool):
        array_value.item_type = e179_pb2.BOOLEAN
        array_value.array_bool_item.array_elements.append(value)
    else:
        array_value.item_type = e179_pb2.STRING
        array_value.array_string_item.array_elements.append(str(value))
    return array_value


def _metadata_value(metadata, key: str) -> str | None:
    for item in metadata:
        if item.key == key:
            return item.value
    return None
