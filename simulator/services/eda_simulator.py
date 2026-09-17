from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import hmac
import math
import os
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from simulator.config.profiles import SecurityProfileConfig
from simulator.config.defaults import (
    DEFAULT_PASSWORD,
    DEFAULT_PRINCIPAL_ID,
    DEFAULT_PARAMETERS,
    SDK_PRIVILEGES,
)
from simulator.model.equipment import EquipmentModel, default_equipment_model
from simulator.persistence.ports import (
    GeneratedRecord,
    InMemorySimulatorPersistence,
    PlanSnapshot,
    SessionSnapshot,
    SimulatorPersistencePort,
)
from simulator.scenario.engine import ScenarioEngine
from simulator.security.auth import AuthService, CredentialPolicy, PrincipalRecord
from eda_sdk.security.hashing import (
    LEGACY_E132_SHA256_HASH_ALGORITHM,
    STANDARD_HASH_ALGORITHM,
    compute_challenge_password_hash,
    derive_acl_password_hash,
    hash_identifier,
)


RecordConsumer = Callable[[GeneratedRecord], Awaitable[None]]


# Closed sessions remembered for plan adoption on reconnect (see
# ``_adopt_orphaned_plans``). Bounded so a long-running simulator does not
# accumulate one entry per session forever.
_MAX_REMEMBERED_CLOSED_SESSIONS = 256

# Floor between two event-triggered ticks. A plan can subscribe to an event its
# own generator emits, which would otherwise let the trigger re-fire the instant
# the tick publishes it and spin the loop at CPU speed.
_MIN_EVENT_TRIGGER_INTERVAL_SECONDS = 0.05


async def _write_audit(
    persistence: SimulatorPersistencePort,
    category: str,
    action: str,
    principal_id: str | None,
    details: dict[str, object],
) -> None:
    """Best-effort audit write; silently swallows errors to avoid blocking normal flow."""
    try:
        await persistence.save_audit_record(category, action, principal_id, details)
    except Exception:
        pass


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    principal_id: str
    equipment_name: str
    established_at: datetime
    consumer_endpoint: str | None = None
    status: str = "established"


@dataclass(frozen=True)
class PlanRecord:
    plan_id: str
    plan_name: str
    equipment_name: str
    parameters: tuple[str, ...]
    sampling_interval_seconds: float
    owner_session_id: str
    events: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    active: bool = False
    # "active" | "suspended" | "hibernated" | "failed"
    consumer_status: str = "active"
    # Trigger engine: "time_frequency" | "event_based" | "composite"
    trigger_type: str = "time_frequency"
    # Event name that starts a sampling window (event_based / composite)
    trigger_event_name: str = ""
    # How long to sample after the trigger event fires (seconds, 0 = use sampling_interval)
    trigger_window_seconds: float = 0.0


class Phase1Simulator:
    def __init__(
        self,
        equipment_model: EquipmentModel | None = None,
        persistence: SimulatorPersistencePort | None = None,
        principals: list[PrincipalRecord] | None = None,
        scenario_engine: ScenarioEngine | None = None,
        security_profile: SecurityProfileConfig | None = None,
        credential_policy: CredentialPolicy | None = None,
        default_scenario_loop: bool = False,
    ) -> None:
        self.model = equipment_model or default_equipment_model()
        self.persistence = persistence or InMemorySimulatorPersistence()
        self.security_profile = security_profile or SecurityProfileConfig()
        # Deployment-wide "keep replaying" switch. It lives here rather than at
        # each call site because every entry point that can start a scenario -
        # boot, the web UI, a future API - would otherwise have to remember to
        # pass the flag, and the one that forgets silently stops producing data.
        self.default_scenario_loop = default_scenario_loop
        self._auth = AuthService(
            principals
            or [
                PrincipalRecord(
                    principal_id=DEFAULT_PRINCIPAL_ID,
                    password=DEFAULT_PASSWORD,
                    privileges=SDK_PRIVILEGES,
                    salt=os.urandom(16),
                )
            ],
            policy=credential_policy,
        )
        self._sessions: dict[str, SessionRecord] = {}
        self._plans: dict[str, PlanRecord] = {}
        self._consumers: dict[str, RecordConsumer] = {}
        self._consumer_closers: dict[str, Callable[[], None]] = {}
        self._generator_tasks: dict[str, asyncio.Task[None]] = {}
        # challenges: principal_id → (challenge_bytes, monotonic_timestamp)
        self._challenges: dict[str, tuple[bytes, float]] = {}
        self._pending_disconnects: dict[str, asyncio.Task[None]] = {}
        # session_id -> principal_id for sessions that have been closed, so a
        # reconnecting client can be recognised as the owner of its old plans.
        self._closed_session_principals: dict[str, str] = {}
        # session_id -> event signalled when the equipment closes that session.
        # Watched by the E132 SessionUsageStream so it can push a
        # SessionClosedNotification instead of letting the client's next call
        # fail with an opaque UNAUTHENTICATED.
        self._session_close_signals: dict[str, threading.Event] = {}
        self._sequence = 0
        self._delivery_buffers: dict[str, list[GeneratedRecord]] = {}
        self._buffering_consumers: set[str] = set()
        self._max_buffer_size: int = 500
        self._delivery_metrics = {
            "generated_records_total": 0,
            "delivered_records_total": 0,
            "replayed_records_total": 0,
            "dropped_records_total": 0,
        }
        self._max_sessions = 8
        self._performance_threshold: int = 5  # active plans beyond this trigger hibernation
        self._hibernated_plans: set[str] = set()  # plan_ids currently hibernated
        self._reconnect_window_seconds: float = 300.0  # 5-minute consumer reconnect window
        # Trigger engine: event name → asyncio.Event; set when matching event fires
        self._trigger_events: dict[str, asyncio.Event] = {}
        self._session_ping_settings = {
            "ping_interval": 30,
            "ping_response_timeout": 10,
            "ping_maximum_failures": 3,
            "ping_retry_interval": 5,
        }
        # Phase 4: scenario engine (lazy init if None)
        self._scenario_engine: ScenarioEngine = scenario_engine or ScenarioEngine()
        self._scenario_tick_task: asyncio.Task[None] | None = None

    async def register_consumer(
        self,
        key: str,
        consumer: RecordConsumer,
        closer: Callable[[], None] | None = None,
    ) -> None:
        if key not in self._consumers:
            self._consumers[key] = consumer
            if closer is not None:
                self._consumer_closers[key] = closer
            # Replay buffered records if any (reconnect scenario)
            if key in self._buffering_consumers and key in self._delivery_buffers:
                buffered = list(self._delivery_buffers.pop(key, []))
                self._buffering_consumers.discard(key)
                for buffered_record in buffered:
                    replayed = dataclasses.replace(
                        buffered_record,
                        attributes={**buffered_record.attributes, "quality": "replayed"},
                    )
                    await self.persistence.save_generated_record(replayed)
                    await consumer(replayed)
                    self._delivery_metrics["replayed_records_total"] += 1

    def get_plan_owner_session(self, plan_id: str) -> str | None:
        """Return the session_id that owns this plan, or None if the plan doesn't exist."""
        plan = self._plans.get(plan_id)
        return plan.owner_session_id if plan is not None else None

    async def update_plan_consumer_status(self, plan_id: str, status: str) -> None:
        """Update the consumer connection status for a plan (called from push-client callbacks)."""
        plan = self._plans.get(plan_id)
        if plan is not None:
            self._plans[plan_id] = dataclasses.replace(plan, consumer_status=status)

    async def unregister_consumer(self, key: str) -> None:
        self._consumers.pop(key, None)
        closer = self._consumer_closers.pop(key, None)
        if closer is not None:
            closer()
        # Start buffering for this consumer key
        if key not in self._delivery_buffers:
            self._delivery_buffers[key] = []
        self._buffering_consumers.add(key)

    async def suspend_consumer_delivery(self, key: str) -> None:
        """Pause live delivery for a consumer and start buffering, without closing the client."""
        self._consumers.pop(key, None)
        # Do NOT pop/call the closer — the push client must stay alive to reconnect
        if key not in self._delivery_buffers:
            self._delivery_buffers[key] = []
        self._buffering_consumers.add(key)

    async def resume_consumer_delivery(self, key: str, consumer: RecordConsumer) -> None:
        """Re-register a consumer after reconnect and replay buffered records."""
        self._consumers[key] = consumer
        # Replay buffered records
        if key in self._buffering_consumers and key in self._delivery_buffers:
            buffered = list(self._delivery_buffers.pop(key, []))
            self._buffering_consumers.discard(key)
            for buffered_record in buffered:
                replayed = dataclasses.replace(
                    buffered_record,
                    attributes={**buffered_record.attributes, "quality": "replayed"},
                )
                await self.persistence.save_generated_record(replayed)
                await consumer(replayed)
                self._delivery_metrics["replayed_records_total"] += 1

    async def get_interfaces(self) -> list[str]:
        return ["E125EquipmentMetadataManagement", "E132SessionManagement", "E134DataCollectionManagement"]

    async def get_equipment_information(self) -> dict[str, str]:
        challenge = uuid.uuid4().bytes
        self._challenges[DEFAULT_PRINCIPAL_ID] = (challenge, time.monotonic())
        return {
            "equipment_name": self.model.equipment_name,
            "equipment_type": "Hybrid Bonding C2W",
            "auth": "phase1-password",
            "challenge_token": challenge.hex(),
        }

    async def establish_session(self, principal_id: str, password: str) -> SessionRecord:
        try:
            principal = self._auth.authenticate(principal_id, password)
        except PermissionError as exc:
            await self._audit("auth", "authenticate_failure", principal_id, {"reason": str(exc)})
            try:
                if self._auth.get_principal(principal_id).locked_out:
                    await self._audit("auth", "principal_locked_out", principal_id, {"lockout_threshold": self._auth.metrics()["lockout_threshold"]})
            except PermissionError:
                pass
            raise
        self._auth.require(principal, "session.establish")
        session = await self._create_session(principal)
        await self._audit("auth", "authenticate_success", principal_id, {"session_id_redacted": _redact(session.session_id)})
        return session

    async def establish_session_with_challenge_hash(
        self,
        principal_id: str,
        challenge_password_hash: bytes,
        consumer_endpoint: str | None = None,
    ) -> SessionRecord:
        principal = self._auth.get_principal(principal_id)
        if principal.locked_out:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "principal account is locked out"})
            raise PermissionError("principal account is locked out")
        entry = self._challenges.pop(principal_id, None)
        if entry is None:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "no pending challenge"})
            raise PermissionError("no pending challenge for principal")
        challenge, issued_at = entry
        if time.monotonic() - issued_at > 60.0:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "challenge expired"})
            raise PermissionError("challenge expired")
        # Challenge auth stores the derived ACL password hash directly after
        # ChangeACLPassword; local-dev principals may still store plaintext.
        if principal.password_hash_version in {
            STANDARD_HASH_ALGORITHM,
            LEGACY_E132_SHA256_HASH_ALGORITHM,
        }:
            password_hash = bytes.fromhex(principal.password)
        else:
            password_hash = derive_acl_password_hash(
                principal.password,
                principal.salt,
                hash_algorithm=STANDARD_HASH_ALGORITHM,
            )
        expected = compute_challenge_password_hash(
            password_hash,
            challenge,
            hash_algorithm=(
                principal.password_hash_version
                if principal.password_hash_version == LEGACY_E132_SHA256_HASH_ALGORITHM
                else STANDARD_HASH_ALGORITHM
            ),
        )
        if not hmac.compare_digest(challenge_password_hash, expected):
            principal.failed_attempts += 1
            locked_now = principal.failed_attempts >= self._auth.policy.lockout_threshold
            if locked_now:
                principal.locked_out = True
                await self._audit("auth", "principal_locked_out", principal_id, {"lockout_threshold": self._auth.policy.lockout_threshold})
            self._auth.record_auth_failure(locked_out=locked_now)
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "invalid challenge response"})
            await self._persist_principal(principal_id)
            raise PermissionError("invalid E132 challenge response")
        principal.failed_attempts = 0
        await self._persist_principal(principal_id)
        self._auth.record_auth_success()
        self._auth.require(principal, "session.establish")
        session = await self._create_session(principal, consumer_endpoint)
        await self._audit("auth", "challenge_authenticate_success", principal_id, {"session_id_redacted": _redact(session.session_id)})
        return session

    def get_or_create_challenge(self, principal_id: str) -> bytes:
        challenge = uuid.uuid4().bytes
        self._challenges[principal_id] = (challenge, time.monotonic())
        return challenge

    def get_principal_salt(self, principal_id: str) -> bytes:
        try:
            return self._auth.get_principal(principal_id).salt
        except PermissionError:
            return b""

    def list_defined_privileges(self) -> list[str]:
        privileges: set[str] = set()
        for principal in self._auth.principals():
            privileges.update(principal.privileges)
        return sorted(privileges)

    def list_acl(self) -> list[PrincipalRecord]:
        return self._auth.principals()

    async def add_acl_privilege_assignment(self, principal_id: str, privileges: list[str]) -> None:
        known = set(SDK_PRIVILEGES) | {"security.admin", "security.password.change.self", "security.password.change.any", "security.password.read", "objtype.read"}
        unknown = sorted(set(privileges) - known)
        if unknown:
            raise ValueError(f"unrecognized privileges: {', '.join(unknown)}")
        try:
            principal = self._auth.get_principal(principal_id)
            self._auth.update_privileges(principal_id, frozenset(set(principal.privileges) | set(privileges)))
        except PermissionError:
            self._auth.add_principal(
                PrincipalRecord(
                    principal_id=principal_id,
                    password="provisioned-secret",
                    privileges=frozenset(privileges),
                    salt=os.urandom(16),
                )
            )
        await self._persist_principal(principal_id)
        await self._audit("security", "acl_entry_added", principal_id, {"privileges": sorted(privileges)})

    async def add_acl_role_assignment(self, principal_id: str, role_id: str) -> None:
        try:
            self._auth.add_role_to_principal(principal_id, role_id)
        except PermissionError:
            self._auth.add_principal(
                PrincipalRecord(
                    principal_id=principal_id,
                    password="provisioned-secret",
                    privileges=frozenset(),
                    roles=frozenset({role_id}),
                    salt=os.urandom(16),
                )
            )
        await self._audit("security", "acl_role_assigned", principal_id, {"role_id": role_id})

    async def delete_acl_entry(self, principal_id: str, *, break_glass: bool = False) -> None:
        self._auth.remove_principal(principal_id, break_glass=break_glass)
        await self._audit("security", "acl_entry_deleted", principal_id, {"break_glass": break_glass})

    def set_max_sessions(self, max_sessions: int) -> None:
        self._max_sessions = max(1, int(max_sessions))

    def get_max_sessions(self) -> int:
        return self._max_sessions

    def set_session_ping_settings(
        self,
        ping_interval: int,
        ping_response_timeout: int,
        ping_maximum_failures: int,
        ping_retry_interval: int,
    ) -> None:
        self._session_ping_settings = {
            "ping_interval": max(1, int(ping_interval)),
            "ping_response_timeout": max(1, int(ping_response_timeout)),
            "ping_maximum_failures": max(1, int(ping_maximum_failures)),
            "ping_retry_interval": max(1, int(ping_retry_interval)),
        }

    def get_session_ping_settings(self) -> dict[str, int]:
        return dict(self._session_ping_settings)

    def get_security_diagnostics(self) -> dict[str, object]:
        return self._auth.diagnostics()

    async def change_acl_password(self, principal_id: str, old_password: str, new_password: str) -> None:
        try:
            principal = self._auth.change_password(principal_id, old_password, new_password)
        except PermissionError as exc:
            await self._audit("security", "password_rotation_failure", principal_id, {"reason": str(exc)})
            raise
        await self._audit(
            "security",
            "password_rotated",
            principal_id,
            {
                "password_hash_version": principal.password_hash_version,
                "password_rotated_at": principal.password_rotated_at,
                "secret_material_redacted": True,
            },
        )

    async def migrate_principal_hash_version(self, principal_id: str, target_version: str | None = None) -> None:
        principal = self._auth.migrate_hash_version(principal_id, target_version)
        await self._audit(
            "security",
            "password_hash_migrated",
            principal_id,
            {
                "password_hash_version": principal.password_hash_version,
                "secret_material_redacted": True,
            },
        )

    async def change_acl_password_hash(self, principal_id: str, salt: bytes, acl_password_hash: bytes) -> None:
        principal = self._auth.set_e132_password_hash(principal_id, salt, acl_password_hash)
        await self._persist_principal(principal_id)
        await self._audit(
            "security",
            "acl_password_hash_rotated",
            principal_id,
            {
                "salt_length": len(salt),
                "acl_password_hash_length": len(acl_password_hash),
                "password_hash_version": principal.password_hash_version,
                "secret_material_redacted": True,
            },
        )

    async def remove_acl_principal(self, principal_id: str, *, break_glass: bool = False) -> None:
        self._auth.remove_principal(principal_id, break_glass=break_glass)
        await self._audit("security", "acl_principal_removed", principal_id, {"break_glass": break_glass})

    def list_active_sessions(self) -> list[SessionRecord]:
        return [session for session in self._sessions.values() if session.status == "established"]

    def get_session(self, session_id: str) -> SessionRecord:
        session = self._sessions.get(session_id)
        if session is None:
            raise PermissionError("unknown or closed session")
        return session

    async def change_session_endpoint(self, session_id: str, consumer_endpoint: str) -> SessionRecord:
        session = self.get_session(session_id)
        if session.consumer_endpoint is None:
            raise ValueError("cannot change endpoint when the session has no Consumer endpoint")
        updated = dataclasses.replace(session, consumer_endpoint=consumer_endpoint)
        self._sessions[session_id] = updated
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=updated.session_id,
                principal_id=updated.principal_id,
                equipment_name=updated.equipment_name,
                status="active",
                created_at=updated.established_at.isoformat(),
                consumer_endpoint=updated.consumer_endpoint,
            )
        )
        await self._audit(
            "session",
            "endpoint_changed",
            updated.principal_id,
            {"session_id_redacted": _redact(updated.session_id)},
        )
        return updated

    def resolve_session_reference(
        self,
        *,
        session_id: str | None = None,
        session_id_hash: str | None = None,
        client_id_hash: str | None = None,
    ) -> str | None:
        if session_id:
            return session_id
        if not session_id_hash:
            return None
        for session in self._sessions.values():
            if hash_identifier(session.session_id) != session_id_hash:
                continue
            if client_id_hash and hash_identifier(session.principal_id) != client_id_hash:
                continue
            return session.session_id
        return None

    async def _create_session(self, principal: PrincipalRecord, consumer_endpoint: str | None = None) -> SessionRecord:
        if not self.security_profile.concurrent_sessions_per_principal:
            await self._close_existing_sessions_for_principal(
                principal.principal_id, self.model.equipment_name
            )
        established_count = sum(1 for session in self._sessions.values() if session.status == "established")
        if established_count >= self._max_sessions:
            raise PermissionError("maximum session count reached")
        session = SessionRecord(
            session_id=str(uuid.uuid4()),
            principal_id=principal.principal_id,
            equipment_name=self.model.equipment_name,
            established_at=datetime.now(UTC),
            consumer_endpoint=consumer_endpoint,
            status="established",
        )
        self._sessions[session.session_id] = session
        self._adopt_orphaned_plans(session)
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=session.session_id,
                principal_id=session.principal_id,
                equipment_name=session.equipment_name,
                status="active",
                created_at=session.established_at.isoformat(),
                consumer_endpoint=session.consumer_endpoint,
            )
        )
        await self._audit("session", "established", principal.principal_id, {"session_id_redacted": _redact(session.session_id)})
        return session

    def _adopt_orphaned_plans(self, session: SessionRecord) -> list[str]:
        """Re-point plans left behind by a closed session of the same principal.

        A DCP belongs to the client, not to the transport session that happened
        to create it. Without this a client that reconnects can never touch its
        own plans again (``_require_plan`` rejects them as owned by another
        session), so collection can never be restored after a session drop.
        Only plans whose owning session is gone are adopted; plans held by a
        live session of the same principal are left alone.
        """
        adopted: list[str] = []
        for plan_id, plan in list(self._plans.items()):
            if plan.equipment_name != session.equipment_name:
                continue
            owner = self._sessions.get(plan.owner_session_id)
            if owner is not None:
                continue  # still owned by a live session
            previous_principal = self._closed_session_principals.get(plan.owner_session_id)
            if previous_principal != session.principal_id:
                continue
            self._plans[plan_id] = PlanRecord(
                **{**plan.__dict__, "owner_session_id": session.session_id}
            )
            adopted.append(plan_id)
        return adopted

    def watch_session_closed(self, session_id: str) -> threading.Event:
        """Return an event that is set when *session_id* is closed by the equipment."""
        return self._session_close_signals.setdefault(session_id, threading.Event())

    def unwatch_session_closed(self, session_id: str) -> None:
        self._session_close_signals.pop(session_id, None)

    def _signal_session_closed(self, session_id: str, principal_id: str | None = None) -> None:
        """Record the close and wake any SessionUsageStream watching *session_id*."""
        if principal_id is not None:
            self._closed_session_principals[session_id] = principal_id
            # Keep the map bounded; only recent closes matter for plan adoption.
            while len(self._closed_session_principals) > _MAX_REMEMBERED_CLOSED_SESSIONS:
                oldest = next(iter(self._closed_session_principals))
                self._closed_session_principals.pop(oldest, None)
        event = self._session_close_signals.get(session_id)
        if event is not None:
            event.set()

    async def _close_existing_sessions_for_principal(self, principal_id: str, equipment_name: str) -> None:
        existing_sessions = [
            session
            for session in self._sessions.values()
            if session.principal_id == principal_id and session.equipment_name == equipment_name
        ]
        for session in existing_sessions:
            owned_active = [p for p in self._plans.values() if p.owner_session_id == session.session_id and p.active]
            for plan in owned_active:
                task = self._generator_tasks.pop(plan.plan_id, None)
                if task:
                    await self._cancel_task(task)
                self._plans[plan.plan_id] = PlanRecord(**{**plan.__dict__, "active": False})
                await self.persistence.save_plan_snapshot(
                    PlanSnapshot(
                        plan_id=plan.plan_id,
                        plan_name=plan.plan_name,
                        equipment_name=plan.equipment_name,
                        active=False,
                        parameters=",".join(plan.parameters),
                        sampling_interval=plan.sampling_interval_seconds,
                        owner_session_id=plan.owner_session_id,
                    )
                )
            self._sessions.pop(session.session_id, None)
            self._signal_session_closed(session.session_id, session.principal_id)
            await self._audit(
                "session",
                "closed",
                session.principal_id,
                {"session_id_redacted": _redact(session.session_id), "reason": "superseded"},
            )

    async def close_session(self, session_id: str, caller_session_id: str | None = None) -> None:
        session = self._sessions.get(session_id)
        if session is None:
            raise PermissionError("unknown or closed session")
        if caller_session_id is not None:
            caller = self._sessions.get(caller_session_id)
            if caller is None:
                raise PermissionError("caller session is unknown or closed")
            caller_principal = self._auth.get_principal(caller.principal_id)
            if caller_session_id == session_id:
                self._auth.require(caller_principal, "session.close.self")
            else:
                self._auth.require(caller_principal, "session.close.any")
        else:
            principal = self._auth.get_principal(session.principal_id)
            self._auth.require(principal, "session.close.self")
        # Cascade: deactivate all active plans owned by this session before removing it,
        # so generator tasks stop and DCPDeactivated notifications are published.
        owned_active = [p for p in self._plans.values() if p.owner_session_id == session_id and p.active]
        for plan in owned_active:
            task = self._generator_tasks.pop(plan.plan_id, None)
            if task:
                await self._cancel_task(task)
            self._plans[plan.plan_id] = PlanRecord(**{**plan.__dict__, "active": False})
            await self.persistence.save_plan_snapshot(
                PlanSnapshot(
                    plan_id=plan.plan_id,
                    plan_name=plan.plan_name,
                    equipment_name=plan.equipment_name,
                    active=False,
                    parameters=",".join(plan.parameters),
                    sampling_interval=plan.sampling_interval_seconds,
                    owner_session_id=plan.owner_session_id,
                )
            )
        # Persist the closed status before removing from the in-memory map so
        # that SQLite-backed history reflects the final state even if the
        # process is queried between close and the next persist cycle.
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=session.session_id,
                principal_id=session.principal_id,
                equipment_name=session.equipment_name,
                status="closed",
                created_at=session.established_at.isoformat(),
                consumer_endpoint=session.consumer_endpoint,
            )
        )
        self._sessions.pop(session.session_id, None)
        self._signal_session_closed(session.session_id, session.principal_id)
        await self._audit("session", "closed", session.principal_id, {"session_id_redacted": _redact(session.session_id)})

    async def get_parameters(self, session_id: str) -> list[dict[str, object]]:
        self._require_session(session_id, "metadata.read")
        return [
            {"name": parameter.name, "unit": parameter.unit, "nominal": parameter.nominal}
            for parameter in self.model.parameters
        ]

    async def get_simple_events(self, session_id: str) -> list[str]:
        self._require_session(session_id, "metadata.read")
        return list(self.model.simple_events)

    async def get_exceptions(self, session_id: str) -> list[str]:
        self._require_session(session_id, "metadata.read")
        return list(self.model.exceptions)

    async def get_latest_revision(self, session_id: str) -> str:
        self._require_session(session_id, "metadata.read")
        return self.model.revision

    async def define_plan(
        self,
        session_id: str,
        plan_name: str,
        parameters: tuple[str, ...] = DEFAULT_PARAMETERS,
        sampling_interval_seconds: float = 1.0,
        events: tuple[str, ...] = (),
        exceptions: tuple[str, ...] = (),
        trigger_type: str = "time_frequency",
        trigger_event_name: str = "",
        trigger_window_seconds: float = 0.0,
    ) -> PlanRecord:
        session = self._require_session(session_id, "dcp.define")
        # Plan name must be unique within the same session.
        for existing in self._plans.values():
            if existing.owner_session_id == session_id and existing.plan_name == plan_name:
                raise ValueError(f"plan name '{plan_name}' already exists for this session")
        # Resolve parameter aliases (short doc names) to canonical names
        alias_map = self.model.build_alias_map()
        resolved_parameters: list[str] = []
        unknown: list[str] = []
        for p in parameters:
            canonical = alias_map.get(p)
            if canonical is not None:
                resolved_parameters.append(canonical)
            else:
                unknown.append(p)
        if unknown:
            raise ValueError(f"unknown parameters: {', '.join(sorted(unknown))}")
        parameters = tuple(dict.fromkeys(resolved_parameters))  # deduplicate, preserve order
        known_events = set(self.model.simple_events)
        unknown_events = sorted(set(events) - known_events)
        if unknown_events:
            raise ValueError(f"unknown events: {', '.join(unknown_events)}")
        known_exceptions = set(self.model.exceptions)
        unknown_exc = sorted(set(exceptions) - known_exceptions)
        if unknown_exc:
            raise ValueError(f"unknown exceptions: {', '.join(unknown_exc)}")
        # Per SEMI E134, a plan must request at least one data item: a parameter,
        # an event, or an exception. Reject empty plans explicitly rather than
        # silently fabricating defaults.
        if not parameters and not events and not exceptions:
            raise ValueError(
                "plan must include at least one parameter, event, or exception subscription"
            )
        # Register asyncio.Event for event-based/composite triggers
        if trigger_type in {"event_based", "composite"} and trigger_event_name:
            if trigger_event_name not in self._trigger_events:
                self._trigger_events[trigger_event_name] = asyncio.Event()
        plan = PlanRecord(
            plan_id=str(uuid.uuid4()),
            plan_name=plan_name,
            equipment_name=session.equipment_name,
            parameters=tuple(parameters),
            sampling_interval_seconds=sampling_interval_seconds,
            owner_session_id=session.session_id,
            events=tuple(events),
            exceptions=tuple(exceptions),
            trigger_type=trigger_type,
            trigger_event_name=trigger_event_name,
            trigger_window_seconds=trigger_window_seconds,
        )
        self._plans[plan.plan_id] = plan
        await self.persistence.save_plan_snapshot(
            PlanSnapshot(
                plan_id=plan.plan_id,
                plan_name=plan.plan_name,
                equipment_name=plan.equipment_name,
                active=False,
                parameters=",".join(plan.parameters),
                sampling_interval=plan.sampling_interval_seconds,
                owner_session_id=plan.owner_session_id,
            )
        )
        await self._audit("dcp", "defined", session.principal_id, {"plan_id_redacted": _redact(plan.plan_id), "plan_name": plan.plan_name})
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="DCPDefined",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name},
            )
        )
        return plan

    async def activate_plan(self, session_id: str, plan_id: str) -> PlanRecord:
        self._require_session(session_id, "dcp.activate")
        plan = self._require_plan(plan_id, owner_session_id=session_id)
        active_plan = PlanRecord(**{**plan.__dict__, "active": True})
        self._plans[plan_id] = active_plan
        await self.persistence.save_plan_snapshot(
            PlanSnapshot(
                plan_id=active_plan.plan_id,
                plan_name=active_plan.plan_name,
                equipment_name=active_plan.equipment_name,
                active=True,
                parameters=",".join(active_plan.parameters),
                sampling_interval=active_plan.sampling_interval_seconds,
                owner_session_id=active_plan.owner_session_id,
            )
        )
        session = self._sessions.get(session_id)
        await self._audit("dcp", "activated", session.principal_id if session else None, {"plan_id_redacted": _redact(active_plan.plan_id)})
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=active_plan.equipment_name,
                plan_id=active_plan.plan_id,
                name="DCPActivated",
                value=active_plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": active_plan.plan_name},
            )
        )
        if plan_id not in self._generator_tasks:
            self._generator_tasks[plan_id] = asyncio.create_task(self._generate_for_plan(active_plan))
        # Hibernate new plan if active plan count exceeds performance threshold
        currently_active = sum(
            1 for p in self._plans.values()
            if p.active and p.consumer_status not in {"hibernated", "failed"}
        )
        if currently_active > self._performance_threshold:
            await self.hibernate_plan(plan_id)
        return active_plan

    async def deactivate_plan(self, session_id: str, plan_id: str) -> None:
        self._require_session(session_id, "dcp.deactivate")
        plan = self._require_plan(plan_id, owner_session_id=session_id)
        self._plans[plan_id] = PlanRecord(**{**plan.__dict__, "active": False})
        await self.persistence.save_plan_snapshot(
            PlanSnapshot(
                plan_id=plan.plan_id,
                plan_name=plan.plan_name,
                equipment_name=plan.equipment_name,
                active=False,
                parameters=",".join(plan.parameters),
                sampling_interval=plan.sampling_interval_seconds,
                owner_session_id=plan.owner_session_id,
            )
        )
        session = self._sessions.get(session_id)
        await self._audit("dcp", "deactivated", session.principal_id if session else None, {"plan_id_redacted": _redact(plan.plan_id)})
        task = self._generator_tasks.pop(plan_id, None)
        if task:
            await self._cancel_task(task)
        self._hibernated_plans.discard(plan_id)
        # Resume one hibernated plan if performance pressure drops below threshold
        active_count = sum(
            1 for p in self._plans.values()
            if p.active and p.consumer_status not in {"hibernated", "failed"}
        )
        if active_count < self._performance_threshold:
            await self.resume_from_hibernation()
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="DCPDeactivated",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name},
            )
        )

    async def delete_plan(self, session_id: str, plan_id: str) -> None:
        self._require_session(session_id, "dcp.delete")
        plan = self._require_plan(plan_id, owner_session_id=session_id)
        if plan.active:
            await self.deactivate_plan(session_id, plan_id)
        self._plans.pop(plan_id, None)
        session = self._sessions.get(session_id)
        await self._audit("dcp", "deleted", session.principal_id if session else None, {"plan_id_redacted": _redact(plan.plan_id)})
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="DCPDeleted",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name},
            )
        )

    async def get_plan_definition(self, session_id: str, plan_id: str) -> PlanRecord:
        self._require_session(session_id, "dcp.read")
        return self._require_plan(plan_id, owner_session_id=session_id)

    async def get_parameter_values(
        self,
        session_id: str,
        parameter_names: tuple[str, ...] | None = None,
    ) -> dict[str, object]:
        self._require_session(session_id, "data.read.current")
        result: dict[str, object] = {}
        now_ns = time.monotonic_ns()
        for parameter in self.model.parameters:
            if parameter_names is not None and parameter.name not in parameter_names:
                continue
            # Return type-appropriate values based on metadata type_id
            if parameter.type_id == "STRING":
                result[parameter.name] = str(parameter.nominal) if parameter.nominal != 0.0 else ""
            elif parameter.type_id == "BOOLEAN":
                result[parameter.name] = bool(parameter.nominal)
            elif parameter.type_id in ("U4", "I4", "I8"):
                if parameter.nominal != 0:
                    jitter_pct = ((now_ns ^ hash(parameter.name)) % 2001 - 1000) / 100000
                    result[parameter.name] = int(parameter.nominal * (1.0 + jitter_pct))
                else:
                    result[parameter.name] = int(parameter.nominal)
            else:
                # F8, F4: apply small measurement jitter around nominal value
                if isinstance(parameter.nominal, (int, float)) and parameter.nominal != 0:
                    jitter_pct = ((now_ns ^ hash(parameter.name)) % 2001 - 1000) / 100000
                    result[parameter.name] = parameter.nominal * (1.0 + jitter_pct)
                else:
                    result[parameter.name] = parameter.nominal
        return result

    async def get_current_set_exceptions(self, session_id: str) -> list[dict[str, str]]:
        self._require_session(session_id, "data.read.current")
        # Phase 4: delegate to scenario engine's exception runtime when a scenario is active
        active_scenario = self._scenario_engine.get_active_scenario()
        if active_scenario is not None:
            return self._scenario_engine.get_current_exceptions()
        # Fallback to legacy hard-coded exception when no scenario is running
        return [{"exception_name": "HeadTemperatureHigh", "severity": "warning", "state": "set"}]

    async def list_defined_plans(self, session_id: str) -> list[str]:
        self._require_session(session_id, "dcp.read")
        return [plan_id for plan_id, plan in self._plans.items() if plan.owner_session_id == session_id]

    async def list_active_plans(self, session_id: str) -> list[str]:
        self._require_session(session_id, "dcp.read")
        return [plan_id for plan_id, plan in self._plans.items() if plan.active and plan.owner_session_id == session_id]

    async def initialize(self) -> None:
        """Restore persisted sessions and plans on startup (SQLite persistence only)."""
        if hasattr(self.persistence, "initialize"):
            await self.persistence.initialize()
        if hasattr(self.persistence, "restore_sessions"):
            for snapshot, status in await self.persistence.restore_sessions():
                if status == "active":
                    if hasattr(self.persistence, "mark_session_frozen"):
                        await self.persistence.mark_session_frozen(snapshot.session_id)
                    session = SessionRecord(
                        session_id=snapshot.session_id,
                        principal_id=snapshot.principal_id,
                        equipment_name=snapshot.equipment_name,
                        established_at=datetime.now(UTC),
                        status="frozen",
                    )
                    self._sessions[session.session_id] = session
        if hasattr(self.persistence, "restore_plans"):
            for snapshot, active in await self.persistence.restore_plans():
                params = tuple(p for p in snapshot.parameters.split(",") if p) if snapshot.parameters else ()
                plan = PlanRecord(
                    plan_id=snapshot.plan_id,
                    plan_name=snapshot.plan_name,
                    equipment_name=snapshot.equipment_name,
                    parameters=params,
                    sampling_interval_seconds=snapshot.sampling_interval or 1.0,
                    owner_session_id=snapshot.owner_session_id or "",
                    active=False,
                )
                self._plans[plan.plan_id] = plan
        if hasattr(self.persistence, "restore_principals"):
            stored = await self.persistence.restore_principals()
            for p in stored:
                try:
                    existing = self._auth.get_principal(p["principal_id"])
                    # Sync persisted state: failed_attempts, locked_out, password_hash
                    existing.failed_attempts = p["failed_attempts"]
                    existing.locked_out = p["locked_out"]
                    if p["password_hash"]:
                        existing.password = p["password_hash"]
                    if p["salt"]:
                        existing.salt = p["salt"]
                except PermissionError:
                    # Principal not in defaults — add it from persisted state
                    self._auth.add_principal(
                        PrincipalRecord(
                            principal_id=p["principal_id"],
                            password=p["password_hash"],
                            privileges=p["privileges"],
                            salt=p["salt"],
                            failed_attempts=p["failed_attempts"],
                            locked_out=p["locked_out"],
                        )
                    )

    async def mark_session_disconnected(self, session_id: str, grace_seconds: float = 30.0) -> None:
        """Mark a session as disconnected; close it after grace_seconds unless reconnected."""
        if session_id not in self._sessions:
            return
        existing = self._pending_disconnects.pop(session_id, None)
        if existing:
            existing.cancel()
        self._pending_disconnects[session_id] = asyncio.create_task(
            self._deferred_session_close(session_id, grace_seconds)
        )
        session = self._sessions[session_id]
        self._sessions[session_id] = dataclasses.replace(session, status="disconnected")
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=session.session_id,
                principal_id=session.principal_id,
                equipment_name=session.equipment_name,
                status="disconnected",
                created_at=session.established_at.isoformat(),
                consumer_endpoint=session.consumer_endpoint,
            )
        )
        await self._audit("session", "stream_disconnected", session.principal_id,
                          {"session_id_redacted": _redact(session_id), "grace_seconds": grace_seconds})

    async def cancel_pending_disconnect(self, session_id: str) -> None:
        """Cancel a pending grace-period close, e.g. when the client reconnects."""
        task = self._pending_disconnects.pop(session_id, None)
        if task:
            task.cancel()
        session = self._sessions.get(session_id)
        if session is not None and session.status in {"disconnected", "frozen"}:
            self._sessions[session_id] = dataclasses.replace(session, status="established")
            await self.persistence.save_session_snapshot(
                SessionSnapshot(
                    session_id=session.session_id,
                    principal_id=session.principal_id,
                    equipment_name=session.equipment_name,
                    status="active",
                    created_at=session.established_at.isoformat(),
                    consumer_endpoint=session.consumer_endpoint,
                )
            )

    async def _deferred_session_close(self, session_id: str, grace_seconds: float) -> None:
        try:
            await asyncio.sleep(grace_seconds)
        except asyncio.CancelledError:
            return
        self._pending_disconnects.pop(session_id, None)
        await self._close_session_internal(session_id)

    async def _close_session_internal(self, session_id: str) -> None:
        """Close a session without privilege check (system-level close)."""
        session = self._sessions.pop(session_id, None)
        if session is None:
            return
        self._signal_session_closed(session_id, session.principal_id)
        owned_active = [p for p in self._plans.values() if p.owner_session_id == session_id and p.active]
        for plan in owned_active:
            task = self._generator_tasks.pop(plan.plan_id, None)
            if task:
                await self._cancel_task(task)
            self._plans[plan.plan_id] = PlanRecord(**{**plan.__dict__, "active": False})
            await self.persistence.save_plan_snapshot(
                PlanSnapshot(
                    plan_id=plan.plan_id,
                    plan_name=plan.plan_name,
                    equipment_name=plan.equipment_name,
                    active=False,
                    parameters=",".join(plan.parameters),
                    sampling_interval=plan.sampling_interval_seconds,
                    owner_session_id=plan.owner_session_id,
                )
            )
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=session.session_id,
                principal_id=session.principal_id,
                equipment_name=session.equipment_name,
                status="closed",
                created_at=session.established_at.isoformat(),
            )
        )
        await self._audit("session", "closed_after_grace_period", session.principal_id,
                          {"session_id_redacted": _redact(session_id)})

    async def shutdown(self) -> None:
        current_loop = asyncio.get_running_loop()
        pending_disconnect_items = list(self._pending_disconnects.items())
        pending_disconnects: list[asyncio.Task] = []
        for session_id, task in pending_disconnect_items:
            if task.get_loop() is current_loop:
                task.cancel()
                pending_disconnects.append(task)
                self._pending_disconnects.pop(session_id, None)
            else:
                task.get_loop().call_soon_threadsafe(task.cancel)
        for closer in list(self._consumer_closers.values()):
            closer()
        self._consumer_closers.clear()
        self._consumers.clear()
        self._buffering_consumers.clear()
        generator_items = list(self._generator_tasks.items())
        tasks: list[asyncio.Task] = []
        for plan_id, task in generator_items:
            if task.get_loop() is current_loop:
                task.cancel()
                tasks.append(task)
                self._generator_tasks.pop(plan_id, None)
            else:
                task.get_loop().call_soon_threadsafe(task.cancel)
        scenario_tick_task = self._scenario_tick_task
        if scenario_tick_task is not None and scenario_tick_task.get_loop() is current_loop:
            scenario_tick_task.cancel()
            self._scenario_tick_task = None
        elif scenario_tick_task is not None:
            scenario_tick_task.get_loop().call_soon_threadsafe(scenario_tick_task.cancel)
        if scenario_tick_task is not None and scenario_tick_task.get_loop() is current_loop:
            tasks.append(scenario_tick_task)
        if pending_disconnects:
            try:
                await asyncio.gather(*pending_disconnects, return_exceptions=True)
            except (ValueError, RuntimeError):
                pass
        if tasks:
            try:
                await asyncio.gather(*tasks, return_exceptions=True)
            except (ValueError, RuntimeError):
                pass

    async def suspend_plan_consumer(self, plan_id: str) -> None:
        """Mark a plan's consumer as suspended (temporarily unreachable)."""
        plan = self._plans.get(plan_id)
        if plan is None:
            return
        if plan.consumer_status == "suspended":
            return
        self._plans[plan_id] = dataclasses.replace(plan, consumer_status="suspended")
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="ConsumerUnreachable",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name, "reason": "stream_failure"},
            )
        )

    async def resume_plan_consumer(self, plan_id: str) -> None:
        """Mark a plan's consumer as active again after successful reconnect."""
        plan = self._plans.get(plan_id)
        if plan is None or plan.consumer_status != "suspended":
            return
        self._plans[plan_id] = dataclasses.replace(plan, consumer_status="active")

    async def auto_deactivate_plan_on_consumer_timeout(self, plan_id: str) -> None:
        """Auto-deactivate a plan after its consumer reconnect window expires."""
        plan = self._plans.get(plan_id)
        if plan is None or not plan.active:
            return
        # Find the owner session
        owner_session = self._sessions.get(plan.owner_session_id)
        if owner_session is None:
            return
        # Use internal close instead of privilege-checked deactivation
        task = self._generator_tasks.pop(plan_id, None)
        if task:
            await self._cancel_task(task)
        self._hibernated_plans.discard(plan_id)
        self._plans[plan_id] = dataclasses.replace(plan, active=False, consumer_status="failed")
        await self.persistence.save_plan_snapshot(
            PlanSnapshot(
                plan_id=plan.plan_id,
                plan_name=plan.plan_name,
                equipment_name=plan.equipment_name,
                active=False,
                parameters=",".join(plan.parameters),
                sampling_interval=plan.sampling_interval_seconds,
                owner_session_id=plan.owner_session_id,
            )
        )
        await self._audit("dcp", "auto_deactivated_consumer_timeout", None, {"plan_id_redacted": _redact(plan_id)})
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="DCPDeactivated",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name, "reason": "consumer_timeout"},
            )
        )

    async def hibernate_plan(self, plan_id: str) -> None:
        """Move an active plan into HIBERNATED state due to resource pressure."""
        plan = self._plans.get(plan_id)
        if plan is None or not plan.active:
            return
        task = self._generator_tasks.pop(plan_id, None)
        if task:
            await self._cancel_task(task)
        self._hibernated_plans.add(plan_id)
        self._plans[plan_id] = dataclasses.replace(plan, consumer_status="hibernated")
        await self._publish(
            GeneratedRecord(
                kind="notification",
                equipment_name=plan.equipment_name,
                plan_id=plan.plan_id,
                name="DCPHibernated",
                value=plan.plan_name,
                equipment_time=self._now(),
                sequence=self._next_sequence(),
                attributes={"plan_name": plan.plan_name, "reason": "performance_threshold"},
            )
        )

    async def resume_from_hibernation(self) -> None:
        """Resume the oldest hibernated plan when resource pressure drops."""
        if not self._hibernated_plans:
            return
        plan_id = next(iter(self._hibernated_plans))
        self._hibernated_plans.discard(plan_id)
        plan = self._plans.get(plan_id)
        if plan is None or not plan.active:
            return
        self._plans[plan_id] = dataclasses.replace(plan, consumer_status="active")
        if plan_id not in self._generator_tasks:
            self._generator_tasks[plan_id] = asyncio.create_task(self._generate_for_plan(plan))

    async def _cancel_task(self, task: asyncio.Task) -> None:
        """Cancel a task, tolerating cross-event-loop scenarios (Python 3.14+)."""
        task.cancel()
        try:
            await asyncio.gather(task, return_exceptions=True)
        except (ValueError, RuntimeError):
            pass  # task belongs to a different event loop (e.g., gRPC thread)

    async def _persist_principal(self, principal_id: str) -> None:
        """Write current in-memory principal state to SQLite when available."""
        if not hasattr(self.persistence, "save_principal"):
            return
        try:
            principal = self._auth.get_principal(principal_id)
        except PermissionError:
            return
        salt_str = principal.salt.hex() if isinstance(principal.salt, bytes) and principal.salt else ""
        await self.persistence.save_principal(
            principal_id=principal.principal_id,
            password_hash=principal.password,
            salt=salt_str,
            privileges=principal.privileges,
            failed_attempts=principal.failed_attempts,
            locked_out=principal.locked_out,
        )

    def _require_session(self, session_id: str, privilege: str) -> SessionRecord:
        session = self._sessions.get(session_id)
        if session is None:
            raise PermissionError("unknown or closed session")
        if session.status != "established":
            raise PermissionError(f"session is {session.status}")
        principal = self._auth.get_principal(session.principal_id)
        self._auth.require(principal, privilege)
        return session

    def _require_plan(self, plan_id: str, owner_session_id: str | None = None) -> PlanRecord:
        plan = self._plans.get(plan_id)
        if plan is None:
            raise KeyError(f"unknown DCP plan: {plan_id}")
        if owner_session_id is not None and plan.owner_session_id != owner_session_id:
            raise PermissionError("DCP plan is owned by another session")
        return plan

    async def _generate_for_plan(self, plan: PlanRecord) -> None:
        tick = 0
        last_tick_at = float("-inf")
        trigger_event: asyncio.Event | None = None
        if plan.trigger_type in {"event_based", "composite"} and plan.trigger_event_name:
            trigger_event = self._trigger_events.get(plan.trigger_event_name)

        async def _do_tick() -> None:
            nonlocal tick, last_tick_at
            tick += 1
            last_tick_at = asyncio.get_running_loop().time()

            # Collect scenario-emitted events/exceptions (advance once per tick).
            # Scenario advancement must not depend on plan.parameters: an
            # event/exception-only DCP (valid per SEMI E134) still needs scenario
            # ticks to deliver the events/exceptions it subscribed to.
            scenario_emitted: list[dict] = []
            if self._scenario_tick_task is None and self._scenario_engine.get_active_scenario() is not None:
                scenario_emitted = self._scenario_engine.advance_tick(plan.sampling_interval_seconds)
            elif plan.parameters:
                # Per-parameter generator path requires a reference parameter; only
                # used when no centralized scenario tick task is driving advancement.
                first_param = plan.parameters[0]
                result = self._scenario_engine.apply_to_plan_generator(
                    first_param, tick, plan.sampling_interval_seconds
                )
                scenario_emitted = result.get("emitted", [])

            # Publish data records (scenario-driven or sinusoidal fallback)
            for parameter_name in plan.parameters:
                await self._publish(self._make_data_record(plan, parameter_name, tick))

            # Publish scenario-emitted events and exceptions (filtered by DCP subscription)
            mfg_attrs = self._scenario_engine.get_mfg_attributes()
            for emitted in scenario_emitted:
                kind = emitted.get("kind", "event")
                name = emitted.get("name", "")
                value = emitted.get("value", None)
                emitted_attrs = emitted.get("attributes", {})
                # State-machine transition events (E164 format) are always delivered;
                # user-defined events and exceptions are filtered by plan subscription.
                is_sm_transition = "state_machine" in emitted_attrs
                if not is_sm_transition:
                    if kind == "event" and name not in plan.events:
                        continue
                    if kind == "exception" and name not in plan.exceptions:
                        continue
                attrs: dict[str, object] = {
                    "plan_name": plan.plan_name,
                    **mfg_attrs,
                    **emitted_attrs,
                }
                await self._publish(
                    GeneratedRecord(
                        kind=kind,
                        equipment_name=plan.equipment_name,
                        plan_id=plan.plan_id,
                        name=name,
                        value=value,
                        equipment_time=self._now(),
                        sequence=self._next_sequence(),
                        attributes=attrs,
                    )
                )

            # Legacy CycleCompleted event when no scenario is running (backward compat)
            active_scenario = self._scenario_engine.get_active_scenario()
            if active_scenario is None and "CycleCompleted" in plan.events:
                await self._publish(
                    GeneratedRecord(
                        kind="event",
                        equipment_name=plan.equipment_name,
                        plan_id=plan.plan_id,
                        name="CycleCompleted",
                        value=f"cycle-{tick}",
                        equipment_time=self._now(),
                        sequence=self._next_sequence(),
                        attributes={"description": "Phase 1 simulated cycle completed"},
                    )
                )

            # Legacy HeadTemperatureHigh exception when no scenario is running
            if active_scenario is None and "HeadTemperatureHigh" in plan.exceptions:
                if tick == 1 or tick % 5 == 0:
                    await self._publish(
                        GeneratedRecord(
                            kind="exception",
                            equipment_name=plan.equipment_name,
                            plan_id=plan.plan_id,
                            name="HeadTemperatureHigh",
                            value=True,
                            equipment_time=self._now(),
                            sequence=self._next_sequence(),
                            attributes={"severity": "warning", "state": "set"},
                        )
                    )
                elif tick % 5 == 2:
                    await self._publish(
                        GeneratedRecord(
                            kind="exception",
                            equipment_name=plan.equipment_name,
                            plan_id=plan.plan_id,
                            name="HeadTemperatureHigh",
                            value=False,
                            equipment_time=self._now(),
                            sequence=self._next_sequence(),
                            attributes={"severity": "warning", "state": "cleared"},
                        )
                    )

        try:
            while True:
                if plan.trigger_type == "event_based" and trigger_event is not None:
                    # Wait for trigger event, then sample for the configured window
                    trigger_event.clear()
                    await trigger_event.wait()
                    window = plan.trigger_window_seconds or plan.sampling_interval_seconds
                    loop = asyncio.get_running_loop()
                    end_time = loop.time() + window
                    while True:
                        await _do_tick()
                        remaining = end_time - loop.time()
                        if remaining <= 0:
                            break
                        await asyncio.sleep(min(plan.sampling_interval_seconds, remaining))

                elif plan.trigger_type == "composite" and trigger_event is not None:
                    # Race: fire on interval OR on trigger event (whichever comes first)
                    loop = asyncio.get_running_loop()
                    since_last_tick = loop.time() - last_tick_at
                    if since_last_tick < _MIN_EVENT_TRIGGER_INTERVAL_SECONDS:
                        await asyncio.sleep(
                            _MIN_EVENT_TRIGGER_INTERVAL_SECONDS - since_last_tick
                        )
                    sleep_task: asyncio.Task[None] | None = None
                    trigger_task: asyncio.Task[None] | None = None
                    try:
                        sleep_task = asyncio.create_task(
                            asyncio.sleep(plan.sampling_interval_seconds)
                        )
                        trigger_task = asyncio.create_task(trigger_event.wait())
                        done, pending = await asyncio.wait(
                            [sleep_task, trigger_task], return_when=asyncio.FIRST_COMPLETED
                        )
                        for task in pending:
                            task.cancel()
                        if pending:
                            await asyncio.gather(*pending, return_exceptions=True)
                        if trigger_task in done:
                            trigger_event.clear()
                    except asyncio.CancelledError:
                        pending_tasks = [
                            task
                            for task in (sleep_task, trigger_task)
                            if task is not None and not task.done()
                        ]
                        for task in pending_tasks:
                            task.cancel()
                        if pending_tasks:
                            await asyncio.gather(*pending_tasks, return_exceptions=True)
                        raise
                    await _do_tick()

                else:
                    # Default: time-frequency sampling
                    await asyncio.sleep(plan.sampling_interval_seconds)
                    await _do_tick()

        except asyncio.CancelledError:
            raise

    def _make_data_record(self, plan: PlanRecord, parameter_name: str, tick: int) -> GeneratedRecord:
        nominal_map = {parameter.name: parameter.nominal for parameter in self.model.parameters}
        type_map = {parameter.name: parameter.type_id for parameter in self.model.parameters}
        nominal = nominal_map.get(parameter_name, 1.0)
        type_id = type_map.get(parameter_name, "F8")

        # Phase 4: use scenario-driven value if available
        scenario_value = self._scenario_engine.get_active_scenario() and self._scenario_engine.get_active_scenario().get_parameter_value(parameter_name)  # type: ignore[union-attr]
        if scenario_value is not None:
            value = scenario_value
        elif type_id == "STRING":
            value = str(nominal) if nominal != 0.0 else ""
        elif type_id == "BOOLEAN":
            value = bool(nominal)
        elif type_id in ("U4", "I4", "I8"):
            value = int(nominal + math.sin(tick / 2.0) * max(nominal * 0.02, 0.1))
        else:
            value = nominal + math.sin(tick / 2.0) * max(nominal * 0.02, 0.1)

        # Build attributes with manufacturing context
        mfg_attrs = self._scenario_engine.get_mfg_attributes()
        attrs: dict[str, object] = {"plan_name": plan.plan_name, **mfg_attrs}
        attrs["quality"] = "simulated"

        return GeneratedRecord(
            kind="data",
            equipment_name=plan.equipment_name,
            plan_id=plan.plan_id,
            name=parameter_name,
            value=round(value, 4) if isinstance(value, float) else value,
            equipment_time=self._now(),
            sequence=self._next_sequence(),
            attributes=attrs,
        )

    # ------------------------------------------------------------------
    # Phase 4: scenario control methods
    # ------------------------------------------------------------------

    async def _scenario_tick_loop(self, sampling_interval: float = 1.0) -> None:
        """Independent tick loop that advances the active scenario every second.

        Runs regardless of whether any DCP plan is active, so scenarios tick
        even when no SDK client is connected.
        """
        while True:
            await asyncio.sleep(sampling_interval)
            emitted = self._scenario_engine.advance_tick(sampling_interval)
            if not emitted:
                # Check if scenario ended naturally
                if self._scenario_engine.get_active_scenario() is None:
                    break
                continue
            mfg_attrs = self._scenario_engine.get_mfg_attributes()
            # Use the first *active* plan_id for routing context; empty string
            # if no plans are active so records don't reach deactivated-plan consumers.
            plan_id = next(
                (pid for pid, p in self._plans.items() if p.active), ""
            )
            for record_dict in emitted:
                kind = record_dict.get("kind", "event")
                name = record_dict.get("name", "")
                value = record_dict.get("value", None)
                attrs: dict[str, object] = {
                    "plan_id": plan_id,
                    **mfg_attrs,
                    **record_dict.get("attributes", {}),
                }
                await self._publish(
                    GeneratedRecord(
                        kind=kind,
                        equipment_name=self.model.equipment_name,
                        plan_id=plan_id,
                        name=name,
                        value=value,
                        equipment_time=self._now(),
                        sequence=self._next_sequence(),
                        attributes=attrs,
                    )
                )

    def start_scenario(
        self,
        scenario_id: str,
        seed: int | None = None,
        loop: bool | None = None,
    ) -> dict[str, object]:
        """Start a named scenario.  Returns scenario status dict.

        Resolution order for looping, from strongest to weakest:

        1. an explicit ``loop`` argument,
        2. ``default_scenario_loop`` on this simulator (the demo config's
           ``scenario_loop``), which makes every scenario replay,
        3. the scenario file's own ``loop:`` field.

        2 and 3 combine rather than override: a deployment that asks for
        continuous data gets it for every scenario, and a scenario that is
        inherently continuous stays that way even when the deployment did not
        ask. Only an explicit argument can force looping off.
        """
        if loop is None and self.default_scenario_loop:
            loop = True
        # Cancel any previous tick task
        if self._scenario_tick_task is not None:
            self._scenario_tick_task.cancel()
            self._scenario_tick_task = None
        self._scenario_engine.start_scenario(scenario_id, seed=seed, loop=loop)
        # Start the independent tick loop only when an event loop is already running.
        # When called from a sync bootstrap context, the DCP generator fallback
        # (see _scenario_tick_task is None branch in _run_dcp_generator) advances
        # ticks instead; the task is created lazily on the next async call.
        try:
            asyncio.get_running_loop()
            self._scenario_tick_task = asyncio.create_task(self._scenario_tick_loop())
        except RuntimeError:
            pass
        return self._scenario_engine.get_scenario_status()

    async def _ensure_scenario_tick_task(self) -> None:
        """Schedule the scenario tick task on the running event loop.

        Call this via ``grpc_server.run_coroutine(simulator._ensure_scenario_tick_task())``
        *after* the gRPC server is constructed so the tick task runs in the correct loop.
        If no scenario is active, or a tick task already exists, this is a no-op.
        """
        if self._scenario_tick_task is None and self._scenario_engine.get_active_scenario() is not None:
            self._scenario_tick_task = asyncio.create_task(self._scenario_tick_loop())

    def stop_scenario(self, scenario_id: str | None = None) -> None:
        """Stop the active scenario."""
        self._scenario_engine.stop_scenario(scenario_id)
        if self._scenario_tick_task is not None:
            self._scenario_tick_task.cancel()
            self._scenario_tick_task = None

    def get_scenario_status(self) -> dict[str, object]:
        """Return current scenario status (Phase 4 diagnostic)."""
        return self._scenario_engine.get_scenario_status()

    def load_scenario(self, path: str | Path) -> dict[str, object]:
        """Load a scenario definition from a YAML/JSON file."""
        defn = self._scenario_engine.load_scenario(path)
        return {
            "scenario_id": defn.scenario_id,
            "name": defn.name,
            "tags": defn.tags,
            "profile": defn.profile,
        }

    def load_scenarios_from_directory(self, directory: str | Path) -> list[dict[str, object]]:
        """Load all scenarios from a directory."""
        defns = self._scenario_engine.load_scenarios_from_directory(directory)
        return [
            {"scenario_id": d.scenario_id, "name": d.name, "tags": d.tags, "profile": d.profile}
            for d in defns
        ]

    async def _publish(self, record: GeneratedRecord) -> None:
        attrs = dict(record.attributes)
        attrs.setdefault("record_id", str(uuid.uuid4()))
        attrs.setdefault("notification_id" if record.kind == "notification" else "report_id", attrs["record_id"])
        attrs.setdefault("quality", "simulated")
        attrs.setdefault("simulator_send_time", self._now())
        if record.plan_id:
            plan = self._plans.get(record.plan_id)
            if plan is not None:
                attrs.setdefault("session_id_hash", hash_identifier(plan.owner_session_id))
                session = self._sessions.get(plan.owner_session_id)
                if session is not None:
                    attrs.setdefault("client_id_hash", hash_identifier(session.principal_id))
        record = dataclasses.replace(record, attributes=attrs)
        await self.persistence.save_generated_record(record)
        self._delivery_metrics["generated_records_total"] += 1
        # Do not push records for deactivated plans to consumers.
        # Notifications (DCPActivated/Deactivated) are exempt — they carry lifecycle
        # state that consumers must see even as the plan transitions to inactive.
        if record.plan_id and record.kind != "notification":
            plan = self._plans.get(record.plan_id)
            if plan is not None and not plan.active:
                return
        for consumer in list(self._consumers.values()):
            await consumer(record)
            self._delivery_metrics["delivered_records_total"] += 1
        # Trigger engine: notify event-based plan generators when a matching event fires
        if record.kind == "event" and record.name in self._trigger_events:
            self._trigger_events[record.name].set()
        # Buffer for disconnected consumers
        for key in list(self._buffering_consumers):
            buf = self._delivery_buffers.setdefault(key, [])
            buf.append(record)
            # Overflow: drop oldest
            while len(buf) > self._max_buffer_size:
                buf.pop(0)
                self._delivery_metrics["dropped_records_total"] += 1

    def get_delivery_metrics(self) -> dict[str, object]:
        return {
            "active_consumers": len(self._consumers),
            "buffering_consumers": len(self._buffering_consumers),
            "buffer_depths": {key: len(buf) for key, buf in self._delivery_buffers.items()},
            "max_buffer_size": self._max_buffer_size,
            **self._delivery_metrics,
        }

    async def get_readiness(self) -> dict[str, object]:
        profile_validation = self.security_profile.validate()
        checks = {
            "metadata": {
                "ready": bool(self.model.equipment_name and self.model.parameters),
                "equipment_name": self.model.equipment_name,
                "revision": self.model.revision,
            },
            "security_store": {
                "ready": bool(self._auth.principals()),
                "principal_count": len(self._auth.principals()),
            },
            "persistence": {
                "ready": await self._persistence_ready(),
                "implementation": type(self.persistence).__name__,
            },
            "grpc_security_profile": {
                "ready": profile_validation.valid,
                "errors": list(profile_validation.errors),
            },
        }
        ready = all(bool(check["ready"]) for check in checks.values())
        return {
            "ready": ready,
            "profile": self.security_profile.profile,
            "checks": checks,
        }

    async def get_metrics(self) -> dict[str, object]:
        records = await self.persistence.query_generated_records()
        generated_by_kind: dict[str, int] = {}
        for record in records:
            generated_by_kind[record.kind] = generated_by_kind.get(record.kind, 0) + 1
        dcp_active = sum(1 for p in self._plans.values() if p.active and p.consumer_status == "active")
        dcp_suspended = sum(1 for p in self._plans.values() if p.active and p.consumer_status == "suspended")
        dcp_inactive = sum(1 for p in self._plans.values() if not p.active)
        dcp_failed = sum(1 for p in self._plans.values() if p.consumer_status == "failed")
        profile_validation = self.security_profile.validate()
        return {
            "sessions": {
                "active": len(self._sessions),
                "by_principal": _count_by([session.principal_id for session in self._sessions.values()]),
            },
            "auth": self._auth.metrics(),
            "authorization": {
                "denials_total": self._auth.metrics().get("authorization_denials_total", 0),
            },
            "dcp": {
                "active": dcp_active,
                "inactive": dcp_inactive,
                "suspended": dcp_suspended,
                "hibernated": len(self._hibernated_plans),
                "failed": dcp_failed,
            },
            "delivery": self.get_delivery_metrics(),
            "generated_records": {
                "total": len(records),
                "by_kind": generated_by_kind,
            },
            "metadata": {
                "revision": self.model.revision,
                "validation_status": "valid" if self.model.equipment_name else "invalid",
            },
            "persistence": {
                "implementation": type(self.persistence).__name__,
                "errors_total": 0,
                "migration_status": "not_required",
            },
            "tls": {
                "enabled": self.security_profile.tls_enabled,
                "mtls_enabled": self.security_profile.mtls_enabled,
                "certificate_expiration_seconds": None,
                "handshake_failures_total": 0,
            },
            "profile": {
                "name": self.security_profile.profile,
                "valid": profile_validation.valid,
            },
        }

    def get_compatibility_profile_diagnostics(self) -> dict[str, object]:
        diagnostics = self.security_profile.diagnostics()
        diagnostics["extensions"] = {
            "simulator_diagnostics_labeled": self.security_profile.profile == "simulator_extended",
            "strict_standard_extensions_enabled": False,
            "vendor_tolerance_enabled": self.security_profile.profile == "vendor_compat",
        }
        return diagnostics

    async def get_conformance_evidence(self) -> dict[str, object]:
        readiness = await self.get_readiness()
        return {
            "freeze_set": self.security_profile.generated_proto_freeze_set,
            "equipment_model": {
                "equipment_name": self.model.equipment_name,
                "revision": self.model.revision,
                "metadata_validation_status": readiness["checks"]["metadata"]["ready"],
            },
            "service_rpc_coverage": {
                "E125EquipmentMetadataManagement": [
                    "GetParameters",
                    "GetSimpleEvents",
                    "GetExceptions",
                    "GetLatestRevision",
                ],
                "E132SessionManagement": [
                    "GetEquipmentInformation",
                    "EstablishSession",
                    "CloseSession",
                    "ChangeACLPassword",
                    "IsEquipmentServerAlive",
                ],
                "E132SecurityAdmin": [
                    "GetDefinedPrivileges",
                    "GetACL",
                    "GetActiveSessions",
                ],
                "E134DataCollectionManagement": [
                    "DefineDCP",
                    "ActivateDCP",
                    "DeactivateDCP",
                    "DeleteDCP",
                    "GetDCP",
                    "GetParameterValues",
                    "GetCurrentSetExceptions",
                ],
            },
            "negative_error_coverage": [
                "AuthenticationError",
                "AuthorizationError",
                "UnauthorizedOperationType",
                "ErrorType",
            ],
            "compatibility_profile": self.get_compatibility_profile_diagnostics(),
            "audit_redaction": {
                "secret_material_redacted": True,
                "plaintext_passwords_exported": False,
                "private_keys_exported": False,
            },
        }

    async def _audit(
        self,
        category: str,
        action: str,
        principal_id: str | None,
        details: dict[str, object],
    ) -> None:
        await _write_audit(self.persistence, category, action, principal_id, _redact_mapping(details))

    async def _persistence_ready(self) -> bool:
        try:
            await self.persistence.query_generated_records()
        except Exception:
            return False
        return True

    def _next_sequence(self) -> int:
        self._sequence += 1
        return self._sequence

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()


def _redact(value: str | None) -> str | None:
    if value is None:
        return None
    if len(value) <= 8:
        return "***"
    return f"{value[:8]}..."


def _redact_mapping(details: dict[str, object]) -> dict[str, object]:
    redacted: dict[str, object] = {}
    for key, value in details.items():
        lowered = key.lower()
        if any(token in lowered for token in ("password", "secret", "private_key", "hash")) and key != "password_hash_version":
            redacted[key] = value if lowered.endswith(("_length", "_count")) else "***REDACTED***"
        elif isinstance(value, dict):
            redacted[key] = _redact_mapping(value)
        else:
            redacted[key] = value
    return redacted


def _count_by(values: list[str]) -> dict[str, int]:
    result: dict[str, int] = {}
    for value in values:
        result[value] = result.get(value, 0) + 1
    return result
