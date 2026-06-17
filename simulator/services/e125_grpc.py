from __future__ import annotations

import sys
from pathlib import Path

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from simulator.services.eda_simulator import Phase1Simulator
from eda_sdk.security.hashing import (
    CLIENT_ID_METADATA_KEY,
    LEGACY_SESSION_ID_METADATA_KEY,
    SESSION_ID_METADATA_KEY,
)


GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e120_02_1225_pb2 as e120_pb2  # noqa: E402
import semi_e125_02_1225_pb2 as e125_pb2  # noqa: E402
import semi_e125_02_1225_pb2_grpc as e125_grpc  # noqa: E402
import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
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

# Exception severity mapping: keyword → ExceptionSeveritySpecifier enum value
_SEVERITY_MAP: dict[str, int] = {
    "fatal":         e125_pb2.FATAL,
    "error":         e125_pb2.ERROR,
    "warning":       e125_pb2.WARNING,
    "informational": e125_pb2.INFORMATIONAL,
}
_DEFAULT_SEVERITY = e125_pb2.WARNING

# Phase 5: per-exception severity assignments for the HB-C2W model
_EXCEPTION_SEVERITY: dict[str, int] = {
    "HeadTemperatureHigh":       e125_pb2.WARNING,
    "AlignmentDrift":            e125_pb2.WARNING,
    "BondForceHigh":             e125_pb2.ERROR,
    "ParticleCritical":          e125_pb2.ERROR,
    "VacuumLow":                 e125_pb2.WARNING,
    "ChuckTemperatureDeviation": e125_pb2.WARNING,
}

# Phase 5: per-exception description strings
_EXCEPTION_DESCRIPTION: dict[str, str] = {
    "HeadTemperatureHigh":       "Bond head temperature exceeded safe operating limit",
    "AlignmentDrift":            "Die-to-wafer alignment offset is drifting beyond tolerance",
    "BondForceHigh":             "Applied bonding force exceeded process window limit",
    "ParticleCritical":          "Surface particle count exceeded critical threshold",
    "VacuumLow":                 "Chuck or pick vacuum level dropped below minimum",
    "ChuckTemperatureDeviation": "Chuck temperature deviated from setpoint beyond tolerance",
}

# Phase 5: per-event description strings
_EVENT_DESCRIPTION: dict[str, str] = {
    "CycleCompleted":             "One complete bond-cycle finished normally",
    "ProcessStarted":             "Equipment processing state entered EXECUTING",
    "ProcessCompleted":           "Equipment processing state returned to IDLE",
    "InspectionCompleted":        "Pre-bond surface inspection scan completed",
    "BondForceDeviationDetected": "Bond force deviated outside the configured process window",
    "AlignmentFailed":            "Die-to-wafer alignment failed to converge within timeout",
    "ParticleThresholdExceeded":  "Surface particle count exceeded the configured warning threshold",
}


def _make_subsystem_element(name: str, description: str) -> e120_pb2.EquipmentElementType:
    """Build a leaf SubsystemType EquipmentElementType node."""
    return e120_pb2.EquipmentElementType(
        name=name,
        description=description,
        uid=name,
        element_type="Subsystem",
        subsystem=e120_pb2.SubsystemType(),
    )


def _make_module_element(
    name: str,
    description: str,
    subsystems: list[e120_pb2.EquipmentElementType],
) -> e120_pb2.EquipmentElementType:
    """Build a ModuleType EquipmentElementType node with given subsystems."""
    return e120_pb2.EquipmentElementType(
        name=name,
        description=description,
        uid=name,
        element_type="Module",
        execution_element=e120_pb2.ExecutionElementType(
            module=e120_pb2.ModuleType(subsystems=subsystems),
        ),
    )


def _build_e120_hierarchy(equipment_name: str) -> e120_pb2.EquipmentElementType:
    """Build the full Phase 5 E120 equipment hierarchy for HB-C2W-9000-A.

    Structure:
      Equipment (HB-C2W-9000-A)
      ├── Module: EFEM
      │   ├── Subsystem: WaferLoadPort_1
      │   ├── Subsystem: WaferLoadPort_2
      │   ├── Subsystem: WaferLoadPort_3
      │   ├── Subsystem: AtmosphericRobot
      │   └── Subsystem: PreAligner
      └── Module: BondingModule
          ├── Subsystem: DiePickAndPlace
          ├── Subsystem: AlignmentSystem
          ├── Subsystem: BondHead
          ├── Subsystem: BondStage
          └── Subsystem: PreBondInspection
    """
    efem_subsystems = [
        _make_subsystem_element("WaferLoadPort_1",  "FOUP load port 1 — process wafers"),
        _make_subsystem_element("WaferLoadPort_2",  "FOUP load port 2 — process wafers"),
        _make_subsystem_element("WaferLoadPort_3",  "FOUP load port 3 — carrier wafers"),
        _make_subsystem_element("AtmosphericRobot", "Atmospheric wafer-handling robot"),
        _make_subsystem_element("PreAligner",       "Wafer pre-alignment station"),
    ]
    bonding_subsystems = [
        _make_subsystem_element("DiePickAndPlace",   "High-accuracy die pick-and-place head"),
        _make_subsystem_element("AlignmentSystem",   "Optical die-to-wafer alignment subsystem"),
        _make_subsystem_element("BondHead",          "Bond head assembly with force and temperature control"),
        _make_subsystem_element("BondStage",         "Heated bonding stage with vacuum chuck"),
        _make_subsystem_element("PreBondInspection", "Pre-bond surface particle detection and inspection"),
    ]
    modules = [
        _make_module_element("EFEM",          "Equipment Front-End Module — wafer handling and load ports", efem_subsystems),
        _make_module_element("BondingModule", "Bonding module — die pick, align, bond, and inspect",       bonding_subsystems),
    ]
    return e120_pb2.EquipmentElementType(
        name=equipment_name,
        description="Hybrid Bonding Chip-to-Wafer (C2W) simulator — Phase 5",
        uid=equipment_name,
        model="HB-C2W-9000",
        model_revision="phase5",
        element_type="Equipment",
        execution_element=e120_pb2.ExecutionElementType(
            equipment=e120_pb2.EquipmentType(modules=modules),
        ),
    )


def _build_state_machines() -> list[e125_pb2.StateMachineType]:
    """Build Phase 5 E164-aligned state machine definitions for the HB-C2W equipment."""

    def _sm(
        sm_id: str,
        description: str,
        states: list[tuple[str, str]],          # [(state_id, description), ...]
        transitions: list[tuple[str, str, str, str]],  # [(tr_id, name, src, tgt), ...]
    ) -> e125_pb2.StateMachineType:
        state_types = [
            e125_pb2.StateType(state_id=s[0], state_name=s[0], description=s[1])
            for s in states
        ]
        transition_types = [
            e125_pb2.TransitionType(
                transition_id=t[0],
                transition_name=t[1],
                source_state_id=t[2],
                target_state_id=t[3],
            )
            for t in transitions
        ]
        # Build E164 event IDs for each transition
        event_types = [
            e125_pb2.StateMachineEventType(
                event_id=f"{sm_id}:{t[0]}:{t[2]}-{t[3]}",
                description=f"{t[1]}: {t[2]} → {t[3]}",
            )
            for t in transitions
        ]
        return e125_pb2.StateMachineType(
            state_machine_id=sm_id,
            description=description,
            top=e125_pb2.StateType(
                state_id=sm_id,
                state_name=sm_id,
                sub_state=e125_pb2.StatesType(states=state_types),
            ),
            transitions=transition_types,
            events=event_types,
        )

    return [
        _sm(
            "ControlState",
            "E30 equipment-level control state (E164 §4.3.1)",
            [
                ("OFFLINE",            "Equipment is offline"),
                ("ATTEMPTING_ONLINE",  "Equipment attempting to go online"),
                ("ONLINE_LOCAL",       "Equipment online, local control mode"),
                ("ONLINE_REMOTE",      "Equipment online, remote control mode"),
            ],
            [
                ("1", "GoOnline",          "OFFLINE",           "ATTEMPTING_ONLINE"),
                ("2", "OnlineRemote",      "ATTEMPTING_ONLINE", "ONLINE_REMOTE"),
                ("3", "SwitchToLocal",     "ONLINE_REMOTE",     "ONLINE_LOCAL"),
                ("4", "SwitchToRemote",    "ONLINE_LOCAL",      "ONLINE_REMOTE"),
                ("5", "GoOffline",         "ONLINE_REMOTE",     "OFFLINE"),
            ],
        ),
        _sm(
            "ProcessingState",
            "E30 equipment-level processing state (E164 §4.3.2)",
            [
                ("IDLE",      "Equipment idle, no active process"),
                ("SETUP",     "Equipment performing process setup"),
                ("READY",     "Equipment ready to start execution"),
                ("EXECUTING", "Equipment actively executing a process"),
                ("PAUSE",     "Execution paused"),
            ],
            [
                ("1", "StartSetup",    "IDLE",      "SETUP"),
                ("2", "ReadyToRun",    "SETUP",     "READY"),
                ("3", "StartExec",     "READY",     "EXECUTING"),
                ("4", "PauseExec",     "EXECUTING", "PAUSE"),
                ("5", "ResumeExec",    "PAUSE",     "EXECUTING"),
                ("6", "CompleteExec",  "EXECUTING", "IDLE"),
            ],
        ),
        _sm(
            "ProcessJobState",
            "E40 process-job state for BondingModule (E164 §4.4.2)",
            [
                ("QUEUED",            "Process job queued"),
                ("SETTING_UP",        "Process job setting up"),
                ("WAIT_FOR_START",    "Process job waiting for start signal"),
                ("PROCESSING",        "Process job executing"),
                ("PROCESS_COMPLETE",  "Process job completed normally"),
                ("STOPPING",          "Process job stopping"),
                ("PAUSING",           "Process job pausing"),
                ("PAUSED",            "Process job paused"),
                ("ABORTING",          "Process job aborting"),
                ("STOPPED",           "Process job stopped"),
                ("ABORTED",           "Process job aborted"),
            ],
            [
                ("1", "SelectForSetup",  "QUEUED",           "SETTING_UP"),
                ("2", "ReadyToStart",    "SETTING_UP",       "WAIT_FOR_START"),
                ("3", "StartProcessing", "WAIT_FOR_START",   "PROCESSING"),
                ("4", "Complete",        "PROCESSING",       "PROCESS_COMPLETE"),
                ("5", "InitiateStop",    "PROCESSING",       "STOPPING"),
                ("6", "Stopped",         "STOPPING",         "STOPPED"),
                ("7", "InitiateAbort",   "PROCESSING",       "ABORTING"),
                ("8", "Aborted",         "ABORTING",         "ABORTED"),
                ("9", "InitiatePause",   "PROCESSING",       "PAUSING"),
                ("10", "Paused",         "PAUSING",          "PAUSED"),
                ("11", "Resume",         "PAUSED",           "PROCESSING"),
            ],
        ),
        _sm(
            "ControlJobState",
            "E94 control-job state at equipment level (E164 §4.4.3)",
            [
                ("QUEUED",          "Control job queued"),
                ("SELECTED",        "Control job selected"),
                ("WAIT_FOR_START",  "Control job waiting for start"),
                ("EXECUTING",       "Control job executing"),
                ("PAUSED",          "Control job paused"),
                ("COMPLETED",       "Control job completed"),
                ("STOPPED",         "Control job stopped"),
                ("ABORTED",         "Control job aborted"),
            ],
            [
                ("1", "Select",       "QUEUED",        "SELECTED"),
                ("2", "WaitStart",    "SELECTED",      "WAIT_FOR_START"),
                ("3", "Execute",      "WAIT_FOR_START","EXECUTING"),
                ("4", "Pause",        "EXECUTING",     "PAUSED"),
                ("5", "Resume",       "PAUSED",        "EXECUTING"),
                ("6", "Complete",     "EXECUTING",     "COMPLETED"),
                ("7", "Stop",         "EXECUTING",     "STOPPED"),
                ("8", "Abort",        "EXECUTING",     "ABORTED"),
            ],
        ),
        _sm(
            "LoadPortTransferState",
            "E87 load port transfer state for each WaferLoadPort (E164 §4.5)",
            [
                ("OUT_OF_SERVICE",    "Load port out of service"),
                ("TRANSFER_BLOCKED",  "Transfer blocked"),
                ("READY_TO_LOAD",     "Ready to accept a carrier"),
                ("READY_TO_UNLOAD",   "Ready to release a carrier"),
                ("IN_SERVICE",        "Load port in normal service"),
            ],
            [
                ("1", "InService",      "OUT_OF_SERVICE",   "IN_SERVICE"),
                ("2", "OutOfService",   "IN_SERVICE",       "OUT_OF_SERVICE"),
                ("3", "ReadyLoad",      "IN_SERVICE",       "READY_TO_LOAD"),
                ("4", "CarrierLoaded",  "READY_TO_LOAD",    "READY_TO_UNLOAD"),
                ("5", "CarrierUnloaded","READY_TO_UNLOAD",  "IN_SERVICE"),
            ],
        ),
        _sm(
            "AccessModeState",
            "E87 access mode state for each WaferLoadPort (E164 §4.5)",
            [
                ("MANUAL", "Manual access mode"),
                ("AUTO",   "Automated access mode"),
            ],
            [
                ("1", "SetAuto",   "MANUAL", "AUTO"),
                ("2", "SetManual", "AUTO",   "MANUAL"),
            ],
        ),
        _sm(
            "ModuleProcessState",
            "E157 module process state — shared by EFEM and BondingModule (E164 §4.6)",
            [
                ("IDLE",       "Module idle"),
                ("SETUP",      "Module performing setup"),
                ("EXECUTING",  "Module executing a process step"),
                ("IDLE_HOLD",  "Module idle but held for maintenance"),
            ],
            [
                ("1", "StartSetup",   "IDLE",      "SETUP"),
                ("2", "Execute",      "SETUP",     "EXECUTING"),
                ("3", "Complete",     "EXECUTING", "IDLE"),
                ("4", "HoldIdle",     "IDLE",      "IDLE_HOLD"),
                ("5", "ReleaseHold",  "IDLE_HOLD", "IDLE"),
            ],
        ),
        _sm(
            "BondCycleState",
            "Equipment-specific bond-cycle state for BondingModule (simulator_extended)",
            [
                ("WAITING",    "Bond cycle waiting for next die"),
                ("PICKING",    "Picking die from carrier wafer"),
                ("ALIGNING",   "Aligning die to target wafer"),
                ("BONDING",    "Pressing and bonding die to wafer"),
                ("INSPECTING", "Post-bond inspection of bonded die"),
            ],
            [
                ("1", "StartPick",    "WAITING",   "PICKING"),
                ("2", "StartAlign",   "PICKING",   "ALIGNING"),
                ("3", "StartBond",    "ALIGNING",  "BONDING"),
                ("4", "StartInspect", "BONDING",   "INSPECTING"),
                ("5", "CycleComplete","INSPECTING","WAITING"),
            ],
        ),
        _sm(
            "RobotState",
            "Equipment-specific atmospheric robot state (simulator_extended)",
            [
                ("IDLE",        "Robot idle at home position"),
                ("EXTENDING",   "Robot arm extending"),
                ("RETRACTING",  "Robot arm retracting"),
                ("ROTATING",    "Robot arm rotating"),
            ],
            [
                ("1", "Extend",   "IDLE",       "EXTENDING"),
                ("2", "Retract",  "EXTENDING",  "RETRACTING"),
                ("3", "GoIdle",   "RETRACTING", "IDLE"),
                ("4", "Rotate",   "IDLE",       "ROTATING"),
                ("5", "DoneRot",  "ROTATING",   "IDLE"),
            ],
        ),
    ]


class E125EquipmentMetadataManagementServicer(e125_grpc.E125EquipmentMetadataManagementServicer):
    def __init__(self, simulator: Phase1Simulator) -> None:
        self._simulator = simulator

    def _check_metadata_read(self, context) -> str | None:
        """Validate session and metadata.read privilege. Returns session_id or None on error.

        Does NOT call context.abort() — callers are responsible for returning a
        structured SEMI error response (StatusCode.OK with error field populated).
        """
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            return None
        try:
            self._simulator._require_session(session_id, "metadata.read")
            return session_id
        except PermissionError:
            return None

    def _get_session_id_or_error(self, context) -> tuple[str | None, str | None]:
        """Return (session_id, error_description) pair.

        When session_id is None, error_description carries the reason:
          - "missing E132 session id" — no session metadata
          - other string — PermissionError from _require_session
        """
        session_id = _session_id_from_metadata(self._simulator, context.invocation_metadata())
        if not session_id:
            return None, "missing E132 session id"
        try:
            self._simulator._require_session(session_id, "metadata.read")
            return session_id, None
        except PermissionError as exc:
            return None, str(exc)

    # ------------------------------------------------------------------
    # Phase 5: full E120 equipment hierarchy
    # ------------------------------------------------------------------

    def GetEquipmentStructure(self, request, context):
        """Return the full E120 equipment hierarchy (Equipment → Modules → Subsystems)."""
        session_id, error_desc = self._get_session_id_or_error(context)
        if session_id is None:
            if error_desc == "missing E132 session id":
                return e125_pb2.GetEquipmentStructureResponseType(
                    error=e179_pb2.ErrorType(source="E125", code=-1, description=error_desc)
                )
            return e125_pb2.GetEquipmentStructureResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=error_desc or "")
            )
        return e125_pb2.GetEquipmentStructureResponseType(
            equipment_structure=_build_e120_hierarchy(self._simulator.model.equipment_name)
        )

    # ------------------------------------------------------------------
    # Phase 5: rich parameter catalog
    # ------------------------------------------------------------------

    def GetParameters(self, request, context):
        """Return E164-aligned parameters, optionally filtered by equipment_node_ids."""
        session_id, error_desc = self._get_session_id_or_error(context)
        if session_id is None:
            if error_desc == "missing E132 session id":
                return e125_pb2.GetParametersResponseType(
                    error=e179_pb2.ErrorType(source="E125", code=-1, description=error_desc)
                )
            return e125_pb2.GetParametersResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=error_desc or "")
            )
        model = self._simulator.model
        params = model.parameters
        unrecognized: list[str] = []
        if request.equipment_node_ids:
            node_ids = {_normalize_node_id(nid, model.equipment_name) for nid in request.equipment_node_ids}
            root_id = model.equipment_name
            # Validate requested node IDs
            known_nodes = {p.subsystem_path for p in params if p.subsystem_path} | {root_id}
            unrecognized = [nid for nid in node_ids if nid not in known_nodes]
            params = tuple(
                p for p in params
                if (not p.subsystem_path and root_id in node_ids) or p.subsystem_path in node_ids
            )
        return e125_pb2.GetParametersResponseType(
            parameters=[
                e125_pb2.ParameterType(
                    parameter_id=p.name,
                    type_name=p.type_id,
                    description=p.description or p.name,
                    unit=e125_pb2.ParameterUnitType(unit_id=p.unit),
                )
                for p in params
            ],
            unrecognized_ids=unrecognized,
        )

    # ------------------------------------------------------------------
    # Phase 5: full event and exception catalog
    # ------------------------------------------------------------------

    def GetSimpleEvents(self, request, context):
        """Return simple events, optionally filtered by equipment_node_ids."""
        session_id, error_desc = self._get_session_id_or_error(context)
        if session_id is None:
            if error_desc == "missing E132 session id":
                return e125_pb2.GetSimpleEventsResponseType(
                    error=e179_pb2.ErrorType(source="E125", code=-1, description=error_desc)
                )
            return e125_pb2.GetSimpleEventsResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=error_desc or "")
            )
        model = self._simulator.model
        events = list(model.simple_events)
        unrecognized: list[str] = []
        if request.equipment_node_ids:
            node_ids = {_normalize_node_id(nid, model.equipment_name) for nid in request.equipment_node_ids}
            known_nodes = {model.equipment_name} | {
                node_id for evt, node_id in model.event_node_assignments
            }
            unrecognized = [nid for nid in node_ids if nid not in known_nodes]
            node_event_map: dict[str, str] = dict(model.event_node_assignments)
            root_id = model.equipment_name
            events = [
                evt for evt in events
                if node_event_map.get(evt, root_id) in node_ids
            ]
        return e125_pb2.GetSimpleEventsResponseType(
            simple_events=[
                e125_pb2.SimpleEventType(
                    event_id=event,
                    description=_EVENT_DESCRIPTION.get(event, event),
                )
                for event in events
            ],
            unrecognized_ids=unrecognized,
        )

    def GetExceptions(self, request, context):
        """Return exception definitions, optionally filtered by equipment_node_ids."""
        session_id, error_desc = self._get_session_id_or_error(context)
        if session_id is None:
            if error_desc == "missing E132 session id":
                return e125_pb2.GetExceptionsResponseType(
                    error=e179_pb2.ErrorType(source="E125", code=-1, description=error_desc)
                )
            return e125_pb2.GetExceptionsResponseType(
                unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(description=error_desc or "")
            )
        model = self._simulator.model
        exceptions = list(model.exceptions)
        unrecognized: list[str] = []
        if request.equipment_node_ids:
            node_ids = {_normalize_node_id(nid, model.equipment_name) for nid in request.equipment_node_ids}
            known_nodes = {model.equipment_name} | {
                node_id for exc_id, node_id in model.exception_node_assignments
            }
            unrecognized = [nid for nid in node_ids if nid not in known_nodes]
            node_exc_map: dict[str, str] = dict(model.exception_node_assignments)
            root_id = model.equipment_name
            exceptions = [
                exc for exc in exceptions
                if node_exc_map.get(exc, root_id) in node_ids
            ]
        return e125_pb2.GetExceptionsResponseType(
            exceptions=[
                e125_pb2.ExceptionType(
                    exception_id=exc,
                    description=_EXCEPTION_DESCRIPTION.get(exc, exc),
                    severity=_EXCEPTION_SEVERITY.get(exc, _DEFAULT_SEVERITY),
                )
                for exc in exceptions
            ],
            unrecognized_ids=unrecognized,
        )

    # ------------------------------------------------------------------
    # Phase 5: E164-aligned state machine definitions
    # ------------------------------------------------------------------

    def GetStateMachines(self, request, context):
        """Return full E164-aligned state machine definitions for the HB-C2W model."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetStateMachinesResponseType()
        state_machines = _build_state_machines()
        return e125_pb2.GetStateMachinesResponseType(
            state_machines=state_machines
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
    # Phase 2 additions (unchanged)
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

    def GetSEMIObjTypes(self, request, context):
        """Return SEMI object type definitions. Returns empty list (placeholder)."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetSEMIObjTypesResponseType()
        return e125_pb2.GetSEMIObjTypesResponseType(obj_types=[])

    # ------------------------------------------------------------------
    # Phase 5: per-node parameter / event / exception associations
    # ------------------------------------------------------------------

    def GetEquipmentNodeDescriptions(self, request, context):
        """Return node descriptions with per-subsystem parameter / event / exception / state machine refs.

        If ``equipment_node_ids`` is empty, returns all known nodes.
        Otherwise only requested IDs are returned; unrecognized IDs are reported.
        """
        if self._check_metadata_read(context) is None:
            return e125_pb2.GetEquipmentNodeDescriptionsResponseType()

        model = self._simulator.model
        root_id = model.equipment_name

        # Build mapping: node_id → [EquipmentParameter]
        node_params: dict[str, list] = {root_id: []}
        for p in model.parameters:
            if p.subsystem_path:
                node_params.setdefault(p.subsystem_path, []).append(p)
            else:
                node_params[root_id].append(p)

        # Build per-node event and exception instance lists from model assignments
        node_event_map: dict[str, str] = dict(model.event_node_assignments)
        node_exc_map: dict[str, str] = dict(model.exception_node_assignments)

        node_events: dict[str, list] = {root_id: []}
        for ev in model.simple_events:
            target_node = node_event_map.get(ev, root_id)
            node_events.setdefault(target_node, []).append(
                e125_pb2.SimpleEventInstanceType(event_id=ev, event_name=ev)
            )

        node_exceptions: dict[str, list] = {root_id: []}
        for exc in model.exceptions:
            target_node = node_exc_map.get(exc, root_id)
            node_exceptions.setdefault(target_node, []).append(
                e125_pb2.ExceptionInstanceType(exception_id=exc, exception_name=exc)
            )

        # Build per-node state machine instances from model state_machines
        node_sm_instances: dict[str, list] = {}
        for sm in model.state_machines:
            scope = sm["scope"]
            # Map "Equipment" scope to the root equipment node
            node_id = root_id if scope == "Equipment" else scope
            node_sm_instances.setdefault(node_id, []).append(
                e125_pb2.StateMachineInstanceType(
                    state_machine_id=sm["sm_id"],
                    state_machine_name=sm["sm_id"],
                )
            )

        # All known nodes are the union of nodes that have parameters, events, exceptions, or SMs
        all_known: set[str] = set(node_params) | set(node_events) | set(node_exceptions) | set(node_sm_instances)

        def _make_node(node_id: str) -> e125_pb2.EquipmentNodeDescriptionType:
            params = node_params.get(node_id, [])
            param_refs = [
                e125_pb2.EquipmentParameterReferenceType(
                    parameter_id=p.name, parameter_name=p.name,
                )
                for p in params
            ]
            return e125_pb2.EquipmentNodeDescriptionType(
                equipment_node_id=node_id,
                parameter_references=param_refs,
                simple_event_instances=node_events.get(node_id, []),
                exception_instances=node_exceptions.get(node_id, []),
                state_machine_instances=node_sm_instances.get(node_id, []),
            )

        all_node_ids = sorted(all_known)
        requested_ids = [_normalize_node_id(nid, model.equipment_name) for nid in request.equipment_node_ids]

        if not requested_ids:
            node_descriptions = [_apply_node_description_filter(_make_node(nid), request.filter) for nid in all_node_ids]
            unrecognized: list[str] = []
        else:
            node_descriptions = []
            unrecognized = []
            for nid in requested_ids:
                if nid in all_known:
                    node_descriptions.append(_apply_node_description_filter(_make_node(nid), request.filter))
                else:
                    unrecognized.append(nid)

        return e125_pb2.GetEquipmentNodeDescriptionsResponseType(
            equipment_node_description=e125_pb2.NodeDescriptionResultType(
                node_descriptions=node_descriptions,
                unrecognized_ids=unrecognized,
            )
        )

    def NotifyOnRevisions(self, request, context):
        """Accept revision-notification subscription request (acknowledgement only)."""
        if self._check_metadata_read(context) is None:
            return e125_pb2.NotifyOnRevisionsResponseType()
        return e125_pb2.NotifyOnRevisionsResponseType()

    def EquipmentMetadataNotificationUsageStream(self, request_iterator, context):
        if self._check_metadata_read(context) is None:
            return
        timestamp = Timestamp()
        timestamp.FromJsonString(self._simulator.model.revision_datetime)
        yield e125_pb2.EquipmentMetadataNotificationUsageStreamResponse(
            metadata_revised_notification=e125_pb2.MetadataRevisedNotificationType(
                revision_date_time=timestamp,
                metadata_fingerprint=self._simulator.model.revision,
            )
        )
        for _ in request_iterator:
            if not context.is_active():
                return


def add_e125_servicers(server: grpc.Server, simulator: Phase1Simulator) -> None:
    e125_grpc.add_E125EquipmentMetadataManagementServicer_to_server(
        E125EquipmentMetadataManagementServicer(simulator),
        server,
    )


def _metadata_value(metadata, key: str) -> str | None:
    normalized_key = key.lower()
    for item in metadata:
        if item.key.lower() == normalized_key:
            return item.value
    return None


def _apply_node_description_filter(node, filter_mask: int):
    if filter_mask & 1:
        node.ClearField("exception_instances")
    if filter_mask & 2:
        node.ClearField("parameter_references")
    if filter_mask & 4:
        node.ClearField("semi_obj_type_references")
    if filter_mask & 8:
        node.ClearField("simple_event_instances")
    if filter_mask & 16:
        node.ClearField("state_machine_instances")
    if filter_mask & 32:
        node.ClearField("state_machine_references")
    return node


def _session_id_from_metadata(simulator: Phase1Simulator, metadata) -> str | None:
    return simulator.resolve_session_reference(
        session_id=_metadata_value(metadata, LEGACY_SESSION_ID_METADATA_KEY),
        session_id_hash=_metadata_value(metadata, SESSION_ID_METADATA_KEY),
        client_id_hash=_metadata_value(metadata, CLIENT_ID_METADATA_KEY),
    )


def _normalize_node_id(node_id: str, equipment_name: str) -> str:
    value = node_id.strip("/")
    for prefix in ("Equipment/", f"{equipment_name}/"):
        if value.startswith(prefix):
            return value[len(prefix):] or equipment_name
    if value in {"Equipment", equipment_name}:
        return equipment_name
    return value
