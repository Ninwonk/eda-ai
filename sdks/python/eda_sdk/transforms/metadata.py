from __future__ import annotations

from typing import Any

from eda_sdk.models.metadata import (
    EquipmentNode,
    EventDef,
    ExceptionDef,
    NodeDescription,
    ParameterDef,
    SemiObjectTypeDef,
    StateMachineDef,
    TypeDef,
    UnitDef,
)


def _collect_states(top_state: Any) -> list[str]:
    """Recursively collect state_id values from a StateType proto object."""
    if top_state is None:
        return []
    states: list[str] = []
    state_id = getattr(top_state, "state_id", None)
    if state_id:
        states.append(state_id)
    sub_state = getattr(top_state, "sub_state", None)
    if sub_state is not None:
        for s in getattr(sub_state, "states", []):
            states.extend(_collect_states(s))
    return states


def _extract_children(pb_structure: Any, parent_id: str | None) -> list[EquipmentNode]:
    """Recursively extract child nodes from execution_element."""
    children: list[EquipmentNode] = []
    # Check execution_element for nested modules/subsystems
    exec_elem = getattr(pb_structure, "execution_element", None)
    if exec_elem is not None:
        # Equipment level: modules live in execution_element.equipment.modules
        equip = getattr(exec_elem, "equipment", None)
        if equip is not None:
            for mod in getattr(equip, "modules", []):
                children.append(_transform_node(mod, parent_id))
            for sub in getattr(equip, "subsystems", []):
                children.append(_transform_node(sub, parent_id))
        # Module level: subsystems live in execution_element.module.subsystems
        module = getattr(exec_elem, "module", None)
        if module is not None:
            for sub in getattr(module, "subsystems", []):
                children.append(_transform_node(sub, parent_id))
    # Some nodes store subsystems directly (without execution_element wrapper)
    if hasattr(pb_structure, "subsystem"):
        sub_obj = getattr(pb_structure, "subsystem", None)
        if sub_obj is not None:
            for child in getattr(sub_obj, "subsystems", []):
                children.append(_transform_node(child, parent_id))
    return children


def _transform_node(pb_structure: Any, parent_id: str | None) -> EquipmentNode:
    """Transform a single protobuf EquipmentElementType to EquipmentNode recursively."""
    name = getattr(pb_structure, "name", "") or ""
    description = getattr(pb_structure, "description", "") or ""
    uid = getattr(pb_structure, "uid", None) or None
    element_type = getattr(pb_structure, "element_type", "") or "equipment"
    node_id = uid or name or "root"
    children = _extract_children(pb_structure, node_id)
    return EquipmentNode(
        node_id=node_id,
        name=name,
        description=description,
        node_type=element_type if element_type else "equipment",
        parent_id=parent_id,
        uid=uid if uid else None,
        children=children,
    )


def transform_equipment_structure(pb_structure: Any) -> EquipmentNode:
    """Convert an e120_pb2.EquipmentElementType to EquipmentNode.

    EquipmentElementType fields: name, description, uid, element_type, model, model_revision
    Recursively extracts children from execution_element (modules, subsystems).
    """
    if pb_structure is None:
        return EquipmentNode(
            node_id="",
            name="",
            description="",
            node_type="equipment",
            parent_id=None,
            uid=None,
        )
    return _transform_node(pb_structure, None)


def transform_parameters(pb_params: Any) -> list[ParameterDef]:
    """Convert list[e125_pb2.ParameterType] to list[ParameterDef].

    ParameterType fields: parameter_id, type_name, description, unit(ParameterUnitType{unit_id})
    """
    result: list[ParameterDef] = []
    for pb in pb_params:
        parameter_id = getattr(pb, "parameter_id", "") or ""
        type_name = getattr(pb, "type_name", "") or ""
        description = getattr(pb, "description", "") or ""
        unit_obj = getattr(pb, "unit", None)
        unit_id: str | None = None
        if unit_obj is not None:
            unit_id = getattr(unit_obj, "unit_id", None) or None
        result.append(
            ParameterDef(
                parameter_id=parameter_id,
                type_name=type_name,
                description=description,
                unit_id=unit_id,
                node_id=None,
            )
        )
    return result


def transform_events(pb_events: Any) -> list[EventDef]:
    """Convert list[e125_pb2.SimpleEventType] to list[EventDef].

    SimpleEventType fields: event_id, description
    """
    result: list[EventDef] = []
    for pb in pb_events:
        event_id = getattr(pb, "event_id", "") or ""
        description = getattr(pb, "description", "") or ""
        result.append(
            EventDef(
                event_id=event_id,
                description=description,
                node_id=None,
            )
        )
    return result


def transform_exceptions(pb_exceptions: Any) -> list[ExceptionDef]:
    """Convert list[e125_pb2.ExceptionType] to list[ExceptionDef].

    ExceptionType fields: exception_id, description, severity (ExceptionSeveritySpecifier enum)
    """
    result: list[ExceptionDef] = []
    for pb in pb_exceptions:
        exception_id = getattr(pb, "exception_id", "") or ""
        description = getattr(pb, "description", "") or ""
        # severity is an enum value; store as int
        severity_val = getattr(pb, "severity", 0)
        if hasattr(severity_val, "value"):
            severity_int = int(severity_val.value)
        else:
            severity_int = int(severity_val) if severity_val else 0
        result.append(
            ExceptionDef(
                exception_id=exception_id,
                description=description,
                severity=severity_int,
                node_id=None,
            )
        )
    return result


def transform_state_machines(pb_sms: Any) -> list[StateMachineDef]:
    """Convert list[e125_pb2.StateMachineType] to list[StateMachineDef].

    StateMachineType fields: state_machine_id, description, top (StateType), transitions, events
    """
    result: list[StateMachineDef] = []
    for pb in pb_sms:
        state_machine_id = getattr(pb, "state_machine_id", "") or ""
        description = getattr(pb, "description", "") or ""
        top = getattr(pb, "top", None)
        states = _collect_states(top)
        result.append(
            StateMachineDef(
                state_machine_id=state_machine_id,
                description=description,
                states=states,
            )
        )
    return result


def transform_type_definitions(pb_types: Any) -> list[TypeDef]:
    """Convert list[TypeDefinitionType] to list[TypeDef].

    TypeDefinitionType fields: type_name, description, type_detail (oneof: simple_type, array, structure, enumeration, variable)
    """
    result: list[TypeDef] = []
    for pb in pb_types:
        type_id = getattr(pb, "type_name", "") or ""
        description = getattr(pb, "description", "") or ""
        # Determine base_type from oneof type_detail
        base_type = "unknown"
        for field_name in ("simple_type", "array", "structure", "enumeration", "variable"):
            detail = getattr(pb, field_name, None)
            if detail is not None:
                # For simple_type it's an enum int; others are sub-messages
                if field_name == "simple_type" and detail:
                    base_type = f"simple:{detail}"
                elif field_name != "simple_type":
                    base_type = field_name
                break
        result.append(
            TypeDef(
                type_id=type_id,
                base_type=base_type,
                description=description,
            )
        )
    return result


def transform_units(pb_units: Any) -> list[UnitDef]:
    """Convert list[UnitType] to list[UnitDef].

    UnitType fields: unit_id, symbol, description
    """
    result: list[UnitDef] = []
    for pb in pb_units:
        unit_id = getattr(pb, "unit_id", "") or ""
        description = getattr(pb, "description", "") or ""
        result.append(
            UnitDef(
                unit_id=unit_id,
                description=description,
            )
        )
    return result


def transform_semi_object_types(pb_obj_types: Any) -> list[SemiObjectTypeDef]:
    """Convert list[SEMIObjType] to list[SemiObjectTypeDef].

    SEMIObjType fields: standard_version, obj_type, state_machine_id, attributes
    """
    result: list[SemiObjectTypeDef] = []
    for pb in pb_obj_types:
        obj_type_id = getattr(pb, "obj_type", "") or ""
        # No dedicated description field; use standard_version as context
        standard_version = getattr(pb, "standard_version", "") or ""
        description = standard_version
        result.append(
            SemiObjectTypeDef(
                obj_type_id=obj_type_id,
                description=description,
            )
        )
    return result


def transform_node_descriptions(pb_result: Any) -> list[NodeDescription]:
    """Convert NodeDescriptionResultType to list[NodeDescription].

    NodeDescriptionResultType has: node_descriptions (list[EquipmentNodeDescriptionType])
    EquipmentNodeDescriptionType: equipment_node_id, parameter_references, simple_event_instances, exception_instances
    """
    result: list[NodeDescription] = []
    node_descs = getattr(pb_result, "node_descriptions", [])
    for pb in node_descs:
        node_id = getattr(pb, "equipment_node_id", "") or ""
        # Collect parameter IDs
        param_refs = getattr(pb, "parameter_references", [])
        parameters = [getattr(ref, "parameter_id", "") or "" for ref in param_refs]
        # Collect event IDs
        event_instances = getattr(pb, "simple_event_instances", [])
        events = [getattr(ev, "event_id", "") or "" for ev in event_instances]
        # Collect exception IDs
        exc_instances = getattr(pb, "exception_instances", [])
        exceptions = [getattr(ex, "exception_id", "") or "" for ex in exc_instances]
        result.append(
            NodeDescription(
                node_id=node_id,
                name=node_id,
                description="",
                parameters=[p for p in parameters if p],
                events=[e for e in events if e],
                exceptions=[ex for ex in exceptions if ex],
            )
        )
    return result
