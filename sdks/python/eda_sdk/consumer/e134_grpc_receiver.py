from __future__ import annotations

import asyncio
import logging
import sys
import threading
from concurrent import futures
from datetime import datetime, timezone
from pathlib import Path

import hashlib

import grpc

from eda_sdk.models.wire import GeneratedRecord
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.security.hashing import hash_identifier


logger = logging.getLogger(__name__)

GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e132_02_1225_pb2_grpc as e132_grpc  # noqa: E402
import semi_e125_02_1225_pb2_grpc as e125_grpc  # noqa: E402
import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402


class E134ConsumerServicer(e134_grpc.E134DataCollectionConsumerServicer):
    """Handles E134 Consumer streams for a single equipment connection."""

    def __init__(
        self,
        consumer: EdaConsumer,
        run_coro,
        equipment_name: str,
        connection_registry=None,
        expected_peer_identity: str | None = None,
    ) -> None:
        self._consumer = consumer
        self._run_coro = run_coro
        self._equipment_name = equipment_name
        self._connection_registry = connection_registry
        self._expected_peer_identity = expected_peer_identity

    def _validate_stream_identity(self, context) -> bool:
        """Validate TLS peer identity and connection registry for data streams.

        Returns True if validation passes; aborts context and returns False otherwise.
        """
        # Check connection registry state
        if self._connection_registry is not None:
            from eda_sdk.models.connection import ConnectionState
            state = self._connection_registry.get_state(self._equipment_name)
            if state not in (
                ConnectionState.ESTABLISHED,
                ConnectionState.RECONCILING,
                ConnectionState.DEGRADED_READ_ONLY,
            ):
                logger.warning(
                    "E134 stream rejected for equipment '%s': "
                    "connection state is %s",
                    self._equipment_name,
                    state,
                )
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"Connection not established for equipment '{self._equipment_name}'",
                )
                return False

        # Validate TLS peer identity
        if self._expected_peer_identity is not None:
            auth_context = context.auth_context()
            peer_identities = _peer_identities(auth_context)
            if self._expected_peer_identity not in peer_identities:
                logger.warning(
                    "E134 stream rejected for equipment '%s': peer identities %s "
                    "do not include expected identity %r",
                    self._equipment_name,
                    sorted(peer_identities),
                    self._expected_peer_identity,
                )
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"Unexpected equipment TLS identity for '{self._equipment_name}'",
                )
                return False
        return True

    def ConsumerDataCollectionUsageStream(self, request_iterator, context):
        """Receive DCRs, events, and exceptions pushed by the equipment."""
        if not self._validate_stream_identity(context):
            return iter(())
        for request in request_iterator:
            if request.HasField("new_data"):
                plan_parameters = self._consumer.plan_parameters(
                    self._equipment_name,
                    request.new_data.plan_id,
                )
                for record in _generated_records_from_new_data(
                    request.new_data,
                    self._equipment_name,
                    plan_parameters=plan_parameters,
                ):
                    receive_coro = self._consumer.receive(record)
                    try:
                        self._run_coro(receive_coro)
                    except Exception as exc:
                        receive_coro.close()
                        logger.debug("Consumer receive stopped for %s: %s", self._equipment_name, exc)
                        return iter(())
        return iter(())

    def ConsumerDataCollectionNotificationUsageStream(self, request_iterator, context):
        """Receive DCP lifecycle notifications pushed by the equipment.

        Notifications (plan activated/deactivated/deleted/hibernated, performance
        warnings) are routed to the consumer store as ``notification`` records.
        """
        if not self._validate_stream_identity(context):
            return iter(())
        for request in request_iterator:
            record = _notification_record_from_stream_request(request, self._equipment_name)
            if record is not None:
                receive_coro = self._consumer.receive(record)
                try:
                    self._run_coro(receive_coro)
                except Exception as exc:
                    receive_coro.close()
                    logger.debug("Consumer notification receive stopped for %s: %s", self._equipment_name, exc)
                    return iter(())
        return iter(())


class E132SessionConsumerServicer(e132_grpc.E132SessionConsumerServicer):
    """Handles E132 session consumer RPCs:

    * ``ConfirmConnection`` — unary call from the equipment to verify the
      Consumer endpoint is reachable after session establishment.
    * ``ConsumerSessionUsageStream`` — bidirectional stream; equipment sends
      session pings and notifications, Consumer sends ping answers.
    """

    def __init__(
        self,
        equipment_name: str,
        client_id: str = "",
        connection_registry=None,
        expected_peer_identity: str | None = None,
    ) -> None:
        self._equipment_name = equipment_name
        self._client_id = client_id
        self._connection_registry = connection_registry
        self._expected_peer_identity = expected_peer_identity

    def ConfirmConnection(self, request, context):
        """Acknowledge the equipment's reachability check.

        E132.2 §6.4: the payload is empty; identity is validated from the
        gRPC channel (TLS) and the local connection registry, not from the
        request body.
        """
        # Validate against connection registry when available
        if self._connection_registry is not None:
            from eda_sdk.models.connection import ConnectionState
            state = self._connection_registry.get_state(self._equipment_name)
            if state not in (
                ConnectionState.CONNECTING,
                ConnectionState.ESTABLISHED,
                ConnectionState.RECONCILING,
            ):
                logger.warning(
                    "ConfirmConnection rejected for equipment '%s': "
                    "connection state is %s",
                    self._equipment_name,
                    state,
                )
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"Connection not expected for equipment '{self._equipment_name}'",
                )

        auth_context = context.auth_context()
        if self._expected_peer_identity is not None:
            peer_identities = _peer_identities(auth_context)
            if self._expected_peer_identity not in peer_identities:
                logger.warning(
                    "ConfirmConnection rejected for equipment '%s': peer identities %s "
                    "do not include expected identity %r",
                    self._equipment_name,
                    sorted(peer_identities),
                    self._expected_peer_identity,
                )
                context.abort(
                    grpc.StatusCode.PERMISSION_DENIED,
                    f"Unexpected equipment TLS identity for '{self._equipment_name}'",
                )

        logger.info(
            "ConfirmConnection accepted for equipment '%s'", self._equipment_name
        )
        if self._connection_registry is not None:
            from eda_sdk.models.connection import ConnectionState
            self._connection_registry.update_state(
                self._equipment_name,
                ConnectionState.ESTABLISHED,
            )
        return e132_pb2.ConfirmConnectionResponseType()

    def ConsumerSessionUsageStream(self, request_iterator, context):
        """Respond to session pings and handle session lifecycle events."""
        for request in request_iterator:
            if request.HasField("session_ping_query_to_receiver"):
                # Respond with a SessionPingAnswerType so equipment knows we are alive
                yield e132_pb2.ConsumerSessionUsageStreamResponse(
                    session_ping_answer_from_receiver=e132_pb2.SessionPingAnswerType(
                        client_id_hash=hash_identifier(
                            self._client_id or self._equipment_name
                        )
                    )
                )
            elif request.HasField("session_closed_notification"):
                logger.info(
                    "SessionClosedNotification received on ConsumerSessionUsageStream "
                    "for equipment '%s'",
                    self._equipment_name,
                )


class E125EquipmentMetadataConsumerServicer(
    e125_grpc.E125EquipmentMetadataConsumerServicer
):
    """Receives E125 metadata revision notifications from equipment."""

    def __init__(self, equipment_name: str, consumer: EdaConsumer, run_coro) -> None:
        self._equipment_name = equipment_name
        self._consumer = consumer
        self._run_coro = run_coro

    def ConsumerEquipmentMetadataNotificationUsageStream(
        self, request_iterator, context
    ):
        for request in request_iterator:
            if request.HasField("metadata_revised_notification"):
                notification = request.metadata_revised_notification
                record = _metadata_revision_record(notification, self._equipment_name)
                self._run_coro(self._consumer.receive(record))
                logger.info(
                    "Metadata revision notification for equipment '%s': %s",
                    self._equipment_name,
                    notification.metadata_fingerprint,
                )
        return iter(())


class E134ConsumerGrpcServer:
    def __init__(
        self,
        consumer: EdaConsumer,
        host: str = "127.0.0.1",
        port: int = 0,
        equipment_name: str = "",
        client_id: str = "",
        tls_enabled: bool = False,
        tls_mtls: bool = False,
        tls_ca_cert: str | None = None,
        tls_server_cert: str | None = None,
        tls_server_key: str | None = None,
        connection_registry=None,
        expected_peer_identity: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self._tls_enabled = tls_enabled or tls_mtls
        self._equipment_name = equipment_name
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(
            target=self._run_loop, name="phase1-e134-consumer", daemon=True
        )
        self._loop_thread.start()
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

        if self._tls_enabled:
            # Load server credentials for TLS/mTLS
            server_key = open(tls_server_key, "rb").read() if tls_server_key else None
            server_cert = open(tls_server_cert, "rb").read() if tls_server_cert else None
            root_certs = open(tls_ca_cert, "rb").read() if tls_ca_cert else None
            if server_key is None or server_cert is None:
                raise RuntimeError(
                    "Consumer TLS requires tls_server_key and tls_server_cert"
                )
            require_client_auth = tls_mtls
            server_credentials = grpc.ssl_server_credentials(
                [(server_key, server_cert)],
                root_certificates=root_certs,
                require_client_auth=require_client_auth,
            )
            bound_port = self._server.add_secure_port(
                f"{host}:{port}", server_credentials
            )
        else:
            bound_port = self._server.add_insecure_port(f"{host}:{port}")

        if bound_port == 0:
            raise RuntimeError("failed to bind E134 Consumer gRPC server")
        self.port = bound_port

        # Register E134 data collection consumer service
        e134_grpc.add_E134DataCollectionConsumerServicer_to_server(
            E134ConsumerServicer(
                consumer,
                self.run_coroutine,
                equipment_name,
                connection_registry=connection_registry,
                expected_peer_identity=expected_peer_identity,
            ),
            self._server,
        )
        # Register E132 session consumer service (ConfirmConnection + keepalive stream)
        e132_grpc.add_E132SessionConsumerServicer_to_server(
            E132SessionConsumerServicer(
                equipment_name,
                client_id=client_id,
                connection_registry=connection_registry,
                expected_peer_identity=expected_peer_identity,
            ),
            self._server,
        )
        e125_grpc.add_E125EquipmentMetadataConsumerServicer_to_server(
            E125EquipmentMetadataConsumerServicer(
                equipment_name,
                consumer,
                self.run_coroutine,
            ),
            self._server,
        )

    @property
    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    def start(self) -> None:
        self._server.start()

    def stop(self) -> None:
        self._server.stop(1).wait()
        self.run_coroutine(_cancel_pending_loop_tasks())
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop_thread.join(timeout=2)

    def run_coroutine(self, awaitable):
        return asyncio.run_coroutine_threadsafe(awaitable, self._loop).result(timeout=10)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()


async def _cancel_pending_loop_tasks() -> None:
    current = asyncio.current_task()
    pending = [
        task
        for task in asyncio.all_tasks()
        if task is not current and not task.done()
    ]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


# ---------------------------------------------------------------------------
# Helpers — protobuf → GeneratedRecord
# ---------------------------------------------------------------------------

# Global monotonic sequence counter for ordering within this Consumer instance
_sequence_counter: int = 0
_sequence_lock = threading.Lock()


def _next_sequence() -> int:
    """Return a monotonically increasing sequence number for record ordering."""
    global _sequence_counter
    with _sequence_lock:
        _sequence_counter += 1
        return _sequence_counter


def _peer_identities(auth_context: dict[str, list[bytes]]) -> set[str]:
    identities: set[str] = set()
    for key in ("x509_common_name", "x509_subject_alternative_name"):
        for raw in auth_context.get(key, []):
            if isinstance(raw, bytes):
                identities.add(raw.decode("utf-8", errors="ignore"))
            else:
                identities.add(str(raw))
    return identities


def _grpc_record_id(equipment_name: str, plan_id: str, name: str, equipment_time: str, request_id: str = "") -> str:
    """Generate a deterministic record_id from content fields.

    Uses SHA-256 over equipment-sourced identity fields (no local sequence)
    so that replayed records produce the same ID for deduplication.
    """
    key = f"{equipment_name}:{plan_id}:{name}:{equipment_time}:{request_id}"
    return hashlib.sha256(key.encode(), usedforsecurity=False).hexdigest()[:32]


def _cached_parameter_values(cached) -> list[object]:
    values: list[object] = []
    if not cached.parameter_array_values:
        return values
    value_array = cached.parameter_array_values[0]
    if value_array.array_double_item.array_elements:
        values.extend(value_array.array_double_item.array_elements)
    elif value_array.array_string_item.array_elements:
        values.extend(value_array.array_string_item.array_elements)
    elif value_array.array_bool_item.array_elements:
        values.extend(value_array.array_bool_item.array_elements)
    return values


def _parameter_value_item(parameter_value):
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


def _generated_records_from_new_data(
    new_data,
    equipment_name: str,
    *,
    plan_parameters: tuple[str, ...] = (),
):
    """Convert E134 NewData message to GeneratedRecord instances.

    Phase 1 simulator convention: each CachedDataReport carries two
    ``parameter_array_values`` entries:
      [0] = the sampled value (double, string, or bool)
      [1] = the parameter name as a string array

    Each CachedDataReport represents exactly ONE parameter sample.  We yield
    exactly one DataRecord per report — never one record per plan parameter.

    Resolution order for the parameter name:
      1. Second array element of the cached report (simulator convention).
      2. Fallback: ``cached_data_request_<id>`` synthetic name.

    ``plan_parameters`` is retained in the signature for callers that still
    pass it, but is no longer used for record generation; the simulator
    convention carries authoritative per-report names.
    """
    eq_time = new_data.report_time.ToDatetime(tzinfo=timezone.utc).isoformat()

    for report in new_data.reports:
        if report.HasField("cached_data_report"):
            cached = report.cached_data_report
            values = _cached_parameter_values(cached)

            # One record per CachedDataReport — extract value and name from
            # the report itself (simulator convention).
            value = values[0] if values else None
            parameter_name = f"cached_data_request_{cached.cached_data_request_id}"

            # Prefer the name carried in the second array element.
            if len(cached.parameter_array_values) > 1:
                name_array = cached.parameter_array_values[1]
                if name_array.array_string_item.array_elements:
                    parameter_name = name_array.array_string_item.array_elements[0]

            seq = _next_sequence()
            yield GeneratedRecord(
                kind="data",
                equipment_name=equipment_name,
                plan_id=new_data.plan_id,
                name=parameter_name,
                value=value,
                equipment_time=eq_time,
                sequence=seq,
                attributes={
                    "transport": "e134-grpc",
                    "cached_data_request_id": cached.cached_data_request_id,
                    "record_id": _grpc_record_id(equipment_name, new_data.plan_id, parameter_name, eq_time, cached.cached_data_request_id),
                },
            )

        elif report.HasField("trace_report"):
            trace = report.trace_report
            for collected in trace.collected_data:
                collection_time = collected.collection_time.ToDatetime(tzinfo=timezone.utc).isoformat()
                for index, parameter_value in enumerate(collected.parameter_values):
                    parameter_name = (
                        plan_parameters[index]
                        if index < len(plan_parameters)
                        else f"trace_request_{trace.trace_request_id}_parameter_{index + 1}"
                    )
                    value = _parameter_value_item(parameter_value)
                    seq = _next_sequence()
                    yield GeneratedRecord(
                        kind="data",
                        equipment_name=equipment_name,
                        plan_id=new_data.plan_id,
                        name=parameter_name,
                        value=value,
                        equipment_time=collection_time,
                        sequence=seq,
                        attributes={
                            "transport": "e134-grpc",
                            "trace_request_id": trace.trace_request_id,
                            "collected_data_index": collected.index,
                            "record_id": _grpc_record_id(
                                equipment_name,
                                new_data.plan_id,
                                parameter_name,
                                collection_time,
                                f"{trace.trace_request_id}:{collected.index}:{index + 1}",
                            ),
                        },
                    )

        elif report.HasField("event_report"):
            event = report.event_report
            event_time = event.event_time.ToDatetime(tzinfo=timezone.utc).isoformat()
            seq = _next_sequence()
            yield GeneratedRecord(
                kind="event",
                equipment_name=event.source_id or equipment_name,
                plan_id=new_data.plan_id,
                name=event.event_name,
                value=event.event_name,
                equipment_time=event_time,
                sequence=seq,
                attributes={
                    "description": event.event_name,
                    "transport": "e134-grpc",
                    "event_request_id": event.event_request_id,
                    "record_id": _grpc_record_id(event.source_id or equipment_name, new_data.plan_id, event.event_name, event_time, event.event_request_id),
                },
            )
        elif report.HasField("exception_report"):
            exception = report.exception_report
            exception_time = exception.exception_time.ToDatetime(tzinfo=timezone.utc).isoformat()
            seq = _next_sequence()
            yield GeneratedRecord(
                kind="exception",
                equipment_name=exception.source_id or equipment_name,
                plan_id=new_data.plan_id,
                name=exception.exception_name,
                value=True,
                equipment_time=exception_time,
                sequence=seq,
                attributes={
                    "severity": "warning",
                    "state": "set",
                    "transport": "e134-grpc",
                    "exception_request_id": exception.exception_request_id,
                    "record_id": _grpc_record_id(exception.source_id or equipment_name, new_data.plan_id, exception.exception_name, exception_time, exception.exception_request_id),
                },
            )


def _notification_record_from_stream_request(request, equipment_name: str) -> GeneratedRecord | None:
    """Convert a ``ConsumerDataCollectionNotificationUsageStreamRequest`` to a GeneratedRecord.

    Uses a monotonic sequence counter for ordering. Equipment time is extracted
    from the notification when available, falling back to SDK receive time.
    """
    from datetime import datetime, timezone as _tz

    # Fall back to SDK time when notification carries no equipment timestamp
    now_iso = datetime.now(_tz.utc).isoformat()
    seq = _next_sequence()

    if request.HasField("performance_warning_notification"):
        s = request.performance_warning_notification
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id="",
            name="performance_warning",
            value="performance_warning",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "performance_warning", "is_below_threshold": s.is_below_threshold},
        )
    elif request.HasField("performance_restored_notification"):
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id="",
            name="performance_restored",
            value="performance_restored",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "performance_restored"},
        )
    elif request.HasField("dcp_deactivation_notification"):
        plan_ids = [d.plan_id for d in request.dcp_deactivation_notification.deactivation_notice]
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id=plan_ids[0] if plan_ids else "",
            name="dcp_deactivation_notification",
            value="dcp_deactivated",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "dcp_deactivation_notification", "plan_ids": plan_ids},
        )
    elif request.HasField("dcp_hibernation_notification"):
        plan_ids = [h.plan_id for h in request.dcp_hibernation_notification.hibernating_plans]
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id=plan_ids[0] if plan_ids else "",
            name="dcp_hibernation_notification",
            value="dcp_hibernated",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "dcp_hibernation_notification", "plan_ids": plan_ids},
        )
    elif request.HasField("dcp_defined_notification"):
        d = request.dcp_defined_notification
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id=d.plan_id,
            name="dcp_defined_notification",
            value="dcp_defined",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "dcp_defined_notification", "plan_name": d.plan_name},
        )
    elif request.HasField("dcp_deleted_notification"):
        d = request.dcp_deleted_notification
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id=d.plan_id,
            name="dcp_deleted_notification",
            value="dcp_deleted",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "dcp_deleted_notification"},
        )
    elif request.HasField("dcp_activation_notification"):
        plan_ids = [p.plan_id for p in request.dcp_activation_notification.activation_notices]
        return GeneratedRecord(
            kind="notification",
            equipment_name=equipment_name,
            plan_id=plan_ids[0] if plan_ids else "",
            name="dcp_activation_notification",
            value="dcp_activated",
            equipment_time=now_iso,
            sequence=seq,
            attributes={"notification_type": "dcp_activation_notification", "plan_ids": plan_ids},
        )
    return None


def _metadata_revision_record(notification, equipment_name: str) -> GeneratedRecord:
    try:
        equipment_time = notification.revision_date_time.ToDatetime(
            tzinfo=timezone.utc
        ).isoformat()
    except Exception:
        equipment_time = datetime.now(timezone.utc).isoformat()
    fingerprint = notification.metadata_fingerprint
    return GeneratedRecord(
        kind="notification",
        equipment_name=equipment_name,
        plan_id="",
        name="metadata_revised",
        value=fingerprint,
        equipment_time=equipment_time,
        sequence=_next_sequence(),
        attributes={
            "notification_type": "metadata_revised",
            "metadata_fingerprint": fingerprint,
            "record_id": _grpc_record_id(
                equipment_name,
                "",
                "metadata_revised",
                equipment_time,
                fingerprint,
            ),
            "transport": "e125-grpc",
        },
    )
