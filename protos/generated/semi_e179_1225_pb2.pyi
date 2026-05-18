import datetime

from google.protobuf import descriptor_pb2 as _descriptor_pb2
from google.protobuf import timestamp_pb2 as _timestamp_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class CustomFieldNumber(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    CUSTOM_FIELD_NUMBER_UNSPECIFIED: _ClassVar[CustomFieldNumber]
    SEMI_STANDARD_INFORMATION_FIELD_NUMBER: _ClassVar[CustomFieldNumber]

class SimpleTypeSpecifier(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SIMPLE_TYPE_SPECIFIER_UNSPECIFIED: _ClassVar[SimpleTypeSpecifier]
    F8: _ClassVar[SimpleTypeSpecifier]
    F4: _ClassVar[SimpleTypeSpecifier]
    I8: _ClassVar[SimpleTypeSpecifier]
    I4: _ClassVar[SimpleTypeSpecifier]
    I2: _ClassVar[SimpleTypeSpecifier]
    I1: _ClassVar[SimpleTypeSpecifier]
    U8: _ClassVar[SimpleTypeSpecifier]
    U4: _ClassVar[SimpleTypeSpecifier]
    U2: _ClassVar[SimpleTypeSpecifier]
    U1: _ClassVar[SimpleTypeSpecifier]
    STRING: _ClassVar[SimpleTypeSpecifier]
    DATE_TIME: _ClassVar[SimpleTypeSpecifier]
    BOOLEAN: _ClassVar[SimpleTypeSpecifier]
    BINARY64: _ClassVar[SimpleTypeSpecifier]
    NO_VALUE: _ClassVar[SimpleTypeSpecifier]
    URI: _ClassVar[SimpleTypeSpecifier]
    ARRAY: _ClassVar[SimpleTypeSpecifier]
    STRUCTURE: _ClassVar[SimpleTypeSpecifier]

class OperatorType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    OPERATOR_TYPE_UNSPECIFIED: _ClassVar[OperatorType]
    EQUAL: _ClassVar[OperatorType]
    NOT_EQUAL: _ClassVar[OperatorType]
    GREATER_THAN: _ClassVar[OperatorType]
    LESS_THAN: _ClassVar[OperatorType]
    GREATER_THAN_EQUAL_TO: _ClassVar[OperatorType]
    LESS_THAN_EQUAL_TO: _ClassVar[OperatorType]

class NoValueReasonType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    NO_VALUE_REASON_TYPE_UNSPECIFIED: _ClassVar[NoValueReasonType]
    VALUE_NOT_AVAILABLE: _ClassVar[NoValueReasonType]
    NO_SUCH_SOURCE: _ClassVar[NoValueReasonType]
    NO_SUCH_PARAMETER: _ClassVar[NoValueReasonType]
CUSTOM_FIELD_NUMBER_UNSPECIFIED: CustomFieldNumber
SEMI_STANDARD_INFORMATION_FIELD_NUMBER: CustomFieldNumber
SIMPLE_TYPE_SPECIFIER_UNSPECIFIED: SimpleTypeSpecifier
F8: SimpleTypeSpecifier
F4: SimpleTypeSpecifier
I8: SimpleTypeSpecifier
I4: SimpleTypeSpecifier
I2: SimpleTypeSpecifier
I1: SimpleTypeSpecifier
U8: SimpleTypeSpecifier
U4: SimpleTypeSpecifier
U2: SimpleTypeSpecifier
U1: SimpleTypeSpecifier
STRING: SimpleTypeSpecifier
DATE_TIME: SimpleTypeSpecifier
BOOLEAN: SimpleTypeSpecifier
BINARY64: SimpleTypeSpecifier
NO_VALUE: SimpleTypeSpecifier
URI: SimpleTypeSpecifier
ARRAY: SimpleTypeSpecifier
STRUCTURE: SimpleTypeSpecifier
OPERATOR_TYPE_UNSPECIFIED: OperatorType
EQUAL: OperatorType
NOT_EQUAL: OperatorType
GREATER_THAN: OperatorType
LESS_THAN: OperatorType
GREATER_THAN_EQUAL_TO: OperatorType
LESS_THAN_EQUAL_TO: OperatorType
NO_VALUE_REASON_TYPE_UNSPECIFIED: NoValueReasonType
VALUE_NOT_AVAILABLE: NoValueReasonType
NO_SUCH_SOURCE: NoValueReasonType
NO_SUCH_PARAMETER: NoValueReasonType
SEMI_STANDARD_INFORMATION_FIELD_NUMBER: _ClassVar[int]
semi_standard_information: _descriptor.FieldDescriptor

class SEMIStandardInformationType(_message.Message):
    __slots__ = ("semi_standard", "proto_buf_file_version")
    SEMI_STANDARD_FIELD_NUMBER: _ClassVar[int]
    PROTO_BUF_FILE_VERSION_FIELD_NUMBER: _ClassVar[int]
    semi_standard: str
    proto_buf_file_version: str
    def __init__(self, semi_standard: _Optional[str] = ..., proto_buf_file_version: _Optional[str] = ...) -> None: ...

class ParameterValueType(_message.Message):
    __slots__ = ("item_type", "float_item", "double_item", "sint32_item", "sint64_item", "uint32_item", "uint64_item", "string_item", "date_time_item", "boolean_item", "bytes_item", "array_value", "enumerated_value", "structured_value", "no_value_item", "fixed32_item", "fixed64_item", "sfixed32_item", "sfixed64_item")
    ITEM_TYPE_FIELD_NUMBER: _ClassVar[int]
    FLOAT_ITEM_FIELD_NUMBER: _ClassVar[int]
    DOUBLE_ITEM_FIELD_NUMBER: _ClassVar[int]
    SINT32_ITEM_FIELD_NUMBER: _ClassVar[int]
    SINT64_ITEM_FIELD_NUMBER: _ClassVar[int]
    UINT32_ITEM_FIELD_NUMBER: _ClassVar[int]
    UINT64_ITEM_FIELD_NUMBER: _ClassVar[int]
    STRING_ITEM_FIELD_NUMBER: _ClassVar[int]
    DATE_TIME_ITEM_FIELD_NUMBER: _ClassVar[int]
    BOOLEAN_ITEM_FIELD_NUMBER: _ClassVar[int]
    BYTES_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_VALUE_FIELD_NUMBER: _ClassVar[int]
    ENUMERATED_VALUE_FIELD_NUMBER: _ClassVar[int]
    STRUCTURED_VALUE_FIELD_NUMBER: _ClassVar[int]
    NO_VALUE_ITEM_FIELD_NUMBER: _ClassVar[int]
    FIXED32_ITEM_FIELD_NUMBER: _ClassVar[int]
    FIXED64_ITEM_FIELD_NUMBER: _ClassVar[int]
    SFIXED32_ITEM_FIELD_NUMBER: _ClassVar[int]
    SFIXED64_ITEM_FIELD_NUMBER: _ClassVar[int]
    item_type: SimpleTypeSpecifier
    float_item: float
    double_item: float
    sint32_item: int
    sint64_item: int
    uint32_item: int
    uint64_item: int
    string_item: str
    date_time_item: _timestamp_pb2.Timestamp
    boolean_item: bool
    bytes_item: bytes
    array_value: ArrayParameterValue
    enumerated_value: EnumeratedParameterValue
    structured_value: StructuredParameterValue
    no_value_item: NoValueType
    fixed32_item: int
    fixed64_item: int
    sfixed32_item: int
    sfixed64_item: int
    def __init__(self, item_type: _Optional[_Union[SimpleTypeSpecifier, str]] = ..., float_item: _Optional[float] = ..., double_item: _Optional[float] = ..., sint32_item: _Optional[int] = ..., sint64_item: _Optional[int] = ..., uint32_item: _Optional[int] = ..., uint64_item: _Optional[int] = ..., string_item: _Optional[str] = ..., date_time_item: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., boolean_item: bool = ..., bytes_item: _Optional[bytes] = ..., array_value: _Optional[_Union[ArrayParameterValue, _Mapping]] = ..., enumerated_value: _Optional[_Union[EnumeratedParameterValue, _Mapping]] = ..., structured_value: _Optional[_Union[StructuredParameterValue, _Mapping]] = ..., no_value_item: _Optional[_Union[NoValueType, _Mapping]] = ..., fixed32_item: _Optional[int] = ..., fixed64_item: _Optional[int] = ..., sfixed32_item: _Optional[int] = ..., sfixed64_item: _Optional[int] = ...) -> None: ...

class ArrayParameterValue(_message.Message):
    __slots__ = ("item_type", "array_float_item", "array_double_item", "array_sint32_item", "array_sint64_item", "array_uint32_item", "array_uint64_item", "array_string_item", "array_timestamp_item", "array_bool_item", "array_bytes_item", "array_structure_item", "array_no_value_item", "array_fixed32_item", "array_fixed64_item", "array_s_fixed32_item", "array_s_fixed64_item", "array_parameter_value_item")
    ITEM_TYPE_FIELD_NUMBER: _ClassVar[int]
    ARRAY_FLOAT_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_DOUBLE_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_SINT32_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_SINT64_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_UINT32_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_UINT64_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_STRING_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_TIMESTAMP_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_BOOL_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_BYTES_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_STRUCTURE_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_NO_VALUE_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_FIXED32_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_FIXED64_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_S_FIXED32_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_S_FIXED64_ITEM_FIELD_NUMBER: _ClassVar[int]
    ARRAY_PARAMETER_VALUE_ITEM_FIELD_NUMBER: _ClassVar[int]
    item_type: SimpleTypeSpecifier
    array_float_item: ArrayFloat
    array_double_item: ArrayDouble
    array_sint32_item: ArraySint32
    array_sint64_item: ArraySint64
    array_uint32_item: ArrayUint32
    array_uint64_item: ArrayUint64
    array_string_item: ArrayString
    array_timestamp_item: ArrayTimestamp
    array_bool_item: ArrayBool
    array_bytes_item: ArrayBytes
    array_structure_item: ArrayStructure
    array_no_value_item: ArrayNoValue
    array_fixed32_item: ArrayFixed32
    array_fixed64_item: ArrayFixed64
    array_s_fixed32_item: ArraySfixed32
    array_s_fixed64_item: ArraySfixed64
    array_parameter_value_item: ArrayOfArrayParameterValue
    def __init__(self, item_type: _Optional[_Union[SimpleTypeSpecifier, str]] = ..., array_float_item: _Optional[_Union[ArrayFloat, _Mapping]] = ..., array_double_item: _Optional[_Union[ArrayDouble, _Mapping]] = ..., array_sint32_item: _Optional[_Union[ArraySint32, _Mapping]] = ..., array_sint64_item: _Optional[_Union[ArraySint64, _Mapping]] = ..., array_uint32_item: _Optional[_Union[ArrayUint32, _Mapping]] = ..., array_uint64_item: _Optional[_Union[ArrayUint64, _Mapping]] = ..., array_string_item: _Optional[_Union[ArrayString, _Mapping]] = ..., array_timestamp_item: _Optional[_Union[ArrayTimestamp, _Mapping]] = ..., array_bool_item: _Optional[_Union[ArrayBool, _Mapping]] = ..., array_bytes_item: _Optional[_Union[ArrayBytes, _Mapping]] = ..., array_structure_item: _Optional[_Union[ArrayStructure, _Mapping]] = ..., array_no_value_item: _Optional[_Union[ArrayNoValue, _Mapping]] = ..., array_fixed32_item: _Optional[_Union[ArrayFixed32, _Mapping]] = ..., array_fixed64_item: _Optional[_Union[ArrayFixed64, _Mapping]] = ..., array_s_fixed32_item: _Optional[_Union[ArraySfixed32, _Mapping]] = ..., array_s_fixed64_item: _Optional[_Union[ArraySfixed64, _Mapping]] = ..., array_parameter_value_item: _Optional[_Union[ArrayOfArrayParameterValue, _Mapping]] = ...) -> None: ...

class ArrayOfArrayParameterValue(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedCompositeFieldContainer[ArrayParameterValue]
    def __init__(self, array_elements: _Optional[_Iterable[_Union[ArrayParameterValue, _Mapping]]] = ...) -> None: ...

class EnumeratedParameterValue(_message.Message):
    __slots__ = ("enumerated_integer_item", "enumerated_string_item")
    ENUMERATED_INTEGER_ITEM_FIELD_NUMBER: _ClassVar[int]
    ENUMERATED_STRING_ITEM_FIELD_NUMBER: _ClassVar[int]
    enumerated_integer_item: int
    enumerated_string_item: str
    def __init__(self, enumerated_integer_item: _Optional[int] = ..., enumerated_string_item: _Optional[str] = ...) -> None: ...

class StructuredParameterValue(_message.Message):
    __slots__ = ("value_items",)
    VALUE_ITEMS_FIELD_NUMBER: _ClassVar[int]
    value_items: _containers.RepeatedCompositeFieldContainer[ParameterValueType]
    def __init__(self, value_items: _Optional[_Iterable[_Union[ParameterValueType, _Mapping]]] = ...) -> None: ...

class NoValueType(_message.Message):
    __slots__ = ("reason_code", "description")
    REASON_CODE_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    reason_code: NoValueReasonType
    description: str
    def __init__(self, reason_code: _Optional[_Union[NoValueReasonType, str]] = ..., description: _Optional[str] = ...) -> None: ...

class EnumeratedIntegerType(_message.Message):
    __slots__ = ("description", "value")
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    description: str
    value: int
    def __init__(self, description: _Optional[str] = ..., value: _Optional[int] = ...) -> None: ...

class EnumeratedIntegersType(_message.Message):
    __slots__ = ("enumerated_integers",)
    ENUMERATED_INTEGERS_FIELD_NUMBER: _ClassVar[int]
    enumerated_integers: _containers.RepeatedCompositeFieldContainer[EnumeratedIntegerType]
    def __init__(self, enumerated_integers: _Optional[_Iterable[_Union[EnumeratedIntegerType, _Mapping]]] = ...) -> None: ...

class EnumeratedStringType(_message.Message):
    __slots__ = ("description", "value")
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    description: str
    value: str
    def __init__(self, description: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...

class EnumeratedStringsType(_message.Message):
    __slots__ = ("enumerated_strings",)
    ENUMERATED_STRINGS_FIELD_NUMBER: _ClassVar[int]
    enumerated_strings: _containers.RepeatedCompositeFieldContainer[EnumeratedStringType]
    def __init__(self, enumerated_strings: _Optional[_Iterable[_Union[EnumeratedStringType, _Mapping]]] = ...) -> None: ...

class ArrayDouble(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[float]
    def __init__(self, array_elements: _Optional[_Iterable[float]] = ...) -> None: ...

class ArrayFloat(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[float]
    def __init__(self, array_elements: _Optional[_Iterable[float]] = ...) -> None: ...

class ArrayUint32(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArrayUint64(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArraySint32(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArraySint64(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArrayBool(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[bool]
    def __init__(self, array_elements: _Optional[_Iterable[bool]] = ...) -> None: ...

class ArrayString(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, array_elements: _Optional[_Iterable[str]] = ...) -> None: ...

class ArrayBytes(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[bytes]
    def __init__(self, array_elements: _Optional[_Iterable[bytes]] = ...) -> None: ...

class ArrayTimestamp(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedCompositeFieldContainer[_timestamp_pb2.Timestamp]
    def __init__(self, array_elements: _Optional[_Iterable[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]]] = ...) -> None: ...

class ArrayStructure(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedCompositeFieldContainer[StructuredParameterValue]
    def __init__(self, array_elements: _Optional[_Iterable[_Union[StructuredParameterValue, _Mapping]]] = ...) -> None: ...

class ArrayNoValue(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedCompositeFieldContainer[NoValueType]
    def __init__(self, array_elements: _Optional[_Iterable[_Union[NoValueType, _Mapping]]] = ...) -> None: ...

class ArrayFixed32(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArrayFixed64(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArraySfixed32(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ArraySfixed64(_message.Message):
    __slots__ = ("array_elements",)
    ARRAY_ELEMENTS_FIELD_NUMBER: _ClassVar[int]
    array_elements: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, array_elements: _Optional[_Iterable[int]] = ...) -> None: ...

class ErrorType(_message.Message):
    __slots__ = ("source", "code", "description", "extension")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    CODE_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    EXTENSION_FIELD_NUMBER: _ClassVar[int]
    source: str
    code: int
    description: str
    extension: str
    def __init__(self, source: _Optional[str] = ..., code: _Optional[int] = ..., description: _Optional[str] = ..., extension: _Optional[str] = ...) -> None: ...

class VariableType(_message.Message):
    __slots__ = ("type_hints",)
    TYPE_HINTS_FIELD_NUMBER: _ClassVar[int]
    type_hints: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, type_hints: _Optional[_Iterable[str]] = ...) -> None: ...

class ArrayType(_message.Message):
    __slots__ = ("min_element", "max_element", "type_definition_ref")
    MIN_ELEMENT_FIELD_NUMBER: _ClassVar[int]
    MAX_ELEMENT_FIELD_NUMBER: _ClassVar[int]
    TYPE_DEFINITION_REF_FIELD_NUMBER: _ClassVar[int]
    min_element: int
    max_element: int
    type_definition_ref: str
    def __init__(self, min_element: _Optional[int] = ..., max_element: _Optional[int] = ..., type_definition_ref: _Optional[str] = ...) -> None: ...

class FieldType(_message.Message):
    __slots__ = ("name", "description", "can_be_null", "type_definition_ref", "unit")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    CAN_BE_NULL_FIELD_NUMBER: _ClassVar[int]
    TYPE_DEFINITION_REF_FIELD_NUMBER: _ClassVar[int]
    UNIT_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    can_be_null: bool
    type_definition_ref: str
    unit: UnitType
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., can_be_null: bool = ..., type_definition_ref: _Optional[str] = ..., unit: _Optional[_Union[UnitType, _Mapping]] = ...) -> None: ...

class StructureType(_message.Message):
    __slots__ = ("fields",)
    FIELDS_FIELD_NUMBER: _ClassVar[int]
    fields: _containers.RepeatedCompositeFieldContainer[FieldType]
    def __init__(self, fields: _Optional[_Iterable[_Union[FieldType, _Mapping]]] = ...) -> None: ...

class EnumerationType(_message.Message):
    __slots__ = ("enumerated_integers", "enumerated_strings")
    ENUMERATED_INTEGERS_FIELD_NUMBER: _ClassVar[int]
    ENUMERATED_STRINGS_FIELD_NUMBER: _ClassVar[int]
    enumerated_integers: EnumeratedIntegersType
    enumerated_strings: EnumeratedStringsType
    def __init__(self, enumerated_integers: _Optional[_Union[EnumeratedIntegersType, _Mapping]] = ..., enumerated_strings: _Optional[_Union[EnumeratedStringsType, _Mapping]] = ...) -> None: ...

class TypeDefinitionType(_message.Message):
    __slots__ = ("type_name", "description", "simple_type", "array", "structure", "enumeration", "variable")
    TYPE_NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SIMPLE_TYPE_FIELD_NUMBER: _ClassVar[int]
    ARRAY_FIELD_NUMBER: _ClassVar[int]
    STRUCTURE_FIELD_NUMBER: _ClassVar[int]
    ENUMERATION_FIELD_NUMBER: _ClassVar[int]
    VARIABLE_FIELD_NUMBER: _ClassVar[int]
    type_name: str
    description: str
    simple_type: SimpleTypeSpecifier
    array: ArrayType
    structure: StructureType
    enumeration: EnumerationType
    variable: VariableType
    def __init__(self, type_name: _Optional[str] = ..., description: _Optional[str] = ..., simple_type: _Optional[_Union[SimpleTypeSpecifier, str]] = ..., array: _Optional[_Union[ArrayType, _Mapping]] = ..., structure: _Optional[_Union[StructureType, _Mapping]] = ..., enumeration: _Optional[_Union[EnumerationType, _Mapping]] = ..., variable: _Optional[_Union[VariableType, _Mapping]] = ...) -> None: ...

class ParameterTypesType(_message.Message):
    __slots__ = ("type_definitions",)
    TYPE_DEFINITIONS_FIELD_NUMBER: _ClassVar[int]
    type_definitions: _containers.RepeatedCompositeFieldContainer[TypeDefinitionType]
    def __init__(self, type_definitions: _Optional[_Iterable[_Union[TypeDefinitionType, _Mapping]]] = ...) -> None: ...

class UnitType(_message.Message):
    __slots__ = ("unit_id", "symbol", "description")
    UNIT_ID_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    unit_id: str
    symbol: str
    description: str
    def __init__(self, unit_id: _Optional[str] = ..., symbol: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class UnitSetType(_message.Message):
    __slots__ = ("units",)
    UNITS_FIELD_NUMBER: _ClassVar[int]
    units: _containers.RepeatedCompositeFieldContainer[UnitType]
    def __init__(self, units: _Optional[_Iterable[_Union[UnitType, _Mapping]]] = ...) -> None: ...
