import semi_e179_1225_pb2 as _semi_e179_1225_pb2
from google.protobuf import descriptor_pb2 as _descriptor_pb2
from google.protobuf import empty_pb2 as _empty_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class MaterialType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    MATERIAL_TYPE_UNSPECIFIED: _ClassVar[MaterialType]
    CARRIER: _ClassVar[MaterialType]
    PROCESS_DURABLE: _ClassVar[MaterialType]
    SUBSTRATE: _ClassVar[MaterialType]
    CONSUMABLE: _ClassVar[MaterialType]
    OTHER: _ClassVar[MaterialType]

class ProcessType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PROCESS_TYPE_UNSPECIFIED: _ClassVar[ProcessType]
    MEASUREMENT: _ClassVar[ProcessType]
    PROCESS: _ClassVar[ProcessType]
    STORAGE: _ClassVar[ProcessType]
    TRANSPORT: _ClassVar[ProcessType]
MATERIAL_TYPE_UNSPECIFIED: MaterialType
CARRIER: MaterialType
PROCESS_DURABLE: MaterialType
SUBSTRATE: MaterialType
CONSUMABLE: MaterialType
OTHER: MaterialType
PROCESS_TYPE_UNSPECIFIED: ProcessType
MEASUREMENT: ProcessType
PROCESS: ProcessType
STORAGE: ProcessType
TRANSPORT: ProcessType

class SoftwareModuleType(_message.Message):
    __slots__ = ("name", "supplier", "description", "version")
    NAME_FIELD_NUMBER: _ClassVar[int]
    SUPPLIER_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    name: str
    supplier: str
    description: str
    version: str
    def __init__(self, name: _Optional[str] = ..., supplier: _Optional[str] = ..., description: _Optional[str] = ..., version: _Optional[str] = ...) -> None: ...

class EquipmentElementType(_message.Message):
    __slots__ = ("name", "description", "uid", "logical_element_aggregates", "element_type", "supplier", "make", "model", "model_revision", "function", "immutable_id", "software_modules", "execution_element", "subsystem", "io_device")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    UID_FIELD_NUMBER: _ClassVar[int]
    LOGICAL_ELEMENT_AGGREGATES_FIELD_NUMBER: _ClassVar[int]
    ELEMENT_TYPE_FIELD_NUMBER: _ClassVar[int]
    SUPPLIER_FIELD_NUMBER: _ClassVar[int]
    MAKE_FIELD_NUMBER: _ClassVar[int]
    MODEL_FIELD_NUMBER: _ClassVar[int]
    MODEL_REVISION_FIELD_NUMBER: _ClassVar[int]
    FUNCTION_FIELD_NUMBER: _ClassVar[int]
    IMMUTABLE_ID_FIELD_NUMBER: _ClassVar[int]
    SOFTWARE_MODULES_FIELD_NUMBER: _ClassVar[int]
    EXECUTION_ELEMENT_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEM_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICE_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    uid: str
    logical_element_aggregates: _containers.RepeatedCompositeFieldContainer[LogicalElementType]
    element_type: str
    supplier: str
    make: str
    model: str
    model_revision: str
    function: str
    immutable_id: str
    software_modules: _containers.RepeatedCompositeFieldContainer[SoftwareModuleType]
    execution_element: ExecutionElementType
    subsystem: SubsystemType
    io_device: _empty_pb2.Empty
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., uid: _Optional[str] = ..., logical_element_aggregates: _Optional[_Iterable[_Union[LogicalElementType, _Mapping]]] = ..., element_type: _Optional[str] = ..., supplier: _Optional[str] = ..., make: _Optional[str] = ..., model: _Optional[str] = ..., model_revision: _Optional[str] = ..., function: _Optional[str] = ..., immutable_id: _Optional[str] = ..., software_modules: _Optional[_Iterable[_Union[SoftwareModuleType, _Mapping]]] = ..., execution_element: _Optional[_Union[ExecutionElementType, _Mapping]] = ..., subsystem: _Optional[_Union[SubsystemType, _Mapping]] = ..., io_device: _Optional[_Union[_empty_pb2.Empty, _Mapping]] = ...) -> None: ...

class MaterialLocationType(_message.Message):
    __slots__ = ("name", "description", "uid", "logical_element_aggregates", "material_type", "material_subtype")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    UID_FIELD_NUMBER: _ClassVar[int]
    LOGICAL_ELEMENT_AGGREGATES_FIELD_NUMBER: _ClassVar[int]
    MATERIAL_TYPE_FIELD_NUMBER: _ClassVar[int]
    MATERIAL_SUBTYPE_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    uid: str
    logical_element_aggregates: _containers.RepeatedCompositeFieldContainer[LogicalElementType]
    material_type: MaterialType
    material_subtype: str
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., uid: _Optional[str] = ..., logical_element_aggregates: _Optional[_Iterable[_Union[LogicalElementType, _Mapping]]] = ..., material_type: _Optional[_Union[MaterialType, str]] = ..., material_subtype: _Optional[str] = ...) -> None: ...

class ExecutionElementType(_message.Message):
    __slots__ = ("process_type", "process_name", "recipe_type", "equipment", "module")
    PROCESS_TYPE_FIELD_NUMBER: _ClassVar[int]
    PROCESS_NAME_FIELD_NUMBER: _ClassVar[int]
    RECIPE_TYPE_FIELD_NUMBER: _ClassVar[int]
    EQUIPMENT_FIELD_NUMBER: _ClassVar[int]
    MODULE_FIELD_NUMBER: _ClassVar[int]
    process_type: ProcessType
    process_name: str
    recipe_type: str
    equipment: EquipmentType
    module: ModuleType
    def __init__(self, process_type: _Optional[_Union[ProcessType, str]] = ..., process_name: _Optional[str] = ..., recipe_type: _Optional[str] = ..., equipment: _Optional[_Union[EquipmentType, _Mapping]] = ..., module: _Optional[_Union[ModuleType, _Mapping]] = ...) -> None: ...

class LogicalElementType(_message.Message):
    __slots__ = ("name", "description", "uid", "logical_element_aggregates", "element_type")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    UID_FIELD_NUMBER: _ClassVar[int]
    LOGICAL_ELEMENT_AGGREGATES_FIELD_NUMBER: _ClassVar[int]
    ELEMENT_TYPE_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    uid: str
    logical_element_aggregates: _containers.RepeatedCompositeFieldContainer[LogicalElementType]
    element_type: str
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., uid: _Optional[str] = ..., logical_element_aggregates: _Optional[_Iterable[_Union[LogicalElementType, _Mapping]]] = ..., element_type: _Optional[str] = ...) -> None: ...

class SubsystemComponentType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SubsystemType(_message.Message):
    __slots__ = ("material_locations", "io_devices", "io_device_refs", "subsystems", "subsystem_refs")
    MATERIAL_LOCATIONS_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICES_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICE_REFS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEMS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEM_REFS_FIELD_NUMBER: _ClassVar[int]
    material_locations: _containers.RepeatedCompositeFieldContainer[MaterialLocationType]
    io_devices: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    io_device_refs: _containers.RepeatedScalarFieldContainer[str]
    subsystems: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    subsystem_refs: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, material_locations: _Optional[_Iterable[_Union[MaterialLocationType, _Mapping]]] = ..., io_devices: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., io_device_refs: _Optional[_Iterable[str]] = ..., subsystems: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., subsystem_refs: _Optional[_Iterable[str]] = ...) -> None: ...

class ModuleType(_message.Message):
    __slots__ = ("material_locations", "io_devices", "io_device_refs", "subsystems", "subsystem_refs", "modules", "module_refs")
    MATERIAL_LOCATIONS_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICES_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICE_REFS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEMS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEM_REFS_FIELD_NUMBER: _ClassVar[int]
    MODULES_FIELD_NUMBER: _ClassVar[int]
    MODULE_REFS_FIELD_NUMBER: _ClassVar[int]
    material_locations: _containers.RepeatedCompositeFieldContainer[MaterialLocationType]
    io_devices: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    io_device_refs: _containers.RepeatedScalarFieldContainer[str]
    subsystems: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    subsystem_refs: _containers.RepeatedScalarFieldContainer[str]
    modules: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    module_refs: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, material_locations: _Optional[_Iterable[_Union[MaterialLocationType, _Mapping]]] = ..., io_devices: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., io_device_refs: _Optional[_Iterable[str]] = ..., subsystems: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., subsystem_refs: _Optional[_Iterable[str]] = ..., modules: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., module_refs: _Optional[_Iterable[str]] = ...) -> None: ...

class EquipmentType(_message.Message):
    __slots__ = ("material_locations", "io_devices", "io_device_refs", "subsystems", "subsystem_refs", "modules", "module_refs", "equipment")
    MATERIAL_LOCATIONS_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICES_FIELD_NUMBER: _ClassVar[int]
    IO_DEVICE_REFS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEMS_FIELD_NUMBER: _ClassVar[int]
    SUBSYSTEM_REFS_FIELD_NUMBER: _ClassVar[int]
    MODULES_FIELD_NUMBER: _ClassVar[int]
    MODULE_REFS_FIELD_NUMBER: _ClassVar[int]
    EQUIPMENT_FIELD_NUMBER: _ClassVar[int]
    material_locations: _containers.RepeatedCompositeFieldContainer[MaterialLocationType]
    io_devices: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    io_device_refs: _containers.RepeatedScalarFieldContainer[str]
    subsystems: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    subsystem_refs: _containers.RepeatedScalarFieldContainer[str]
    modules: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    module_refs: _containers.RepeatedScalarFieldContainer[str]
    equipment: _containers.RepeatedCompositeFieldContainer[EquipmentElementType]
    def __init__(self, material_locations: _Optional[_Iterable[_Union[MaterialLocationType, _Mapping]]] = ..., io_devices: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., io_device_refs: _Optional[_Iterable[str]] = ..., subsystems: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., subsystem_refs: _Optional[_Iterable[str]] = ..., modules: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ..., module_refs: _Optional[_Iterable[str]] = ..., equipment: _Optional[_Iterable[_Union[EquipmentElementType, _Mapping]]] = ...) -> None: ...
