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
import semi_e179_1225_pb2 as e179_pb2  # noqa: E402


# Mapping from type_id string to SimpleTypeSpecifier enum value.
_TYPE_ID_TO_SIMPLE: dict[str, int] = {
    "F8": e179_pb2.F8,
    "F4": e179_pb2.F4,
    "I8": e179_pb2.I8,
    "I4": e179_pb2.I4,
    "I2": e179_pb2.I2,
    "I1": e179_pb2.I1,
    "U8": e179_pb2.U8,
    "U4": e179_pb2.U4,
    "U2": e179_pb2.U2,
    "U1": e179_pb2.U1,
    "STRING": e179_pb2.STRING,
    "BOOLEAN": e179_pb2.BOOLEAN,
    "DATE_TIME": e179_pb2.DATE_TIME,
}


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

    # ------------------------------------------------------------------
    # Phase 1 methods (unchanged)
    # ------------------------------------------------------------------

    def GetEquipmentStructure(self, request, context):
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetEquipmentStructureResponseType()
        return e125_pb2.GetEquipmentStructureResponseType(
            equipment_structure=e120_pb2.EquipmentElementType(
                name=self._simulator.model.equipment_name,
                description="Phase 2 Hybrid Bonding C2W simulator",
                uid=self._simulator.model.equipment_name,
                model="HB-C2W-9000",
                model_revision="phase2",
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
                    description=f"Phase 2 parameter {parameter.name}",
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
                e125_pb2.SimpleEventType(event_id=event, description=f"Phase 2 event {event}")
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
                    description=f"Phase 2 exception {exception}",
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

    # ------------------------------------------------------------------
    # Phase 2 additions
    # ------------------------------------------------------------------

    def GetUnits(self, request, context):
        """Return the unit catalogue defined on the equipment model."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetUnitsResponseType()
        units = [
            e179_pb2.UnitType(
                unit_id=u["unit_id"],
                symbol=u.get("symbol", u["unit_id"]),
                description=u.get("description", ""),
            )
            for u in self._simulator.model.units
        ]
        return e125_pb2.GetUnitsResponseType(units=units)

    def GetTypeDefinitions(self, request, context):
        """Return SEMI scalar/complex type definitions used by this equipment."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetTypeDefinitionsResponseType()
        type_defs = []
        for td in self._simulator.model.type_definitions:
            type_id = td["type_id"]
            description = td.get("description", "")
            simple_specifier = _TYPE_ID_TO_SIMPLE.get(type_id, e179_pb2.SIMPLE_TYPE_SPECIFIER_UNSPECIFIED)
            type_defs.append(
                e179_pb2.TypeDefinitionType(
                    type_name=type_id,
                    description=description,
                    simple_type=simple_specifier,
                )
            )
        return e125_pb2.GetTypeDefinitionsResponseType(type_definitions=type_defs)

    def GetStateMachines(self, request, context):
        """Return state machine definitions. Phase 2: returns empty list (placeholder)."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetStateMachinesResponseType()
        # Full state machine modelling is deferred; return empty list per Phase 2 scope.
        return e125_pb2.GetStateMachinesResponseType(state_machines=[])

    def GetSEMIObjTypes(self, request, context):
        """Return SEMI object type definitions. Phase 2: returns empty list (placeholder)."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetSEMIObjTypesResponseType()
        return e125_pb2.GetSEMIObjTypesResponseType(obj_types=[])

    def GetEquipmentNodeDescriptions(self, request, context):
        """Return node descriptions for the equipment.

        If ``equipment_node_ids`` is empty, returns the root equipment node
        with all parameters and events as instances.  If specific IDs are
        requested, only the matching root node is returned (unrecognized IDs
        are reported separately).
        """
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetEquipmentNodeDescriptionsResponseType()

        model = self._simulator.model
        root_id = model.equipment_name

        # Build the root node description
        parameter_refs = [
            e125_pb2.EquipmentParameterReferenceType(
                parameter_id=p.name,
                parameter_name=p.name,
            )
            for p in model.parameters
        ]
        simple_event_instances = [
            e125_pb2.SimpleEventInstanceType(
                event_id=event,
                event_name=event,
            )
            for event in model.simple_events
        ]
        exception_instances = [
            e125_pb2.ExceptionInstanceType(
                exception_id=exc,
                exception_name=exc,
            )
            for exc in model.exceptions
        ]

        root_node = e125_pb2.EquipmentNodeDescriptionType(
            equipment_node_id=root_id,
            parameter_references=parameter_refs,
            simple_event_instances=simple_event_instances,
            exception_instances=exception_instances,
        )

        requested_ids = list(request.equipment_node_ids)
        if not requested_ids:
            # Return root node for all-nodes query
            node_descriptions = [root_node]
            unrecognized: list[str] = []
        else:
            node_descriptions = []
            unrecognized = []
            for nid in requested_ids:
                if nid == root_id:
                    node_descriptions.append(root_node)
                else:
                    unrecognized.append(nid)

        return e125_pb2.GetEquipmentNodeDescriptionsResponseType(
            equipment_node_description=e125_pb2.NodeDescriptionResultType(
                node_descriptions=node_descriptions,
                unrecognized_ids=unrecognized,
            )
        )

    def NotifyOnRevisions(self, request, context):
        """Accept revision-notification subscription request.

        Phase 2 does not push live metadata revision notifications; this
        method simply acknowledges the request successfully.
        """
        if self._check_metadata_read(context) is None:
            return e125_pb2.NotifyOnRevisionsResponseType()
        return e125_pb2.NotifyOnRevisionsResponseType()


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
