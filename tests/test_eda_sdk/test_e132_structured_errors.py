from __future__ import annotations

import grpc

from eda_sdk.client.e132_grpc_client import _raise_if_response_error
from protos.generated import semi_e132_02_1225_pb2 as e132_pb2


def test_e132_structured_unauthorized_response_raises_permission_denied() -> None:
    response = e132_pb2.GetMaxSessionsResponseType(
        unauthorized_operation_error=e132_pb2.UnauthorizedOperationType(
            description="SecurityAdmin privilege is required.",
            required_privileges=["urn:semi-org.auth:securityAdminPrivileges"],
        )
    )

    try:
        _raise_if_response_error(response, "GetMaxSessions")
    except grpc.RpcError as exc:
        assert exc.code() == grpc.StatusCode.PERMISSION_DENIED
        assert exc.details() == "SecurityAdmin privilege is required."
    else:
        raise AssertionError("Expected structured unauthorized response to raise RpcError.")
