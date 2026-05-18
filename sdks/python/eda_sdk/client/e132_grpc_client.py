from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import grpc

from simulator.services.phase1 import SessionRecord


GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e132_02_1225_pb2_grpc as e132_grpc  # noqa: E402


@dataclass
class E132GrpcClient:
    endpoint: str

    def __post_init__(self) -> None:
        self._channel = grpc.insecure_channel(self.endpoint)
        self.session_management = e132_grpc.E132SessionManagementStub(self._channel)
        self.security_admin = e132_grpc.E132SecurityAdminStub(self._channel)
        self.interface_discovery = e132_grpc.E132InterfaceDiscoveryStub(self._channel)

    def discover_interfaces(self) -> list[str]:
        response = self.interface_discovery.GetInterfaces(e132_pb2.GetInterfacesRequestType())
        names: list[str] = []
        for equipment in response.equipment_interface_descriptions:
            for group in equipment.session_groups:
                if group.session_manager.name:
                    names.append(group.session_manager.name)
                if group.security_admin.name:
                    names.append(group.security_admin.name)
                names.extend(interface.name for interface in group.interface_descriptions)
        return names

    def establish_session(
        self,
        equipment_name: str,
        principal_id: str,
        password: str,
        consumer_endpoint: str | None = None,
    ) -> SessionRecord:
        equipment_info = self.session_management.GetEquipmentInformation(
            e132_pb2.GetEquipmentInformationRequestType(
                equipment_id=equipment_name,
                client_id=principal_id,
            )
        )
        challenge_hash = hashlib.sha256(equipment_info.challenge_token + password.encode("utf-8")).digest()
        request = e132_pb2.EstablishSessionRequestType(
                equipment_id=equipment_name,
                client_id=principal_id,
                challenge_password_hash=challenge_hash,
                operational_recipient=e132_pb2.CONSUMER,
                notification_recipients=e132_pb2.BOTH,
            )
        if consumer_endpoint:
            host, port = consumer_endpoint.rsplit(":", 1)
            request.http_endpoint.connection_port.target_address = host
            request.http_endpoint.connection_port.port_number = int(port)
            request.http_endpoint.connection_port.use_secure_connection = False
        response = self.session_management.EstablishSession(request)
        return SessionRecord(
            session_id=response.session_id,
            principal_id=principal_id,
            equipment_name=equipment_name,
            established_at=datetime.now(UTC),
        )

    def close_session(self, session_id: str) -> None:
        self.session_management.CloseSession(e132_pb2.CloseSessionRequestType(session_id_to_close=session_id))

    def list_defined_privileges(self) -> list[str]:
        response = self.security_admin.GetDefinedPrivileges(e132_pb2.GetDefinedPrivilegesRequestType())
        return [privilege.privilege_id for privilege in response.privileges]

    def list_acl(self) -> dict[str, list[str]]:
        response = self.security_admin.GetACL(e132_pb2.GetACLRequestType())
        acl: dict[str, list[str]] = {}
        for entry in response.acl_entries:
            assignment = entry.privilege_assignment
            principal_id = assignment.subject.principal.principal_id
            acl[principal_id] = list(assignment.privileges)
        return acl

    def list_active_sessions(self) -> list[str]:
        response = self.security_admin.GetActiveSessions(e132_pb2.GetActiveSessionsRequestType())
        return [session.session_id for session in response.active_sessions]

    def close(self) -> None:
        self._channel.close()
