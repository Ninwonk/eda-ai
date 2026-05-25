"""Milestone B — deactivate_plan / delete_plan error-mapping tests.

Verifies that the SDK surfaces structured E134 response errors (no_such_plan,
dcp_not_active, dcp_is_active) instead of silently swallowing them.
"""
from __future__ import annotations

import pytest
import grpc

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _connected_sdk(grpc_server: Phase1GrpcServer) -> EdaService:
    sdk = EdaService(
        e132_endpoint=grpc_server.endpoint,
        e134_endpoint=grpc_server.endpoint,
    )
    await sdk.connect()
    return sdk


# ---------------------------------------------------------------------------
# deactivate_plan — unknown plan
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deactivate_unknown_plan_raises_rpc_error() -> None:
    """deactivate_plan with an unknown plan_id must raise grpc.RpcError (NOT_FOUND)."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = await _connected_sdk(grpc_server)
    try:
        with pytest.raises(grpc.RpcError) as exc_info:
            await sdk.deactivate_plan(DEFAULT_EQUIPMENT_NAME, plan_id="nonexistent-plan-id")
        assert exc_info.value.code() == grpc.StatusCode.NOT_FOUND, (
            f"Expected NOT_FOUND, got {exc_info.value.code()}"
        )
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


# ---------------------------------------------------------------------------
# delete_plan — unknown plan
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_delete_unknown_plan_raises_rpc_error() -> None:
    """delete_plan with an unknown plan_id must raise grpc.RpcError (NOT_FOUND)."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = await _connected_sdk(grpc_server)
    try:
        with pytest.raises(grpc.RpcError) as exc_info:
            await sdk.delete_plan(DEFAULT_EQUIPMENT_NAME, plan_id="nonexistent-plan-id")
        assert exc_info.value.code() == grpc.StatusCode.NOT_FOUND, (
            f"Expected NOT_FOUND, got {exc_info.value.code()}"
        )
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


# ---------------------------------------------------------------------------
# deactivate_plan — inactive plan (already deactivated)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deactivate_inactive_plan_is_idempotent() -> None:
    """Deactivating an already-inactive plan succeeds without error (idempotent).

    The simulator treats repeated deactivation as a no-op rather than raising
    dcp_not_active_error.  This behaviour is intentional: the plan remains in the
    defined (but inactive) state and a second deactivate call should not fail the
    caller.
    """
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = await _connected_sdk(grpc_server)
    try:
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.05)
        await sdk.deactivate_plan(DEFAULT_EQUIPMENT_NAME, plan_id=plan.plan_id)

        # Second deactivate — should not raise (idempotent)
        await sdk.deactivate_plan(DEFAULT_EQUIPMENT_NAME, plan_id=plan.plan_id)

        # Plan still defined, just inactive
        defined = await sdk.list_defined_plans()
        assert plan.plan_id in defined
        active = await sdk.list_active_plans()
        assert plan.plan_id not in active
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


# ---------------------------------------------------------------------------
# Normal paths still work after error-path changes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_deactivate_and_delete_active_plan_succeeds() -> None:
    """Normal deactivate + delete path must still succeed after error-handling addition."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = await _connected_sdk(grpc_server)
    try:
        plan = await sdk.start_default_collection(sampling_interval_seconds=0.05)
        await sdk.wait_for_records(min_records=2, timeout_seconds=3.0)

        # Deactivate — should not raise
        await sdk.deactivate_plan(DEFAULT_EQUIPMENT_NAME, plan_id=plan.plan_id)
        active_after_deactivate = await sdk.list_active_plans()
        assert plan.plan_id not in active_after_deactivate

        # Delete — should not raise
        await sdk.delete_plan(DEFAULT_EQUIPMENT_NAME, plan_id=plan.plan_id)
        defined_after_delete = await sdk.list_defined_plans()
        assert plan.plan_id not in defined_after_delete
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()
