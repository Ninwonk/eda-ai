from __future__ import annotations

from dataclasses import dataclass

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
    revision: str = "phase1-static-rev-1"
    revision_datetime: str = "2025-01-01T00:00:00Z"


def default_equipment_model() -> EquipmentModel:
    units = {
        "BondForce": ("N", 120.0),
        "HeadTemperature": ("C", 42.0),
        "AlignmentAccuracy": ("um", 0.8),
        "ParticleCount_Surface": ("count", 3.0),
    }
    return EquipmentModel(
        equipment_name=DEFAULT_EQUIPMENT_NAME,
        parameters=tuple(
            EquipmentParameter(name=name, unit=units[name][0], nominal=units[name][1])
            for name in DEFAULT_PARAMETERS
        ),
        simple_events=("CycleCompleted",),
        exceptions=("HeadTemperatureHigh",),
    )
