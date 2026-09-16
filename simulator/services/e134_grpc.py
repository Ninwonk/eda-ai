from __future__ import annotations

import logging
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
from simulator.services.eda_simulator import Phase1Simulator, PlanRecord
from eda_sdk.security.hashing import (
    CLIENT_ID_METADATA_KEY,
    LEGACY_SESSION_ID_METADATA_KEY,
    SESSION_ID_METADATA_KEY,
    hash_identifier,
)


GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e132_02_1225_pb2_grpc as e132_session_grpc  # noqa: E402
import semi_e134_02_1225_pb2 as e134_pb2  # noqa: E402
import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402
import semi_e179_1225_pb2 as e179_pb2  # noqa: E402

logger = logging.getLogger(__name__)

# Depth of the per-consumer push queue. It absorbs bursts where the equipment
# generates records faster than the Consumer stream drains them; once it is full
# records are dropped outright, and a dropped exception record is lost for good
# because exceptions are edge-triggered (one record per set/clear transition).
# A queued record costs ~2 KB, so this bounds the buffer at roughly 40 MB. Long
# consumer outages are covered by the simulator's delivery buffer and replay,
# not by this queue.
DEFAULT_PUSH_QUEUE_SIZE = 20_000


class E134DataCollectionManagementServicer(e134_grpc.E134DataCollectionManagementServicer):
    def __init__(
        self,
        simulator: Phase1Simulator,
        run_coro: Callable,
        channel_credentials=None,
    ) -> None:
        self._simulator = simulator
        self._run_coro = run_coro
        self._channel_credentials = channel_credentials

    def DefinePlan(self, request, context):
        session_id = self._require_session(context)
        trigger_type, trigger_event_name, trigger_window = _trigger_spec_from_plan(request.new_plan)
        try:
            plan = self._run_coro(
                self._simulator.define_plan(
                    session_id=session_id,
                    plan_name=request.new_plan.plan_name,
                    parameters=_parameters_from_plan(request.new_plan, self._simulator.model),
                    sampling_interval_seconds=_sampling_interval_from_plan(request.new_plan),
                    events=_events_from_plan(request.new_plan),
                    exceptions=_exceptions_from_plan(request.new_plan),
                    trigger_type=trigger_type,
                    trigger_event_name=trigger_event_name,
                    trigger_window_seconds=trigger_window,
                )
            )
            return e134_pb2.DefinePlanResponseType(plan_defined=_plan_defined(plan, self._simulator))
        except PermissionError as exc:
            return e134_pb2.DefinePlanResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(
                    description=str(exc),
                )
            )
        except (ValueError, KeyError) as exc:
            return e134_pb2.DefinePlanResponseType(
                error=e179_pb2.ErrorType(source="E134", code=-1, description=str(exc))
            )
        except Exception as exc:
            return e134_pb2.DefinePlanResponseType(
                error=e179_pb2.ErrorType(source="E134", code=-1, description=str(exc))
            )

    def ActivatePlan(self, request, context):
        session_id = self._require_session(context)
        try:
            consumer_endpoint = self._simulator.get_session(session_id).consumer_endpoint
            if consumer_endpoint:
                # Verify Consumer is reachable via ConfirmConnection before completing activation.
                if not _probe_consumer_connection(
                    consumer_endpoint,
                    timeout=5.0,
                    channel_credentials=self._channel_credentials,
                ):
                    context.abort(
                        grpc.StatusCode.UNAVAILABLE,
                        "Consumer endpoint unreachable; ConfirmConnection failed",
                    )
                    return e134_pb2.ActivatePlanResponseType()

                plan_id = request.plan_id
                run_coro = self._run_coro
                simulator = self._simulator
                channel_credentials = self._channel_credentials

                _consumer_key = f"endpoint:{consumer_endpoint}"
                _owner_session_id = session_id
                _sim = self._simulator

                def _on_consumer_failed() -> None:
                    run_coro(simulator.auto_deactivate_plan_on_consumer_timeout(plan_id))

                def _on_consumer_suspended() -> None:
                    # Pause delivery so _publish routes records to delivery buffer;
                    # do NOT unregister (which would call client.close and kill reconnect).
                    run_coro(simulator.suspend_consumer_delivery(_consumer_key))
                    run_coro(simulator.suspend_plan_consumer(plan_id))

                def _on_consumer_resumed() -> None:
                    # Re-register to replay buffered records and resume live delivery
                    run_coro(simulator.resume_consumer_delivery(
                        _consumer_key, _session_filtered_push
                    ))
                    run_coro(simulator.resume_plan_consumer(plan_id))

                client = E134ConsumerPushClient(
                    consumer_endpoint,
                    on_failed=_on_consumer_failed,
                    on_suspended=_on_consumer_suspended,
                    on_resumed=_on_consumer_resumed,
                    channel_credentials=channel_credentials,
                    reconnect_window_seconds=simulator._reconnect_window_seconds,
                )

                async def _session_filtered_push(record: GeneratedRecord) -> None:
                    # Only deliver records whose DCP is owned by this session.
                    if record.plan_id:
                        owner = _sim.get_plan_owner_session(record.plan_id)
                        if owner is not None and owner != _owner_session_id:
                            return
                    await client.push(record)

                self._run_coro(
                    self._simulator.register_consumer(
                        _consumer_key, _session_filtered_push, client.close
                    )
                )
            plan = self._run_coro(self._simulator.activate_plan(session_id, request.plan_id))
            return e134_pb2.ActivatePlanResponseType(activated_plan=_plan_activated(plan, self._simulator))
        except PermissionError as exc:
            return e134_pb2.ActivatePlanResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(
                    description=str(exc),
                )
            )
        except KeyError as exc:
            return e134_pb2.ActivatePlanResponseType(
                no_such_plan_error=str(exc)
            )
        except Exception as exc:
            return e134_pb2.ActivatePlanResponseType(
                error=e179_pb2.ErrorType(source="E134", code=-1, description=str(exc))
            )

    def DeactivatePlan(self, request, context):
        session_id = self._require_session(context)
        try:
            self._run_coro(self._simulator.deactivate_plan(session_id, request.plan_id))
            return e134_pb2.DeactivatePlanResponseType()
        except KeyError as exc:
            return e134_pb2.DeactivatePlanResponseType(no_such_plan_error=str(exc))
        except ValueError as exc:
            return e134_pb2.DeactivatePlanResponseType(dcp_not_active_error=str(exc))
        except PermissionError as exc:
            return e134_pb2.DeactivatePlanResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=str(exc))
            )

    def DeletePlan(self, request, context):
        session_id = self._require_session(context)
        try:
            self._run_coro(self._simulator.delete_plan(session_id, request.plan_id))
            return e134_pb2.DeletePlanResponseType()
        except KeyError as exc:
            return e134_pb2.DeletePlanResponseType(no_such_plan_error=str(exc))
        except PermissionError as exc:
            return e134_pb2.DeletePlanResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=str(exc))
            )

    def GetDefinedPlanIds(self, request, context):
        session_id = self._require_session(context)
        plan_ids = self._run_coro(self._simulator.list_defined_plans(session_id))
        return e134_pb2.GetDefinedPlanIdsResponseType(
                defined_plans=[
                    _plan_defined(
                        self._run_coro(self._simulator.get_plan_definition(session_id, plan_id)),
                        self._simulator,
                    )
                    for plan_id in plan_ids
                ]
        )

    def GetActivePlanIds(self, request, context):
        session_id = self._require_session(context)
        plan_ids = self._run_coro(self._simulator.list_active_plans(session_id))
        return e134_pb2.GetActivePlanIdsResponseType(
                activated_plans=[
                    _plan_activated(
                        self._run_coro(self._simulator.get_plan_definition(session_id, plan_id)),
                        self._simulator,
                    )
                    for plan_id in plan_ids
                ]
        )

    def GetPlanDefinition(self, request, context):
        session_id = self._require_session(context)
        try:
            plan = self._run_coro(self._simulator.get_plan_definition(session_id, request.plan_id))
            return e134_pb2.GetPlanDefinitionResponseType(plan_definition=_plan_definition(plan))
        except KeyError as exc:
            return e134_pb2.GetPlanDefinitionResponseType(
                no_such_plan_error=str(exc)
            )

    def GetParameterValues(self, request, context):
        session_id = self._require_session(context)
        try:
            requested_names: tuple[str, ...] | None = None
            if hasattr(request, "parameter_requests") and request.parameter_requests:
                model = self._simulator.model
                requested_names = tuple(
                    resolved
                    for pr in request.parameter_requests
                    if pr.parameter_name
                    for resolved in (_resolve_param(pr, model),)
                    if resolved
                )
            values = self._run_coro(
                self._simulator.get_parameter_values(session_id, parameter_names=requested_names)
            )
            if requested_names is not None:
                values = {
                    name: values[name]
                    for name in requested_names
                    if name in values
                }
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
        session_id = self._require_session(context)
        try:
            self._simulator._require_session(session_id, "dcp.read")
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return
        self._run_coro(asyncio.sleep(0))
        out: queue.Queue = queue.Queue(maxsize=500)
        key = f"client-data:{session_id}"

        async def _capture(record: GeneratedRecord) -> None:
            if record.kind == "notification":
                return
            # Route only records whose DCP is owned by this session to enforce the
            # "owning E132 session / designated Consumer" routing boundary.
            if record.plan_id:
                owner = self._simulator.get_plan_owner_session(record.plan_id)
                if owner is not None and owner != session_id:
                    return
            try:
                out.put_nowait(e134_pb2.DataCollectionUsageStreamResponse(new_data=_new_data(record)))
            except queue.Full:
                pass

        self._run_coro(self._simulator.register_consumer(key, _capture))
        done = threading.Event()

        def _drain() -> None:
            try:
                for _ in request_iterator:
                    pass
            except grpc.RpcError:
                pass
            done.set()

        threading.Thread(target=_drain, daemon=True).start()
        try:
            while context.is_active() and not done.is_set():
                try:
                    yield out.get(timeout=1.0)
                except queue.Empty:
                    continue
        finally:
            self._run_coro(self._simulator.unregister_consumer(key))

    def DataCollectionNotificationUsageStream(self, request_iterator, context):
        session_id = self._require_session(context)
        try:
            self._simulator._require_session(session_id, "dcp.read")
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return
        out: queue.Queue = queue.Queue(maxsize=500)
        key = f"client-notify:{session_id}"

        async def _capture(record: GeneratedRecord) -> None:
            if record.kind != "notification":
                return
            # Notifications for a DCP (defined/activated/deactivated/deleted) are only
            # relevant to the session that owns the DCP.
            if record.plan_id:
                owner = self._simulator.get_plan_owner_session(record.plan_id)
                if owner is not None and owner != session_id:
                    return
            response = _notification_response(record)
            if response is None:
                return
            try:
                out.put_nowait(response)
            except queue.Full:
                pass

        self._run_coro(self._simulator.register_consumer(key, _capture))
        done = threading.Event()

        def _drain() -> None:
            try:
                for _ in request_iterator:
                    pass
            except grpc.RpcError:
                pass
            done.set()

        threading.Thread(target=_drain, daemon=True).start()
        try:
            while context.is_active() and not done.is_set():
                try:
                    yield out.get(timeout=1.0)
                except queue.Empty:
                    continue
        finally:
            self._run_coro(self._simulator.unregister_consumer(key))

    def GetCurrentDateTime(self, request, context):
        """Return equipment wall-clock time."""
        session_id = self._require_session(context)
        try:
            self._simulator._require_session(session_id, "data.read.current")
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
        timestamp = Timestamp()
        timestamp.GetCurrentTime()
        return e134_pb2.GetCurrentDateTimeResponseType(current_time=timestamp)

    def GetCurrentPerformanceStatus(self, request, context):
        session_id = self._require_session(context)
        try:
            active_plan_ids = self._run_coro(self._simulator.list_active_plans(session_id))
            active_plans = [
                _plan_activated(
                    self._run_coro(self._simulator.get_plan_definition(session_id, plan_id)),
                    self._simulator,
                )
                for plan_id in active_plan_ids
            ]
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return e134_pb2.GetCurrentPerformanceStatusResponseType()
        timestamp = Timestamp()
        timestamp.GetCurrentTime()
        metrics = self._run_coro(self._simulator.get_metrics())
        dcp_metrics = metrics.get("dcp", {})
        hibernated_count = int(dcp_metrics.get("hibernated", 0))
        suspended_count = int(dcp_metrics.get("suspended", 0))
        threshold = getattr(self._simulator, "_performance_threshold", 5)
        active_count = int(dcp_metrics.get("active", len(active_plans)))
        degraded = active_count > threshold or hibernated_count > 0
        description_parts = []
        if hibernated_count > 0:
            description_parts.append(f"{hibernated_count} plans hibernated")
        if suspended_count > 0:
            description_parts.append(f"{suspended_count} consumer(s) suspended")
        if active_count > threshold:
            description_parts.append(f"active plan count {active_count} exceeds threshold {threshold}")
        description = "; ".join(description_parts) if description_parts else "Nominal"
        affected = []
        if degraded:
            affected = [
                e134_pb2.AffectedSystemType(
                    equipment_component="E134DataCollection",
                    description=description,
                )
            ]
        return e134_pb2.GetCurrentPerformanceStatusResponseType(
            status=e134_pb2.PerformanceStatusType(
                time_last_evaluated=timestamp,
                is_below_threshold=degraded,
                description=description,
                active_plans=active_plans,
                affected_systems=affected,
            )
        )

    def GetObjTypeInstanceIds(self, request, context):
        session_id = self._require_session(context)
        try:
            self._simulator._require_session(session_id, "objtype.read")
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
        results = []
        modules = [m["module_id"] for m in self._simulator.model.modules]
        for obj_type in request.obj_types:
            requested = obj_type.obj_type_id.lower()
            if requested in {"module", "subsystem", "equipmentnode", "equipment_node"}:
                results.append(
                    e134_pb2.ObjTypeResultType(
                        source_id=obj_type.source_id or self._simulator.model.equipment_name,
                        obj_type_id=obj_type.obj_type_id,
                        obj_type_instances=e134_pb2.ArrayObjTypeInstanceType(instance_ids=modules),
                    )
                )
            else:
                results.append(
                    e134_pb2.ObjTypeResultType(
                        source_id=obj_type.source_id,
                        obj_type_id=obj_type.obj_type_id,
                        obj_type_request_error=e134_pb2.ObjTypeRequestErrorType(invalid_obj_type=True),
                    )
                )
        return e134_pb2.GetObjTypeInstanceIdsResponseType(obj_type_results=results)

    def GetObjTypeAttributes(self, request, context):
        session_id = self._require_session(context)
        try:
            self._simulator._require_session(session_id, "objtype.read")
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
        descriptions = {m["module_id"]: m.get("description", "") for m in self._simulator.model.modules}
        values = []
        attr_ids = list(request.attr_ids) or ["description"]
        for obj_id in request.obj_ids:
            attr_data = []
            for attr_id in attr_ids:
                value = descriptions.get(obj_id, "") if attr_id in {"description", "Description"} else obj_id
                attr_data.append(
                    e134_pb2.AttributeDataType(
                        attribute_id=attr_id,
                        attribute_value=_parameter_value(value),
                    )
                )
            values.append(e134_pb2.ObjectAttributeValueType(obj_id=obj_id, attr_data_list=attr_data))
        return e134_pb2.GetObjTypeAttributesResponseType(
            obj_type_attribute_result=e134_pb2.ObjTypeAttributeResultType(
                source_id=request.obj_type.source_id or self._simulator.model.equipment_name,
                obj_type_id=request.obj_type.obj_type_id,
                obj_type_attributes=e134_pb2.ArrayObjTypeAttributeType(obj_attribute_values=values),
            )
        )

    def _require_session(self, context) -> str:
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        return session_id  # type: ignore


class E134ConsumerPushClient:
    """Push-side client that maintains a persistent gRPC stream with reconnect/backoff."""

    _SENTINEL = object()
    # After this many consecutive stream failures the plan is marked failed.
    _FAIL_AFTER_FAILURES = 3

    def __init__(
        self,
        endpoint: str,
        on_failed: Callable[[], None] | None = None,
        on_suspended: Callable[[], None] | None = None,
        on_resumed: Callable[[], None] | None = None,
        channel_credentials=None,
        reconnect_window_seconds: float = 300.0,
        queue_size: int = DEFAULT_PUSH_QUEUE_SIZE,
    ) -> None:
        self._endpoint = endpoint
        if channel_credentials is not None:
            self._channel = grpc.secure_channel(endpoint, channel_credentials)
        else:
            self._channel = grpc.insecure_channel(endpoint)
        self._stub = e134_grpc.E134DataCollectionConsumerStub(self._channel)
        self._queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self._dropped_records = 0
        self._closed = False
        self._on_failed = on_failed
        self._on_suspended = on_suspended
        self._on_resumed = on_resumed
        self._reconnect_window_seconds = reconnect_window_seconds
        self._suspended = False
        self._suspension_started_at: float | None = None
        self._suspended_notified = False
        self._consecutive_failures = 0
        self._failed_notified = False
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

    def _notify_failed(self) -> None:
        if not self._failed_notified and self._on_failed is not None:
            self._failed_notified = True
            try:
                self._on_failed()
            except Exception:
                pass

    def _notify_suspended(self) -> None:
        if not self._suspended_notified and self._on_suspended is not None:
            self._suspended_notified = True
            self._suspended = True
            self._suspension_started_at = time.monotonic()
            try:
                self._on_suspended()
            except Exception:
                pass

    def _notify_resumed(self) -> None:
        if self._suspended and self._on_resumed is not None:
            self._suspended = False
            self._suspension_started_at = None
            self._suspended_notified = False
            try:
                self._on_resumed()
            except Exception:
                pass

    def _check_reconnect_window_exceeded(self) -> bool:
        if self._suspension_started_at is None:
            return False
        return (time.monotonic() - self._suspension_started_at) > self._reconnect_window_seconds

    def _stream_loop(self) -> None:
        backoff = 1.0
        max_backoff = 30.0
        while not self._closed:
            try:
                self._run_stream()
                # Successful stream — reset all failure state
                backoff = 1.0
                self._consecutive_failures = 0
                self._failed_notified = False
                self._notify_resumed()
            except grpc.RpcError:
                if self._closed:
                    return
                self._consecutive_failures += 1
                if self._consecutive_failures >= 1:
                    self._notify_suspended()
                if self._check_reconnect_window_exceeded():
                    self._notify_failed()
                    return
                time.sleep(min(backoff, max_backoff))
                backoff = min(backoff * 2, max_backoff)
            except Exception:
                if self._closed:
                    return
                self._consecutive_failures += 1
                if self._consecutive_failures >= 1:
                    self._notify_suspended()
                if self._check_reconnect_window_exceeded():
                    self._notify_failed()
                    return
                time.sleep(min(backoff, max_backoff))
                backoff = min(backoff * 2, max_backoff)

    @property
    def dropped_records(self) -> int:
        """Records discarded because the push queue was full."""
        return self._dropped_records

    async def push(self, record: GeneratedRecord) -> None:
        if self._closed:
            return
        try:
            self._queue.put_nowait(record)
        except queue.Full:
            # Drop on overflow; buffered replay handles reconnect scenarios.
            # Log the first drop and then every 1000th so a saturated consumer
            # is visible instead of silently losing records.
            self._dropped_records += 1
            if self._dropped_records == 1 or self._dropped_records % 1000 == 0:
                logger.warning(
                    "Consumer push queue full for %s; dropped %d record(s) so far "
                    "(latest: kind=%s name=%s)",
                    self._endpoint,
                    self._dropped_records,
                    record.kind,
                    record.name,
                )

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
    channel_credentials=None,
) -> E134DataCollectionManagementServicer:
    servicer = E134DataCollectionManagementServicer(simulator, run_coro, channel_credentials)
    e134_grpc.add_E134DataCollectionManagementServicer_to_server(servicer, server)
    return servicer


def _probe_consumer_connection(endpoint: str, timeout: float = 5.0, channel_credentials=None) -> bool:
    """Call ConfirmConnection on the Consumer to verify reachability before activation."""
    if channel_credentials is not None:
        channel = grpc.secure_channel(endpoint, channel_credentials)
    else:
        channel = grpc.insecure_channel(endpoint)
    try:
        stub = e132_session_grpc.E132SessionConsumerStub(channel)
        stub.ConfirmConnection(e132_pb2.ConfirmConnectionRequestType(), timeout=timeout)
        return True
    except grpc.RpcError:
        return False
    finally:
        channel.close()


def _parameters_from_plan(plan, model=None) -> tuple[str, ...]:
    """Extract cyclical sampling parameter names from a DCP plan definition.

    Per SEMI E134, only ``CachedDataRequestType.parameter_requests`` describes
    cyclical sampling. ``EventRequestType.parameter_requests`` is the
    snapshot-on-event payload (delivered as part of the EventReport, not as a
    cyclical signal) and ``TraceRequestType.parameter_requests`` is a
    trigger-bounded burst sampling — neither is treated as cyclical here.
    ``ExceptionRequestType`` has no parameter sub-collection at all.

    Returns an empty tuple when the plan does not cyclically sample anything
    (e.g. event/exception-only plans, valid per E134).
    """
    parameters: list[str] = []
    for request in plan.requests:
        if request.HasField("cached_data_request"):
            for p in request.cached_data_request.parameter_requests:
                parameters.append(_resolve_param(p, model))
    return tuple(dict.fromkeys(n for n in parameters if n))


def _resolve_param(param_req, model) -> str:
    """Resolve a ParameterRequestType to a canonical parameter name."""
    name = param_req.parameter_name
    if not name:
        return ""
    if model is None:
        return name
    source_id = param_req.source_id if hasattr(param_req, "source_id") else ""
    resolved = model.resolve_qualified_parameter(source_id, name)
    return resolved if resolved is not None else name


def _trigger_spec_from_plan(plan) -> tuple[str, str, float]:
    """Extract trigger type, trigger event name, and window from a DataCollectionPlanType.

    Returns (trigger_type, trigger_event_name, trigger_window_seconds).
    trigger_type is one of: "time_frequency", "event_based", "composite".

    Only ``trace_request.start_on.event_triggers`` makes a plan event-driven.
    A bare ``event_request`` is a *subscription* — "report this event to me" —
    not a trigger. Treating it as one made every plan that subscribed to events
    fire on each of them, including the ones the plan's own generator emits,
    which turns the generator loop into an unbounded self-retriggering spin.
    """
    event_triggers: list[str] = []
    has_time_component = False

    for request in plan.requests:
        if request.HasField("cached_data_request"):
            has_time_component = True
        elif request.HasField("trace_request"):
            tr = request.trace_request
            has_time_component = True
            for sel in tr.start_on:
                if sel.HasField("event_triggers") and sel.event_triggers.event_name:
                    event_triggers.append(sel.event_triggers.event_name)

    if event_triggers and has_time_component:
        return "composite", event_triggers[0], 0.0
    if event_triggers:
        window = float(plan.buffer_time_in_seconds or 0)
        return "event_based", event_triggers[0], window
    return "time_frequency", "", 0.0


def _events_from_plan(plan) -> tuple[str, ...]:
    events: list[str] = []
    for request in plan.requests:
        if request.HasField("event_request") and request.event_request.event_name:
            events.append(request.event_request.event_name)
    return tuple(dict.fromkeys(events))


def _exceptions_from_plan(plan) -> tuple[str, ...]:
    exceptions: list[str] = []
    for request in plan.requests:
        if request.HasField("exception_request") and request.exception_request.exception_name:
            exceptions.append(request.exception_request.exception_name)
    return tuple(dict.fromkeys(exceptions))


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


def _plan_client_id_hash(plan: PlanRecord, simulator: Phase1Simulator) -> str:
    try:
        return hash_identifier(simulator.get_session(plan.owner_session_id).principal_id)
    except PermissionError:
        return ""


def _plan_defined(plan: PlanRecord, simulator: Phase1Simulator):
    timestamp = Timestamp()
    timestamp.GetCurrentTime()
    return e134_pb2.DCPDefinedType(
        plan_id=plan.plan_id,
        plan_name=plan.plan_name,
        time_defined=timestamp,
        client_id_hash=_plan_client_id_hash(plan, simulator),
        description="Phase 1 DCP defined",
    )


def _plan_activated(plan: PlanRecord, simulator: Phase1Simulator):
    timestamp = Timestamp()
    timestamp.GetCurrentTime()
    return e134_pb2.DCPActivatedType(
        plan_id=plan.plan_id,
        plan_name=plan.plan_name,
        time_activated=timestamp,
        client_id_hash=_plan_client_id_hash(plan, simulator),
        description="Phase 1 DCP activated",
    )


def _new_data_request(record: GeneratedRecord):
    return e134_pb2.ConsumerDataCollectionUsageStreamRequest(new_data=_new_data(record))


def _new_data(record: GeneratedRecord):
    timestamp = Timestamp()
    timestamp.FromJsonString(record.equipment_time)
    return e134_pb2.NewDataType(
        report_time=timestamp,
        plan_id=record.plan_id or "",
        reports=[_report(record, timestamp)],
    )


def _notification_response(record: GeneratedRecord):
    timestamp = Timestamp()
    timestamp.FromJsonString(record.equipment_time)
    if record.name == "DCPDefined":
        return e134_pb2.DataCollectionNotificationUsageStreamResponse(
            dcp_defined_notification=e134_pb2.DCPDefinedType(
                plan_id=record.plan_id or "",
                plan_name=str(record.value or record.attributes.get("plan_name", "")),
                time_defined=timestamp,
                client_id_hash=str(record.attributes.get("client_id_hash", "")),
                description="DCP defined",
            )
        )
    if record.name == "DCPActivated":
        return e134_pb2.DataCollectionNotificationUsageStreamResponse(
            dcp_activation_notification=e134_pb2.DCPActivationType(
                activation_notices=[
                    e134_pb2.DCPActivatedType(
                        plan_id=record.plan_id or "",
                        plan_name=str(record.value or record.attributes.get("plan_name", "")),
                        time_activated=timestamp,
                        client_id_hash=str(record.attributes.get("client_id_hash", "")),
                        description="DCP activated",
                    )
                ]
            )
        )
    if record.name == "DCPDeactivated":
        return e134_pb2.DataCollectionNotificationUsageStreamResponse(
            dcp_deactivation_notification=e134_pb2.DCPDeactivationType(
                deactivation_notice=[
                    e134_pb2.DCPDeactivatedType(
                        plan_id=record.plan_id or "",
                        time_deactivated=timestamp,
                        client_id_hash=str(record.attributes.get("client_id_hash", "")),
                        reason="deactivated",
                    )
                ]
            )
        )
    if record.name == "DCPDeleted":
        return e134_pb2.DataCollectionNotificationUsageStreamResponse(
            dcp_deleted_notification=e134_pb2.DCPDeletedType(
                plan_id=record.plan_id or "",
                time_deleted=timestamp,
                client_id_hash=str(record.attributes.get("client_id_hash", "")),
            )
        )
    if record.name == "DCPHibernated":
        timestamp = Timestamp()
        timestamp.GetCurrentTime()
        return e134_pb2.DataCollectionNotificationUsageStreamResponse(
            dcp_hibernation_notification=e134_pb2.DCPHibernationType(
                hibernating_plans=[
                    e134_pb2.DCPHibernatedType(
                        plan_id=record.plan_id or "",
                        time_hibernated=timestamp,
                    )
                ]
            )
        )
    return None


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
        array_value.array_double_item.array_elements.extend([float(value)] * 16)
    elif isinstance(value, bool):
        array_value.item_type = e179_pb2.BOOLEAN
        array_value.array_bool_item.array_elements.extend([value] * 16)
    else:
        array_value.item_type = e179_pb2.STRING
        array_value.array_string_item.array_elements.extend([str(value)] * 16)
    return array_value


def _metadata_value(metadata, key: str) -> str | None:
    normalized_key = key.lower()
    for item in metadata:
        if item.key.lower() == normalized_key:
            return item.value
    return None


def _session_id_from_metadata(simulator: Phase1Simulator, metadata) -> str | None:
    return simulator.resolve_session_reference(
        session_id=_metadata_value(metadata, LEGACY_SESSION_ID_METADATA_KEY),
        session_id_hash=_metadata_value(metadata, SESSION_ID_METADATA_KEY),
        client_id_hash=_metadata_value(metadata, CLIENT_ID_METADATA_KEY),
    )
