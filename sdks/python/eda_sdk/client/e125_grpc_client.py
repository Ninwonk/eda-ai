from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import grpc

from eda_sdk.security.hashing import build_session_metadata


GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e125_02_1225_pb2 as e125_pb2  # noqa: E402
import semi_e125_02_1225_pb2_grpc as e125_grpc  # noqa: E402

from eda_sdk.models.metadata import (  # noqa: E402
    EquipmentMetadata,
    EquipmentNode,
    EventDef,
    ExceptionDef,
    MetadataRevisionStatus,
    NodeDescription,
    ParameterDef,
    SemiObjectTypeDef,
    StateMachineDef,
    TypeDef,
    UnitDef,
)
from eda_sdk.transforms.metadata import (  # noqa: E402
    transform_equipment_structure,
    transform_events,
    transform_exceptions,
    transform_node_descriptions,
    transform_parameters,
    transform_semi_object_types,
    transform_state_machines,
    transform_type_definitions,
    transform_units,
)


@dataclass
class E125GrpcClient:
    endpoint: str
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
        self._stub = e125_grpc.E125EquipmentMetadataManagementStub(self._channel)

    # ------------------------------------------------------------------
    # Phase 1 backward-compatible method (returns raw dict)
    # ------------------------------------------------------------------

    def get_metadata(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, object]:
        metadata = self._metadata(session_id, client_id)
        structure = self._stub.GetEquipmentStructure(e125_pb2.GetEquipmentStructureRequestType(), metadata=metadata)
        parameters = self._stub.GetParameters(e125_pb2.GetParametersRequestType(), metadata=metadata)
        events = self._stub.GetSimpleEvents(e125_pb2.GetSimpleEventsRequestType(), metadata=metadata)
        exceptions = self._stub.GetExceptions(e125_pb2.GetExceptionsRequestType(), metadata=metadata)
        revision = self._stub.GetLatestRevision(e125_pb2.GetLatestRevisionRequestType(), metadata=metadata)
        return {
            "equipment_name": structure.equipment_structure.name or equipment_name,
            "revision": revision.metadata_fingerprint,
            "parameters": [
                {
                    "name": parameter.parameter_id,
                    "unit": parameter.unit.unit_id,
                    "type": parameter.type_name,
                    "description": parameter.description,
                }
                for parameter in parameters.parameters
            ],
            "simple_events": [event.event_id for event in events.simple_events],
            "exceptions": [exception.exception_id for exception in exceptions.exceptions],
            "transport": "grpc-e125",
        }

    # ------------------------------------------------------------------
    # Phase 2 typed methods
    # ------------------------------------------------------------------

    def get_equipment_structure(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> EquipmentNode:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetEquipmentStructure(
            e125_pb2.GetEquipmentStructureRequestType(), metadata=meta
        )
        return transform_equipment_structure(response.equipment_structure)

    def get_node_descriptions(
        self,
        equipment_name: str,
        session_id: str | None = None,
        node_ids: list[str] | None = None,
        client_id: str | None = None,
        filter_mask: int = 0,
    ) -> list[NodeDescription]:
        meta = self._metadata(session_id, client_id)
        request = e125_pb2.GetEquipmentNodeDescriptionsRequestType(
            equipment_node_ids=node_ids or [],
            filter=filter_mask,
        )
        response = self._stub.GetEquipmentNodeDescriptions(request, metadata=meta)
        return transform_node_descriptions(response.equipment_node_description)

    def get_parameters(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[ParameterDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetParameters(e125_pb2.GetParametersRequestType(), metadata=meta)
        return transform_parameters(response.parameters)

    def get_state_machines(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[StateMachineDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetStateMachines(e125_pb2.GetStateMachinesRequestType(), metadata=meta)
        return transform_state_machines(response.state_machines)

    def get_events(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[EventDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetSimpleEvents(e125_pb2.GetSimpleEventsRequestType(), metadata=meta)
        return transform_events(response.simple_events)

    def get_exceptions(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[ExceptionDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetExceptions(e125_pb2.GetExceptionsRequestType(), metadata=meta)
        return transform_exceptions(response.exceptions)

    def get_type_definitions(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[TypeDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetTypeDefinitions(
            e125_pb2.GetTypeDefinitionsRequestType(), metadata=meta
        )
        return transform_type_definitions(response.type_definitions)

    def get_units(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[UnitDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetUnits(e125_pb2.GetUnitsRequestType(), metadata=meta)
        return transform_units(response.units)

    def get_semi_object_types(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> list[SemiObjectTypeDef]:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetSEMIObjTypes(e125_pb2.GetSEMIObjTypesRequestType(), metadata=meta)
        return transform_semi_object_types(response.obj_types)

    def get_latest_metadata_revision(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> MetadataRevisionStatus:
        meta = self._metadata(session_id, client_id)
        response = self._stub.GetLatestRevision(
            e125_pb2.GetLatestRevisionRequestType(), metadata=meta
        )
        fingerprint = getattr(response, "metadata_fingerprint", "") or ""
        ts = getattr(response, "revision_date_time", None)
        if ts is not None:
            # google.protobuf.Timestamp → datetime
            try:
                observed_at = datetime.fromtimestamp(
                    ts.seconds + ts.nanos / 1e9, tz=UTC
                )
            except Exception:
                observed_at = datetime.now(UTC)
        else:
            observed_at = datetime.now(UTC)
        return MetadataRevisionStatus(
            equipment_name=equipment_name,
            revision=fingerprint,
            observed_at=observed_at,
            source="get_latest_revision",
            confidence="authoritative",
        )

    def notify_on_revisions(
        self,
        enabled: bool,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> None:
        meta = self._metadata(session_id, client_id)
        response = self._stub.NotifyOnRevisions(
            e125_pb2.NotifyOnRevisionsRequestType(enable=enabled),
            metadata=meta,
        )
        which = response.WhichOneof("error_information")
        if which == "unauthorized_operation_error":
            raise grpc.RpcError(response.unauthorized_operation_error.description)
        if which == "error":
            raise grpc.RpcError(response.error.description)

    def get_full_metadata(
        self,
        equipment_name: str,
        session_id: str | None = None,
        client_id: str | None = None,
    ) -> EquipmentMetadata:
        structure = self.get_equipment_structure(equipment_name, session_id, client_id)
        parameters = self.get_parameters(equipment_name, session_id, client_id)
        events = self.get_events(equipment_name, session_id, client_id)
        exceptions = self.get_exceptions(equipment_name, session_id, client_id)
        state_machines = self.get_state_machines(equipment_name, session_id, client_id)
        type_definitions = self.get_type_definitions(equipment_name, session_id, client_id)
        units = self.get_units(equipment_name, session_id, client_id)
        semi_object_types = self.get_semi_object_types(equipment_name, session_id, client_id)
        revision = self.get_latest_metadata_revision(equipment_name, session_id, client_id)
        return EquipmentMetadata(
            equipment_name=equipment_name,
            structure=structure,
            parameters=parameters,
            events=events,
            exceptions=exceptions,
            state_machines=state_machines,
            type_definitions=type_definitions,
            units=units,
            semi_object_types=semi_object_types,
            revision=revision,
        )

    def close(self) -> None:
        self._channel.close()

    def _metadata(
        self,
        session_id: str | None,
        client_id: str | None,
    ) -> tuple[tuple[str, str], ...]:
        return build_session_metadata(
            session_id,
            client_id,
            include_legacy_session_id=self.include_legacy_session_id_metadata,
        )
