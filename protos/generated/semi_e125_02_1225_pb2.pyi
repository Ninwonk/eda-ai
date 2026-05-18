import datetime

import semi_e179_1225_pb2 as _semi_e179_1225_pb2
import semi_e120_02_1225_pb2 as _semi_e120_02_1225_pb2
import semi_e132_02_1225_pb2 as _semi_e132_02_1225_pb2
from google.protobuf import descriptor_pb2 as _descriptor_pb2
from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ParameterTransientNature(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PARAMETER_TRANSIENT_NATURE_UNSPECIFIED: _ClassVar[ParameterTransientNature]
    TRANSIENT: _ClassVar[ParameterTransientNature]
    RESTRICTED: _ClassVar[ParameterTransientNature]
    UNRESTRICTED: _ClassVar[ParameterTransientNature]

class SecsVariableTypeSpecifier(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SECS_VARIABLE_TYPE_SPECIFIER_UNSPECIFIED: _ClassVar[SecsVariableTypeSpecifier]
    STATUS_VARIABLE: _ClassVar[SecsVariableTypeSpecifier]
    EQUIPMENT_CONSTANT_VARIABLE: _ClassVar[SecsVariableTypeSpecifier]
    DATA_VARIABLE: _ClassVar[SecsVariableTypeSpecifier]

class ExceptionSeveritySpecifier(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    EXCEPTION_SEVERITY_SPECIFIER_UNSPECIFIED: _ClassVar[ExceptionSeveritySpecifier]
    FATAL: _ClassVar[ExceptionSeveritySpecifier]
    ERROR: _ClassVar[ExceptionSeveritySpecifier]
    WARNING: _ClassVar[ExceptionSeveritySpecifier]
    INFORMATIONAL: _ClassVar[ExceptionSeveritySpecifier]
PARAMETER_TRANSIENT_NATURE_UNSPECIFIED: ParameterTransientNature
TRANSIENT: ParameterTransientNature
RESTRICTED: ParameterTransientNature
UNRESTRICTED: ParameterTransientNature
SECS_VARIABLE_TYPE_SPECIFIER_UNSPECIFIED: SecsVariableTypeSpecifier
STATUS_VARIABLE: SecsVariableTypeSpecifier
EQUIPMENT_CONSTANT_VARIABLE: SecsVariableTypeSpecifier
DATA_VARIABLE: SecsVariableTypeSpecifier
EXCEPTION_SEVERITY_SPECIFIER_UNSPECIFIED: ExceptionSeveritySpecifier
FATAL: ExceptionSeveritySpecifier
ERROR: ExceptionSeveritySpecifier
WARNING: ExceptionSeveritySpecifier
INFORMATIONAL: ExceptionSeveritySpecifier

class EquipmentParameterReferenceType(_message.Message):
    __slots__ = ("parameter_name", "parameter_id")
    PARAMETER_NAME_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_ID_FIELD_NUMBER: _ClassVar[int]
    parameter_name: str
    parameter_id: str
    def __init__(self, parameter_name: _Optional[str] = ..., parameter_id: _Optional[str] = ...) -> None: ...

class StateMachineInstanceEventType(_message.Message):
    __slots__ = ("event_id", "event_name", "secs_ceid", "available_parameters")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    SECS_CEID_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    event_name: str
    secs_ceid: int
    available_parameters: _containers.RepeatedCompositeFieldContainer[EquipmentParameterReferenceType]
    def __init__(self, event_id: _Optional[str] = ..., event_name: _Optional[str] = ..., secs_ceid: _Optional[int] = ..., available_parameters: _Optional[_Iterable[_Union[EquipmentParameterReferenceType, _Mapping]]] = ...) -> None: ...

class StateMachineInstanceType(_message.Message):
    __slots__ = ("state_machine_id", "state_machine_name", "current_state", "previous_state", "state_machine_instance_events", "nested_state_machines")
    STATE_MACHINE_ID_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_NAME_FIELD_NUMBER: _ClassVar[int]
    CURRENT_STATE_FIELD_NUMBER: _ClassVar[int]
    PREVIOUS_STATE_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_INSTANCE_EVENTS_FIELD_NUMBER: _ClassVar[int]
    NESTED_STATE_MACHINES_FIELD_NUMBER: _ClassVar[int]
    state_machine_id: str
    state_machine_name: str
    current_state: EquipmentParameterReferenceType
    previous_state: EquipmentParameterReferenceType
    state_machine_instance_events: _containers.RepeatedCompositeFieldContainer[StateMachineInstanceEventType]
    nested_state_machines: _containers.RepeatedCompositeFieldContainer[StateMachineInstanceType]
    def __init__(self, state_machine_id: _Optional[str] = ..., state_machine_name: _Optional[str] = ..., current_state: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., previous_state: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., state_machine_instance_events: _Optional[_Iterable[_Union[StateMachineInstanceEventType, _Mapping]]] = ..., nested_state_machines: _Optional[_Iterable[_Union[StateMachineInstanceType, _Mapping]]] = ...) -> None: ...

class ParameterClassificationType(_message.Message):
    __slots__ = ("is_transient", "description")
    IS_TRANSIENT_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    is_transient: ParameterTransientNature
    description: str
    def __init__(self, is_transient: _Optional[_Union[ParameterTransientNature, str]] = ..., description: _Optional[str] = ...) -> None: ...

class ConstraintType(_message.Message):
    __slots__ = ("name", "description", "definition")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    DEFINITION_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    definition: str
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., definition: _Optional[str] = ...) -> None: ...

class SECSVarRefType(_message.Message):
    __slots__ = ("secs_vid", "secs_var_class")
    SECS_VID_FIELD_NUMBER: _ClassVar[int]
    SECS_VAR_CLASS_FIELD_NUMBER: _ClassVar[int]
    secs_vid: int
    secs_var_class: SecsVariableTypeSpecifier
    def __init__(self, secs_vid: _Optional[int] = ..., secs_var_class: _Optional[_Union[SecsVariableTypeSpecifier, str]] = ...) -> None: ...

class CachedDataPropertiesType(_message.Message):
    __slots__ = ("min_collection_interval", "max_collection_interval", "min_reporting_interval", "max_reporting_interval")
    MIN_COLLECTION_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    MAX_COLLECTION_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    MIN_REPORTING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    MAX_REPORTING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    min_collection_interval: float
    max_collection_interval: float
    min_reporting_interval: int
    max_reporting_interval: int
    def __init__(self, min_collection_interval: _Optional[float] = ..., max_collection_interval: _Optional[float] = ..., min_reporting_interval: _Optional[int] = ..., max_reporting_interval: _Optional[int] = ...) -> None: ...

class ParameterType(_message.Message):
    __slots__ = ("parameter_id", "type_name", "description", "constraints", "controls", "configurations", "data", "unit", "secs_variable", "properties")
    PARAMETER_ID_FIELD_NUMBER: _ClassVar[int]
    TYPE_NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    CONSTRAINTS_FIELD_NUMBER: _ClassVar[int]
    CONTROLS_FIELD_NUMBER: _ClassVar[int]
    CONFIGURATIONS_FIELD_NUMBER: _ClassVar[int]
    DATA_FIELD_NUMBER: _ClassVar[int]
    UNIT_FIELD_NUMBER: _ClassVar[int]
    SECS_VARIABLE_FIELD_NUMBER: _ClassVar[int]
    PROPERTIES_FIELD_NUMBER: _ClassVar[int]
    parameter_id: str
    type_name: str
    description: str
    constraints: _containers.RepeatedCompositeFieldContainer[ConstraintType]
    controls: ParameterClassificationType
    configurations: ParameterClassificationType
    data: ParameterClassificationType
    unit: ParameterUnitType
    secs_variable: SECSVarRefType
    properties: CachedDataPropertiesType
    def __init__(self, parameter_id: _Optional[str] = ..., type_name: _Optional[str] = ..., description: _Optional[str] = ..., constraints: _Optional[_Iterable[_Union[ConstraintType, _Mapping]]] = ..., controls: _Optional[_Union[ParameterClassificationType, _Mapping]] = ..., configurations: _Optional[_Union[ParameterClassificationType, _Mapping]] = ..., data: _Optional[_Union[ParameterClassificationType, _Mapping]] = ..., unit: _Optional[_Union[ParameterUnitType, _Mapping]] = ..., secs_variable: _Optional[_Union[SECSVarRefType, _Mapping]] = ..., properties: _Optional[_Union[CachedDataPropertiesType, _Mapping]] = ...) -> None: ...

class ParameterUnitType(_message.Message):
    __slots__ = ("unit_id", "available_unit")
    UNIT_ID_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_UNIT_FIELD_NUMBER: _ClassVar[int]
    unit_id: str
    available_unit: UnitConfigType
    def __init__(self, unit_id: _Optional[str] = ..., available_unit: _Optional[_Union[UnitConfigType, _Mapping]] = ...) -> None: ...

class UnitConfigType(_message.Message):
    __slots__ = ("unit_ids", "unit_symbol_parameter")
    UNIT_IDS_FIELD_NUMBER: _ClassVar[int]
    UNIT_SYMBOL_PARAMETER_FIELD_NUMBER: _ClassVar[int]
    unit_ids: _containers.RepeatedScalarFieldContainer[str]
    unit_symbol_parameter: EquipmentParameterReferenceType
    def __init__(self, unit_ids: _Optional[_Iterable[str]] = ..., unit_symbol_parameter: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ...) -> None: ...

class TransitionType(_message.Message):
    __slots__ = ("transition_name", "transition_id", "description", "source_state_id", "target_state_id")
    TRANSITION_NAME_FIELD_NUMBER: _ClassVar[int]
    TRANSITION_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SOURCE_STATE_ID_FIELD_NUMBER: _ClassVar[int]
    TARGET_STATE_ID_FIELD_NUMBER: _ClassVar[int]
    transition_name: str
    transition_id: str
    description: str
    source_state_id: str
    target_state_id: str
    def __init__(self, transition_name: _Optional[str] = ..., transition_id: _Optional[str] = ..., description: _Optional[str] = ..., source_state_id: _Optional[str] = ..., target_state_id: _Optional[str] = ...) -> None: ...

class StateMachineEventType(_message.Message):
    __slots__ = ("event_id", "description", "transition_ids")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    TRANSITION_IDS_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    description: str
    transition_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, event_id: _Optional[str] = ..., description: _Optional[str] = ..., transition_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class StateType(_message.Message):
    __slots__ = ("state_name", "state_id", "description", "sub_state", "state_machine")
    STATE_NAME_FIELD_NUMBER: _ClassVar[int]
    STATE_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SUB_STATE_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_FIELD_NUMBER: _ClassVar[int]
    state_name: str
    state_id: str
    description: str
    sub_state: StatesType
    state_machine: StateMachinesType
    def __init__(self, state_name: _Optional[str] = ..., state_id: _Optional[str] = ..., description: _Optional[str] = ..., sub_state: _Optional[_Union[StatesType, _Mapping]] = ..., state_machine: _Optional[_Union[StateMachinesType, _Mapping]] = ...) -> None: ...

class StatesType(_message.Message):
    __slots__ = ("states",)
    STATES_FIELD_NUMBER: _ClassVar[int]
    states: _containers.RepeatedCompositeFieldContainer[StateType]
    def __init__(self, states: _Optional[_Iterable[_Union[StateType, _Mapping]]] = ...) -> None: ...

class StateMachineType(_message.Message):
    __slots__ = ("state_machine_id", "description", "top", "transitions", "events")
    STATE_MACHINE_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    TOP_FIELD_NUMBER: _ClassVar[int]
    TRANSITIONS_FIELD_NUMBER: _ClassVar[int]
    EVENTS_FIELD_NUMBER: _ClassVar[int]
    state_machine_id: str
    description: str
    top: StateType
    transitions: _containers.RepeatedCompositeFieldContainer[TransitionType]
    events: _containers.RepeatedCompositeFieldContainer[StateMachineEventType]
    def __init__(self, state_machine_id: _Optional[str] = ..., description: _Optional[str] = ..., top: _Optional[_Union[StateType, _Mapping]] = ..., transitions: _Optional[_Iterable[_Union[TransitionType, _Mapping]]] = ..., events: _Optional[_Iterable[_Union[StateMachineEventType, _Mapping]]] = ...) -> None: ...

class StateMachinesType(_message.Message):
    __slots__ = ("state_machines",)
    STATE_MACHINES_FIELD_NUMBER: _ClassVar[int]
    state_machines: _containers.RepeatedCompositeFieldContainer[StateMachineType]
    def __init__(self, state_machines: _Optional[_Iterable[_Union[StateMachineType, _Mapping]]] = ...) -> None: ...

class StateMachineReferenceType(_message.Message):
    __slots__ = ("state_machine_id", "state_machine_instance_parameter", "current_state", "previous_state", "state_machine_reference_events", "nested_state_machines")
    STATE_MACHINE_ID_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_INSTANCE_PARAMETER_FIELD_NUMBER: _ClassVar[int]
    CURRENT_STATE_FIELD_NUMBER: _ClassVar[int]
    PREVIOUS_STATE_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_REFERENCE_EVENTS_FIELD_NUMBER: _ClassVar[int]
    NESTED_STATE_MACHINES_FIELD_NUMBER: _ClassVar[int]
    state_machine_id: str
    state_machine_instance_parameter: EquipmentParameterReferenceType
    current_state: EquipmentParameterReferenceType
    previous_state: EquipmentParameterReferenceType
    state_machine_reference_events: _containers.RepeatedCompositeFieldContainer[StateMachineReferenceEventType]
    nested_state_machines: _containers.RepeatedCompositeFieldContainer[StateMachineReferenceType]
    def __init__(self, state_machine_id: _Optional[str] = ..., state_machine_instance_parameter: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., current_state: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., previous_state: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., state_machine_reference_events: _Optional[_Iterable[_Union[StateMachineReferenceEventType, _Mapping]]] = ..., nested_state_machines: _Optional[_Iterable[_Union[StateMachineReferenceType, _Mapping]]] = ...) -> None: ...

class StateMachineReferenceEventType(_message.Message):
    __slots__ = ("event_id", "event_name", "secs_ceid", "available_parameters")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    SECS_CEID_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    event_name: str
    secs_ceid: int
    available_parameters: _containers.RepeatedCompositeFieldContainer[EquipmentParameterReferenceType]
    def __init__(self, event_id: _Optional[str] = ..., event_name: _Optional[str] = ..., secs_ceid: _Optional[int] = ..., available_parameters: _Optional[_Iterable[_Union[EquipmentParameterReferenceType, _Mapping]]] = ...) -> None: ...

class SimpleEventType(_message.Message):
    __slots__ = ("event_id", "description", "secs_ceid")
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SECS_CEID_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    description: str
    secs_ceid: int
    def __init__(self, event_id: _Optional[str] = ..., description: _Optional[str] = ..., secs_ceid: _Optional[int] = ...) -> None: ...

class SimpleEventInstanceType(_message.Message):
    __slots__ = ("event_name", "event_id", "available_parameters")
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    AVAILABLE_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    event_name: str
    event_id: str
    available_parameters: _containers.RepeatedCompositeFieldContainer[EquipmentParameterReferenceType]
    def __init__(self, event_name: _Optional[str] = ..., event_id: _Optional[str] = ..., available_parameters: _Optional[_Iterable[_Union[EquipmentParameterReferenceType, _Mapping]]] = ...) -> None: ...

class SEMIObjType(_message.Message):
    __slots__ = ("standard_version", "obj_type", "state_machine_id", "attributes")
    STANDARD_VERSION_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_ID_FIELD_NUMBER: _ClassVar[int]
    ATTRIBUTES_FIELD_NUMBER: _ClassVar[int]
    standard_version: str
    obj_type: str
    state_machine_id: str
    attributes: _containers.RepeatedCompositeFieldContainer[AttributeType]
    def __init__(self, standard_version: _Optional[str] = ..., obj_type: _Optional[str] = ..., state_machine_id: _Optional[str] = ..., attributes: _Optional[_Iterable[_Union[AttributeType, _Mapping]]] = ...) -> None: ...

class AttributeType(_message.Message):
    __slots__ = ("attribute_id", "type_name", "associated_parameter", "description", "unit")
    ATTRIBUTE_ID_FIELD_NUMBER: _ClassVar[int]
    TYPE_NAME_FIELD_NUMBER: _ClassVar[int]
    ASSOCIATED_PARAMETER_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    UNIT_FIELD_NUMBER: _ClassVar[int]
    attribute_id: str
    type_name: str
    associated_parameter: EquipmentParameterReferenceType
    description: str
    unit: ParameterUnitType
    def __init__(self, attribute_id: _Optional[str] = ..., type_name: _Optional[str] = ..., associated_parameter: _Optional[_Union[EquipmentParameterReferenceType, _Mapping]] = ..., description: _Optional[str] = ..., unit: _Optional[_Union[ParameterUnitType, _Mapping]] = ...) -> None: ...

class SEMIObjTypeReferenceType(_message.Message):
    __slots__ = ("obj_type",)
    OBJ_TYPE_FIELD_NUMBER: _ClassVar[int]
    obj_type: str
    def __init__(self, obj_type: _Optional[str] = ...) -> None: ...

class ExceptionType(_message.Message):
    __slots__ = ("exception_id", "description", "severity", "secs_exception")
    EXCEPTION_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    SECS_EXCEPTION_FIELD_NUMBER: _ClassVar[int]
    exception_id: str
    description: str
    severity: ExceptionSeveritySpecifier
    secs_exception: SECSExceptionRefType
    def __init__(self, exception_id: _Optional[str] = ..., description: _Optional[str] = ..., severity: _Optional[_Union[ExceptionSeveritySpecifier, str]] = ..., secs_exception: _Optional[_Union[SECSExceptionRefType, _Mapping]] = ...) -> None: ...

class SECSExceptionRefType(_message.Message):
    __slots__ = ("secs_alid", "secs_set_ceid", "secs_clear_ceid")
    SECS_ALID_FIELD_NUMBER: _ClassVar[int]
    SECS_SET_CEID_FIELD_NUMBER: _ClassVar[int]
    SECS_CLEAR_CEID_FIELD_NUMBER: _ClassVar[int]
    secs_alid: int
    secs_set_ceid: int
    secs_clear_ceid: int
    def __init__(self, secs_alid: _Optional[int] = ..., secs_set_ceid: _Optional[int] = ..., secs_clear_ceid: _Optional[int] = ...) -> None: ...

class ExceptionInstanceType(_message.Message):
    __slots__ = ("exception_name", "exception_id", "exception_parameters")
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    exception_name: str
    exception_id: str
    exception_parameters: _containers.RepeatedCompositeFieldContainer[EquipmentParameterReferenceType]
    def __init__(self, exception_name: _Optional[str] = ..., exception_id: _Optional[str] = ..., exception_parameters: _Optional[_Iterable[_Union[EquipmentParameterReferenceType, _Mapping]]] = ...) -> None: ...

class EquipmentNodeDescriptionType(_message.Message):
    __slots__ = ("equipment_node_id", "state_machine_references", "state_machine_instances", "semi_obj_type_references", "exception_instances", "parameter_references", "simple_event_instances")
    EQUIPMENT_NODE_ID_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_REFERENCES_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_INSTANCES_FIELD_NUMBER: _ClassVar[int]
    SEMI_OBJ_TYPE_REFERENCES_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_INSTANCES_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_REFERENCES_FIELD_NUMBER: _ClassVar[int]
    SIMPLE_EVENT_INSTANCES_FIELD_NUMBER: _ClassVar[int]
    equipment_node_id: str
    state_machine_references: _containers.RepeatedCompositeFieldContainer[StateMachineReferenceType]
    state_machine_instances: _containers.RepeatedCompositeFieldContainer[StateMachineInstanceType]
    semi_obj_type_references: _containers.RepeatedCompositeFieldContainer[SEMIObjTypeReferenceType]
    exception_instances: _containers.RepeatedCompositeFieldContainer[ExceptionInstanceType]
    parameter_references: _containers.RepeatedCompositeFieldContainer[EquipmentParameterReferenceType]
    simple_event_instances: _containers.RepeatedCompositeFieldContainer[SimpleEventInstanceType]
    def __init__(self, equipment_node_id: _Optional[str] = ..., state_machine_references: _Optional[_Iterable[_Union[StateMachineReferenceType, _Mapping]]] = ..., state_machine_instances: _Optional[_Iterable[_Union[StateMachineInstanceType, _Mapping]]] = ..., semi_obj_type_references: _Optional[_Iterable[_Union[SEMIObjTypeReferenceType, _Mapping]]] = ..., exception_instances: _Optional[_Iterable[_Union[ExceptionInstanceType, _Mapping]]] = ..., parameter_references: _Optional[_Iterable[_Union[EquipmentParameterReferenceType, _Mapping]]] = ..., simple_event_instances: _Optional[_Iterable[_Union[SimpleEventInstanceType, _Mapping]]] = ...) -> None: ...

class GetUnitsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetUnitsResponseType(_message.Message):
    __slots__ = ("units", "error", "unauthorized_operation_error")
    UNITS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    units: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.UnitType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, units: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.UnitType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetTypeDefinitionsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetTypeDefinitionsResponseType(_message.Message):
    __slots__ = ("type_definitions", "error", "unauthorized_operation_error")
    TYPE_DEFINITIONS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    type_definitions: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.TypeDefinitionType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, type_definitions: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.TypeDefinitionType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetStateMachinesRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetStateMachinesResponseType(_message.Message):
    __slots__ = ("state_machines", "error", "unauthorized_operation_error")
    STATE_MACHINES_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    state_machines: _containers.RepeatedCompositeFieldContainer[StateMachineType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, state_machines: _Optional[_Iterable[_Union[StateMachineType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetSEMIObjTypesRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSEMIObjTypesResponseType(_message.Message):
    __slots__ = ("obj_types", "error", "unauthorized_operation_error")
    OBJ_TYPES_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    obj_types: _containers.RepeatedCompositeFieldContainer[SEMIObjType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, obj_types: _Optional[_Iterable[_Union[SEMIObjType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetExceptionsRequestType(_message.Message):
    __slots__ = ("equipment_node_ids",)
    EQUIPMENT_NODE_IDS_FIELD_NUMBER: _ClassVar[int]
    equipment_node_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, equipment_node_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class GetExceptionsResponseType(_message.Message):
    __slots__ = ("exceptions", "unrecognized_ids", "error", "unauthorized_operation_error")
    EXCEPTIONS_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_IDS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    exceptions: _containers.RepeatedCompositeFieldContainer[ExceptionType]
    unrecognized_ids: _containers.RepeatedScalarFieldContainer[str]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, exceptions: _Optional[_Iterable[_Union[ExceptionType, _Mapping]]] = ..., unrecognized_ids: _Optional[_Iterable[str]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetParametersRequestType(_message.Message):
    __slots__ = ("equipment_node_ids",)
    EQUIPMENT_NODE_IDS_FIELD_NUMBER: _ClassVar[int]
    equipment_node_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, equipment_node_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class GetParametersResponseType(_message.Message):
    __slots__ = ("parameters", "unrecognized_ids", "error", "unauthorized_operation_error")
    PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_IDS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    parameters: _containers.RepeatedCompositeFieldContainer[ParameterType]
    unrecognized_ids: _containers.RepeatedScalarFieldContainer[str]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, parameters: _Optional[_Iterable[_Union[ParameterType, _Mapping]]] = ..., unrecognized_ids: _Optional[_Iterable[str]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetSimpleEventsRequestType(_message.Message):
    __slots__ = ("equipment_node_ids",)
    EQUIPMENT_NODE_IDS_FIELD_NUMBER: _ClassVar[int]
    equipment_node_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, equipment_node_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class GetSimpleEventsResponseType(_message.Message):
    __slots__ = ("simple_events", "unrecognized_ids", "error", "unauthorized_operation_error")
    SIMPLE_EVENTS_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_IDS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    simple_events: _containers.RepeatedCompositeFieldContainer[SimpleEventType]
    unrecognized_ids: _containers.RepeatedScalarFieldContainer[str]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, simple_events: _Optional[_Iterable[_Union[SimpleEventType, _Mapping]]] = ..., unrecognized_ids: _Optional[_Iterable[str]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetEquipmentStructureRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetEquipmentStructureResponseType(_message.Message):
    __slots__ = ("equipment_structure", "error", "unauthorized_operation_error")
    EQUIPMENT_STRUCTURE_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    equipment_structure: _semi_e120_02_1225_pb2.EquipmentElementType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, equipment_structure: _Optional[_Union[_semi_e120_02_1225_pb2.EquipmentElementType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetEquipmentNodeDescriptionsRequestType(_message.Message):
    __slots__ = ("equipment_node_ids", "filter")
    EQUIPMENT_NODE_IDS_FIELD_NUMBER: _ClassVar[int]
    FILTER_FIELD_NUMBER: _ClassVar[int]
    equipment_node_ids: _containers.RepeatedScalarFieldContainer[str]
    filter: int
    def __init__(self, equipment_node_ids: _Optional[_Iterable[str]] = ..., filter: _Optional[int] = ...) -> None: ...

class NodeDescriptionResultType(_message.Message):
    __slots__ = ("node_descriptions", "unrecognized_ids")
    NODE_DESCRIPTIONS_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_IDS_FIELD_NUMBER: _ClassVar[int]
    node_descriptions: _containers.RepeatedCompositeFieldContainer[EquipmentNodeDescriptionType]
    unrecognized_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, node_descriptions: _Optional[_Iterable[_Union[EquipmentNodeDescriptionType, _Mapping]]] = ..., unrecognized_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class GetEquipmentNodeDescriptionsResponseType(_message.Message):
    __slots__ = ("equipment_node_description", "error", "unauthorized_operation_error")
    EQUIPMENT_NODE_DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    equipment_node_description: NodeDescriptionResultType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, equipment_node_description: _Optional[_Union[NodeDescriptionResultType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetLatestRevisionRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetLatestRevisionResponseType(_message.Message):
    __slots__ = ("revision_date_time", "metadata_fingerprint", "error", "unauthorized_operation_error")
    REVISION_DATE_TIME_FIELD_NUMBER: _ClassVar[int]
    METADATA_FINGERPRINT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    revision_date_time: _timestamp_pb2.Timestamp
    metadata_fingerprint: str
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, revision_date_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., metadata_fingerprint: _Optional[str] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class NotifyOnRevisionsRequestType(_message.Message):
    __slots__ = ("enable",)
    ENABLE_FIELD_NUMBER: _ClassVar[int]
    enable: bool
    def __init__(self, enable: bool = ...) -> None: ...

class NotifyOnRevisionsResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class MetadataRevisedNotificationType(_message.Message):
    __slots__ = ("revision_date_time", "metadata_fingerprint")
    REVISION_DATE_TIME_FIELD_NUMBER: _ClassVar[int]
    METADATA_FINGERPRINT_FIELD_NUMBER: _ClassVar[int]
    revision_date_time: _timestamp_pb2.Timestamp
    metadata_fingerprint: str
    def __init__(self, revision_date_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., metadata_fingerprint: _Optional[str] = ...) -> None: ...

class EquipmentMetadataNotificationUsageStreamRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class EquipmentMetadataNotificationUsageStreamResponse(_message.Message):
    __slots__ = ("metadata_revised_notification",)
    METADATA_REVISED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    metadata_revised_notification: MetadataRevisedNotificationType
    def __init__(self, metadata_revised_notification: _Optional[_Union[MetadataRevisedNotificationType, _Mapping]] = ...) -> None: ...

class ConsumerEquipmentMetadataNotificationUsageStreamRequest(_message.Message):
    __slots__ = ("metadata_revised_notification",)
    METADATA_REVISED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    metadata_revised_notification: MetadataRevisedNotificationType
    def __init__(self, metadata_revised_notification: _Optional[_Union[MetadataRevisedNotificationType, _Mapping]] = ...) -> None: ...

class ConsumerEquipmentMetadataNotificationUsageStreamResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...
