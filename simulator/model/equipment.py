from __future__ import annotations

from dataclasses import dataclass

from simulator.config.defaults import DEFAULT_EQUIPMENT_NAME


@dataclass(frozen=True)
class EquipmentParameter:
    name: str
    unit: str
    nominal: float
    type_id: str = "F8"         # F8=float64, STRING, BOOLEAN, U4=uint32, I8=int64
    subsystem_path: str = ""    # E120 node path, e.g. "BondingModule/BondHead"
    description: str = ""


@dataclass(frozen=True)
class EquipmentModel:
    equipment_name: str
    parameters: tuple[EquipmentParameter, ...]
    simple_events: tuple[str, ...]
    exceptions: tuple[str, ...]
    revision: str = "phase5-static-rev-1"
    revision_datetime: str = "2026-01-01T00:00:00Z"
    # Phase 2 additions
    units: tuple[dict[str, str], ...] = ()
    type_definitions: tuple[dict[str, str], ...] = ()
    state_machines: tuple[dict[str, str], ...] = ()
    modules: tuple[dict[str, str], ...] = ()
    # Phase 5: node assignments for events and exceptions (event_id → node_id)
    event_node_assignments: tuple[tuple[str, str], ...] = ()
    exception_node_assignments: tuple[tuple[str, str], ...] = ()


def default_equipment_model() -> EquipmentModel:
    """Build the Phase 5 HB-C2W-9000 equipment model.

    Implements the full E164-aligned parameter catalog defined in
    docs/01-eda-server-simulator.md §3.4.6 (Hybrid Bonding C2W Equipment Model).
    The four DCP-default parameters (BondForce, HeadTemperature,
    AlignmentAccuracy, ParticleCount_Surface) are preserved with identical
    names and nominal values so all existing DCP plans continue to work.
    """
    # Each entry: (name, unit, nominal, type_id, subsystem_path, description)
    _param_defs: list[tuple[str, str, float, str, str, str]] = [
        # ------------------------------------------------------------------ #
        # Equipment-level  (E30 / E94 / E164)
        # ------------------------------------------------------------------ #
        ("ControlStateCurrState",       "-",       0.0, "STRING", "",
         "E30 ControlState current state"),
        ("ProcessingStateCurrState",    "-",       0.0, "STRING", "",
         "E30 ProcessingState current state"),
        ("ControlJobId",                "-",       0.0, "STRING", "",
         "E94 Control Job ID"),
        ("ControlJobCurrState",         "-",       0.0, "STRING", "",
         "E94 ControlJobState current state"),

        # ------------------------------------------------------------------ #
        # EFEM module-level  (E157)
        # ------------------------------------------------------------------ #
        ("EFEM_ModuleProcessCurrState", "-",       0.0, "STRING", "EFEM",
         "E157 EFEM ModuleProcessState current state"),
        ("EFEM_RCID",                   "-",       0.0, "STRING", "EFEM",
         "E157 Recipe/Command ID for EFEM"),
        ("EFEM_StepID",                 "-",       0.0, "STRING", "EFEM",
         "E157 Step ID for EFEM"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_1  (E87)
        # ------------------------------------------------------------------ #
        ("LP1_WaferPresent",            "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_1",
         "Wafer present sensor at load port 1"),
        ("LP1_FoupDocked",              "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_1",
         "FOUP docked at load port 1"),
        ("LP1_SlotMap",                 "-",       0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "Slot map string for load port 1"),
        ("LP1_LoadPortTransferCurrState", "-",     0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "E87 LoadPortTransferState current state"),
        ("LP1_AccessModeCurrState",     "-",       0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_2  (E87)
        # ------------------------------------------------------------------ #
        ("LP2_WaferPresent",            "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_2",
         "Wafer present sensor at load port 2"),
        ("LP2_FoupDocked",              "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_2",
         "FOUP docked at load port 2"),
        ("LP2_SlotMap",                 "-",       0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "Slot map string for load port 2"),
        ("LP2_LoadPortTransferCurrState", "-",     0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "E87 LoadPortTransferState current state"),
        ("LP2_AccessModeCurrState",     "-",       0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_3  (carrier wafers, E87)
        # ------------------------------------------------------------------ #
        ("LP3_WaferPresent",            "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_3",
         "Wafer present sensor at load port 3 (carrier)"),
        ("LP3_FoupDocked",              "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_3",
         "FOUP docked at load port 3 (carrier)"),
        ("LP3_SlotMap",                 "-",       0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "Slot map string for load port 3"),
        ("LP3_LoadPortTransferCurrState", "-",     0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "E87 LoadPortTransferState current state"),
        ("LP3_AccessModeCurrState",     "-",       0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # AtmosphericRobot
        # ------------------------------------------------------------------ #
        ("Robot_ArmExtend",             "mm",      0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm extension position"),
        ("Robot_ArmRotate",             "deg",     0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm rotation angle"),
        ("Robot_ArmZ",                  "mm",      0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm Z-axis position"),
        ("Robot_WaferPresent",          "-",       0.0, "BOOLEAN", "EFEM/AtmosphericRobot",
         "Wafer present on robot end-effector"),
        ("Robot_TransferCount",         "count",   0.0, "U4", "EFEM/AtmosphericRobot",
         "Cumulative wafer transfer count"),

        # ------------------------------------------------------------------ #
        # PreAligner
        # ------------------------------------------------------------------ #
        ("PreAligner_WaferNotchAngle",  "deg",     0.0, "F8", "EFEM/PreAligner",
         "Detected wafer notch angle after pre-alignment"),
        ("PreAligner_AlignmentStatus",  "-",       0.0, "STRING", "EFEM/PreAligner",
         "Pre-aligner status (ALIGNED / FAILED / IDLE)"),

        # ------------------------------------------------------------------ #
        # BondingModule module-level  (E157 / E40)
        # ------------------------------------------------------------------ #
        ("BM_ModuleProcessCurrState",   "-",       0.0, "STRING", "BondingModule",
         "E157 BondingModule ModuleProcessState current state"),
        ("BM_RCID",                     "-",       0.0, "STRING", "BondingModule",
         "E157 Recipe/Command ID for bonding module"),
        ("BM_StepID",                   "-",       0.0, "STRING", "BondingModule",
         "E157 Step ID for bonding module"),
        ("BM_ProcessJobId",             "-",       0.0, "STRING", "BondingModule",
         "E40 Process Job ID"),
        ("BM_ProcessJobCurrState",      "-",       0.0, "STRING", "BondingModule",
         "E40 ProcessJobState current state"),
        ("BM_ProcessJobPrevState",      "-",       0.0, "STRING", "BondingModule",
         "E40 ProcessJobState previous state"),

        # ------------------------------------------------------------------ #
        # DiePickAndPlace
        # ------------------------------------------------------------------ #
        ("PickForce",                   "N",       5.0, "F8", "BondingModule/DiePickAndPlace",
         "Applied die pick force"),
        ("PlacementForce",              "N",       8.0, "F8", "BondingModule/DiePickAndPlace",
         "Applied die placement force"),
        ("PickVacuumLevel",             "kPa",   -85.0, "F8", "BondingModule/DiePickAndPlace",
         "Vacuum level at pick nozzle"),
        ("DieThickness",                "µm",     50.0, "F8", "BondingModule/DiePickAndPlace",
         "Measured die thickness"),
        ("DieSize_X",                   "mm",      2.0, "F8", "BondingModule/DiePickAndPlace",
         "Die X dimension"),
        ("DieSize_Y",                   "mm",      2.0, "F8", "BondingModule/DiePickAndPlace",
         "Die Y dimension"),
        ("PickCycleTime",               "sec",     0.8, "F8", "BondingModule/DiePickAndPlace",
         "Pick cycle time"),
        ("DieShiftCompensation_X",      "µm",      0.0, "F8", "BondingModule/DiePickAndPlace",
         "Die shift compensation in X direction"),
        ("DieShiftCompensation_Y",      "µm",      0.0, "F8", "BondingModule/DiePickAndPlace",
         "Die shift compensation in Y direction"),

        # ------------------------------------------------------------------ #
        # AlignmentSystem
        # ------------------------------------------------------------------ #
        ("Alignment_X_Offset",          "µm",      0.0, "F8", "BondingModule/AlignmentSystem",
         "Measured alignment offset in X"),
        ("Alignment_Y_Offset",          "µm",      0.0, "F8", "BondingModule/AlignmentSystem",
         "Measured alignment offset in Y"),
        ("Alignment_Theta_Offset",      "µrad",    0.0, "F8", "BondingModule/AlignmentSystem",
         "Measured alignment theta offset"),
        ("AlignmentAccuracy",           "nm",      0.8, "F8", "BondingModule/AlignmentSystem",
         "Die-to-wafer alignment accuracy (3-sigma RMS)"),
        ("AlignmentDuration",           "sec",     0.3, "F8", "BondingModule/AlignmentSystem",
         "Time taken for the alignment step"),
        ("PatternRecognitionScore",     "%",      98.0, "F8", "BondingModule/AlignmentSystem",
         "Pattern recognition confidence score"),

        # ------------------------------------------------------------------ #
        # BondHead
        # ------------------------------------------------------------------ #
        ("BondForce",                   "N",     120.0, "F8", "BondingModule/BondHead",
         "Applied bonding force"),
        ("BondForce_Setpoint",          "N",     120.0, "F8", "BondingModule/BondHead",
         "Bonding force setpoint"),
        ("HeadTilt_X",                  "µrad",    0.0, "F8", "BondingModule/BondHead",
         "Bond head tilt in X direction"),
        ("HeadTilt_Y",                  "µrad",    0.0, "F8", "BondingModule/BondHead",
         "Bond head tilt in Y direction"),
        ("BondHead_Z_Position",         "µm",      0.0, "F8", "BondingModule/BondHead",
         "Bond head Z-axis position"),
        ("HeadTemperature",             "°C",     42.0, "F8", "BondingModule/BondHead",
         "Bond head temperature"),

        # ------------------------------------------------------------------ #
        # BondStage
        # ------------------------------------------------------------------ #
        ("Stage_X_Position",            "mm",      0.0, "F8", "BondingModule/BondStage",
         "Stage X-axis position"),
        ("Stage_Y_Position",            "mm",      0.0, "F8", "BondingModule/BondStage",
         "Stage Y-axis position"),
        ("Stage_Theta",                 "mrad",    0.0, "F8", "BondingModule/BondStage",
         "Stage theta rotation"),
        ("ChuckVacuumLevel",            "kPa",   -90.0, "F8", "BondingModule/BondStage",
         "Chuck vacuum level"),
        ("ChuckTemperature",            "°C",     25.0, "F8", "BondingModule/BondStage",
         "Chuck temperature"),
        ("WaferWarpageCenter",          "µm",      0.0, "F8", "BondingModule/BondStage",
         "Wafer warpage at center point"),

        # ------------------------------------------------------------------ #
        # PreBondInspection
        # ------------------------------------------------------------------ #
        ("ParticleCount_Surface",       "count",   3.0, "U4", "BondingModule/PreBondInspection",
         "Surface particle count from pre-bond inspection scan"),
        ("MaxParticleSize",             "nm",     50.0, "F8", "BondingModule/PreBondInspection",
         "Maximum particle size detected during inspection"),
        ("SurfaceScanArea",             "mm²",   706.0, "F8", "BondingModule/PreBondInspection",
         "Total surface area scanned during inspection"),
        ("InspectionDuration",          "sec",     2.0, "F8", "BondingModule/PreBondInspection",
         "Time taken for the surface inspection step"),
    ]

    parameters = tuple(
        EquipmentParameter(
            name=p[0], unit=p[1], nominal=p[2],
            type_id=p[3], subsystem_path=p[4], description=p[5],
        )
        for p in _param_defs
    )

    return EquipmentModel(
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        parameters=parameters,
        # Phase 5: full event catalog (state-machine transition events are
        # generated dynamically by the scenario engine using E164 format)
        simple_events=(
            "CycleCompleted",
            "ProcessStarted",
            "ProcessCompleted",
            "InspectionCompleted",
            "BondForceDeviationDetected",
            "AlignmentFailed",
            "ParticleThresholdExceeded",
        ),
        # Phase 5: full exception catalog
        exceptions=(
            "HeadTemperatureHigh",
            "AlignmentDrift",
            "BondForceHigh",
            "ParticleCritical",
            "VacuumLow",
            "ChuckTemperatureDeviation",
        ),
        # Unit catalogue for the HB-C2W equipment (unit_id uses E145 symbols)
        units=(
            {"unit_id": "N",    "symbol": "N",    "description": "Newton, force unit"},
            {"unit_id": "°C",   "symbol": "°C",   "description": "Celsius, temperature unit"},
            {"unit_id": "nm",   "symbol": "nm",   "description": "Nanometre, length unit"},
            {"unit_id": "µm",   "symbol": "µm",   "description": "Micrometre, length unit"},
            {"unit_id": "mm",   "symbol": "mm",   "description": "Millimetre, length unit"},
            {"unit_id": "mm²",  "symbol": "mm²",  "description": "Square millimetre, area unit"},
            {"unit_id": "kPa",  "symbol": "kPa",  "description": "Kilopascal, pressure unit"},
            {"unit_id": "µrad", "symbol": "µrad", "description": "Microradian, angle unit"},
            {"unit_id": "mrad", "symbol": "mrad", "description": "Milliradian, angle unit"},
            {"unit_id": "deg",  "symbol": "°",    "description": "Degree, angle unit"},
            {"unit_id": "sec",  "symbol": "s",    "description": "Second, time unit"},
            {"unit_id": "count","symbol": "#",    "description": "Dimensionless count"},
            {"unit_id": "%",    "symbol": "%",    "description": "Percentage"},
            {"unit_id": "-",    "symbol": "-",    "description": "Dimensionless / non-numeric"},
        ),
        # SEMI scalar type definitions used by this equipment
        type_definitions=(
            {"type_id": "F8",      "base_type": "float64", "description": "64-bit floating point (IEEE 754 double)"},
            {"type_id": "F4",      "base_type": "float32", "description": "32-bit floating point (IEEE 754 single)"},
            {"type_id": "I4",      "base_type": "int32",   "description": "32-bit signed integer"},
            {"type_id": "U4",      "base_type": "uint32",  "description": "32-bit unsigned integer"},
            {"type_id": "I8",      "base_type": "int64",   "description": "64-bit signed integer"},
            {"type_id": "STRING",  "base_type": "string",  "description": "Variable-length UTF-8 string"},
            {"type_id": "BOOLEAN", "base_type": "bool",    "description": "Boolean true/false"},
        ),
        # Phase 5: E164-aligned state machines (names only; full definitions
        # are returned by the E125 GetStateMachines RPC)
        state_machines=(
            {"sm_id": "ControlState",          "scope": "Equipment",                    "e164_source": "E30"},
            {"sm_id": "ProcessingState",        "scope": "Equipment",                    "e164_source": "E30"},
            {"sm_id": "ProcessJobState",        "scope": "BondingModule",                "e164_source": "E40"},
            {"sm_id": "ControlJobState",        "scope": "Equipment",                    "e164_source": "E94"},
            {"sm_id": "LoadPortTransferState",  "scope": "EFEM/WaferLoadPort_1",         "e164_source": "E87"},
            {"sm_id": "AccessModeState",        "scope": "EFEM/WaferLoadPort_1",         "e164_source": "E87"},
            {"sm_id": "ModuleProcessState",     "scope": "EFEM",                         "e164_source": "E157"},
            {"sm_id": "BondCycleState",         "scope": "BondingModule",                "e164_source": "simulator_extended"},
            {"sm_id": "RobotState",             "scope": "EFEM/AtmosphericRobot",        "e164_source": "simulator_extended"},
        ),
        # Phase 5: per-node event assignments (event_id → subsystem_path or equipment_name)
        # Events not listed here default to the equipment root node.
        event_node_assignments=(
            ("InspectionCompleted",        "BondingModule/PreBondInspection"),
            ("BondForceDeviationDetected", "BondingModule/BondHead"),
            ("AlignmentFailed",            "BondingModule/AlignmentSystem"),
            ("ParticleThresholdExceeded",  "BondingModule/PreBondInspection"),
        ),
        # Phase 5: per-node exception assignments (exception_id → subsystem_path)
        exception_node_assignments=(
            ("HeadTemperatureHigh",        "BondingModule/BondHead"),
            ("AlignmentDrift",             "BondingModule/AlignmentSystem"),
            ("BondForceHigh",              "BondingModule/BondHead"),
            ("ParticleCritical",           "BondingModule/PreBondInspection"),
            ("VacuumLow",                  "BondingModule/BondStage"),
            ("ChuckTemperatureDeviation",  "BondingModule/BondStage"),
        ),
        # Phase 5: E120 module/subsystem structure
        modules=(
            {"module_id": "EFEM",             "description": "Equipment Front-End Module — wafer handling and load ports"},
            {"module_id": "BondingModule",    "description": "Bonding module — die pick, align, bond, and inspect"},
            {"module_id": "WaferLoadPort_1",  "description": "FOUP load port 1 (process wafers)"},
            {"module_id": "WaferLoadPort_2",  "description": "FOUP load port 2 (process wafers)"},
            {"module_id": "WaferLoadPort_3",  "description": "FOUP load port 3 (carrier wafers)"},
            {"module_id": "AtmosphericRobot", "description": "Atmospheric robot for wafer transfer"},
            {"module_id": "PreAligner",       "description": "Wafer pre-alignment station"},
            {"module_id": "DiePickAndPlace",  "description": "High-accuracy die pick-and-place head"},
            {"module_id": "AlignmentSystem",  "description": "Optical die-to-wafer alignment subsystem"},
            {"module_id": "BondHead",         "description": "Bond head assembly with force and temperature control"},
            {"module_id": "BondStage",        "description": "Heated bonding stage with vacuum chuck"},
            {"module_id": "PreBondInspection","description": "Pre-bond surface particle detection and inspection"},
        ),
    )
