from __future__ import annotations

from dataclasses import dataclass, field

from simulator.config.defaults import DEFAULT_EQUIPMENT_NAME, DEFAULT_PARAMETERS


@dataclass(frozen=True)
class EquipmentParameter:
    name: str
    unit: str
    nominal: float


@dataclass(frozen=True)
class EquipmentModel:
    equipment_name: str
    parameters: tuple[EquipmentParameter, ...]
    simple_events: tuple[str, ...]
    exceptions: tuple[str, ...]
    revision: str = "phase2-static-rev-1"
    revision_datetime: str = "2025-01-01T00:00:00Z"
    # Phase 2 additions
    units: tuple[dict[str, str], ...] = ()
    type_definitions: tuple[dict[str, str], ...] = ()
    state_machines: tuple[dict[str, str], ...] = ()
    modules: tuple[dict[str, str], ...] = ()


def default_equipment_model() -> EquipmentModel:
    _units = {
        "BondForce": ("N", 120.0),
        "HeadTemperature": ("C", 42.0),
        "AlignmentAccuracy": ("um", 0.8),
        "ParticleCount_Surface": ("count", 3.0),
    }
    return EquipmentModel(
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        parameters=tuple(
            EquipmentParameter(name=name, unit=_units[name][0], nominal=_units[name][1])
            for name in DEFAULT_PARAMETERS
        ),
        simple_events=("CycleCompleted",),
        exceptions=("HeadTemperatureHigh",),
        # Phase 2: unit catalogue for the HB-C2W equipment
        units=(
            {"unit_id": "N", "symbol": "N", "description": "Newton, force unit"},
            {"unit_id": "C", "symbol": "°C", "description": "Celsius, temperature unit"},
            {"unit_id": "um", "symbol": "μm", "description": "Micrometer, length unit"},
            {"unit_id": "count", "symbol": "#", "description": "Dimensionless count"},
        ),
        # Phase 2: SEMI scalar type definitions used by this equipment
        type_definitions=(
            {"type_id": "F8", "base_type": "float64", "description": "64-bit floating point (IEEE 754 double)"},
            {"type_id": "F4", "base_type": "float32", "description": "32-bit floating point (IEEE 754 single)"},
            {"type_id": "I4", "base_type": "int32", "description": "32-bit signed integer"},
            {"type_id": "U4", "base_type": "uint32", "description": "32-bit unsigned integer"},
            {"type_id": "STRING", "base_type": "string", "description": "Variable-length UTF-8 string"},
            {"type_id": "BOOLEAN", "base_type": "bool", "description": "Boolean true/false"},
        ),
        # Phase 2: state machines placeholder (full implementation deferred)
        state_machines=(),
        # Phase 2: HB-C2W sub-system modules
        modules=(
            {"module_id": "BondHead", "description": "Bond head assembly with force and temperature control"},
            {"module_id": "Alignment", "description": "Optical alignment subsystem"},
            {"module_id": "Inspection", "description": "Post-bond surface inspection subsystem"},
        ),
    )
