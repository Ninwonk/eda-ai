"""Regression: E134 Deactivate/Delete unauthorized responses must use the
E132 UnauthorizedOperationType (E134 has no such message; the proto field is
imported from E132)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

GENERATED_DIR = Path(__file__).resolve().parents[2] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e132_02_1225_pb2 as e132_pb2  # noqa: E402
import semi_e134_02_1225_pb2 as e134_pb2  # noqa: E402

from eda_sdk.security.hashing import build_session_metadata  # noqa: E402
from simulator.services.e134_grpc import E134DataCollectionManagementServicer  # noqa: E402


def _ctx(session_id: str = "sess-1"):
    ctx = MagicMock()
    md_item = SimpleNamespace(key="session-id", value=session_id)
    ctx.invocation_metadata.return_value = (md_item,)
    return ctx


def _ctx_standard(session_id: str = "sess-1", client_id: str = "client-1"):
    ctx = MagicMock()
    ctx.invocation_metadata.return_value = tuple(
        SimpleNamespace(key=key, value=value)
        for key, value in build_session_metadata(session_id, client_id)
    )
    return ctx


def _servicer_with_permission_error():
    simulator = SimpleNamespace()
    simulator.resolve_session_reference = lambda session_id=None, **_: session_id or "sess-1"

    async def _raise(*args, **kwargs):
        raise PermissionError("missing ACL: dcp.deactivate")

    simulator.deactivate_plan = _raise
    simulator.delete_plan = _raise

    def _run_coro(awaitable):
        try:
            awaitable.send(None)
        except StopIteration as stop:
            return stop.value
        except PermissionError:
            raise

    return E134DataCollectionManagementServicer(simulator, _run_coro)


def test_deactivate_plan_unauthorized_uses_e132_type() -> None:
    servicer = _servicer_with_permission_error()
    request = e134_pb2.DeactivatePlanRequestType(plan_id="plan-1")
    response = servicer.DeactivatePlan(request, _ctx())

    assert isinstance(response, e134_pb2.DeactivatePlanResponseType)
    assert isinstance(
        response.unauthorized_operation_error, e132_pb2.UnauthorizedOperationType
    )


def test_standard_session_metadata_is_accepted() -> None:
    servicer = _servicer_with_permission_error()
    request = e134_pb2.DeactivatePlanRequestType(plan_id="plan-1")
    response = servicer.DeactivatePlan(request, _ctx_standard())

    assert isinstance(response, e134_pb2.DeactivatePlanResponseType)
    assert isinstance(
        response.unauthorized_operation_error, e132_pb2.UnauthorizedOperationType
    )
    assert "dcp.deactivate" in response.unauthorized_operation_error.description
    assert "dcp.deactivate" in response.unauthorized_operation_error.description


def test_delete_plan_unauthorized_uses_e132_type() -> None:
    servicer = _servicer_with_permission_error()
    request = e134_pb2.DeletePlanRequestType(plan_id="plan-1")
    response = servicer.DeletePlan(request, _ctx())

    assert isinstance(response, e134_pb2.DeletePlanResponseType)
    assert isinstance(
        response.unauthorized_operation_error, e132_pb2.UnauthorizedOperationType
    )
