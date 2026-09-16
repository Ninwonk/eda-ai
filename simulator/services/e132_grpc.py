from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from collections.abc import Callable

import grpc

from simulator.services.eda_simulator import Phase1Simulator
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
import semi_e132_02_1225_pb2_grpc as e132_grpc  # noqa: E402
import semi_e179_1225_pb2 as e179_pb2  # noqa: E402


class E132SessionManagementServicer(e132_grpc.E132SessionManagementServicer):
    def __init__(self, simulator: Phase1Simulator, run_coro: Callable) -> None:
        self._simulator = simulator
        self._run_coro = run_coro

    def GetEquipmentInformation(self, request, context):
        # Validate equipment_id when provided
        if request.equipment_id and request.equipment_id != self._simulator.model.equipment_name:
            context.abort(grpc.StatusCode.NOT_FOUND, f"unknown equipment: {request.equipment_id}")
            return e132_pb2.GetEquipmentInformationResponseType()
        principal_id = request.client_id
        # Return empty salt for unknown principals (enumeration protection);
        # EstablishSession will reject them after the challenge response check.
        salt = self._simulator.get_principal_salt(principal_id)
        challenge = self._simulator.get_or_create_challenge(principal_id)
        return e132_pb2.GetEquipmentInformationResponseType(
            salt=salt,
            challenge_token=challenge,
        )

    def ChangeACLPassword(self, request, context):
        caller_session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not caller_session_id:
            return e132_pb2.ChangeACLPasswordResponseType(
                error=e179_pb2.ErrorType(
                    source="E132",
                    code=-1,
                    description="missing E132 session id",
                )
            )
        try:
            caller_session = self._simulator.get_session(caller_session_id)
            caller_principal = self._simulator._auth.get_principal(caller_session.principal_id)
            if request.client_id == caller_session.principal_id:
                self._simulator._auth.require(caller_principal, "security.password.change.self")
            else:
                self._simulator._auth.require(caller_principal, "security.password.change.any")
            self._run_coro(
                self._simulator.change_acl_password_hash(
                    request.client_id,
                    request.salt,
                    request.acl_password_hash,
                )
            )
            return e132_pb2.ChangeACLPasswordResponseType()
        except PermissionError as exc:
            return e132_pb2.ChangeACLPasswordResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(
                    description=str(exc),
                )
            )

    def IsEquipmentServerAlive(self, request, context):
        caller_session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not caller_session_id:
            return e132_pb2.IsEquipmentServerAliveResponseType(
                error=e179_pb2.ErrorType(
                    source="E132",
                    code=-1,
                    description="missing or unrecognized E132 session id",
                )
            )
        return e132_pb2.IsEquipmentServerAliveResponseType(
            equipment_id=self._simulator.model.equipment_name,
        )

    def EstablishSession(self, request, context):
        try:
            session = self._run_coro(
                self._simulator.establish_session_with_challenge_hash(
                    request.client_id,
                    request.challenge_password_hash,
                    _endpoint_from_http_endpoint(request.http_endpoint) if request.HasField("http_endpoint") else None,
                )
            )
            return e132_pb2.EstablishSessionResponseType(session_id=session.session_id)
        except PermissionError as exc:
            return e132_pb2.EstablishSessionResponseType(
                error=e179_pb2.ErrorType(
                    source="E132",
                    code=-1,
                    description=str(exc),
                )
            )

    def CloseSession(self, request, context):
        caller_session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not caller_session_id:
            return e132_pb2.CloseSessionResponseType(
                error=e179_pb2.ErrorType(
                    source="E132",
                    code=-1,
                    description="missing E132 session id",
                )
            )
        try:
            self._run_coro(
                self._simulator.close_session(
                    request.session_id_to_close,
                    caller_session_id=caller_session_id,
                )
            )
            return e132_pb2.CloseSessionResponseType()
        except PermissionError as exc:
            return e132_pb2.CloseSessionResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(
                    description=str(exc),
                )
            )

    def InitiateChangeSessionEndpoint(self, request, context):
        caller_session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not caller_session_id:
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6005, "missing or unrecognized E132 session id")
            )
        if not request.HasField("endpoint") or not request.endpoint.HasField("connection_port"):
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6012, "endpoint must use the connection_port form")
            )
        endpoint = _endpoint_from_http_endpoint(request.endpoint)
        if not endpoint:
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6012, "endpoint is invalid")
            )
        try:
            self._run_coro(self._simulator.change_session_endpoint(caller_session_id, endpoint))
            return e132_pb2.InitiateChangeSessionEndpointResponseType()
        except ValueError as exc:
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6026, str(exc))
            )
        except PermissionError as exc:
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6005, str(exc))
            )
        except Exception:
            return e132_pb2.InitiateChangeSessionEndpointResponseType(
                error=_e132_error(6025, "could not change the session endpoint")
            )

    def SessionUsageStream(self, request_iterator, context):
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
            return
        try:
            self._simulator.get_session(session_id)
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return

        # Cancel any pending grace-period close for reconnection
        try:
            self._run_coro(self._simulator.cancel_pending_disconnect(session_id))
        except Exception:
            pass

        ping_settings = self._simulator.get_session_ping_settings()
        ping_interval = float(ping_settings["ping_interval"])
        ping_response_timeout = float(ping_settings["ping_response_timeout"])
        ping_maximum_failures = int(ping_settings["ping_maximum_failures"])

        pong_received = threading.Event()
        done = threading.Event()
        # Set when the equipment closes this session (superseded by another
        # session for the same principal, or closed administratively).
        session_closed = self._simulator.watch_session_closed(session_id)

        def _drain_requests():
            try:
                for req in request_iterator:
                    if req.HasField("session_ping_answer_from_receiver"):
                        pong_received.set()
            except grpc.RpcError:
                pass
            done.set()

        threading.Thread(target=_drain_requests, daemon=True).start()

        yield e132_pb2.SessionUsageStreamResponse(
            session_established_notification=e132_pb2.SessionEstablishedNotificationType(from_frozen=False)
        )

        consecutive_failures = 0
        try:
            while not _wait_any((done, session_closed), ping_interval):
                if not context.is_active():
                    return
                try:
                    self._simulator.get_session(session_id)
                except PermissionError:
                    session_closed.set()
                    break
                pong_received.clear()
                yield e132_pb2.SessionUsageStreamResponse(
                    session_ping_query_to_receiver=e132_pb2.SessionPingQueryType()
                )
                if not pong_received.wait(timeout=ping_response_timeout):
                    consecutive_failures += 1
                    if consecutive_failures >= ping_maximum_failures:
                        return  # Max failures reached — close stream; grace period applies
                else:
                    consecutive_failures = 0

            if session_closed.is_set():
                # E132.2 §6.5: tell the client its session is gone instead of
                # letting the next call fail with an opaque UNAUTHENTICATED.
                # The client uses this to distinguish a deliberate server-side
                # close from a transport failure it should retry.
                yield e132_pb2.SessionUsageStreamResponse(
                    session_closed_notification=e132_pb2.SessionClosedNotificationType(
                        session_id_hash=hash_identifier(session_id)
                    )
                )
                return
        finally:
            self._simulator.unwatch_session_closed(session_id)
            # Grace period = 3 × ping_interval + 60 s (design doc §session-recovery).
            # Client reconnecting within this window cancels the deferred close.
            grace_seconds = 3.0 * ping_interval + 60.0
            try:
                coro = self._simulator.mark_session_disconnected(session_id, grace_seconds=grace_seconds)
                try:
                    self._run_coro(coro)
                except Exception:
                    coro.close()
            except Exception:
                pass


def _wait_any(events, timeout: float, poll_interval: float = 0.05) -> bool:
    """Wait until any of *events* is set or *timeout* elapses.

    ``threading.Event.wait`` only takes one event, and the session stream must
    react to both "client hung up" and "equipment closed the session".
    """
    deadline = time.monotonic() + timeout
    while True:
        if any(event.is_set() for event in events):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(poll_interval, remaining))


class E132SecurityAdminServicer(e132_grpc.E132SecurityAdminServicer):
    def __init__(self, simulator: Phase1Simulator, run_coro: Callable) -> None:
        self._simulator = simulator
        self._run_coro = run_coro

    def _check_security_read(self, context) -> bool:
        """Validate session metadata and security.read privilege. Returns True on success."""
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
            return False
        try:
            self._simulator._require_session(session_id, "security.read")
            return True
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return False

    def GetDefinedPrivileges(self, request, context):
        if not self._check_security_read(context):
            return e132_pb2.GetDefinedPrivilegesResponseType()
        return e132_pb2.GetDefinedPrivilegesResponseType(
            privileges=[
                e132_pb2.DefinedPrivilegeType(privilege_id=privilege, description=f"Phase 1 privilege {privilege}")
                for privilege in self._simulator.list_defined_privileges()
            ]
        )

    def GetACL(self, request, context):
        if not self._check_security_read(context):
            return e132_pb2.GetACLResponseType()
        acl_entries = []
        for principal in self._simulator.list_acl():
            acl_entries.append(
                e132_pb2.ACLEntrySelectorType(
                    privilege_assignment=e132_pb2.PrivilegeAssignmentType(
                        subject=e132_pb2.SubjectSelectorType(
                            principal=e132_pb2.PrincipalType(principal_id=principal.principal_id)
                        ),
                        privileges=sorted(principal.privileges),
                    )
                )
            )
        return e132_pb2.GetACLResponseType(acl_entries=acl_entries)

    def GetActiveSessions(self, request, context):
        if not self._check_security_read(context):
            return e132_pb2.GetActiveSessionsResponseType()
        active_sessions = []
        for session in self._simulator.list_active_sessions():
            active = e132_pb2.ActiveSessionType(
                session_id=session.session_id,
                client_id=session.principal_id,
                operational_recipient=e132_pb2.CONSUMER,
            )
            if session.consumer_endpoint:
                active.session_endpoint.CopyFrom(_http_endpoint_from_endpoint_string(session.consumer_endpoint))
            active_sessions.append(active)
        return e132_pb2.GetActiveSessionsResponseType(
            active_sessions=active_sessions
        )

    def AddACLEntry(self, request, context):
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        try:
            self._simulator._require_session(session_id, "security.admin")  # type: ignore[arg-type]
            entry = request.acl_entry
            if entry.HasField("privilege_assignment"):
                assignment = entry.privilege_assignment
                subject = assignment.subject
                if subject.HasField("principal"):
                    principal_id = subject.principal.principal_id
                elif subject.HasField("role"):
                    principal_id = subject.role.role_id
                else:
                    raise ValueError("ACL subject is required")
                self._run_coro(
                    self._simulator.add_acl_privilege_assignment(
                        principal_id,
                        list(assignment.privileges),
                    )
                )
            elif entry.HasField("role_assignment"):
                principal_id = entry.role_assignment.principal.principal_id
                role_id = entry.role_assignment.role.role_id
                self._run_coro(self._simulator.add_acl_role_assignment(principal_id, role_id))
            else:
                raise ValueError("ACL assignment is required")
            return e132_pb2.AddACLEntryResponseType()
        except ValueError as exc:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(exc))
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def DeleteACLEntry(self, request, context):
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        try:
            self._simulator._require_session(session_id, "security.admin")  # type: ignore[arg-type]
            self._run_coro(self._simulator.delete_acl_entry(request.subject_id))
            return e132_pb2.DeleteACLEntryResponseType()
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def SetMaxSessions(self, request, context):
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        try:
            self._simulator._require_session(session_id, "security.admin")  # type: ignore[arg-type]
            self._simulator.set_max_sessions(request.max_sessions)
            return e132_pb2.SetMaxSessionsResponseType(session_count=len(self._simulator.list_active_sessions()))
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def GetMaxSessions(self, request, context):
        if not self._check_security_read(context):
            return e132_pb2.GetMaxSessionsResponseType()
        return e132_pb2.GetMaxSessionsResponseType(
            max_session=self._simulator.get_max_sessions(),
            session_count=len(self._simulator.list_active_sessions()),
        )

    def SetSessionPingSettings(self, request, context):
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
        try:
            self._simulator._require_session(session_id, "security.admin")  # type: ignore[arg-type]
            self._simulator.set_session_ping_settings(
                request.ping_interval,
                request.ping_response_timeout,
                request.ping_maximum_failures,
                request.ping_retry_interval,
            )
            return e132_pb2.SetSessionPingSettingsResponseType()
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def GetSessionPingSettings(self, request, context):
        if not self._check_security_read(context):
            return e132_pb2.GetSessionPingSettingsResponseType()
        settings = self._simulator.get_session_ping_settings()
        return e132_pb2.GetSessionPingSettingsResponseType(**settings)

    def GetNewSalt(self, request, context):
        return e132_pb2.GetNewSaltResponseType(salt=os.urandom(16))


class E132InterfaceDiscoveryServicer(e132_grpc.E132InterfaceDiscoveryServicer):
    def __init__(self, simulator: Phase1Simulator, endpoint: str, secure_connection: bool = False) -> None:
        self._simulator = simulator
        self._endpoint = endpoint
        self._secure_connection = secure_connection

    def GetInterfaces(self, request, context):
        session_group = e132_pb2.SessionGroupType(
            name="phase1-default",
            description="Phase 1 E132/E125/E134 interface group",
            session_manager=_interface("E132SessionManagement", self._endpoint, "E132.2", self._secure_connection),
            security_admin=_interface("E132SecurityAdmin", self._endpoint, "E132.2", self._secure_connection),
            interface_descriptions=[
                _interface("E125EquipmentMetadataManagement", self._endpoint, "E125.2", self._secure_connection),
                _interface("E134DataCollectionManagement", self._endpoint, "E134.2", self._secure_connection),
            ],
        )
        return e132_pb2.GetInterfacesResponseType(
            equipment_interface_descriptions=[
                e132_pb2.EquipmentInterfaceDescriptionType(
                    name=self._simulator.model.equipment_name,
                    description="Phase 1 simulator interface description",
                    session_groups=[session_group],
                )
            ]
        )


def add_e132_servicers(
    server: grpc.Server,
    simulator: Phase1Simulator,
    endpoint: str,
    run_coro: Callable,
    secure_connection: bool = False,
) -> None:
    e132_grpc.add_E132SessionManagementServicer_to_server(E132SessionManagementServicer(simulator, run_coro), server)
    e132_grpc.add_E132SecurityAdminServicer_to_server(E132SecurityAdminServicer(simulator, run_coro), server)
    e132_grpc.add_E132InterfaceDiscoveryServicer_to_server(
        E132InterfaceDiscoveryServicer(simulator, endpoint, secure_connection),
        server,
    )


def _interface(
    name: str,
    endpoint: str,
    standard: str,
    secure_connection: bool = False,
) -> e132_pb2.InterfaceDescriptionType:
    host, port = endpoint.rsplit(":", 1)
    return e132_pb2.InterfaceDescriptionType(
        name=name,
        description=f"Phase 1 {name}",
        connection_port=e132_pb2.PortConfigurationType(
            target_address=host,
            port_number=int(port),
            use_secure_connection=secure_connection,
        ),
        standard=standard,
        standard_name=f"SEMI {standard}",
        standard_version="Phase1",
    )


def _endpoint_from_http_endpoint(endpoint: e132_pb2.HttpEndPointType) -> str | None:
    if endpoint.HasField("connection_port"):
        port = endpoint.connection_port
        return f"{port.target_address}:{port.port_number}"
    if endpoint.url:
        return endpoint.url.removeprefix("http://").removeprefix("https://")
    return None


def _http_endpoint_from_endpoint_string(endpoint: str) -> e132_pb2.HttpEndPointType:
    host, port = endpoint.rsplit(":", 1)
    return e132_pb2.HttpEndPointType(
        connection_port=e132_pb2.PortConfigurationType(
            target_address=host,
            port_number=int(port),
            use_secure_connection=False,
        )
    )


def _e132_error(code: int, description: str) -> e179_pb2.ErrorType:
    return e179_pb2.ErrorType(source="E132", code=code, description=description)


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
