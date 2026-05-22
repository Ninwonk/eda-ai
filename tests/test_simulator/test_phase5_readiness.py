from __future__ import annotations

from datetime import UTC, datetime

import pytest

from simulator.config.defaults import DEFAULT_PASSWORD, DEFAULT_PRINCIPAL_ID, SDK_PRIVILEGES
from simulator.config.profiles import SecurityProfileConfig
from simulator.persistence.ports import InMemorySimulatorPersistence
from simulator.security.auth import CredentialPolicy, LastAdminProtectionError, PrincipalRecord
from simulator.services.grpc_runtime import Phase1GrpcServer
from simulator.services.eda_simulator import Phase1Simulator
from simulator.web.snapshot import RuntimeSnapshotService


def test_local_dev_insecure_rejects_nonlocal_grpc_bind() -> None:
    sim = Phase1Simulator(
        security_profile=SecurityProfileConfig(
            profile="local_dev",
            insecure_grpc=True,
        )
    )

    with pytest.raises(RuntimeError, match="localhost"):
        Phase1GrpcServer(simulator=sim, host="0.0.0.0")


def test_production_like_profile_requires_tls_configuration() -> None:
    profile = SecurityProfileConfig(profile="strict_standard", insecure_grpc=True, tls_enabled=False)
    result = profile.validate()

    assert result.valid is False
    assert "strict_standard profile must not use insecure gRPC" in result.errors
    assert "strict_standard profile requires TLS to be enabled" in result.errors


def test_production_like_profile_requires_mtls_identity_semantics() -> None:
    profile = SecurityProfileConfig(
        profile="simulator_extended",
        insecure_grpc=False,
        tls_enabled=True,
        mtls_enabled=True,
        server_certificate_path="server.crt",
        server_private_key_path="server.key",
    )
    result = profile.validate()

    assert result.valid is False
    assert "simulator_extended mTLS requires client_ca_path" in result.errors
    assert "simulator_extended mTLS requires certificate_identity_policy" in result.errors


@pytest.mark.asyncio
async def test_lockout_threshold_audits_without_secret_material() -> None:
    persistence = InMemorySimulatorPersistence()
    sim = Phase1Simulator(
        persistence=persistence,
        credential_policy=CredentialPolicy(lockout_threshold=2),
    )

    for _ in range(2):
        with pytest.raises(PermissionError):
            await sim.establish_session(DEFAULT_PRINCIPAL_ID, "wrong-password")

    principal = sim.list_acl()[0]
    assert principal.locked_out is True
    assert principal.failed_attempts == 2

    audit = await persistence.query_audit_records(category="auth")
    assert any(record.action == "principal_locked_out" for record in audit)
    serialized = repr([record.details for record in audit])
    assert "wrong-password" not in serialized
    assert DEFAULT_PASSWORD not in serialized


@pytest.mark.asyncio
async def test_password_rotation_and_hash_version_metadata_are_redacted() -> None:
    persistence = InMemorySimulatorPersistence()
    sim = Phase1Simulator(
        persistence=persistence,
        credential_policy=CredentialPolicy(current_hash_version="phase5-v2", minimum_password_length=8),
    )

    await sim.change_acl_password(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD, "rotated-secret")

    principal = sim.list_acl()[0]
    assert principal.password_hash_version == "phase5-v2"
    assert principal.password_rotated_at is not None
    assert principal.password_rotation_count == 1

    diagnostics = sim.get_security_diagnostics()
    assert "rotated-secret" not in repr(diagnostics)
    assert diagnostics["principals"][0]["secret_material_redacted"] is True

    audit = await persistence.query_audit_records(category="security")
    assert audit[-1].action == "password_rotated"
    assert audit[-1].details["password_hash_version"] == "phase5-v2"
    assert "rotated-secret" not in repr(audit[-1].details)


@pytest.mark.asyncio
async def test_change_acl_password_hash_audit_redacts_hash_bytes() -> None:
    persistence = InMemorySimulatorPersistence()
    sim = Phase1Simulator(persistence=persistence)

    await sim.change_acl_password_hash(DEFAULT_PRINCIPAL_ID, b"salt-value", b"raw-hash-bytes")

    audit = await persistence.query_audit_records(category="security")
    assert audit[-1].action == "acl_password_hash_rotated"
    assert audit[-1].details["acl_password_hash_length"] == len(b"raw-hash-bytes")
    assert "raw-hash-bytes" not in repr(audit[-1].details)
    assert "salt-value" not in repr(audit[-1].details)


def test_last_admin_protection_blocks_last_active_admin_removal() -> None:
    sim = Phase1Simulator(
        principals=[
            PrincipalRecord("admin", "admin-secret", frozenset({"security.admin"})),
            PrincipalRecord("operator", "operator-secret", frozenset({"metadata.read"})),
        ]
    )

    with pytest.raises(LastAdminProtectionError):
        sim._auth.remove_principal("admin")

    sim._auth.remove_principal("admin", break_glass=True)
    assert [principal.principal_id for principal in sim.list_acl()] == ["operator"]


@pytest.mark.asyncio
async def test_readiness_metrics_and_conformance_evidence_are_redacted() -> None:
    persistence = InMemorySimulatorPersistence()
    sim = Phase1Simulator(
        persistence=persistence,
        principals=[
            PrincipalRecord(
                principal_id=DEFAULT_PRINCIPAL_ID,
                password=DEFAULT_PASSWORD,
                privileges=SDK_PRIVILEGES,
            )
        ],
    )

    session = await sim.establish_session(DEFAULT_PRINCIPAL_ID, DEFAULT_PASSWORD)
    plan = await sim.define_plan(session.session_id, "Phase5Plan", sampling_interval_seconds=1.0)
    await sim.activate_plan(session.session_id, plan.plan_id)

    readiness = await sim.get_readiness()
    metrics = await sim.get_metrics()
    evidence = await sim.get_conformance_evidence()

    assert readiness["ready"] is True
    assert readiness["checks"]["metadata"]["ready"] is True
    assert metrics["sessions"]["active"] == 1
    assert metrics["dcp"]["active"] == 1
    assert metrics["auth"]["auth_successes_total"] == 1
    assert evidence["service_rpc_coverage"]["E132SessionManagement"]
    assert evidence["audit_redaction"]["plaintext_passwords_exported"] is False
    assert DEFAULT_PASSWORD not in repr(readiness)
    assert DEFAULT_PASSWORD not in repr(metrics)
    assert DEFAULT_PASSWORD not in repr(evidence)

    await sim.shutdown()


@pytest.mark.asyncio
async def test_invalid_production_profile_degrades_readiness() -> None:
    sim = Phase1Simulator(
        security_profile=SecurityProfileConfig(profile="vendor_compat", insecure_grpc=True, tls_enabled=False)
    )

    readiness = await sim.get_readiness()

    assert readiness["ready"] is False
    assert readiness["checks"]["grpc_security_profile"]["ready"] is False
    assert readiness["checks"]["grpc_security_profile"]["errors"]


@pytest.mark.asyncio
async def test_snapshot_summary_includes_phase5_read_only_surfaces() -> None:
    sim = Phase1Simulator()
    snapshot = RuntimeSnapshotService(sim, run_id="run-phase5", started_at=datetime.now(UTC))

    summary = await snapshot.get_summary()
    metrics = await snapshot.get_metrics()
    evidence = await snapshot.get_conformance_evidence()

    assert summary["readiness"]["ready"] is True
    assert summary["compatibility_profile"]["profile"] == "local_dev"
    assert metrics["profile"]["name"] == "local_dev"
    assert evidence["freeze_set"]
