from __future__ import annotations

import sys
import threading
from pathlib import Path
from collections.abc import Callable

import grpc

from simulator.services.phase1 import Phase1Simulator


GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e132_02_1225_pb2_grpc as e132_grpc  # noqa: E402


class E132SessionManagementServicer(e132_grpc.E132SessionManagementServicer):
    def __init__(self, simulator: Phase1Simulator, run_coro: Callable) -> None:
        self._simulator = simulator
        self._run_coro = run_coro

    def GetEquipmentInformation(self, request, context):
        principal_id = request.client_id
        salt = self._simulator.get_principal_salt(principal_id)
        challenge = self._simulator.get_or_create_challenge(principal_id)
        return e132_pb2.GetEquipmentInformationResponseType(
            salt=salt,
            challenge_token=challenge,
        )

    def ChangeACLPassword(self, request, context):
        try:
            self._run_coro(
                self._simulator.change_acl_password_hash(
                    request.client_id,
                    request.salt,
                    request.acl_password_hash,
                )
            )
            return e132_pb2.ChangeACLPasswordResponseType()
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def IsEquipmentServerAlive(self, request, context):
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
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def CloseSession(self, request, context):
        try:
            self._run_coro(self._simulator.close_session(request.session_id_to_close))
            return e132_pb2.CloseSessionResponseType()
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))

    def SessionUsageStream(self, request_iterator, context):
        session_id = _metadata_value(context.invocation_metadata(), "session-id")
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

        done = threading.Event()

        def _drain_requests():
            for _ in request_iterator:
                pass
            done.set()

        threading.Thread(target=_drain_requests, daemon=True).start()

        yield e132_pb2.SessionUsageStreamResponse(
            session_established_notification=e132_pb2.SessionEstablishedNotificationType(from_frozen=False)
        )

        try:
            while not done.wait(timeout=30):
                if not context.is_active():
                    return
                try:
                    self._simulator.get_session(session_id)
                except PermissionError:
                    return
                yield e132_pb2.SessionUsageStreamResponse(
                    session_ping_query_to_receiver=e132_pb2.SessionPingQueryType()
                )
        finally:
            # Schedule a grace-period close instead of immediately destroying the session.
            # If the client reconnects within the grace period the pending close is cancelled.
            # If CloseSession was already called the session is gone and this is a no-op.
            try:
                self._run_coro(self._simulator.mark_session_disconnected(session_id, grace_seconds=30.0))
            except Exception:
                pass


class E132SecurityAdminServicer(e132_grpc.E132SecurityAdminServicer):
    def __init__(self, simulator: Phase1Simulator, run_coro: Callable) -> None:
        self._simulator = simulator
        self._run_coro = run_coro

    def _check_security_read(self, context) -> bool:
        """Validate session-id and security.read privilege. Returns True on success."""
        session_id = _metadata_value(context.invocation_metadata(), "session-id")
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
        return e132_pb2.GetActiveSessionsResponseType(
            active_sessions=[
                e132_pb2.ActiveSessionType(
                    session_id=session.session_id,
                    client_id=session.principal_id,
                    operational_recipient=e132_pb2.CONSUMER,
                )
                for session in self._simulator.list_active_sessions()
            ]
        )

    def AddACLEntry(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "AddACLEntry not supported in Phase 1")

    def DeleteACLEntry(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "DeleteACLEntry not supported in Phase 1")

    def SetMaxSessions(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "SetMaxSessions not supported in Phase 1")

    def GetMaxSessions(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetMaxSessions not supported in Phase 1")

    def SetSessionPingSettings(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "SetSessionPingSettings not supported in Phase 1")

    def GetSessionPingSettings(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetSessionPingSettings not supported in Phase 1")

    def GetNewSalt(self, request, context):
        context.abort(grpc.StatusCode.UNIMPLEMENTED, "GetNewSalt not supported in Phase 1")


class E132InterfaceDiscoveryServicer(e132_grpc.E132InterfaceDiscoveryServicer):
    def __init__(self, simulator: Phase1Simulator, endpoint: str) -> None:
        self._simulator = simulator
        self._endpoint = endpoint

    def GetInterfaces(self, request, context):
        session_group = e132_pb2.SessionGroupType(
            name="phase1-default",
            description="Phase 1 E132/E125/E134 interface group",
            session_manager=_interface("E132SessionManagement", self._endpoint, "E132.2"),
            security_admin=_interface("E132SecurityAdmin", self._endpoint, "E132.2"),
            interface_descriptions=[
                _interface("E125EquipmentMetadataManagement", self._endpoint, "E125.2"),
                _interface("E134DataCollectionManagement", self._endpoint, "E134.2"),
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


def add_e132_servicers(server: grpc.Server, simulator: Phase1Simulator, endpoint: str, run_coro: Callable) -> None:
    e132_grpc.add_E132SessionManagementServicer_to_server(E132SessionManagementServicer(simulator, run_coro), server)
    e132_grpc.add_E132SecurityAdminServicer_to_server(E132SecurityAdminServicer(simulator, run_coro), server)
    e132_grpc.add_E132InterfaceDiscoveryServicer_to_server(E132InterfaceDiscoveryServicer(simulator, endpoint), server)


def _interface(name: str, endpoint: str, standard: str) -> e132_pb2.InterfaceDescriptionType:
    host, port = endpoint.rsplit(":", 1)
    return e132_pb2.InterfaceDescriptionType(
        name=name,
        description=f"Phase 1 {name}",
        connection_port=e132_pb2.PortConfigurationType(
            target_address=host,
            port_number=int(port),
            use_secure_connection=False,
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


def _metadata_value(metadata, key: str) -> str | None:
    for item in metadata:
        if item.key == key:
            return item.value
    return None
