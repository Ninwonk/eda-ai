import semi_e179_1225_pb2 as _semi_e179_1225_pb2
from google.protobuf import descriptor_pb2 as _descriptor_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class NotificationDestination(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    NOTIFICATION_DESTINATION_UNSPECIFIED: _ClassVar[NotificationDestination]
    CLIENT_ONLY: _ClassVar[NotificationDestination]
    CONSUMER_ONLY: _ClassVar[NotificationDestination]
    BOTH: _ClassVar[NotificationDestination]
    NONE: _ClassVar[NotificationDestination]

class OperationalDestination(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    OPERATIONAL_DESTINATION_UNSPECIFIED: _ClassVar[OperationalDestination]
    CLIENT: _ClassVar[OperationalDestination]
    CONSUMER: _ClassVar[OperationalDestination]
    NO_OPERATIONAL_DESTINATION: _ClassVar[OperationalDestination]
NOTIFICATION_DESTINATION_UNSPECIFIED: NotificationDestination
CLIENT_ONLY: NotificationDestination
CONSUMER_ONLY: NotificationDestination
BOTH: NotificationDestination
NONE: NotificationDestination
OPERATIONAL_DESTINATION_UNSPECIFIED: OperationalDestination
CLIENT: OperationalDestination
CONSUMER: OperationalDestination
NO_OPERATIONAL_DESTINATION: OperationalDestination

class PortConfigurationType(_message.Message):
    __slots__ = ("target_address", "port_number", "use_secure_connection")
    TARGET_ADDRESS_FIELD_NUMBER: _ClassVar[int]
    PORT_NUMBER_FIELD_NUMBER: _ClassVar[int]
    USE_SECURE_CONNECTION_FIELD_NUMBER: _ClassVar[int]
    target_address: str
    port_number: int
    use_secure_connection: bool
    def __init__(self, target_address: _Optional[str] = ..., port_number: _Optional[int] = ..., use_secure_connection: bool = ...) -> None: ...

class HttpEndPointType(_message.Message):
    __slots__ = ("url", "connection_port")
    URL_FIELD_NUMBER: _ClassVar[int]
    CONNECTION_PORT_FIELD_NUMBER: _ClassVar[int]
    url: str
    connection_port: PortConfigurationType
    def __init__(self, url: _Optional[str] = ..., connection_port: _Optional[_Union[PortConfigurationType, _Mapping]] = ...) -> None: ...

class ActiveSessionType(_message.Message):
    __slots__ = ("session_id", "client_id", "operational_recipient", "session_endpoint")
    SESSION_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    OPERATIONAL_RECIPIENT_FIELD_NUMBER: _ClassVar[int]
    SESSION_ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    session_id: str
    client_id: str
    operational_recipient: OperationalDestination
    session_endpoint: HttpEndPointType
    def __init__(self, session_id: _Optional[str] = ..., client_id: _Optional[str] = ..., operational_recipient: _Optional[_Union[OperationalDestination, str]] = ..., session_endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ...) -> None: ...

class PrincipalType(_message.Message):
    __slots__ = ("principal_id", "salt", "password_hash")
    PRINCIPAL_ID_FIELD_NUMBER: _ClassVar[int]
    SALT_FIELD_NUMBER: _ClassVar[int]
    PASSWORD_HASH_FIELD_NUMBER: _ClassVar[int]
    principal_id: str
    salt: bytes
    password_hash: bytes
    def __init__(self, principal_id: _Optional[str] = ..., salt: _Optional[bytes] = ..., password_hash: _Optional[bytes] = ...) -> None: ...

class RoleType(_message.Message):
    __slots__ = ("role_id",)
    ROLE_ID_FIELD_NUMBER: _ClassVar[int]
    role_id: str
    def __init__(self, role_id: _Optional[str] = ...) -> None: ...

class RoleAssignmentType(_message.Message):
    __slots__ = ("principal", "role")
    PRINCIPAL_FIELD_NUMBER: _ClassVar[int]
    ROLE_FIELD_NUMBER: _ClassVar[int]
    principal: PrincipalType
    role: RoleType
    def __init__(self, principal: _Optional[_Union[PrincipalType, _Mapping]] = ..., role: _Optional[_Union[RoleType, _Mapping]] = ...) -> None: ...

class SubjectSelectorType(_message.Message):
    __slots__ = ("principal", "role")
    PRINCIPAL_FIELD_NUMBER: _ClassVar[int]
    ROLE_FIELD_NUMBER: _ClassVar[int]
    principal: PrincipalType
    role: RoleType
    def __init__(self, principal: _Optional[_Union[PrincipalType, _Mapping]] = ..., role: _Optional[_Union[RoleType, _Mapping]] = ...) -> None: ...

class PrivilegeAssignmentType(_message.Message):
    __slots__ = ("subject", "privileges")
    SUBJECT_FIELD_NUMBER: _ClassVar[int]
    PRIVILEGES_FIELD_NUMBER: _ClassVar[int]
    subject: SubjectSelectorType
    privileges: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, subject: _Optional[_Union[SubjectSelectorType, _Mapping]] = ..., privileges: _Optional[_Iterable[str]] = ...) -> None: ...

class ACLEntrySelectorType(_message.Message):
    __slots__ = ("privilege_assignment", "role_assignment")
    PRIVILEGE_ASSIGNMENT_FIELD_NUMBER: _ClassVar[int]
    ROLE_ASSIGNMENT_FIELD_NUMBER: _ClassVar[int]
    privilege_assignment: PrivilegeAssignmentType
    role_assignment: RoleAssignmentType
    def __init__(self, privilege_assignment: _Optional[_Union[PrivilegeAssignmentType, _Mapping]] = ..., role_assignment: _Optional[_Union[RoleAssignmentType, _Mapping]] = ...) -> None: ...

class UnauthorizedOperationType(_message.Message):
    __slots__ = ("description", "required_privileges")
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    REQUIRED_PRIVILEGES_FIELD_NUMBER: _ClassVar[int]
    description: str
    required_privileges: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, description: _Optional[str] = ..., required_privileges: _Optional[_Iterable[str]] = ...) -> None: ...

class UnrecognizedPrivilegeType(_message.Message):
    __slots__ = ("description", "unrecognized_privileges")
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_PRIVILEGES_FIELD_NUMBER: _ClassVar[int]
    description: str
    unrecognized_privileges: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, description: _Optional[str] = ..., unrecognized_privileges: _Optional[_Iterable[str]] = ...) -> None: ...

class GetEquipmentInformationRequestType(_message.Message):
    __slots__ = ("equipment_id", "client_id")
    EQUIPMENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    equipment_id: str
    client_id: str
    def __init__(self, equipment_id: _Optional[str] = ..., client_id: _Optional[str] = ...) -> None: ...

class GetEquipmentInformationResponseType(_message.Message):
    __slots__ = ("salt", "challenge_token", "error")
    SALT_FIELD_NUMBER: _ClassVar[int]
    CHALLENGE_TOKEN_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    salt: bytes
    challenge_token: bytes
    error: _semi_e179_1225_pb2.ErrorType
    def __init__(self, salt: _Optional[bytes] = ..., challenge_token: _Optional[bytes] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ...) -> None: ...

class ChangeACLPasswordRequestType(_message.Message):
    __slots__ = ("client_id", "salt", "acl_password_hash")
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    SALT_FIELD_NUMBER: _ClassVar[int]
    ACL_PASSWORD_HASH_FIELD_NUMBER: _ClassVar[int]
    client_id: str
    salt: bytes
    acl_password_hash: bytes
    def __init__(self, client_id: _Optional[str] = ..., salt: _Optional[bytes] = ..., acl_password_hash: _Optional[bytes] = ...) -> None: ...

class ChangeACLPasswordResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class IsEquipmentServerAliveRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class IsEquipmentServerAliveResponseType(_message.Message):
    __slots__ = ("equipment_id", "error")
    EQUIPMENT_ID_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    equipment_id: str
    error: _semi_e179_1225_pb2.ErrorType
    def __init__(self, equipment_id: _Optional[str] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ...) -> None: ...

class EstablishSessionRequestType(_message.Message):
    __slots__ = ("equipment_id", "client_id", "challenge_password_hash", "operational_recipient", "notification_recipients", "http_endpoint")
    EQUIPMENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CHALLENGE_PASSWORD_HASH_FIELD_NUMBER: _ClassVar[int]
    OPERATIONAL_RECIPIENT_FIELD_NUMBER: _ClassVar[int]
    NOTIFICATION_RECIPIENTS_FIELD_NUMBER: _ClassVar[int]
    HTTP_ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    equipment_id: str
    client_id: str
    challenge_password_hash: bytes
    operational_recipient: OperationalDestination
    notification_recipients: NotificationDestination
    http_endpoint: HttpEndPointType
    def __init__(self, equipment_id: _Optional[str] = ..., client_id: _Optional[str] = ..., challenge_password_hash: _Optional[bytes] = ..., operational_recipient: _Optional[_Union[OperationalDestination, str]] = ..., notification_recipients: _Optional[_Union[NotificationDestination, str]] = ..., http_endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ...) -> None: ...

class EstablishSessionResponseType(_message.Message):
    __slots__ = ("session_id", "error")
    SESSION_ID_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    session_id: str
    error: _semi_e179_1225_pb2.ErrorType
    def __init__(self, session_id: _Optional[str] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ...) -> None: ...

class CloseSessionRequestType(_message.Message):
    __slots__ = ("session_id_to_close",)
    SESSION_ID_TO_CLOSE_FIELD_NUMBER: _ClassVar[int]
    session_id_to_close: str
    def __init__(self, session_id_to_close: _Optional[str] = ...) -> None: ...

class CloseSessionResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class InitiateChangeSessionEndpointRequestType(_message.Message):
    __slots__ = ("endpoint",)
    ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    endpoint: HttpEndPointType
    def __init__(self, endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ...) -> None: ...

class InitiateChangeSessionEndpointResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class SessionClosedNotificationType(_message.Message):
    __slots__ = ("session_id_hash",)
    SESSION_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    session_id_hash: str
    def __init__(self, session_id_hash: _Optional[str] = ...) -> None: ...

class AclPasswordChangedNotificationType(_message.Message):
    __slots__ = ("session_id_hash",)
    SESSION_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    session_id_hash: str
    def __init__(self, session_id_hash: _Optional[str] = ...) -> None: ...

class SessionPingQueryType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SessionPingAnswerType(_message.Message):
    __slots__ = ("client_id_hash", "error")
    CLIENT_ID_HASH_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    client_id_hash: str
    error: _semi_e179_1225_pb2.ErrorType
    def __init__(self, client_id_hash: _Optional[str] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ...) -> None: ...

class SessionEstablishedNotificationType(_message.Message):
    __slots__ = ("from_frozen",)
    FROM_FROZEN_FIELD_NUMBER: _ClassVar[int]
    from_frozen: bool
    def __init__(self, from_frozen: bool = ...) -> None: ...

class SessionFrozenNotificationType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class InitiateChangeSessionEndpointCompleteNotificationType(_message.Message):
    __slots__ = ("new_endpoint", "error")
    NEW_ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    new_endpoint: HttpEndPointType
    error: _semi_e179_1225_pb2.ErrorType
    def __init__(self, new_endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ...) -> None: ...

class SessionEndpointChangedNotificationType(_message.Message):
    __slots__ = ("new_endpoint", "previous_endpoint")
    NEW_ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    PREVIOUS_ENDPOINT_FIELD_NUMBER: _ClassVar[int]
    new_endpoint: HttpEndPointType
    previous_endpoint: HttpEndPointType
    def __init__(self, new_endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ..., previous_endpoint: _Optional[_Union[HttpEndPointType, _Mapping]] = ...) -> None: ...

class DefinedPrivilegeType(_message.Message):
    __slots__ = ("privilege_id", "description")
    PRIVILEGE_ID_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    privilege_id: str
    description: str
    def __init__(self, privilege_id: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class GetDefinedPrivilegesRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetDefinedPrivilegesResponseType(_message.Message):
    __slots__ = ("privileges", "error", "unauthorized_operation_error")
    PRIVILEGES_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    privileges: _containers.RepeatedCompositeFieldContainer[DefinedPrivilegeType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, privileges: _Optional[_Iterable[_Union[DefinedPrivilegeType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetACLRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetACLResponseType(_message.Message):
    __slots__ = ("acl_entries", "error", "unauthorized_operation_error")
    ACL_ENTRIES_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    acl_entries: _containers.RepeatedCompositeFieldContainer[ACLEntrySelectorType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, acl_entries: _Optional[_Iterable[_Union[ACLEntrySelectorType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class AddACLEntryRequestType(_message.Message):
    __slots__ = ("acl_entry",)
    ACL_ENTRY_FIELD_NUMBER: _ClassVar[int]
    acl_entry: ACLEntrySelectorType
    def __init__(self, acl_entry: _Optional[_Union[ACLEntrySelectorType, _Mapping]] = ...) -> None: ...

class AddACLEntryResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error", "unrecognized_privilege_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    UNRECOGNIZED_PRIVILEGE_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    unrecognized_privilege_error: UnrecognizedPrivilegeType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ..., unrecognized_privilege_error: _Optional[_Union[UnrecognizedPrivilegeType, _Mapping]] = ...) -> None: ...

class DeleteACLEntryRequestType(_message.Message):
    __slots__ = ("subject_id",)
    SUBJECT_ID_FIELD_NUMBER: _ClassVar[int]
    subject_id: str
    def __init__(self, subject_id: _Optional[str] = ...) -> None: ...

class DeleteACLEntryResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetActiveSessionsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetActiveSessionsResponseType(_message.Message):
    __slots__ = ("active_sessions", "error", "unauthorized_operation_error")
    ACTIVE_SESSIONS_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    active_sessions: _containers.RepeatedCompositeFieldContainer[ActiveSessionType]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, active_sessions: _Optional[_Iterable[_Union[ActiveSessionType, _Mapping]]] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class SetMaxSessionsRequestType(_message.Message):
    __slots__ = ("max_sessions",)
    MAX_SESSIONS_FIELD_NUMBER: _ClassVar[int]
    max_sessions: int
    def __init__(self, max_sessions: _Optional[int] = ...) -> None: ...

class SetMaxSessionsResponseType(_message.Message):
    __slots__ = ("session_count", "error", "unauthorized_operation_error")
    SESSION_COUNT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    session_count: int
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, session_count: _Optional[int] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetMaxSessionsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetMaxSessionsResponseType(_message.Message):
    __slots__ = ("max_session", "session_count", "error", "unauthorized_operation_error")
    MAX_SESSION_FIELD_NUMBER: _ClassVar[int]
    SESSION_COUNT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    max_session: int
    session_count: int
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, max_session: _Optional[int] = ..., session_count: _Optional[int] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class SetSessionPingSettingsRequestType(_message.Message):
    __slots__ = ("ping_interval", "ping_response_timeout", "ping_maximum_failures", "ping_retry_interval")
    PING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    PING_RESPONSE_TIMEOUT_FIELD_NUMBER: _ClassVar[int]
    PING_MAXIMUM_FAILURES_FIELD_NUMBER: _ClassVar[int]
    PING_RETRY_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    ping_interval: int
    ping_response_timeout: int
    ping_maximum_failures: int
    ping_retry_interval: int
    def __init__(self, ping_interval: _Optional[int] = ..., ping_response_timeout: _Optional[int] = ..., ping_maximum_failures: _Optional[int] = ..., ping_retry_interval: _Optional[int] = ...) -> None: ...

class SetSessionPingSettingsResponseType(_message.Message):
    __slots__ = ("error", "unauthorized_operation_error")
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetSessionPingSettingsRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSessionPingSettingsResponseType(_message.Message):
    __slots__ = ("ping_interval", "ping_response_timeout", "ping_maximum_failures", "ping_retry_interval", "error", "unauthorized_operation_error")
    PING_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    PING_RESPONSE_TIMEOUT_FIELD_NUMBER: _ClassVar[int]
    PING_MAXIMUM_FAILURES_FIELD_NUMBER: _ClassVar[int]
    PING_RETRY_INTERVAL_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    ping_interval: int
    ping_response_timeout: int
    ping_maximum_failures: int
    ping_retry_interval: int
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, ping_interval: _Optional[int] = ..., ping_response_timeout: _Optional[int] = ..., ping_maximum_failures: _Optional[int] = ..., ping_retry_interval: _Optional[int] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class GetNewSaltRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetNewSaltResponseType(_message.Message):
    __slots__ = ("salt", "error", "unauthorized_operation_error")
    SALT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    UNAUTHORIZED_OPERATION_ERROR_FIELD_NUMBER: _ClassVar[int]
    salt: bytes
    error: _semi_e179_1225_pb2.ErrorType
    unauthorized_operation_error: UnauthorizedOperationType
    def __init__(self, salt: _Optional[bytes] = ..., error: _Optional[_Union[_semi_e179_1225_pb2.ErrorType, _Mapping]] = ..., unauthorized_operation_error: _Optional[_Union[UnauthorizedOperationType, _Mapping]] = ...) -> None: ...

class SessionUsageStreamRequest(_message.Message):
    __slots__ = ("session_ping_answer_from_receiver",)
    SESSION_PING_ANSWER_FROM_RECEIVER_FIELD_NUMBER: _ClassVar[int]
    session_ping_answer_from_receiver: SessionPingAnswerType
    def __init__(self, session_ping_answer_from_receiver: _Optional[_Union[SessionPingAnswerType, _Mapping]] = ...) -> None: ...

class SessionUsageStreamResponse(_message.Message):
    __slots__ = ("session_established_notification", "session_frozen_notification", "session_closed_notification", "session_ping_query_to_receiver", "initiate_change_session_endpoint_complete_notification", "session_endpoint_changed_notification", "acl_password_changed_notification")
    SESSION_ESTABLISHED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_FROZEN_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_CLOSED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_PING_QUERY_TO_RECEIVER_FIELD_NUMBER: _ClassVar[int]
    INITIATE_CHANGE_SESSION_ENDPOINT_COMPLETE_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_ENDPOINT_CHANGED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    ACL_PASSWORD_CHANGED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    session_established_notification: SessionEstablishedNotificationType
    session_frozen_notification: SessionFrozenNotificationType
    session_closed_notification: SessionClosedNotificationType
    session_ping_query_to_receiver: SessionPingQueryType
    initiate_change_session_endpoint_complete_notification: InitiateChangeSessionEndpointCompleteNotificationType
    session_endpoint_changed_notification: SessionEndpointChangedNotificationType
    acl_password_changed_notification: AclPasswordChangedNotificationType
    def __init__(self, session_established_notification: _Optional[_Union[SessionEstablishedNotificationType, _Mapping]] = ..., session_frozen_notification: _Optional[_Union[SessionFrozenNotificationType, _Mapping]] = ..., session_closed_notification: _Optional[_Union[SessionClosedNotificationType, _Mapping]] = ..., session_ping_query_to_receiver: _Optional[_Union[SessionPingQueryType, _Mapping]] = ..., initiate_change_session_endpoint_complete_notification: _Optional[_Union[InitiateChangeSessionEndpointCompleteNotificationType, _Mapping]] = ..., session_endpoint_changed_notification: _Optional[_Union[SessionEndpointChangedNotificationType, _Mapping]] = ..., acl_password_changed_notification: _Optional[_Union[AclPasswordChangedNotificationType, _Mapping]] = ...) -> None: ...

class ConsumerSessionUsageStreamRequest(_message.Message):
    __slots__ = ("session_ping_query_to_receiver", "session_established_notification", "session_frozen_notification", "session_closed_notification", "initiate_change_session_endpoint_complete_notification", "session_endpoint_changed_notification", "acl_password_changed_notification")
    SESSION_PING_QUERY_TO_RECEIVER_FIELD_NUMBER: _ClassVar[int]
    SESSION_ESTABLISHED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_FROZEN_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_CLOSED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    INITIATE_CHANGE_SESSION_ENDPOINT_COMPLETE_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    SESSION_ENDPOINT_CHANGED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    ACL_PASSWORD_CHANGED_NOTIFICATION_FIELD_NUMBER: _ClassVar[int]
    session_ping_query_to_receiver: SessionPingQueryType
    session_established_notification: SessionEstablishedNotificationType
    session_frozen_notification: SessionFrozenNotificationType
    session_closed_notification: SessionClosedNotificationType
    initiate_change_session_endpoint_complete_notification: InitiateChangeSessionEndpointCompleteNotificationType
    session_endpoint_changed_notification: SessionEndpointChangedNotificationType
    acl_password_changed_notification: AclPasswordChangedNotificationType
    def __init__(self, session_ping_query_to_receiver: _Optional[_Union[SessionPingQueryType, _Mapping]] = ..., session_established_notification: _Optional[_Union[SessionEstablishedNotificationType, _Mapping]] = ..., session_frozen_notification: _Optional[_Union[SessionFrozenNotificationType, _Mapping]] = ..., session_closed_notification: _Optional[_Union[SessionClosedNotificationType, _Mapping]] = ..., initiate_change_session_endpoint_complete_notification: _Optional[_Union[InitiateChangeSessionEndpointCompleteNotificationType, _Mapping]] = ..., session_endpoint_changed_notification: _Optional[_Union[SessionEndpointChangedNotificationType, _Mapping]] = ..., acl_password_changed_notification: _Optional[_Union[AclPasswordChangedNotificationType, _Mapping]] = ...) -> None: ...

class ConsumerSessionUsageStreamResponse(_message.Message):
    __slots__ = ("session_ping_answer_from_receiver",)
    SESSION_PING_ANSWER_FROM_RECEIVER_FIELD_NUMBER: _ClassVar[int]
    session_ping_answer_from_receiver: SessionPingAnswerType
    def __init__(self, session_ping_answer_from_receiver: _Optional[_Union[SessionPingAnswerType, _Mapping]] = ...) -> None: ...

class EquipmentInterfaceDescriptionType(_message.Message):
    __slots__ = ("name", "description", "session_groups")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SESSION_GROUPS_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    session_groups: _containers.RepeatedCompositeFieldContainer[SessionGroupType]
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., session_groups: _Optional[_Iterable[_Union[SessionGroupType, _Mapping]]] = ...) -> None: ...

class SessionGroupType(_message.Message):
    __slots__ = ("name", "description", "session_manager", "security_admin", "interface_descriptions")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    SESSION_MANAGER_FIELD_NUMBER: _ClassVar[int]
    SECURITY_ADMIN_FIELD_NUMBER: _ClassVar[int]
    INTERFACE_DESCRIPTIONS_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    session_manager: InterfaceDescriptionType
    security_admin: InterfaceDescriptionType
    interface_descriptions: _containers.RepeatedCompositeFieldContainer[InterfaceDescriptionType]
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., session_manager: _Optional[_Union[InterfaceDescriptionType, _Mapping]] = ..., security_admin: _Optional[_Union[InterfaceDescriptionType, _Mapping]] = ..., interface_descriptions: _Optional[_Iterable[_Union[InterfaceDescriptionType, _Mapping]]] = ...) -> None: ...

class InterfaceDescriptionType(_message.Message):
    __slots__ = ("name", "description", "url", "connection_port", "standard", "standard_name", "standard_version")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    URL_FIELD_NUMBER: _ClassVar[int]
    CONNECTION_PORT_FIELD_NUMBER: _ClassVar[int]
    STANDARD_FIELD_NUMBER: _ClassVar[int]
    STANDARD_NAME_FIELD_NUMBER: _ClassVar[int]
    STANDARD_VERSION_FIELD_NUMBER: _ClassVar[int]
    name: str
    description: str
    url: str
    connection_port: PortConfigurationType
    standard: str
    standard_name: str
    standard_version: str
    def __init__(self, name: _Optional[str] = ..., description: _Optional[str] = ..., url: _Optional[str] = ..., connection_port: _Optional[_Union[PortConfigurationType, _Mapping]] = ..., standard: _Optional[str] = ..., standard_name: _Optional[str] = ..., standard_version: _Optional[str] = ...) -> None: ...

class GetInterfacesRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetInterfacesResponseType(_message.Message):
    __slots__ = ("equipment_interface_descriptions",)
    EQUIPMENT_INTERFACE_DESCRIPTIONS_FIELD_NUMBER: _ClassVar[int]
    equipment_interface_descriptions: _containers.RepeatedCompositeFieldContainer[EquipmentInterfaceDescriptionType]
    def __init__(self, equipment_interface_descriptions: _Optional[_Iterable[_Union[EquipmentInterfaceDescriptionType, _Mapping]]] = ...) -> None: ...

class ConfirmConnectionRequestType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ConfirmConnectionResponseType(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...
