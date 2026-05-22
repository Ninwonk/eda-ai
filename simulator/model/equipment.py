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
    aliases: tuple[str, ...] = ()  # Alternative locator-relative names from reference docs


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

    def build_alias_map(self) -> dict[str, str]:
        """Return a mapping from alias → canonical parameter name.

        Includes the canonical name itself so callers can use this for lookup/normalization.
        Ambiguous aliases (shared by multiple parameters) are excluded, but canonical
        names are never removed even if an alias collides with them.
        """
        # First pass: register all canonical names (immutable)
        canonical_names: set[str] = {p.name for p in self.parameters}
        result: dict[str, str] = {p.name: p.name for p in self.parameters}
        ambiguous: set[str] = set()
        for p in self.parameters:
            for alias in p.aliases:
                if alias in canonical_names:
                    # Never let an alias shadow a canonical parameter name
                    continue
                if alias in ambiguous:
                    continue
                if alias in result and result[alias] != p.name:
                    # Alias maps to multiple canonical names — mark ambiguous and remove
                    ambiguous.add(alias)
                    del result[alias]
                else:
                    result[alias] = p.name
        return result

    def resolve_qualified_parameter(self, source_id: str, short_name: str) -> str | None:
        """Resolve a locator-relative parameter name using the equipment node (source_id).

        Returns the canonical parameter name if found, or None if unresolvable.
        This handles ambiguous short names (e.g. WaferPresent) by matching against
        the subsystem_path of each parameter that declares that alias.
        """
        # Direct canonical name match always wins
        canonical_names = {p.name for p in self.parameters}
        if short_name in canonical_names:
            return short_name
        # Try unqualified alias map first (works for unambiguous aliases)
        alias_map = self.build_alias_map()
        if short_name in alias_map:
            return alias_map[short_name]
        # Qualified lookup: find parameters whose aliases include short_name
        # and whose subsystem_path matches source_id
        if not source_id:
            return None
        for p in self.parameters:
            if short_name in p.aliases:
                if p.subsystem_path == source_id or source_id.endswith(p.subsystem_path):
                    return p.name
        return None


def default_equipment_model() -> EquipmentModel:
    """Build the Phase 5 HB-C2W-9000 equipment model.

    Implements the full E164-aligned parameter catalog defined in
    docs/01-eda-server-simulator.md §3.4.6 (Hybrid Bonding C2W Equipment Model).
    The four DCP-default parameters (BondForce, HeadTemperature,
    AlignmentAccuracy, ParticleCountSurface) are preserved with identical
    names and nominal values so all existing DCP plans continue to work.

    Note: Parameter names use globally unique identifiers that include
    subsystem prefixes (e.g. Lp1WaferPresent, EfemRcid, RobotArmExtend)
    rather than scope-relative short names from the SEMI docs.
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
        ("ProcessJobId",                "-",       0.0, "STRING", "BondingModule",
         "E40 Process Job ID"),
        ("ProcessJobCurrState",         "-",       0.0, "STRING", "BondingModule",
         "E40 ProcessJobState current state"),
        ("ProcessJobPrevState",         "-",       0.0, "STRING", "BondingModule",
         "E40 ProcessJobState previous state"),

        # ------------------------------------------------------------------ #
        # EFEM module-level  (E157)
        # ------------------------------------------------------------------ #
        ("EfemModuleProcessCurrState",  "-",       0.0, "STRING", "EFEM",
         "E157 EFEM ModuleProcessState current state"),
        ("EfemRcid",                    "-",       0.0, "STRING", "EFEM",
         "E157 Recipe/Command ID for EFEM"),
        ("EfemStepId",                  "-",       0.0, "STRING", "EFEM",
         "E157 Step ID for EFEM"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_1  (E87)
        # ------------------------------------------------------------------ #
        ("Lp1WaferPresent",             "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_1",
         "Wafer present sensor at load port 1"),
        ("Lp1FoupDocked",               "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_1",
         "FOUP docked at load port 1"),
        ("Lp1SlotMap",                  "-",       0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "Slot map string for load port 1"),
        ("Lp1LoadPortTransferCurrState", "-",      0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "E87 LoadPortTransferState current state"),
        ("Lp1AccessModeCurrState",      "-",       0.0, "STRING",  "EFEM/WaferLoadPort_1",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_2  (E87)
        # ------------------------------------------------------------------ #
        ("Lp2WaferPresent",             "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_2",
         "Wafer present sensor at load port 2"),
        ("Lp2FoupDocked",               "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_2",
         "FOUP docked at load port 2"),
        ("Lp2SlotMap",                  "-",       0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "Slot map string for load port 2"),
        ("Lp2LoadPortTransferCurrState", "-",      0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "E87 LoadPortTransferState current state"),
        ("Lp2AccessModeCurrState",      "-",       0.0, "STRING",  "EFEM/WaferLoadPort_2",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # WaferLoadPort_3  (carrier wafers, E87)
        # ------------------------------------------------------------------ #
        ("Lp3WaferPresent",             "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_3",
         "Wafer present sensor at load port 3 (carrier)"),
        ("Lp3FoupDocked",               "-",       0.0, "BOOLEAN", "EFEM/WaferLoadPort_3",
         "FOUP docked at load port 3 (carrier)"),
        ("Lp3SlotMap",                  "-",       0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "Slot map string for load port 3"),
        ("Lp3LoadPortTransferCurrState", "-",      0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "E87 LoadPortTransferState current state"),
        ("Lp3AccessModeCurrState",      "-",       0.0, "STRING",  "EFEM/WaferLoadPort_3",
         "E87 AccessModeState current state"),

        # ------------------------------------------------------------------ #
        # AtmosphericRobot
        # ------------------------------------------------------------------ #
        ("RobotArmExtend",              "mm",      0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm extension position"),
        ("RobotArmRotate",              "deg",     0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm rotation angle"),
        ("RobotArmZ",                   "mm",      0.0, "F8", "EFEM/AtmosphericRobot",
         "Robot arm Z-axis position"),
        ("RobotWaferPresent",           "-",       0.0, "BOOLEAN", "EFEM/AtmosphericRobot",
         "Wafer present on robot end-effector"),
        ("RobotTransferCount",          "count",   0.0, "U4", "EFEM/AtmosphericRobot",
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
        ("BmModuleProcessCurrState",    "-",       0.0, "STRING", "BondingModule",
         "E157 BondingModule ModuleProcessState current state"),
        ("BmRcid",                      "-",       0.0, "STRING", "BondingModule",
         "E157 Recipe/Command ID for bonding module"),
        ("BmStepId",                    "-",       0.0, "STRING", "BondingModule",
         "E157 Step ID for bonding module"),
        ("BmProcessJobId",              "-",       0.0, "STRING", "BondingModule",
         "E40 Process Job ID"),
        ("BmProcessJobCurrState",       "-",       0.0, "STRING", "BondingModule",
         "E40 ProcessJobState current state"),
        ("BmProcessJobPrevState",       "-",       0.0, "STRING", "BondingModule",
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
        ("DieSizeX",                    "mm",      2.0, "F8", "BondingModule/DiePickAndPlace",
         "Die X dimension"),
        ("DieSizeY",                    "mm",      2.0, "F8", "BondingModule/DiePickAndPlace",
         "Die Y dimension"),
        ("PickCycleTime",               "sec",     0.8, "F8", "BondingModule/DiePickAndPlace",
         "Pick cycle time"),
        ("DieShiftCompensationX",       "µm",      0.0, "F8", "BondingModule/DiePickAndPlace",
         "Die shift compensation in X direction"),
        ("DieShiftCompensationY",       "µm",      0.0, "F8", "BondingModule/DiePickAndPlace",
         "Die shift compensation in Y direction"),

        # ------------------------------------------------------------------ #
        # AlignmentSystem
        # ------------------------------------------------------------------ #
        ("AlignmentXOffset",            "µm",      0.0, "F8", "BondingModule/AlignmentSystem",
         "Measured alignment offset in X"),
        ("AlignmentYOffset",            "µm",      0.0, "F8", "BondingModule/AlignmentSystem",
         "Measured alignment offset in Y"),
        ("AlignmentThetaOffset",        "µrad",    0.0, "F8", "BondingModule/AlignmentSystem",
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
        ("BondHeadZPosition",           "µm",      0.0, "F8", "BondingModule/BondHead",
         "Bond head Z-axis position"),
        ("HeadTemperature",             "°C",     42.0, "F8", "BondingModule/BondHead",
         "Bond head temperature"),

        # ------------------------------------------------------------------ #
        # BondStage
        # ------------------------------------------------------------------ #
        ("StageXPosition",              "mm",      0.0, "F8", "BondingModule/BondStage",
         "Stage X-axis position"),
        ("StageYPosition",              "mm",      0.0, "F8", "BondingModule/BondStage",
         "Stage Y-axis position"),
        ("StageTheta",                  "mrad",    0.0, "F8", "BondingModule/BondStage",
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
        ("ParticleCountSurface",        "count",   3.0, "U4", "BondingModule/PreBondInspection",
         "Surface particle count from pre-bond inspection scan"),
        ("MaxParticleSize",             "nm",     50.0, "F8", "BondingModule/PreBondInspection",
         "Maximum particle size detected during inspection"),
        ("SurfaceScanArea",             "mm²",   706.0, "F8", "BondingModule/PreBondInspection",
         "Total surface area scanned during inspection"),
        ("InspectionDuration",          "sec",     2.0, "F8", "BondingModule/PreBondInspection",
         "Time taken for the surface inspection step"),
    ]

    # Reference-doc aliases: short/locator-relative names from SEMI docs → canonical names.
    # Clients can use either name when defining a DCP.
    _alias_map: dict[str, tuple[str, ...]] = {
        # EFEM / E157
        "EfemModuleProcessCurrState":  ("ModuleProcessCurrState",),
        "EfemRcid":                    ("RCID",),
        "EfemStepId":                  ("StepID",),
        # BondingModule / E157 / E40
        "BmModuleProcessCurrState":    ("ModuleProcessCurrState",),
        "BmRcid":                      ("RCID",),
        "BmStepId":                    ("StepID",),
        "BmProcessJobId":              ("ProcessJobId",),
        "BmProcessJobCurrState":       ("ProcessJobCurrState",),
        "BmProcessJobPrevState":       ("ProcessJobPrevState",),
        # WaferLoadPort_1
        "Lp1WaferPresent":             ("WaferPresent",),
        "Lp1FoupDocked":               ("FoupDocked",),
        "Lp1SlotMap":                  ("SlotMap",),
        "Lp1LoadPortTransferCurrState": ("LoadPortTransferCurrState",),
        "Lp1AccessModeCurrState":      ("AccessModeCurrState",),
        # WaferLoadPort_2
        "Lp2WaferPresent":             ("WaferPresent",),
        "Lp2FoupDocked":               ("FoupDocked",),
        "Lp2SlotMap":                  ("SlotMap",),
        "Lp2LoadPortTransferCurrState": ("LoadPortTransferCurrState",),
        "Lp2AccessModeCurrState":      ("AccessModeCurrState",),
        # WaferLoadPort_3
        "Lp3WaferPresent":             ("WaferPresent",),
        "Lp3FoupDocked":               ("FoupDocked",),
        "Lp3SlotMap":                  ("SlotMap",),
        "Lp3LoadPortTransferCurrState": ("LoadPortTransferCurrState",),
        "Lp3AccessModeCurrState":      ("AccessModeCurrState",),
        # AtmosphericRobot
        "RobotArmExtend":              ("RobotArm_Extend",),
        "RobotArmRotate":              ("RobotArm_Rotate",),
        "RobotArmZ":                   ("RobotArm_Z",),
        "RobotWaferPresent":           ("WaferPresent",),
        "RobotTransferCount":          ("TransferCount",),
        # PreAligner
        "PreAligner_WaferNotchAngle":  ("WaferNotchAngle",),
        "PreAligner_AlignmentStatus":  ("AlignmentStatus",),
        # DiePickAndPlace
        "DieSizeX":                    ("DieSize_X",),
        "DieSizeY":                    ("DieSize_Y",),
        "DieShiftCompensationX":       ("DieShiftCompensation_X",),
        "DieShiftCompensationY":       ("DieShiftCompensation_Y",),
        # AlignmentSystem
        "AlignmentXOffset":            ("Alignment_X_Offset",),
        "AlignmentYOffset":            ("Alignment_Y_Offset",),
        "AlignmentThetaOffset":        ("Alignment_Theta_Offset",),
        # BondHead
        "BondHeadZPosition":           ("Z_Position",),
        # BondStage
        "StageXPosition":              ("Stage_X_Position",),
        "StageYPosition":              ("Stage_Y_Position",),
        # PreBondInspection
        "ParticleCountSurface":        ("ParticleCount_Surface",),
    }

    parameters = tuple(
        EquipmentParameter(
            name=p[0], unit=p[1], nominal=p[2],
            type_id=p[3], subsystem_path=p[4], description=p[5],
            aliases=_alias_map.get(p[0], ()),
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
            "WaferLoaded",
            "WaferUnloaded",
            "DiePickComplete",
            "AlignmentComplete",
            "BondComplete",
            "PreBondInspectionComplete",
            "RecipeChanged",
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
            "AlignmentOutOfTolerance",
            "BondForceDeviation",
            "ParticleContamination",
            "DiePickFailure",
            "ChuckVacuumLoss",
            "HeadTiltExcessive",
            "WaferTransferError",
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
            {"sm_id": "LoadPortTransferState",  "scope": "EFEM/WaferLoadPort_2",         "e164_source": "E87"},
            {"sm_id": "LoadPortTransferState",  "scope": "EFEM/WaferLoadPort_3",         "e164_source": "E87"},
            {"sm_id": "AccessModeState",        "scope": "EFEM/WaferLoadPort_1",         "e164_source": "E87"},
            {"sm_id": "AccessModeState",        "scope": "EFEM/WaferLoadPort_2",         "e164_source": "E87"},
            {"sm_id": "AccessModeState",        "scope": "EFEM/WaferLoadPort_3",         "e164_source": "E87"},
            {"sm_id": "ModuleProcessState",     "scope": "EFEM",                         "e164_source": "E157"},
            {"sm_id": "BondCycleState",         "scope": "BondingModule",                "e164_source": "simulator_extended"},
            {"sm_id": "RobotState",             "scope": "EFEM/AtmosphericRobot",        "e164_source": "simulator_extended"},
        ),
        # Phase 5: per-node event assignments (event_id → subsystem_path or equipment_name)
        # Events not listed here default to the equipment root node.
        event_node_assignments=(
            ("WaferLoaded",                 "EFEM/WaferLoadPort_1"),
            ("WaferUnloaded",               "EFEM/WaferLoadPort_1"),
            ("DiePickComplete",             "BondingModule/DiePickAndPlace"),
            ("AlignmentComplete",           "BondingModule/AlignmentSystem"),
            ("BondComplete",                "BondingModule/BondHead"),
            ("PreBondInspectionComplete",   "BondingModule/PreBondInspection"),
            ("InspectionCompleted",        "BondingModule/PreBondInspection"),
            ("BondForceDeviationDetected", "BondingModule/BondHead"),
            ("AlignmentFailed",            "BondingModule/AlignmentSystem"),
            ("ParticleThresholdExceeded",  "BondingModule/PreBondInspection"),
        ),
        # Phase 5: per-node exception assignments (exception_id → subsystem_path)
        exception_node_assignments=(
            ("HeadTemperatureHigh",        "BondingModule/BondHead"),
            ("AlignmentOutOfTolerance",    "BondingModule/AlignmentSystem"),
            ("BondForceDeviation",         "BondingModule/BondHead"),
            ("ParticleContamination",      "BondingModule/PreBondInspection"),
            ("DiePickFailure",             "BondingModule/DiePickAndPlace"),
            ("ChuckVacuumLoss",            "BondingModule/BondStage"),
            ("HeadTiltExcessive",          "BondingModule/BondHead"),
            ("WaferTransferError",         "EFEM/AtmosphericRobot"),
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
