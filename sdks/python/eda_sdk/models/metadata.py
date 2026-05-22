from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class EquipmentNode:
    node_id: str
    name: str
    description: str
    node_type: str  # "equipment" | "module" | "subsystem" | "unit"
    parent_id: str | None
    uid: str | None
    children: list["EquipmentNode"] = field(default_factory=list)


@dataclass(frozen=True)
class InterfaceInfo:
    name: str
    interface_type: str = ""
    version: str | None = None
    endpoint: str | None = None

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            return self.name == other
        return super().__eq__(other)


@dataclass(frozen=True)
class NodeDescription:
    node_id: str
    name: str
    description: str
    parameters: list[str]  # parameter_id list
    events: list[str]      # event_id list
    exceptions: list[str]  # exception_id list


@dataclass(frozen=True)
class ParameterDef:
    parameter_id: str
    type_name: str
    description: str
    unit_id: str | None
    node_id: str | None


@dataclass(frozen=True)
class EventDef:
    event_id: str
    description: str
    node_id: str | None


@dataclass(frozen=True)
class ExceptionDef:
    exception_id: str
    description: str
    severity: int
    node_id: str | None


@dataclass(frozen=True)
class StateMachineDef:
    state_machine_id: str
    description: str
    states: list[str]


@dataclass(frozen=True)
class TypeDef:
    type_id: str
    base_type: str
    description: str


@dataclass(frozen=True)
class UnitDef:
    unit_id: str
    description: str


@dataclass(frozen=True)
class SemiObjectTypeDef:
    obj_type_id: str
    description: str


@dataclass(frozen=True)
class MetadataRevisionStatus:
    equipment_name: str
    revision: str
    observed_at: datetime
    source: str  # "get_latest_revision" | "metadata_query" | "notification"
    confidence: str  # "authoritative" | "derived" | "stale"


@dataclass(frozen=True)
class EquipmentMetadata:
    equipment_name: str
    structure: EquipmentNode
    parameters: list[ParameterDef]
    events: list[EventDef]
    exceptions: list[ExceptionDef]
    state_machines: list[StateMachineDef]
    type_definitions: list[TypeDef]
    units: list[UnitDef]
    semi_object_types: list[SemiObjectTypeDef]
    revision: MetadataRevisionStatus


def _serialize(obj: Any) -> Any:
    """Recursively convert metadata objects to JSON-compatible types."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, (list, tuple)):
        return [_serialize(item) for item in obj]
    if hasattr(obj, "__dataclass_fields__"):
        return {k: _serialize(v) for k, v in asdict(obj).items()}
    return obj


def metadata_to_dict(obj: Any) -> dict[str, Any]:
    """Recursively convert metadata objects to stable JSON-compatible dicts.

    Handles datetime → ISO string conversion.
    Does not leak protobuf objects.
    """
    if hasattr(obj, "__dataclass_fields__"):
        result: dict[str, Any] = {}
        for k, v in asdict(obj).items():
            if isinstance(v, datetime):
                result[k] = v.isoformat()
            elif isinstance(v, dict):
                result[k] = {dk: _serialize(dv) for dk, dv in v.items()}
            elif isinstance(v, (list, tuple)):
                result[k] = [_serialize(item) for item in v]
            else:
                result[k] = v
        return result
    return _serialize(obj)
