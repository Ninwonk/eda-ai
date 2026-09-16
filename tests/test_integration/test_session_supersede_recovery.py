"""Session supersede handling and post-reconnect collection recovery.

Covers the failure mode where several clients share one principal against the
same simulator: each new session evicts the previous one, the evicted SDK
reconnects, and the two keep superseding each other forever while their DCPs
stay deactivated.
"""

from __future__ import annotations

import asyncio

import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.errors import EdaSessionClosedByEquipmentError
from eda_sdk.models.connection import ConnectionState
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.config.profiles import SecurityProfileConfig

_SUPERSEDING_PROFILE = SecurityProfileConfig(allow_concurrent_sessions_per_principal=False)


async def _wait_until(predicate, timeout: float = 5.0, interval: float = 0.05) -> bool:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


@pytest.mark.asyncio
async def test_superseded_session_is_reported_and_not_retried() -> None:
    from simulator.services.grpc_runtime import Phase1GrpcServer

    simulator = Phase1Simulator(security_profile=_SUPERSEDING_PROFILE)
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    first = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    second = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    eq = DEFAULT_EQUIPMENT_NAME
    try:
        await first.connect(eq)
        await second.connect(eq)  # supersedes the first session

        assert await _wait_until(lambda: eq in first._session_closed_by_equipment), (
            "the first SDK was never told its session had been closed"
        )
        recorded = first._session_closed_by_equipment[eq]
        assert isinstance(recorded, EdaSessionClosedByEquipmentError)
        assert recorded.error_code == "session_closed_by_equipment"
        assert first._registry.get_state(eq) == ConnectionState.DISCONNECTED

        # No ping-pong: the evicted client must not take the session back.
        await asyncio.sleep(1.0)
        active = simulator.list_active_sessions()
        assert len(active) == 1
        assert active[0].session_id == second._sessions[eq]

        # And the caller is told why rather than silently reconnecting.
        with pytest.raises(EdaSessionClosedByEquipmentError):
            await first._ensure_connected(eq)
    finally:
        second.close()
        first.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_reconnect_adopts_and_reactivates_its_own_plan() -> None:
    from simulator.services.grpc_runtime import Phase1GrpcServer

    simulator = Phase1Simulator(security_profile=_SUPERSEDING_PROFILE)
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    first = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    second = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    eq = DEFAULT_EQUIPMENT_NAME
    try:
        await first.connect(eq)
        plan = await first.start_default_collection(equipment_name=eq)
        plan_id = plan.plan_id
        assert plan_id in first._desired_active_plans[eq]
        assert plan_id in await first.list_active_plans(eq)

        # Another client takes the principal; the evicted session's plan is
        # deactivated and left orphaned.
        await second.connect(eq)
        assert await _wait_until(lambda: eq in first._session_closed_by_equipment)
        assert plan_id not in await second.list_active_plans(eq)

        second.close()
        await _wait_until(lambda: not simulator.list_active_sessions(), timeout=2.0)

        # Explicit reconnect: the simulator hands the orphaned plan back to the
        # same principal, and the SDK restores what it had active.
        await first.connect(eq)
        assert eq not in first._session_closed_by_equipment
        assert first._restore_desired_plans(eq) is None
        assert plan_id in await first.list_active_plans(eq)
    finally:
        first.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_restore_drops_plans_that_no_longer_exist() -> None:
    from simulator.services.grpc_runtime import Phase1GrpcServer

    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    eq = DEFAULT_EQUIPMENT_NAME
    try:
        await sdk.connect(eq)
        sdk._desired_active_plans[eq] = {"plan-that-was-deleted"}

        message = sdk._restore_desired_plans(eq)
        assert message is not None
        assert "plan-that-was-deleted" in message
        # Dropped, so the next reconnect does not retry it forever.
        assert "plan-that-was-deleted" not in sdk._desired_active_plans[eq]
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()
