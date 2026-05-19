from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import grpc


GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e125_02_1225_pb2 as e125_pb2  # noqa: E402
import semi_e125_02_1225_pb2_grpc as e125_grpc  # noqa: E402


@dataclass
class E125GrpcClient:
    endpoint: str

    def __post_init__(self) -> None:
        self._channel = grpc.insecure_channel(self.endpoint)
        self._stub = e125_grpc.E125EquipmentMetadataManagementStub(self._channel)

    def get_metadata(self, equipment_name: str, session_id: str | None = None) -> dict[str, object]:
        metadata = [("session-id", session_id)] if session_id else []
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

    def close(self) -> None:
        self._channel.close()
