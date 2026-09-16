from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import grpc

from eda_sdk.errors import translate_grpc_error
from eda_sdk.models.metadata import InterfaceInfo
from eda_sdk.models.session import SessionInfo, EquipmentInfo
from eda_sdk.security.hashing import (
    LEGACY_E132_SHA256_HASH_ALGORITHM,
    build_session_metadata,
    compute_challenge_password_hash,
    derive_acl_password_hash,
    hash_identifier,
    normalize_hash_algorithm,
)


logger = logging.getLogger(__name__)

GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e132_02_1225_pb2_grpc as e132_grpc  # noqa: E402


def _enum_value(name: str, default: int) -> int:
    return int(getattr(e132_pb2, name, default))


def _recipient_value(destination: str) -> int:
    normalized = destination.upper()
    if normalized == "CLIENT":
        return _enum_value("CLIENT", e132_pb2.CONSUMER)
    if normalized == "BOTH":
        return _enum_value("BOTH", e132_pb2.CONSUMER)
    return e132_pb2.CONSUMER


def _notification_value(destination: str) -> int:
    normalized = destination.upper()
    if normalized == "CLIENT":
        return _enum_value("CLIENT", e132_pb2.BOTH)
    if normalized == "CONSUMER":
        return e132_pb2.CONSUMER
    return e132_pb2.BOTH


def _make_channel(endpoint: str, tls_enabled: bool = False, tls_mtls: bool = False,
                  ca_cert: str | None = None, client_cert: str | None = None,
                  client_key: str | None = None, server_name: str | None = None) -> grpc.Channel:
    """Create a gRPC channel with optional TLS/mTLS credentials.

    For the ``local_dev`` / ``simulator`` profile (``tls_enabled=False``) an
    insecure channel is returned.  For production profiles a
    ``grpc.SslChannelCredentials`` channel is created.
    """
    if not tls_enabled and not tls_mtls:
        return grpc.insecure_channel(endpoint)

    # Read PEM material
    root_certs = open(ca_cert, "rb").read() if ca_cert else None
    certificate_chain = open(client_cert, "rb").read() if client_cert else None
    private_key = open(client_key, "rb").read() if client_key else None

    credentials = grpc.ssl_channel_credentials(
        root_certificates=root_certs,
        private_key=private_key,
        certificate_chain=certificate_chain,
    )
    options: list[tuple[str, str]] = []
    if server_name:
        options.append(("grpc.ssl_target_name_override", server_name))
    return grpc.secure_channel(endpoint, credentials, options=options or None)


def _endpoint_from_description(interface) -> str | None:
    if getattr(interface, "url", ""):
        return interface.url
    port_config = getattr(interface, "connection_port", None)
    if port_config is None:
        return None
    target = getattr(port_config, "target_address", "")
    port = getattr(port_config, "port_number", 0)
    if target and port:
        scheme = "grpcs" if getattr(port_config, "use_secure_connection", False) else "grpc"
        return f"{scheme}://{target}:{port}"
    return None


def _interface_info_from_description(
    interface,
    *,
    interface_type: str,
) -> InterfaceInfo:
    version = getattr(interface, "standard_version", "") or None
    if version is None and getattr(interface, "standard", ""):
        version = interface.standard
    return InterfaceInfo(
        name=interface.name,
        interface_type=interface_type,
        version=version,
        endpoint=_endpoint_from_description(interface),
    )


class _SemiStructuredRpcError(grpc.RpcError):
    """Raised when a SEMI E132 response carries a structured error field."""

    def __init__(self, status_code: grpc.StatusCode, details: str) -> None:
        super().__init__(details)
        self._code = status_code
        self._details = details

    def code(self) -> grpc.StatusCode:
        return self._code

    def details(self) -> str:
        return self._details


def _raise_if_response_error(response, response_name: str = "") -> None:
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


class E132GrpcClient:
    def __init__(
        self,
        endpoint: str,
        tls_enabled: bool = False,
        tls_mtls: bool = False,
        ca_cert: str | None = None,
        client_cert: str | None = None,
        client_key: str | None = None,
        server_name: str | None = None,
        hash_algorithm: str | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.hash_algorithm = normalize_hash_algorithm(hash_algorithm)
        self._include_legacy_session_id_metadata = (
            self.hash_algorithm == LEGACY_E132_SHA256_HASH_ALGORITHM
        )
        self._tls_enabled = tls_enabled or tls_mtls
        self._channel = _make_channel(
            endpoint,
            tls_enabled=tls_enabled,
            tls_mtls=tls_mtls,
            ca_cert=ca_cert,
            client_cert=client_cert,
            client_key=client_key,
            server_name=server_name,
        )
        self.session_management = e132_grpc.E132SessionManagementStub(self._channel)
        self.security_admin = e132_grpc.E132SecurityAdminStub(self._channel)
        self.interface_discovery = e132_grpc.E132InterfaceDiscoveryStub(self._channel)
        # keepalive state: session_id -> (thread, stop_event)
        self._keepalive_threads: dict[str, tuple[threading.Thread, threading.Event]] = {}

    def discover_interfaces(self) -> list[InterfaceInfo]:
        response = self.interface_discovery.GetInterfaces(e132_pb2.GetInterfacesRequestType())
        interfaces: list[InterfaceInfo] = []
        for equipment in response.equipment_interface_descriptions:
            for group in equipment.session_groups:
                if group.session_manager.name:
                    interfaces.append(
                        _interface_info_from_description(
                            group.session_manager,
                            interface_type="session_manager",
                        )
                    )
                if group.security_admin.name:
                    interfaces.append(
                        _interface_info_from_description(
                            group.security_admin,
                            interface_type="security_admin",
                        )
                    )
                interfaces.extend(
                    _interface_info_from_description(
                        interface,
                        interface_type=interface.standard_name or interface.standard or "interface",
                    )
                    for interface in group.interface_descriptions
                    if interface.name
                )
        return interfaces

    def establish_session(
        self,
        equipment_name: str,
        principal_id: str,
        password: str,
        consumer_endpoint: str | None = None,
        *,
        operational_destination: str = "CONSUMER",
        notification_destination: str = "CONSUMER",
    ) -> SessionInfo:
        try:
            equipment_info = self.session_management.GetEquipmentInformation(
                e132_pb2.GetEquipmentInformationRequestType(
                    equipment_id=equipment_name,
                    client_id=principal_id,
                )
            )
        except grpc.RpcError as exc:
            raise translate_grpc_error(exc, equipment_name, "GetEquipmentInformation") from exc
        salt = equipment_info.salt
        password_hash = derive_acl_password_hash(
            password,
            salt,
            hash_algorithm=self.hash_algorithm,
        )
        challenge_hash = compute_challenge_password_hash(
            password_hash,
            equipment_info.challenge_token,
            hash_algorithm=self.hash_algorithm,
        )
        request = e132_pb2.EstablishSessionRequestType(
                equipment_id=equipment_name,
                client_id=principal_id,
                challenge_password_hash=challenge_hash,
                operational_recipient=_recipient_value(operational_destination), # type: ignore
                notification_recipients=_notification_value(notification_destination), # type: ignore
            )
        if consumer_endpoint:
            host, port = consumer_endpoint.rsplit(":", 1)
            request.http_endpoint.connection_port.target_address = host
            request.http_endpoint.connection_port.port_number = int(port)
            request.http_endpoint.connection_port.use_secure_connection = self._tls_enabled
        try:
            response = self.session_management.EstablishSession(request)
        except grpc.RpcError as exc:
            raise translate_grpc_error(exc, equipment_name, "EstablishSession") from exc
        # SEMI E132 structured error: check error_information oneof in response body
        which = response.WhichOneof("error_information")
        if which == "error":
            from eda_sdk.errors import EdaAuthorizationError
            raise EdaAuthorizationError(
                f"EstablishSession rejected by {equipment_name}: {response.error.description}"
            )
        return SessionInfo(
            session_id=response.session_id,
            principal_id=principal_id,
            equipment_name=equipment_name,
            established_at=datetime.now(UTC),
        )

    def close_session(self, session_id: str, client_id: str | None = None) -> None:
        response = self.session_management.CloseSession(
            e132_pb2.CloseSessionRequestType(session_id_to_close=session_id),
            metadata=self._metadata(session_id, client_id),
        )
        _raise_if_response_error(response, "CloseSession")

    def initiate_change_session_endpoint(
        self,
        consumer_endpoint: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, object]:
        host, port = consumer_endpoint.rsplit(":", 1)
        response = self.session_management.InitiateChangeSessionEndpoint(
            e132_pb2.InitiateChangeSessionEndpointRequestType(
                endpoint=e132_pb2.HttpEndPointType(
                    connection_port=e132_pb2.PortConfigurationType(
                        target_address=host,
                        port_number=int(port),
                        use_secure_connection=self._tls_enabled,
                    )
                )
            ),
            metadata=self._metadata(session_id, client_id),
        )
        _raise_if_response_error(response, "InitiateChangeSessionEndpoint")
        return {
            "target_address": host,
            "port_number": int(port),
            "use_secure_connection": self._tls_enabled,
        }

    def list_defined_privileges(self, session_id: str | None = None, client_id: str | None = None) -> list[str]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetDefinedPrivileges(e132_pb2.GetDefinedPrivilegesRequestType(), metadata=meta)
        _raise_if_response_error(response, "GetDefinedPrivileges")
        return [privilege.privilege_id for privilege in response.privileges]

    def list_acl(self, session_id: str | None = None, client_id: str | None = None) -> dict[str, list[str]]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetACL(e132_pb2.GetACLRequestType(), metadata=meta)
        _raise_if_response_error(response, "GetACL")
        acl: dict[str, list[str]] = {}
        for entry in response.acl_entries:
            assignment = entry.privilege_assignment
            principal_id = assignment.subject.principal.principal_id
            acl[principal_id] = list(assignment.privileges)
        return acl

    def list_active_sessions(self, session_id: str | None = None, client_id: str | None = None) -> list[str]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetActiveSessions(e132_pb2.GetActiveSessionsRequestType(), metadata=meta)
        _raise_if_response_error(response, "GetActiveSessions")
        return [session.session_id for session in response.active_sessions]

    def list_active_session_details(
        self,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[dict[str, object]]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetActiveSessions(
            e132_pb2.GetActiveSessionsRequestType(),
            metadata=meta,
        )
        _raise_if_response_error(response, "GetActiveSessions")
        sessions: list[dict[str, object]] = []
        for session in response.active_sessions:
            endpoint: dict[str, object] | None = None
            if session.HasField("session_endpoint") and session.session_endpoint.HasField("connection_port"):
                port = session.session_endpoint.connection_port
                endpoint = {
                    "target_address": port.target_address,
                    "port_number": int(port.port_number),
                    "use_secure_connection": bool(port.use_secure_connection),
                }
            sessions.append(
                {
                    "session_id": session.session_id,
                    "client_id": session.client_id,
                    "operational_recipient": e132_pb2.OperationalDestination.Name(
                        session.operational_recipient
                    ),
                    "session_endpoint": endpoint,
                }
            )
        return sessions

    def set_max_sessions(
        self,
        max_sessions: int,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, int]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.SetMaxSessions(
            e132_pb2.SetMaxSessionsRequestType(max_sessions=max_sessions),
            metadata=meta,
        )
        _raise_if_response_error(response, "SetMaxSessions")
        return {"session_count": int(response.session_count)}

    def get_max_sessions(
        self,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, int]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetMaxSessions(
            e132_pb2.GetMaxSessionsRequestType(),
            metadata=meta,
        )
        _raise_if_response_error(response, "GetMaxSessions")
        return {
            "max_sessions": int(response.max_session),
            "session_count": int(response.session_count),
        }

    def set_session_ping_settings(
        self,
        *,
        ping_interval: int,
        ping_response_timeout: int,
        ping_maximum_failures: int,
        ping_retry_interval: int,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> None:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.SetSessionPingSettings(
            e132_pb2.SetSessionPingSettingsRequestType(
                ping_interval=ping_interval,
                ping_response_timeout=ping_response_timeout,
                ping_maximum_failures=ping_maximum_failures,
                ping_retry_interval=ping_retry_interval,
            ),
            metadata=meta,
        )
        _raise_if_response_error(response, "SetSessionPingSettings")

    def get_session_ping_settings(
        self,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, int]:
        meta = self._metadata(session_id, client_id)
        response = self.security_admin.GetSessionPingSettings(
            e132_pb2.GetSessionPingSettingsRequestType(),
            metadata=meta,
        )
        _raise_if_response_error(response, "GetSessionPingSettings")
        return {
            "ping_interval": int(response.ping_interval),
            "ping_response_timeout": int(response.ping_response_timeout),
            "ping_maximum_failures": int(response.ping_maximum_failures),
            "ping_retry_interval": int(response.ping_retry_interval),
        }

    def get_equipment_info(self, equipment_name: str, principal_id: str) -> EquipmentInfo:
        response = self.session_management.GetEquipmentInformation(
            e132_pb2.GetEquipmentInformationRequestType(
                equipment_id=equipment_name,
                client_id=principal_id,
            )
        )
        return EquipmentInfo(equipment_name=equipment_name, salt=bytes(response.salt))

    def is_alive(
        self,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> bool:
        if not session_id:
            return False
        meta = self._metadata(session_id, client_id)
        try:
            response = self.session_management.IsEquipmentServerAlive(
                e132_pb2.IsEquipmentServerAliveRequestType(),
                metadata=meta,
            )
            # `error` lives inside the `error_information` oneof; an unset oneof means the
            # server is healthy. Testing `response.error` directly is wrong because an empty
            # protobuf message is always truthy, which made this always report "not alive".
            return response.WhichOneof("error_information") is None
        except grpc.RpcError:
            return False

    def change_acl_password(
        self,
        client_id: str,
        new_password: str,
        session_id: str | None = None,
    ) -> None:
        meta = self._metadata(session_id, client_id)
        salt_response = self.security_admin.GetNewSalt(
            e132_pb2.GetNewSaltRequestType(), metadata=meta
        )
        salt = bytes(salt_response.salt)
        password_hash = derive_acl_password_hash(
            new_password,
            salt,
            hash_algorithm=self.hash_algorithm,
        )
        response = self.session_management.ChangeACLPassword(
            e132_pb2.ChangeACLPasswordRequestType(
                client_id=client_id,
                salt=salt,
                acl_password_hash=password_hash,
            ),
            metadata=meta,
        )
        _raise_if_response_error(response, "ChangeACLPassword")

    def close(self) -> None:
        for session_id in list(self._keepalive_threads):
            self.stop_session_keepalive(session_id)
        self._channel.close()

    # ------------------------------------------------------------------
    # Session keepalive — SessionUsageStream (E132 §6.5)
    # ------------------------------------------------------------------

    def start_session_keepalive(
        self,
        session_id: str,
        client_id: str,
        ping_interval_seconds: float = 30.0,
        on_failure: Callable[[str, Exception], None] | None = None,
        on_session_closed: Callable[[str], None] | None = None,
    ) -> None:
        """Start a background ``SessionUsageStream`` keepalive for *session_id*.

        The equipment sends ``SessionPingQueryType`` messages on the stream; the
        SDK responds with ``SessionPingAnswerType``.  If the stream breaks, the
        optional *on_failure* callback is invoked with ``(session_id, exc)``.

        A ``SessionClosedNotification`` is a different thing entirely: the
        equipment closed the session on purpose, so *on_session_closed* fires
        instead and the keepalive stops rather than retrying.
        """
        if session_id in self._keepalive_threads:
            return  # already running

        stop_event = threading.Event()

        def _run() -> None:
            meta = self._metadata(session_id, client_id)
            while not stop_event.is_set():
                try:
                    def request_generator():
                        # Send one empty answer to open the stream, then yield
                        # SessionPingAnswerType replies to pings as they arrive.
                        # We keep the generator alive until stop_event is set.
                        while not stop_event.is_set():
                            stop_event.wait(timeout=ping_interval_seconds)
                            if stop_event.is_set():
                                return
                            # Yield an answer ping so the equipment knows we are alive
                            yield e132_pb2.SessionUsageStreamRequest(
                                session_ping_answer_from_receiver=e132_pb2.SessionPingAnswerType(
                                    client_id_hash=hash_identifier(client_id)
                                )
                            )

                    stream = self.session_management.SessionUsageStream(
                        request_generator(), metadata=meta
                    )
                    for response in stream:
                        if stop_event.is_set():
                            break
                        # Handle ping query from equipment
                        if response.HasField("session_ping_query_to_receiver"):
                            # The SDK answers via the request_generator above
                            pass
                        elif response.HasField("session_closed_notification"):
                            logger.info(
                                "Session %s received SessionClosedNotification", session_id
                            )
                            stop_event.set()
                            if on_session_closed is not None:
                                try:
                                    on_session_closed(session_id)
                                except Exception:
                                    logger.exception(
                                        "on_session_closed callback failed for %s", session_id
                                    )
                            break
                except grpc.RpcError as exc:
                    if stop_event.is_set():
                        break
                    code = exc.code()
                    if code in (grpc.StatusCode.UNIMPLEMENTED,):
                        # Equipment does not support SessionUsageStream — silent skip
                        logger.debug("SessionUsageStream not implemented, keepalive disabled")
                        break
                    logger.warning(
                        "SessionUsageStream broken for %s (%s: %s) — retrying in %s s",
                        session_id, code, exc.details(), ping_interval_seconds
                    )
                    if on_failure is not None:
                        try:
                            on_failure(session_id, exc)
                        except Exception:
                            pass
                    stop_event.wait(timeout=ping_interval_seconds)
                except Exception as exc:
                    if stop_event.is_set():
                        break
                    logger.warning("SessionUsageStream unexpected error: %s", exc)
                    if on_failure is not None:
                        try:
                            on_failure(session_id, exc)
                        except Exception:
                            pass
                    stop_event.wait(timeout=ping_interval_seconds)

        thread = threading.Thread(
            target=_run,
            name=f"e132-keepalive-{session_id[:8]}",
            daemon=True,
        )
        self._keepalive_threads[session_id] = (thread, stop_event)
        thread.start()
        logger.debug("Started E132 session keepalive for %s", session_id)

    def _metadata(
        self,
        session_id: str | None,
        client_id: str | None,
    ) -> tuple[tuple[str, str], ...]:
        return build_session_metadata(
            session_id,
            client_id,
            include_legacy_session_id=self._include_legacy_session_id_metadata,
        )

    def stop_session_keepalive(self, session_id: str) -> None:
        """Stop the background keepalive for *session_id* (non-blocking)."""
        entry = self._keepalive_threads.pop(session_id, None)
        if entry is None:
            return
        thread, stop_event = entry
        stop_event.set()
        thread.join(timeout=2)
