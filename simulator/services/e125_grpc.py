from __future__ import annotations

import sys
from pathlib import Path

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from simulator.services.phase1 import Phase1Simulator


GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e120_02_1225_pb2 as e120_pb2  # noqa: E402
import semi_e125_02_1225_pb2 as e125_pb2  # noqa: E402
import semi_e125_02_1225_pb2_grpc as e125_grpc  # noqa: E402


class E125EquipmentMetadataManagementServicer(e125_grpc.E125EquipmentMetadataManagementServicer):
    def __init__(self, simulator: Phase1Simulator) -> None:
        self._simulator = simulator

    def _check_metadata_read(self, context) -> str | None:
        """Validate session and metadata.read privilege. Returns session_id or None on error."""
        session_id = _metadata_value(context.invocation_metadata(), "session-id")
        if not session_id:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing E132 session id")
            return None
        try:
            self._simulator._require_session(session_id, "metadata.read")
            return session_id
        except PermissionError as exc:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, str(exc))
            return None

    def GetEquipmentStructure(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetEquipmentStructureResponseType()
        return e125_pb2.GetEquipmentStructureResponseType(
            equipment_structure=e120_pb2.EquipmentElementType(
                name=self._simulator.model.equipment_name,
                description="Phase 1 Hybrid Bonding C2W simulator",
                uid=self._simulator.model.equipment_name,
                model="HB-C2W-9000",
                model_revision="phase1",
            )
        )

    def GetParameters(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetParametersResponseType()
        return e125_pb2.GetParametersResponseType(
            parameters=[
                e125_pb2.ParameterType(
                    parameter_id=parameter.name,
                    type_name="F8",
                    description=f"Phase 1 parameter {parameter.name}",
                    unit=e125_pb2.ParameterUnitType(unit_id=parameter.unit),
                )
                for parameter in self._simulator.model.parameters
            ]
        )

    def GetSimpleEvents(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetSimpleEventsResponseType()
        return e125_pb2.GetSimpleEventsResponseType(
            simple_events=[
                e125_pb2.SimpleEventType(event_id=event, description=f"Phase 1 event {event}")
                for event in self._simulator.model.simple_events
            ]
        )

    def GetExceptions(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetExceptionsResponseType()
        return e125_pb2.GetExceptionsResponseType(
            exceptions=[
                e125_pb2.ExceptionType(
                    exception_id=exception,
                    description=f"Phase 1 exception {exception}",
                    severity=3,
                )
                for exception in self._simulator.model.exceptions
            ]
        )

    def GetLatestRevision(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetLatestRevisionResponseType()
        timestamp = Timestamp()
        timestamp.FromJsonString(self._simulator.model.revision_datetime)
        return e125_pb2.GetLatestRevisionResponseType(
            revision_date_time=timestamp,
            metadata_fingerprint=self._simulator.model.revision,
        )


def add_e125_servicers(server: grpc.Server, simulator: Phase1Simulator) -> None:
    e125_grpc.add_E125EquipmentMetadataManagementServicer_to_server(
        E125EquipmentMetadataManagementServicer(simulator),
        server,
    )


def _metadata_value(metadata, key: str) -> str | None:
    for item in metadata:
        if item.key == key:
            return item.value
    return None
