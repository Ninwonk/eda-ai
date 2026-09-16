from __future__ import annotations

import grpc
import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.errors import EdaAuthorizationError
from eda_sdk.models.connection import EquipmentConnection
from eda_sdk.security.hashing import (
    LEGACY_E132_SHA256_HASH_ALGORITHM,
    derive_acl_password_hash,
)
from eda_sdk.service import EdaService
from simulator.config.defaults import SDK_PRIVILEGES
from simulator.config.profiles import SecurityProfileConfig
from simulator import Phase1Simulator
from simulator.security.auth import PrincipalRecord
from simulator.services.e132_grpc import E132InterfaceDiscoveryServicer
from simulator.services.grpc_runtime import Phase1GrpcServer
import semi_e132_02_1225_pb2 as e132_pb2


@pytest.mark.asyncio
async def test_sdk_uses_e132_grpc_for_auth_acl_and_session_registry() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        interfaces = await sdk.discover_interfaces()
        assert "E132SessionManagement" in interfaces
        assert "E132SecurityAdmin" in interfaces

        before_connect = await sdk.health_check()
        assert before_connect.alive is False
        assert before_connect.connected is False
        assert before_connect.session_id is None

        await sdk.connect()
        health = await sdk.health_check()
        security = await sdk.get_e132_security_snapshot()

        assert health.alive is True
        assert health.connected is True
        assert health.session_id is not None
        assert security["transport"] == "grpc-e132"
        assert "session.establish" in security["defined_privileges"]
        assert "phase1-sdk" in security["acl"]
        assert security["active_sessions"]
        assert security["active_session_details"][0]["session_id"] in security["active_sessions"]
        assert security["max_sessions"]["max_sessions"] >= 1
        assert security["max_sessions"]["session_count"] >= 1
        assert security["session_ping_settings"]["ping_interval"] >= 0

        changed_endpoint = await sdk.initiate_change_session_endpoint()
        refreshed_security = await sdk.get_e132_security_snapshot()
        session_endpoint = refreshed_security["active_session_details"][0]["session_endpoint"]

        assert changed_endpoint["target_address"] == "127.0.0.1"
        assert session_endpoint == changed_endpoint

        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=2)

        assert plan.equipment_name == DEFAULT_EQUIPMENT_NAME
        assert status.data_records >= 4
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e132_grpc_rejects_bad_challenge_response() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        with pytest.raises((grpc.RpcError, EdaAuthorizationError)):
            await sdk.connect(password="bad-password")

        assert simulator.list_active_sessions() == []
    finally:
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e132_security_admin_settings_round_trip() -> None:
    principal_id = "settings-admin"
    password = "admin-secret"
    simulator = Phase1Simulator(
        principals=[
            PrincipalRecord(
                principal_id=principal_id,
                password=password,
                privileges=frozenset(SDK_PRIVILEGES | {"security.admin"}),
            )
        ]
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect(principal_id=principal_id, password=password)

        max_result = await sdk.set_e132_max_sessions(7)
        current_max = await sdk.get_e132_max_sessions()
        await sdk.set_e132_session_ping_settings(
            ping_interval=11,
            ping_response_timeout=3,
            ping_maximum_failures=2,
            ping_retry_interval=5,
        )
        ping_settings = await sdk.get_e132_session_ping_settings()

        assert max_result["session_count"] == 1
        assert current_max == {"max_sessions": 7, "session_count": 1}
        assert ping_settings == {
            "ping_interval": 11,
            "ping_response_timeout": 3,
            "ping_maximum_failures": 2,
            "ping_retry_interval": 5,
        }
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e132_grpc_supports_explicit_legacy_hash_algorithm() -> None:
    principal_id = "legacy-client"
    password = "legacy-secret"
    salt = b"legacy-salt-1234"
    simulator = Phase1Simulator(
        principals=[
            PrincipalRecord(
                principal_id=principal_id,
                password=derive_acl_password_hash(
                    password,
                    salt,
                    hash_algorithm=LEGACY_E132_SHA256_HASH_ALGORITHM,
                ).hex(),
                privileges=SDK_PRIVILEGES,
                salt=salt,
                password_hash_version=LEGACY_E132_SHA256_HASH_ALGORITHM,
            )
        ]
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    host, port = grpc_server.endpoint.rsplit(":", 1)
    sdk = EdaService(
        connections=[
            EquipmentConnection(
                name=DEFAULT_EQUIPMENT_NAME,
                host=host,
                port=int(port),
                client_id=principal_id,
                credential_ref=password,
                hash_algorithm=LEGACY_E132_SHA256_HASH_ALGORITHM,
            )
        ]
    )
    try:
        session = await sdk.connect()
        assert session.principal_id == principal_id
        assert len(simulator.list_active_sessions()) == 1
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_sdk_close_closes_e132_session() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        assert len(simulator.list_active_sessions()) == 1
        session_id = simulator.list_active_sessions()[0].session_id

        sdk.close()

        # In-memory registry must be cleared
        assert simulator.list_active_sessions() == []
        assert session_id not in simulator._sessions

        # Persistence snapshot must record status="closed" so SQLite-backed
        # history reflects the final state.
        snapshot = simulator.persistence._sessions.get(session_id)
        assert snapshot is not None, (
            "close_session() must write a SessionSnapshot to persistence"
        )
        assert snapshot.status == "closed", (
            f"Expected persistence snapshot status='closed', got {snapshot.status!r}"
        )
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_close_session_persists_closed_status_directly() -> None:
    """close_session() must persist status='closed' before removing from _sessions.

    Regression test: the original close_session() only popped from _sessions and
    emitted an audit event, but never called persistence.save_session_snapshot().
    This meant the SQLite-backed history never saw the 'closed' status.
    """
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        session_id = simulator.list_active_sessions()[0].session_id

        # Call close_session directly (bypassing the SDK to test the simulator path)
        grpc_server.run_coroutine(
            simulator.close_session(session_id, caller_session_id=session_id)
        )

        # Not in _sessions map any more
        assert session_id not in simulator._sessions

        # Persistence snapshot must exist with status='closed'
        snapshot = simulator.persistence._sessions.get(session_id)
        assert snapshot is not None, "close_session() must persist a closed snapshot"
        assert snapshot.status == "closed", f"Got {snapshot.status!r}"
        assert snapshot.session_id == session_id
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e132_grpc_password_rotation_uses_session_management_rpc() -> None:
    principal_id = "password-admin"
    original_password = "admin-secret"
    simulator = Phase1Simulator(
        principals=[
            PrincipalRecord(
                principal_id=principal_id,
                password=original_password,
                privileges=frozenset(SDK_PRIVILEGES | {"security.password.change.self"}),
            )
        ]
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    old_password_sdk: EdaService | None = None
    new_password_sdk: EdaService | None = None
    rotated_password = "rotated-secret"
    try:
        await sdk.connect(principal_id=principal_id, password=original_password)
        await sdk.rotate_acl_password(
            DEFAULT_EQUIPMENT_NAME,
            credential_ref=rotated_password,
            principal_id=principal_id,
        )
        sdk.close()

        old_password_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
        with pytest.raises((grpc.RpcError, EdaAuthorizationError)):
            await old_password_sdk.connect(principal_id=principal_id, password=original_password)

        new_password_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
        await new_password_sdk.connect(principal_id=principal_id, password=rotated_password)
        assert len(simulator.list_active_sessions()) == 1
        new_password_sdk.close()
    finally:
        sdk.close()
        if old_password_sdk is not None:
            old_password_sdk.close()
        if new_password_sdk is not None:
            new_password_sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_e134_get_parameter_values_returns_requested_names_and_values() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()

        values = await sdk.read_parameters(
            DEFAULT_EQUIPMENT_NAME,
            param_names=["HeadTemperature", "BondForce"],
        )

        assert [value.parameter_name for value in values] == ["HeadTemperature", "BondForce"]
        assert all(isinstance(value.value, float) for value in values)
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


def test_interface_discovery_reports_secure_connection_flag_from_runtime_profile() -> None:
    simulator = Phase1Simulator()
    servicer = E132InterfaceDiscoveryServicer(
        simulator,
        "eda.example.test:443",
        secure_connection=True,
    )

    response = servicer.GetInterfaces(e132_pb2.GetInterfacesRequestType(), context=None)
    group = response.equipment_interface_descriptions[0].session_groups[0]
    descriptions = [
        group.session_manager,
        group.security_admin,
        *group.interface_descriptions,
    ]

    assert all(
        description.connection_port.use_secure_connection
        for description in descriptions
    )


@pytest.mark.asyncio
async def test_reconnect_with_same_principal_replaces_stale_session() -> None:
    # One-session-per-principal is the strict policy: a second EstablishSession
    # for the same principal supersedes the first. Requested explicitly here
    # because local_dev defaults to allowing concurrent sessions.
    simulator = Phase1Simulator(
        security_profile=SecurityProfileConfig(allow_concurrent_sessions_per_principal=False)
    )
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    first_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    second_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await first_sdk.connect()
        first_session_id = simulator.list_active_sessions()[0].session_id

        await second_sdk.connect()

        active_sessions = simulator.list_active_sessions()
        assert len(active_sessions) == 1
        assert active_sessions[0].session_id != first_session_id
    finally:
        second_sdk.close()
        first_sdk.close()
        await simulator.shutdown()
        grpc_server.stop()


@pytest.mark.asyncio
async def test_concurrent_sessions_for_same_principal_allowed_in_local_dev() -> None:
    # Several local demo clients share the seeded account; superseding each
    # other would make them evict one another in a loop.
    simulator = Phase1Simulator()
    assert simulator.security_profile.concurrent_sessions_per_principal is True
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    first_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    second_sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await first_sdk.connect()
        first_session_id = simulator.list_active_sessions()[0].session_id

        await second_sdk.connect()

        session_ids = {s.session_id for s in simulator.list_active_sessions()}
        assert len(session_ids) == 2
        assert first_session_id in session_ids
    finally:
        second_sdk.close()
        first_sdk.close()
        await simulator.shutdown()
        grpc_server.stop()
