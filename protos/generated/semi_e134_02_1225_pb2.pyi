import datetime

import semi_e179_1225_pb2 as _semi_e179_1225_pb2
import semi_e125_02_1225_pb2 as _semi_e125_02_1225_pb2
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

class JobType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    JOB_TYPE_UNSPECIFIED: _ClassVar[JobType]
    SEMI_E94_CONTROL_JOB: _ClassVar[JobType]
    SEMI_E40_PROCESS_JOB: _ClassVar[JobType]
    SEMI_E30_PP_SELECT: _ClassVar[JobType]
    SEMI_E30_RCP_SELECT: _ClassVar[JobType]

class ExceptionState(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    EXCEPTION_STATE_UNSPECIFIED: _ClassVar[ExceptionState]
    SET_STATE: _ClassVar[ExceptionState]
    CLEAR_STATE: _ClassVar[ExceptionState]
    NO_STATE: _ClassVar[ExceptionState]
JOB_TYPE_UNSPECIFIED: JobType
SEMI_E94_CONTROL_JOB: JobType
SEMI_E40_PROCESS_JOB: JobType
SEMI_E30_PP_SELECT: JobType
SEMI_E30_RCP_SELECT: JobType
EXCEPTION_STATE_UNSPECIFIED: ExceptionState
SET_STATE: ExceptionState
CLEAR_STATE: ExceptionState
NO_STATE: ExceptionState

class ReportType(_message.Message):
    __slots__ = ("trace_report", "event_report", "exception_report", "cached_data_report")
    TRACE_REPORT_FIELD_NUMBER: _ClassVar[int]
    EVENT_REPORT_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_REPORT_FIELD_NUMBER: _ClassVar[int]
    CACHED_DATA_REPORT_FIELD_NUMBER: _ClassVar[int]
    trace_report: TraceReportType
    event_report: EventReportType
    exception_report: ExceptionReportType
    cached_data_report: CachedDataReportType
    def __init__(self, trace_report: _Optional[_Union[TraceReportType, _Mapping]] = ..., event_report: _Optional[_Union[EventReportType, _Mapping]] = ..., exception_report: _Optional[_Union[ExceptionReportType, _Mapping]] = ..., cached_data_report: _Optional[_Union[CachedDataReportType, _Mapping]] = ...) -> None: ...

class EventReportType(_message.Message):
    __slots__ = ("event_request_id", "source_id", "event_name", "event_time", "numeric_id", "parameter_values")
    EVENT_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    EVENT_TIME_FIELD_NUMBER: _ClassVar[int]
    NUMERIC_ID_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_VALUES_FIELD_NUMBER: _ClassVar[int]
    event_request_id: int
    source_id: str
    event_name: str
    event_time: _timestamp_pb2.Timestamp
    numeric_id: int
    parameter_values: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.ParameterValueType]
    def __init__(self, event_request_id: _Optional[int] = ..., source_id: _Optional[str] = ..., event_name: _Optional[str] = ..., event_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., numeric_id: _Optional[int] = ..., parameter_values: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]]] = ...) -> None: ...

class ExceptionReportType(_message.Message):
    __slots__ = ("exception_request_id", "source_id", "exception_name", "description", "exception_time", "severity", "state", "numeric_id", "details", "parameter_values")
    EXCEPTION_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_TIME_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    NUMERIC_ID_FIELD_NUMBER: _ClassVar[int]
    DETAILS_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_VALUES_FIELD_NUMBER: _ClassVar[int]
    exception_request_id: int
    source_id: str
    exception_name: str
    description: str
    exception_time: _timestamp_pb2.Timestamp
    severity: _semi_e125_02_1225_pb2.ExceptionSeveritySpecifier
    state: ExceptionState
    numeric_id: int
    details: str
    parameter_values: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.ParameterValueType]
    def __init__(self, exception_request_id: _Optional[int] = ..., source_id: _Optional[str] = ..., exception_name: _Optional[str] = ..., description: _Optional[str] = ..., exception_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., severity: _Optional[_Union[_semi_e125_02_1225_pb2.ExceptionSeveritySpecifier, str]] = ..., state: _Optional[_Union[ExceptionState, str]] = ..., numeric_id: _Optional[int] = ..., details: _Optional[str] = ..., parameter_values: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]]] = ...) -> None: ...

class TraceReportType(_message.Message):
    __slots__ = ("trace_request_id", "report_time", "start_trigger_timestamp", "stop_trigger_timestamp", "start_on", "stop_on", "collected_data")
    TRACE_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    REPORT_TIME_FIELD_NUMBER: _ClassVar[int]
    START_TRIGGER_TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    STOP_TRIGGER_TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    START_ON_FIELD_NUMBER: _ClassVar[int]
    STOP_ON_FIELD_NUMBER: _ClassVar[int]
    COLLECTED_DATA_FIELD_NUMBER: _ClassVar[int]
    trace_request_id: int
    report_time: _timestamp_pb2.Timestamp
    start_trigger_timestamp: _timestamp_pb2.Timestamp
    stop_trigger_timestamp: _timestamp_pb2.Timestamp
    start_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    stop_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    collected_data: _containers.RepeatedCompositeFieldContainer[CollectedDataType]
    def __init__(self, trace_request_id: _Optional[int] = ..., report_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., start_trigger_timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., stop_trigger_timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., start_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., stop_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., collected_data: _Optional[_Iterable[_Union[CollectedDataType, _Mapping]]] = ...) -> None: ...

class CollectedDataType(_message.Message):
    __slots__ = ("index", "collection_time", "parameter_values")
    INDEX_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_TIME_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_VALUES_FIELD_NUMBER: _ClassVar[int]
    index: int
    collection_time: _timestamp_pb2.Timestamp
    parameter_values: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.ParameterValueType]
    def __init__(self, index: _Optional[int] = ..., collection_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., parameter_values: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]]] = ...) -> None: ...

class CachedDataReportType(_message.Message):
    __slots__ = ("cached_data_request_id", "report_time", "start_trigger_timestamp", "stop_trigger_timestamp", "collection_time", "collection_interval", "start_on", "stop_on", "parameter_array_values", "data_collection_error")
    CACHED_DATA_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    REPORT_TIME_FIELD_NUMBER: _ClassVar[int]
    START_TRIGGER_TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    STOP_TRIGGER_TIMESTAMP_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_TIME_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    START_ON_FIELD_NUMBER: _ClassVar[int]
    STOP_ON_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_ARRAY_VALUES_FIELD_NUMBER: _ClassVar[int]
    DATA_COLLECTION_ERROR_FIELD_NUMBER: _ClassVar[int]
    cached_data_request_id: int
    report_time: _timestamp_pb2.Timestamp
    start_trigger_timestamp: _timestamp_pb2.Timestamp
    stop_trigger_timestamp: _timestamp_pb2.Timestamp
    collection_time: _timestamp_pb2.Timestamp
    collection_interval: float
    start_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    stop_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    parameter_array_values: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.ArrayParameterValue]
    data_collection_error: CachedDataCollectionErrorType
    def __init__(self, cached_data_request_id: _Optional[int] = ..., report_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., start_trigger_timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., stop_trigger_timestamp: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., collection_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., collection_interval: _Optional[float] = ..., start_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., stop_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., parameter_array_values: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.ArrayParameterValue, _Mapping]]] = ..., data_collection_error: _Optional[_Union[CachedDataCollectionErrorType, _Mapping]] = ...) -> None: ...

class CachedDataCollectionErrorType(_message.Message):
    __slots__ = ("error_code", "description", "not_valid_value_indicies")
    ERROR_CODE_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    NOT_VALID_VALUE_INDICIES_FIELD_NUMBER: _ClassVar[int]
    error_code: int
    description: str
    not_valid_value_indicies: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, error_code: _Optional[int] = ..., description: _Optional[str] = ..., not_valid_value_indicies: _Optional[_Iterable[int]] = ...) -> None: ...

class TriggerSelectorType(_message.Message):
    __slots__ = ("event_triggers", "exception_triggers")
    EVENT_TRIGGERS_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_TRIGGERS_FIELD_NUMBER: _ClassVar[int]
    event_triggers: EventTriggerType
    exception_triggers: ExceptionTriggerType
    def __init__(self, event_triggers: _Optional[_Union[EventTriggerType, _Mapping]] = ..., exception_triggers: _Optional[_Union[ExceptionTriggerType, _Mapping]] = ...) -> None: ...

class EventTriggerType(_message.Message):
    __slots__ = ("event_trigger_id", "source_id", "event_name", "state_machine", "conditions")
    EVENT_TRIGGER_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_FIELD_NUMBER: _ClassVar[int]
    CONDITIONS_FIELD_NUMBER: _ClassVar[int]
    event_trigger_id: int
    source_id: str
    event_name: str
    state_machine: str
    conditions: _containers.RepeatedCompositeFieldContainer[ConditionType]
    def __init__(self, event_trigger_id: _Optional[int] = ..., source_id: _Optional[str] = ..., event_name: _Optional[str] = ..., state_machine: _Optional[str] = ..., conditions: _Optional[_Iterable[_Union[ConditionType, _Mapping]]] = ...) -> None: ...

class ConditionType(_message.Message):
    __slots__ = ("operator", "condition_value", "parameter")
    OPERATOR_FIELD_NUMBER: _ClassVar[int]
    CONDITION_VALUE_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_FIELD_NUMBER: _ClassVar[int]
    operator: _semi_e179_1225_pb2.OperatorType
    condition_value: _semi_e179_1225_pb2.ParameterValueType
    parameter: ParameterRequestType
    def __init__(self, operator: _Optional[_Union[_semi_e179_1225_pb2.OperatorType, str]] = ..., condition_value: _Optional[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]] = ..., parameter: _Optional[_Union[ParameterRequestType, _Mapping]] = ...) -> None: ...

class ExceptionTriggerType(_message.Message):
    __slots__ = ("exception_trigger_id", "source_id", "exception_name", "exception_state")
    EXCEPTION_TRIGGER_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_STATE_FIELD_NUMBER: _ClassVar[int]
    exception_trigger_id: int
    source_id: str
    exception_name: str
    exception_state: ExceptionState
    def __init__(self, exception_trigger_id: _Optional[int] = ..., source_id: _Optional[str] = ..., exception_name: _Optional[str] = ..., exception_state: _Optional[_Union[ExceptionState, str]] = ...) -> None: ...

class ParameterRequestType(_message.Message):
    __slots__ = ("source_id", "parameter_name")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_NAME_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    parameter_name: str
    def __init__(self, source_id: _Optional[str] = ..., parameter_name: _Optional[str] = ...) -> None: ...

class EventRequestType(_message.Message):
    __slots__ = ("event_request_id", "source_id", "event_name", "state_machine", "parameter_requests")
    EVENT_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    STATE_MACHINE_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    event_request_id: int
    source_id: str
    event_name: str
    state_machine: str
    parameter_requests: _containers.RepeatedCompositeFieldContainer[ParameterRequestType]
    def __init__(self, event_request_id: _Optional[int] = ..., source_id: _Optional[str] = ..., event_name: _Optional[str] = ..., state_machine: _Optional[str] = ..., parameter_requests: _Optional[_Iterable[_Union[ParameterRequestType, _Mapping]]] = ...) -> None: ...

class ExceptionRequestType(_message.Message):
    __slots__ = ("exception_request_id", "source_id", "exception_name", "severity")
    EXCEPTION_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    exception_request_id: int
    source_id: str
    exception_name: str
    severity: _semi_e125_02_1225_pb2.ExceptionSeveritySpecifier
    def __init__(self, exception_request_id: _Optional[int] = ..., source_id: _Optional[str] = ..., exception_name: _Optional[str] = ..., severity: _Optional[_Union[_semi_e125_02_1225_pb2.ExceptionSeveritySpecifier, str]] = ...) -> None: ...

class TraceRequestType(_message.Message):
    __slots__ = ("trace_request_id", "interval_in_seconds", "collection_count", "group_size", "is_cyclical", "start_on", "stop_on", "parameter_requests")
    TRACE_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    INTERVAL_IN_SECONDS_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_COUNT_FIELD_NUMBER: _ClassVar[int]
    GROUP_SIZE_FIELD_NUMBER: _ClassVar[int]
    IS_CYCLICAL_FIELD_NUMBER: _ClassVar[int]
    START_ON_FIELD_NUMBER: _ClassVar[int]
    STOP_ON_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    trace_request_id: int
    interval_in_seconds: float
    collection_count: int
    group_size: int
    is_cyclical: bool
    start_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    stop_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    parameter_requests: _containers.RepeatedCompositeFieldContainer[ParameterRequestType]
    def __init__(self, trace_request_id: _Optional[int] = ..., interval_in_seconds: _Optional[float] = ..., collection_count: _Optional[int] = ..., group_size: _Optional[int] = ..., is_cyclical: bool = ..., start_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., stop_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., parameter_requests: _Optional[_Iterable[_Union[ParameterRequestType, _Mapping]]] = ...) -> None: ...

class CachedDataRequestType(_message.Message):
    __slots__ = ("cached_data_request_id", "collection_interval", "collection_count", "reporting_interval", "is_cyclical", "start_on", "stop_on", "parameter_requests")
    CACHED_DATA_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    COLLECTION_COUNT_FIELD_NUMBER: _ClassVar[int]
    REPORTING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    IS_CYCLICAL_FIELD_NUMBER: _ClassVar[int]
    START_ON_FIELD_NUMBER: _ClassVar[int]
    STOP_ON_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    cached_data_request_id: int
    collection_interval: float
    collection_count: int
    reporting_interval: int
    is_cyclical: bool
    start_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    stop_on: _containers.RepeatedCompositeFieldContainer[TriggerSelectorType]
    parameter_requests: _containers.RepeatedCompositeFieldContainer[ParameterRequestType]
    def __init__(self, cached_data_request_id: _Optional[int] = ..., collection_interval: _Optional[float] = ..., collection_count: _Optional[int] = ..., reporting_interval: _Optional[int] = ..., is_cyclical: bool = ..., start_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., stop_on: _Optional[_Iterable[_Union[TriggerSelectorType, _Mapping]]] = ..., parameter_requests: _Optional[_Iterable[_Union[ParameterRequestType, _Mapping]]] = ...) -> None: ...

class RequestType(_message.Message):
    __slots__ = ("event_request", "exception_request", "trace_request", "cached_data_request")
    EVENT_REQUEST_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_REQUEST_FIELD_NUMBER: _ClassVar[int]
    TRACE_REQUEST_FIELD_NUMBER: _ClassVar[int]
    CACHED_DATA_REQUEST_FIELD_NUMBER: _ClassVar[int]
    event_request: EventRequestType
    exception_request: ExceptionRequestType
    trace_request: TraceRequestType
    cached_data_request: CachedDataRequestType
    def __init__(self, event_request: _Optional[_Union[EventRequestType, _Mapping]] = ..., exception_request: _Optional[_Union[ExceptionRequestType, _Mapping]] = ..., trace_request: _Optional[_Union[TraceRequestType, _Mapping]] = ..., cached_data_request: _Optional[_Union[CachedDataRequestType, _Mapping]] = ...) -> None: ...

class DataCollectionPlanType(_message.Message):
    __slots__ = ("plan_name", "plan_id", "buffer_time_in_seconds", "is_persistent", "description", "requests")
    PLAN_NAME_FIELD_NUMBER: _ClassVar[int]
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    BUFFER_TIME_IN_SECONDS_FIELD_NUMBER: _ClassVar[int]
    IS_PERSISTENT_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    REQUESTS_FIELD_NUMBER: _ClassVar[int]
    plan_name: str
    plan_id: str
    buffer_time_in_seconds: int
    is_persistent: bool
    description: str
    requests: _containers.RepeatedCompositeFieldContainer[RequestType]
    def __init__(self, plan_name: _Optional[str] = ..., plan_id: _Optional[str] = ..., buffer_time_in_seconds: _Optional[int] = ..., is_persistent: bool = ..., description: _Optional[str] = ..., requests: _Optional[_Iterable[_Union[RequestType, _Mapping]]] = ...) -> None: ...

class DCPDefinedType(_message.Message):
    __slots__ = ("plan_id", "plan_name", "time_defined", "client_id", "client_id_hash", "description")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    PLAN_NAME_FIELD_NUMBER: _ClassVar[int]
    TIME_DEFINED_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    plan_name: str
    time_defined: _timestamp_pb2.Timestamp
    client_id: str
    client_id_hash: str
    description: str
    def __init__(self, plan_id: _Optional[str] = ..., plan_name: _Optional[str] = ..., time_defined: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., client_id: _Optional[str] = ..., client_id_hash: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class InvalidEventRequestType(_message.Message):
    __slots__ = ("source_id", "event_name", "invalid_source_id", "invalid_event_name", "not_produced_by_source", "is_duplicate", "is_request_id_invalid", "invalid_request_id", "invalid_parameters")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    INVALID_SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_EVENT_NAME_FIELD_NUMBER: _ClassVar[int]
    NOT_PRODUCED_BY_SOURCE_FIELD_NUMBER: _ClassVar[int]
    IS_DUPLICATE_FIELD_NUMBER: _ClassVar[int]
    IS_REQUEST_ID_INVALID_FIELD_NUMBER: _ClassVar[int]
    INVALID_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    event_name: str
    invalid_source_id: bool
    invalid_event_name: bool
    not_produced_by_source: bool
    is_duplicate: bool
    is_request_id_invalid: bool
    invalid_request_id: int
    invalid_parameters: _containers.RepeatedCompositeFieldContainer[InvalidParameterRequestType]
    def __init__(self, source_id: _Optional[str] = ..., event_name: _Optional[str] = ..., invalid_source_id: bool = ..., invalid_event_name: bool = ..., not_produced_by_source: bool = ..., is_duplicate: bool = ..., is_request_id_invalid: bool = ..., invalid_request_id: _Optional[int] = ..., invalid_parameters: _Optional[_Iterable[_Union[InvalidParameterRequestType, _Mapping]]] = ...) -> None: ...

class InvalidExceptionRequestType(_message.Message):
    __slots__ = ("source_id", "exception_name", "severity", "invalid_source_id", "invalid_exception_name", "invalid_severity", "not_produced_by_source", "is_duplicate", "is_request_id_invalid", "invalid_request_id")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    INVALID_SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    INVALID_SEVERITY_FIELD_NUMBER: _ClassVar[int]
    NOT_PRODUCED_BY_SOURCE_FIELD_NUMBER: _ClassVar[int]
    IS_DUPLICATE_FIELD_NUMBER: _ClassVar[int]
    IS_REQUEST_ID_INVALID_FIELD_NUMBER: _ClassVar[int]
    INVALID_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    exception_name: str
    severity: _semi_e125_02_1225_pb2.ExceptionSeveritySpecifier
    invalid_source_id: bool
    invalid_exception_name: bool
    invalid_severity: bool
    not_produced_by_source: bool
    is_duplicate: bool
    is_request_id_invalid: bool
    invalid_request_id: int
    def __init__(self, source_id: _Optional[str] = ..., exception_name: _Optional[str] = ..., severity: _Optional[_Union[_semi_e125_02_1225_pb2.ExceptionSeveritySpecifier, str]] = ..., invalid_source_id: bool = ..., invalid_exception_name: bool = ..., invalid_severity: bool = ..., not_produced_by_source: bool = ..., is_duplicate: bool = ..., is_request_id_invalid: bool = ..., invalid_request_id: _Optional[int] = ...) -> None: ...

class InvalidParameterRequestType(_message.Message):
    __slots__ = ("source_id", "parameter_name", "invalid_source_id", "invalid_parameter_name", "not_produced_by_source", "invalid_context", "not_available_for_cached_data")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_NAME_FIELD_NUMBER: _ClassVar[int]
    INVALID_SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_PARAMETER_NAME_FIELD_NUMBER: _ClassVar[int]
    NOT_PRODUCED_BY_SOURCE_FIELD_NUMBER: _ClassVar[int]
    INVALID_CONTEXT_FIELD_NUMBER: _ClassVar[int]
    NOT_AVAILABLE_FOR_CACHED_DATA_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    parameter_name: str
    invalid_source_id: bool
    invalid_parameter_name: bool
    not_produced_by_source: bool
    invalid_context: bool
    not_available_for_cached_data: bool
    def __init__(self, source_id: _Optional[str] = ..., parameter_name: _Optional[str] = ..., invalid_source_id: bool = ..., invalid_parameter_name: bool = ..., not_produced_by_source: bool = ..., invalid_context: bool = ..., not_available_for_cached_data: bool = ...) -> None: ...

class InvalidConditionType(_message.Message):
    __slots__ = ("unknown_operator", "bad_operator", "unknown_parameter", "invalid_parameter", "bad_value")
    UNKNOWN_OPERATOR_FIELD_NUMBER: _ClassVar[int]
    BAD_OPERATOR_FIELD_NUMBER: _ClassVar[int]
    UNKNOWN_PARAMETER_FIELD_NUMBER: _ClassVar[int]
    INVALID_PARAMETER_FIELD_NUMBER: _ClassVar[int]
    BAD_VALUE_FIELD_NUMBER: _ClassVar[int]
    unknown_operator: bool
    bad_operator: bool
    unknown_parameter: bool
    invalid_parameter: bool
    bad_value: bool
    def __init__(self, unknown_operator: bool = ..., bad_operator: bool = ..., unknown_parameter: bool = ..., invalid_parameter: bool = ..., bad_value: bool = ...) -> None: ...

class InvalidTriggerType(_message.Message):
    __slots__ = ("source_id", "item_name", "invalid_start_trigger", "invalid_event_trigger", "invalid_exception_state", "invalid_source_id", "invalid_item_name", "not_produced_by_source", "is_duplicate", "is_trigger_id_invalid", "invalid_trigger_id", "invalid_conditions")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    ITEM_NAME_FIELD_NUMBER: _ClassVar[int]
    INVALID_START_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    INVALID_EVENT_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    INVALID_EXCEPTION_STATE_FIELD_NUMBER: _ClassVar[int]
    INVALID_SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_ITEM_NAME_FIELD_NUMBER: _ClassVar[int]
    NOT_PRODUCED_BY_SOURCE_FIELD_NUMBER: _ClassVar[int]
    IS_DUPLICATE_FIELD_NUMBER: _ClassVar[int]
    IS_TRIGGER_ID_INVALID_FIELD_NUMBER: _ClassVar[int]
    INVALID_TRIGGER_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_CONDITIONS_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    item_name: str
    invalid_start_trigger: bool
    invalid_event_trigger: bool
    invalid_exception_state: bool
    invalid_source_id: bool
    invalid_item_name: bool
    not_produced_by_source: bool
    is_duplicate: bool
    is_trigger_id_invalid: bool
    invalid_trigger_id: int
    invalid_conditions: _containers.RepeatedCompositeFieldContainer[InvalidConditionType]
    def __init__(self, source_id: _Optional[str] = ..., item_name: _Optional[str] = ..., invalid_start_trigger: bool = ..., invalid_event_trigger: bool = ..., invalid_exception_state: bool = ..., invalid_source_id: bool = ..., invalid_item_name: bool = ..., not_produced_by_source: bool = ..., is_duplicate: bool = ..., is_trigger_id_invalid: bool = ..., invalid_trigger_id: _Optional[int] = ..., invalid_conditions: _Optional[_Iterable[_Union[InvalidConditionType, _Mapping]]] = ...) -> None: ...

class InvalidTraceRequestType(_message.Message):
    __slots__ = ("trace_request_id", "is_request_id_invalid", "invalid_parameters", "invalid_triggers", "invalid_interval", "invalid_cycle", "invalid_group_size_for_interval")
    TRACE_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    IS_REQUEST_ID_INVALID_FIELD_NUMBER: _ClassVar[int]
    INVALID_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    INVALID_TRIGGERS_FIELD_NUMBER: _ClassVar[int]
    INVALID_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    INVALID_CYCLE_FIELD_NUMBER: _ClassVar[int]
    INVALID_GROUP_SIZE_FOR_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    trace_request_id: int
    is_request_id_invalid: bool
    invalid_parameters: _containers.RepeatedCompositeFieldContainer[InvalidParameterRequestType]
    invalid_triggers: _containers.RepeatedCompositeFieldContainer[InvalidTriggerType]
    invalid_interval: InvalidIntervalType
    invalid_cycle: InvalidCycleType
    invalid_group_size_for_interval: InvalidGroupSizeForIntervalType
    def __init__(self, trace_request_id: _Optional[int] = ..., is_request_id_invalid: bool = ..., invalid_parameters: _Optional[_Iterable[_Union[InvalidParameterRequestType, _Mapping]]] = ..., invalid_triggers: _Optional[_Iterable[_Union[InvalidTriggerType, _Mapping]]] = ..., invalid_interval: _Optional[_Union[InvalidIntervalType, _Mapping]] = ..., invalid_cycle: _Optional[_Union[InvalidCycleType, _Mapping]] = ..., invalid_group_size_for_interval: _Optional[_Union[InvalidGroupSizeForIntervalType, _Mapping]] = ...) -> None: ...

class InvalidIntervalType(_message.Message):
    __slots__ = ("valid_interval",)
    VALID_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    valid_interval: float
    def __init__(self, valid_interval: _Optional[float] = ...) -> None: ...

class InvalidCycleType(_message.Message):
    __slots__ = ("needs_start_trigger", "needs_stop_trigger")
    NEEDS_START_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    NEEDS_STOP_TRIGGER_FIELD_NUMBER: _ClassVar[int]
    needs_start_trigger: bool
    needs_stop_trigger: bool
    def __init__(self, needs_start_trigger: bool = ..., needs_stop_trigger: bool = ...) -> None: ...

class InvalidGroupSizeForIntervalType(_message.Message):
    __slots__ = ("valid_group_size",)
    VALID_GROUP_SIZE_FIELD_NUMBER: _ClassVar[int]
    valid_group_size: int
    def __init__(self, valid_group_size: _Optional[int] = ...) -> None: ...

class InvalidCachedDataRequestType(_message.Message):
    __slots__ = ("cached_data_request_id", "is_request_id_invalid", "invalid_parameters", "invalid_triggers", "invalid_interval", "invalid_cycle", "invalid_reporting_interval")
    CACHED_DATA_REQUEST_ID_FIELD_NUMBER: _ClassVar[int]
    IS_REQUEST_ID_INVALID_FIELD_NUMBER: _ClassVar[int]
    INVALID_PARAMETERS_FIELD_NUMBER: _ClassVar[int]
    INVALID_TRIGGERS_FIELD_NUMBER: _ClassVar[int]
    INVALID_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    INVALID_CYCLE_FIELD_NUMBER: _ClassVar[int]
    INVALID_REPORTING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    cached_data_request_id: int
    is_request_id_invalid: bool
    invalid_parameters: _containers.RepeatedCompositeFieldContainer[InvalidParameterRequestType]
    invalid_triggers: _containers.RepeatedCompositeFieldContainer[InvalidTriggerType]
    invalid_interval: InvalidIntervalType
    invalid_cycle: InvalidCycleType
    invalid_reporting_interval: InvalidReportingIntervalType
    def __init__(self, cached_data_request_id: _Optional[int] = ..., is_request_id_invalid: bool = ..., invalid_parameters: _Optional[_Iterable[_Union[InvalidParameterRequestType, _Mapping]]] = ..., invalid_triggers: _Optional[_Iterable[_Union[InvalidTriggerType, _Mapping]]] = ..., invalid_interval: _Optional[_Union[InvalidIntervalType, _Mapping]] = ..., invalid_cycle: _Optional[_Union[InvalidCycleType, _Mapping]] = ..., invalid_reporting_interval: _Optional[_Union[InvalidReportingIntervalType, _Mapping]] = ...) -> None: ...

class InvalidReportingIntervalType(_message.Message):
    __slots__ = ("valid_reporting_interval",)
    VALID_REPORTING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    valid_reporting_interval: int
    def __init__(self, valid_reporting_interval: _Optional[int] = ...) -> None: ...

class InvalidPlanType(_message.Message):
    __slots__ = ("plan_id", "description", "invalid_events", "invalid_exceptions", "duplicate_plan_id", "invalid_trace_requests", "invalid_cached_data_requests")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    INVALID_EVENTS_FIELD_NUMBER: _ClassVar[int]
    INVALID_EXCEPTIONS_FIELD_NUMBER: _ClassVar[int]
    DUPLICATE_PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    INVALID_TRACE_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    INVALID_CACHED_DATA_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    description: str
    invalid_events: _containers.RepeatedCompositeFieldContainer[InvalidEventRequestType]
    invalid_exceptions: _containers.RepeatedCompositeFieldContainer[InvalidExceptionRequestType]
    duplicate_plan_id: DCPDefinedType
    invalid_trace_requests: _containers.RepeatedCompositeFieldContainer[InvalidTraceRequestType]
    invalid_cached_data_requests: _containers.RepeatedCompositeFieldContainer[InvalidCachedDataRequestType]
    def __init__(self, plan_id: _Optional[str] = ..., description: _Optional[str] = ..., invalid_events: _Optional[_Iterable[_Union[InvalidEventRequestType, _Mapping]]] = ..., invalid_exceptions: _Optional[_Iterable[_Union[InvalidExceptionRequestType, _Mapping]]] = ..., duplicate_plan_id: _Optional[_Union[DCPDefinedType, _Mapping]] = ..., invalid_trace_requests: _Optional[_Iterable[_Union[InvalidTraceRequestType, _Mapping]]] = ..., invalid_cached_data_requests: _Optional[_Iterable[_Union[InvalidCachedDataRequestType, _Mapping]]] = ...) -> None: ...

class DCPActivatedType(_message.Message):
    __slots__ = ("plan_id", "plan_name", "time_activated", "client_id", "client_id_hash", "description")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    PLAN_NAME_FIELD_NUMBER: _ClassVar[int]
    TIME_ACTIVATED_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    plan_name: str
    time_activated: _timestamp_pb2.Timestamp
    client_id: str
    client_id_hash: str
    description: str
    def __init__(self, plan_id: _Optional[str] = ..., plan_name: _Optional[str] = ..., time_activated: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., client_id: _Optional[str] = ..., client_id_hash: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class DCPDeactivatedType(_message.Message):
    __slots__ = ("plan_id", "time_deactivated", "client_id", "client_id_hash", "reason")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    TIME_DEACTIVATED_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    time_deactivated: _timestamp_pb2.Timestamp
    client_id: str
    client_id_hash: str
    reason: str
    def __init__(self, plan_id: _Optional[str] = ..., time_deactivated: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., client_id: _Optional[str] = ..., client_id_hash: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class DCPDeactivationType(_message.Message):
    __slots__ = ("deactivation_notice",)
    DEACTIVATION_NOTICE_FIELD_NUMBER: _ClassVar[int]
    deactivation_notice: _containers.RepeatedCompositeFieldContainer[DCPDeactivatedType]
    def __init__(self, deactivation_notice: _Optional[_Iterable[_Union[DCPDeactivatedType, _Mapping]]] = ...) -> None: ...

class DCPDeletedType(_message.Message):
    __slots__ = ("plan_id", "time_deleted", "client_id", "client_id_hash")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    TIME_DELETED_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    time_deleted: _timestamp_pb2.Timestamp
    client_id: str
    client_id_hash: str
    def __init__(self, plan_id: _Optional[str] = ..., time_deleted: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., client_id: _Optional[str] = ..., client_id_hash: _Optional[str] = ...) -> None: ...

class DCPActivationType(_message.Message):
    __slots__ = ("activation_notices",)
    ACTIVATION_NOTICES_FIELD_NUMBER: _ClassVar[int]
    activation_notices: _containers.RepeatedCompositeFieldContainer[DCPActivatedType]
    def __init__(self, activation_notices: _Optional[_Iterable[_Union[DCPActivatedType, _Mapping]]] = ...) -> None: ...

class ObjTypeRequestType(_message.Message):
    __slots__ = ("source_id", "obj_type_id")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_ID_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    obj_type_id: str
    def __init__(self, source_id: _Optional[str] = ..., obj_type_id: _Optional[str] = ...) -> None: ...

class ObjTypeRequestErrorType(_message.Message):
    __slots__ = ("invalid_source", "invalid_obj_type", "source_does_not_produce_obj_type")
    INVALID_SOURCE_FIELD_NUMBER: _ClassVar[int]
    INVALID_OBJ_TYPE_FIELD_NUMBER: _ClassVar[int]
    SOURCE_DOES_NOT_PRODUCE_OBJ_TYPE_FIELD_NUMBER: _ClassVar[int]
    invalid_source: bool
    invalid_obj_type: bool
    source_does_not_produce_obj_type: bool
    def __init__(self, invalid_source: bool = ..., invalid_obj_type: bool = ..., source_does_not_produce_obj_type: bool = ...) -> None: ...

class ObjTypeResultType(_message.Message):
    __slots__ = ("source_id", "obj_type_id", "obj_type_instances", "obj_type_request_error")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_ID_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_INSTANCES_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_REQUEST_ERROR_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    obj_type_id: str
    obj_type_instances: ArrayObjTypeInstanceType
    obj_type_request_error: ObjTypeRequestErrorType
    def __init__(self, source_id: _Optional[str] = ..., obj_type_id: _Optional[str] = ..., obj_type_instances: _Optional[_Union[ArrayObjTypeInstanceType, _Mapping]] = ..., obj_type_request_error: _Optional[_Union[ObjTypeRequestErrorType, _Mapping]] = ...) -> None: ...

class ArrayObjTypeInstanceType(_message.Message):
    __slots__ = ("instance_ids",)
    INSTANCE_IDS_FIELD_NUMBER: _ClassVar[int]
    instance_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, instance_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class ActiveJobType(_message.Message):
    __slots__ = ("job_id", "job_type")
    JOB_ID_FIELD_NUMBER: _ClassVar[int]
    JOB_TYPE_FIELD_NUMBER: _ClassVar[int]
    job_id: str
    job_type: JobType
    def __init__(self, job_id: _Optional[str] = ..., job_type: _Optional[_Union[JobType, str]] = ...) -> None: ...

class AffectedSystemType(_message.Message):
    __slots__ = ("equipment_component", "description")
    EQUIPMENT_COMPONENT_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    equipment_component: str
    description: str
    def __init__(self, equipment_component: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class PerformanceStatusType(_message.Message):
    __slots__ = ("time_last_evaluated", "is_below_threshold", "description", "active_plans", "active_jobs", "affected_systems")
    TIME_LAST_EVALUATED_FIELD_NUMBER: _ClassVar[int]
    IS_BELOW_THRESHOLD_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    ACTIVE_PLANS_FIELD_NUMBER: _ClassVar[int]
    ACTIVE_JOBS_FIELD_NUMBER: _ClassVar[int]
    AFFECTED_SYSTEMS_FIELD_NUMBER: _ClassVar[int]
    time_last_evaluated: _timestamp_pb2.Timestamp
    is_below_threshold: bool
    description: str
    active_plans: _containers.RepeatedCompositeFieldContainer[DCPActivatedType]
    active_jobs: _containers.RepeatedCompositeFieldContainer[ActiveJobType]
    affected_systems: _containers.RepeatedCompositeFieldContainer[AffectedSystemType]
    def __init__(self, time_last_evaluated: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., is_below_threshold: bool = ..., description: _Optional[str] = ..., active_plans: _Optional[_Iterable[_Union[DCPActivatedType, _Mapping]]] = ..., active_jobs: _Optional[_Iterable[_Union[ActiveJobType, _Mapping]]] = ..., affected_systems: _Optional[_Iterable[_Union[AffectedSystemType, _Mapping]]] = ...) -> None: ...

class DCPHibernatedType(_message.Message):
    __slots__ = ("plan_id", "time_hibernated")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    TIME_HIBERNATED_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    time_hibernated: _timestamp_pb2.Timestamp
    def __init__(self, plan_id: _Optional[str] = ..., time_hibernated: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ...) -> None: ...

class DCPHibernationType(_message.Message):
    __slots__ = ("hibernating_plans",)
    HIBERNATING_PLANS_FIELD_NUMBER: _ClassVar[int]
    hibernating_plans: _containers.RepeatedCompositeFieldContainer[DCPHibernatedType]
    def __init__(self, hibernating_plans: _Optional[_Iterable[_Union[DCPHibernatedType, _Mapping]]] = ...) -> None: ...

class DefinePlanRequestType(_message.Message):
    __slots__ = ("new_plan",)
    NEW_PLAN_FIELD_NUMBER: _ClassVar[int]
    new_plan: DataCollectionPlanType
    def __init__(self, new_plan: _Optional[_Union[DataCollectionPlanType, _Mapping]] = ...) -> None: ...

class DefinePlanResponseType(_message.Message):
    __slots__ = ("plan_defined", "error", "unauthorized_operation_error", "invalid_plan_error")
    PLAN_DEFINED_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    INVALID_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    plan_defined: DCPDefinedType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    invalid_plan_error: InvalidPlanType
    def __init__(self, plan_defined: _Optional[_Union[DCPDefinedType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ..., invalid_plan_error: _Optional[_Union[InvalidPlanType, _Mapping]] = ...) -> None: ...

class GetDefinedPlanIdsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetDefinedPlanIdsResponseType(_message.Message):
    __slots__ = ("defined_plans", "error", "unauthorized_operation_error")
    DEFINED_PLANS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    defined_plans: _containers.RepeatedCompositeFieldContainer[DCPDefinedType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, defined_plans: _Optional[_Iterable[_Union[DCPDefinedType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetPlanDefinitionRequestType(_message.Message):
    __slots__ = ("plan_id",)
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    def __init__(self, plan_id: _Optional[str] = ...) -> None: ...

class GetPlanDefinitionResponseType(_message.Message):
    __slots__ = ("plan_definition", "error", "unauthorized_operation_error", "no_such_plan_error")
    PLAN_DEFINITION_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    NO_SUCH_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    plan_definition: DataCollectionPlanType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    no_such_plan_error: str
    def __init__(self, plan_definition: _Optional[_Union[DataCollectionPlanType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ..., no_such_plan_error: _Optional[str] = ...) -> None: ...

class ActivatePlanRequestType(_message.Message):
    __slots__ = ("plan_id",)
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    def __init__(self, plan_id: _Optional[str] = ...) -> None: ...

class ActivatePlanResponseType(_message.Message):
    __slots__ = ("activated_plan", "error", "unauthorized_operation_error", "no_such_plan_error", "invalid_plan_error", "dcp_is_active_error")
    ACTIVATED_PLAN_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    NO_SUCH_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    INVALID_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    DCP_IS_ACTIVE_ERROR_FIELD_NUMBER: _ClassVar[int]
    activated_plan: DCPActivatedType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    no_such_plan_error: str
    invalid_plan_error: InvalidPlanType
    dcp_is_active_error: DCPActivatedType
    def __init__(self, activated_plan: _Optional[_Union[DCPActivatedType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ..., no_such_plan_error: _Optional[str] = ..., invalid_plan_error: _Optional[_Union[InvalidPlanType, _Mapping]] = ..., dcp_is_active_error: _Optional[_Union[DCPActivatedType, _Mapping]] = ...) -> None: ...

class GetActivePlanIdsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetActivePlanIdsResponseType(_message.Message):
    __slots__ = ("activated_plans", "error", "unauthorized_operation_error")
    ACTIVATED_PLANS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    activated_plans: _containers.RepeatedCompositeFieldContainer[DCPActivatedType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, activated_plans: _Optional[_Iterable[_Union[DCPActivatedType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class DeactivatePlanRequestType(_message.Message):
    __slots__ = ("plan_id", "terminate")
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    TERMINATE_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    terminate: bool
    def __init__(self, plan_id: _Optional[str] = ..., terminate: bool = ...) -> None: ...

class DeactivatePlanResponseType(_message.Message):
    __slots__ = ("deactivated_plan", "error", "unauthorized_operation_error", "no_such_plan_error", "dcp_not_active_error")
    DEACTIVATED_PLAN_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    NO_SUCH_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    DCP_NOT_ACTIVE_ERROR_FIELD_NUMBER: _ClassVar[int]
    deactivated_plan: DCPDeactivatedType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    no_such_plan_error: str
    dcp_not_active_error: str
    def __init__(self, deactivated_plan: _Optional[_Union[DCPDeactivatedType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ..., no_such_plan_error: _Optional[str] = ..., dcp_not_active_error: _Optional[str] = ...) -> None: ...

class DeletePlanRequestType(_message.Message):
    __slots__ = ("plan_id",)
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    plan_id: str
    def __init__(self, plan_id: _Optional[str] = ...) -> None: ...

class DeletePlanResponseType(_message.Message):
    __slots__ = ("deleted_plan", "error", "unauthorized_operation_error", "no_such_plan_error", "dcp_is_active_error")
    DELETED_PLAN_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    NO_SUCH_PLAN_ERROR_FIELD_NUMBER: _ClassVar[int]
    DCP_IS_ACTIVE_ERROR_FIELD_NUMBER: _ClassVar[int]
    deleted_plan: DCPDeletedType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    no_such_plan_error: str
    dcp_is_active_error: DCPActivatedType
    def __init__(self, deleted_plan: _Optional[_Union[DCPDeletedType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ..., no_such_plan_error: _Optional[str] = ..., dcp_is_active_error: _Optional[_Union[DCPActivatedType, _Mapping]] = ...) -> None: ...

class GetParameterValuesRequestType(_message.Message):
    __slots__ = ("parameter_requests",)
    PARAMETER_REQUESTS_FIELD_NUMBER: _ClassVar[int]
    parameter_requests: _containers.RepeatedCompositeFieldContainer[ParameterRequestType]
    def __init__(self, parameter_requests: _Optional[_Iterable[_Union[ParameterRequestType, _Mapping]]] = ...) -> None: ...

class GetParameterValuesResponseType(_message.Message):
    __slots__ = ("report_time", "parameter_values", "error", "unauthorized_operation_error")
    REPORT_TIME_FIELD_NUMBER: _ClassVar[int]
    PARAMETER_VALUES_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    report_time: _timestamp_pb2.Timestamp
    parameter_values: _containers.RepeatedCompositeFieldContainer[_semi_e179_1225_pb2.ParameterValueType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, report_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., parameter_values: _Optional[_Iterable[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetObjTypeInstanceIdsRequestType(_message.Message):
    __slots__ = ("obj_types",)
    OBJ_TYPES_FIELD_NUMBER: _ClassVar[int]
    obj_types: _containers.RepeatedCompositeFieldContainer[ObjTypeRequestType]
    def __init__(self, obj_types: _Optional[_Iterable[_Union[ObjTypeRequestType, _Mapping]]] = ...) -> None: ...

class GetObjTypeInstanceIdsResponseType(_message.Message):
    __slots__ = ("obj_type_results", "error", "unauthorized_operation_error")
    OBJ_TYPE_RESULTS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    obj_type_results: _containers.RepeatedCompositeFieldContainer[ObjTypeResultType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, obj_type_results: _Optional[_Iterable[_Union[ObjTypeResultType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetCurrentPerformanceStatusRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetCurrentPerformanceStatusResponseType(_message.Message):
    __slots__ = ("status", "error", "unauthorized_operation_error")
    STATUS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    status: PerformanceStatusType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, status: _Optional[_Union[PerformanceStatusType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetCurrentDateTimeRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetCurrentDateTimeResponseType(_message.Message):
    __slots__ = ("current_time", "error", "unauthorized_operation_error")
    CURRENT_TIME_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    current_time: _timestamp_pb2.Timestamp
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, current_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetCurrentSetExceptionsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SetExceptionReportType(_message.Message):
    __slots__ = ("source_id", "exception_name", "description", "exception_time", "severity")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    EXCEPTION_TIME_FIELD_NUMBER: _ClassVar[int]
    SEVERITY_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    exception_name: str
    description: str
    exception_time: _timestamp_pb2.Timestamp
    severity: _semi_e125_02_1225_pb2.ExceptionSeveritySpecifier
    def __init__(self, source_id: _Optional[str] = ..., exception_name: _Optional[str] = ..., description: _Optional[str] = ..., exception_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., severity: _Optional[_Union[_semi_e125_02_1225_pb2.ExceptionSeveritySpecifier, str]] = ...) -> None: ...

class GetCurrentSetExceptionsResponseType(_message.Message):
    __slots__ = ("set_exceptions", "error", "unauthorized_operation_error")
    SET_EXCEPTIONS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    set_exceptions: _containers.RepeatedCompositeFieldContainer[SetExceptionReportType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, set_exceptions: _Optional[_Iterable[_Union[SetExceptionReportType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetObjTypeAttributesRequestType(_message.Message):
    __slots__ = ("obj_type", "obj_ids", "attr_ids")
    OBJ_TYPE_FIELD_NUMBER: _ClassVar[int]
    OBJ_IDS_FIELD_NUMBER: _ClassVar[int]
    ATTR_IDS_FIELD_NUMBER: _ClassVar[int]
    obj_type: ObjTypeRequestType
    obj_ids: _containers.RepeatedScalarFieldContainer[str]
    attr_ids: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, obj_type: _Optional[_Union[ObjTypeRequestType, _Mapping]] = ..., obj_ids: _Optional[_Iterable[str]] = ..., attr_ids: _Optional[_Iterable[str]] = ...) -> None: ...

class ObjTypeAttributeResultType(_message.Message):
    __slots__ = ("source_id", "obj_type_id", "obj_type_attributes", "obj_type_request_error")
    SOURCE_ID_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_ID_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_ATTRIBUTES_FIELD_NUMBER: _ClassVar[int]
    OBJ_TYPE_REQUEST_ERROR_FIELD_NUMBER: _ClassVar[int]
    source_id: str
    obj_type_id: str
    obj_type_attributes: ArrayObjTypeAttributeType
    obj_type_request_error: ObjTypeRequestErrorType
    def __init__(self, source_id: _Optional[str] = ..., obj_type_id: _Optional[str] = ..., obj_type_attributes: _Optional[_Union[ArrayObjTypeAttributeType, _Mapping]] = ..., obj_type_request_error: _Optional[_Union[ObjTypeRequestErrorType, _Mapping]] = ...) -> None: ...

class ArrayObjTypeAttributeType(_message.Message):
    __slots__ = ("obj_attribute_values",)
    OBJ_ATTRIBUTE_VALUES_FIELD_NUMBER: _ClassVar[int]
    obj_attribute_values: _containers.RepeatedCompositeFieldContainer[ObjectAttributeValueType]
    def __init__(self, obj_attribute_values: _Optional[_Iterable[_Union[ObjectAttributeValueType, _Mapping]]] = ...) -> None: ...

class ObjectAttributeValueType(_message.Message):
    __slots__ = ("obj_id", "attr_data_list")
    OBJ_ID_FIELD_NUMBER: _ClassVar[int]
    ATTR_DATA_LIST_FIELD_NUMBER: _ClassVar[int]
    obj_id: str
    attr_data_list: _containers.RepeatedCompositeFieldContainer[AttributeDataType]
    def __init__(self, obj_id: _Optional[str] = ..., attr_data_list: _Optional[_Iterable[_Union[AttributeDataType, _Mapping]]] = ...) -> None: ...

class AttributeDataType(_message.Message):
    __slots__ = ("attribute_id", "attribute_value")
    ATTRIBUTE_ID_FIELD_NUMBER: _ClassVar[int]
    ATTRIBUTE_VALUE_FIELD_NUMBER: _ClassVar[int]
    attribute_id: str
    attribute_value: _semi_e179_1225_pb2.ParameterValueType
    def __init__(self, attribute_id: _Optional[str] = ..., attribute_value: _Optional[_Union[_semi_e179_1225_pb2.ParameterValueType, _Mapping]] = ...) -> None: ...

class GetObjTypeAttributesResponseType(_message.Message):
    __slots__ = ("obj_type_attribute_result", "error", "unauthorized_operation_error")
    OBJ_TYPE_ATTRIBUTE_RESULT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    obj_type_attribute_result: ObjTypeAttributeResultType
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: _semi_e132_02_1225_pb2.UnauthorizedOperationType
    def __init__(self, obj_type_attribute_result: _Optional[_Union[ObjTypeAttributeResultType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[_semi_e132_02_1225_pb2.UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class NewDataType(_message.Message):
    __slots__ = ("report_time", "plan_id", "buffer_start_time", "buffer_end_time", "reports")
    REPORT_TIME_FIELD_NUMBER: _ClassVar[int]
    PLAN_ID_FIELD_NUMBER: _ClassVar[int]
    BUFFER_START_TIME_FIELD_NUMBER: _ClassVar[int]
    BUFFER_END_TIME_FIELD_NUMBER: _ClassVar[int]
    REPORTS_FIELD_NUMBER: _ClassVar[int]
    report_time: _timestamp_pb2.Timestamp
    plan_id: str
    buffer_start_time: _timestamp_pb2.Timestamp
    buffer_end_time: _timestamp_pb2.Timestamp
    reports: _containers.RepeatedCompositeFieldContainer[ReportType]
    def __init__(self, report_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., plan_id: _Optional[str] = ..., buffer_start_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., buffer_end_time: _Optional[_Union[datetime.datetime, _timestamp_pb2.Timestamp, _Mapping]] = ..., reports: _Optional[_Iterable[_Union[ReportType, _Mapping]]] = ...) -> None: ...

class ConsumerDataCollectionUsageStreamRequest(_message.Message):
    __slots__ = ("new_data",)
    NEW_DATA_FIELD_NUMBER: _ClassVar[int]
    new_data: NewDataType
    def __init__(self, new_data: _Optional[_Union[NewDataType, _Mapping]] = ...) -> None: ...

class ConsumerDataCollectionUsageStreamResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class DataCollectionNotificationUsageStreamRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class DataCollectionNotificationUsageStreamResponse(_message.Message):
    __slots__ = ("performance_warning_notification", "performance_restored_notification", "dcp_deactivation_notification", "dcp_hibernation_notification", "dcp_defined_notification", "dcp_deleted_notification", "dcp_activation_notification")
    PERFORMANCE_WARNING_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    PERFORMANCE_RESTORED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DEACTIVATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_HIBERNATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DEFINED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DELETED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_ACTIVATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    performance_warning_notification: PerformanceStatusType
    performance_restored_notification: PerformanceStatusType
    dcp_deactivation_notification: DCPDeactivationType
    dcp_hibernation_notification: DCPHibernationType
    dcp_defined_notification: DCPDefinedType
    dcp_deleted_notification: DCPDeletedType
    dcp_activation_notification: DCPActivationType
    def __init__(self, performance_warning_notification: _Optional[_Union[PerformanceStatusType, _Mapping]] = ..., performance_restored_notification: _Optional[_Union[PerformanceStatusType, _Mapping]] = ..., dcp_deactivation_notification: _Optional[_Union[DCPDeactivationType, _Mapping]] = ..., dcp_hibernation_notification: _Optional[_Union[DCPHibernationType, _Mapping]] = ..., dcp_defined_notification: _Optional[_Union[DCPDefinedType, _Mapping]] = ..., dcp_deleted_notification: _Optional[_Union[DCPDeletedType, _Mapping]] = ..., dcp_activation_notification: _Optional[_Union[DCPActivationType, _Mapping]] = ...) -> None: ...

class ConsumerDataCollectionNotificationUsageStreamRequest(_message.Message):
    __slots__ = ("performance_warning_notification", "performance_restored_notification", "dcp_deactivation_notification", "dcp_hibernation_notification", "dcp_defined_notification", "dcp_deleted_notification", "dcp_activation_notification")
    PERFORMANCE_WARNING_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    PERFORMANCE_RESTORED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DEACTIVATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_HIBERNATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DEFINED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_DELETED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    DCP_ACTIVATION_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    performance_warning_notification: PerformanceStatusType
    performance_restored_notification: PerformanceStatusType
    dcp_deactivation_notification: DCPDeactivationType
    dcp_hibernation_notification: DCPHibernationType
    dcp_defined_notification: DCPDefinedType
    dcp_deleted_notification: DCPDeletedType
    dcp_activation_notification: DCPActivationType
    def __init__(self, performance_warning_notification: _Optional[_Union[PerformanceStatusType, _Mapping]] = ..., performance_restored_notification: _Optional[_Union[PerformanceStatusType, _Mapping]] = ..., dcp_deactivation_notification: _Optional[_Union[DCPDeactivationType, _Mapping]] = ..., dcp_hibernation_notification: _Optional[_Union[DCPHibernationType, _Mapping]] = ..., dcp_defined_notification: _Optional[_Union[DCPDefinedType, _Mapping]] = ..., dcp_deleted_notification: _Optional[_Union[DCPDeletedType, _Mapping]] = ..., dcp_activation_notification: _Optional[_Union[DCPActivationType, _Mapping]] = ...) -> None: ...

class ConsumerDataCollectionNotificationUsageStreamResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class DataCollectionUsageStreamRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class DataCollectionUsageStreamResponse(_message.Message):
    __slots__ = ("new_data",)
    NEW_DATA_FIELD_NUMBER: _ClassVar[int]
    new_data: NewDataType
    def __init__(self, new_data: _Optional[_Union[NewDataType, _Mapping]] = ...) -> None: ...
