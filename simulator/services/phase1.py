from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import math
import os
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


RecordConsumer = Callable[[GeneratedRecord], Awaitable[None]]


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


@dataclass(frozen=True)
class PlanRecord:
    plan_id: str
    plan_name: str
    equipment_name: str
    parameters: tuple[str, ...]
    sampling_interval_seconds: float
    owner_session_id: str
    events: tuple[str, ...] = ("CycleCompleted",)
    exceptions: tuple[str, ...] = ("HeadTemperatureHigh",)
    active: bool = False


class Phase1Simulator:
    def __init__(
        self,
        equipment_model: EquipmentModel | None = None,
        persistence: SimulatorPersistencePort | None = None,
        principals: list[PrincipalRecord] | None = None,
        scenario_engine: ScenarioEngine | None = None,
        security_profile: SecurityProfileConfig | None = None,
        credential_policy: CredentialPolicy | None = None,
    ) -> None:
        self.model = equipment_model or default_equipment_model()
        self.persistence = persistence or InMemorySimulatorPersistence()
        self.security_profile = security_profile or SecurityProfileConfig()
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

    async def unregister_consumer(self, key: str) -> None:
        self._consumers.pop(key, None)
        closer = self._consumer_closers.pop(key, None)
        if closer is not None:
            closer()
        # Start buffering for this consumer key
        if key not in self._delivery_buffers:
            self._delivery_buffers[key] = []
        self._buffering_consumers.add(key)

    async def get_interfaces(self) -> list[str]:
        return ["E125EquipmentMetadataManagement", "E132SessionManagement", "E134DataCollectionManagement"]

    async def get_equipment_information(self) -> dict[str, str]:
        challenge = uuid.uuid4().bytes
        self._challenges[DEFAULT_PRINCIPAL_ID] = challenge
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
        entry = self._challenges.pop(principal_id, None)
        if entry is None:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "no pending challenge"})
            raise PermissionError("no pending challenge for principal")
        challenge, issued_at = entry
        if time.monotonic() - issued_at > 60.0:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "challenge expired"})
            raise PermissionError("challenge expired")
        # sha256(challenge + sha256(salt + password))
        password_hash = hashlib.sha256(principal.salt + principal.password.encode("utf-8")).digest()
        expected = hashlib.sha256(challenge + password_hash).digest()
        if challenge_password_hash != expected:
            await self._audit("auth", "challenge_authenticate_failure", principal_id, {"reason": "invalid challenge response"})
            raise PermissionError("invalid E132 challenge response")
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
        new_password = acl_password_hash.hex()
        principal = self._auth.set_password(principal_id, new_password)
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
        return list(self._sessions.values())

    def get_session(self, session_id: str) -> SessionRecord:
        session = self._sessions.get(session_id)
        if session is None:
            raise PermissionError("unknown or closed session")
        return session

    async def _create_session(self, principal: PrincipalRecord, consumer_endpoint: str | None = None) -> SessionRecord:
        await self._close_existing_sessions_for_principal(principal.principal_id, self.model.equipment_name)
        session = SessionRecord(
            session_id=str(uuid.uuid4()),
            principal_id=principal.principal_id,
            equipment_name=self.model.equipment_name,
            established_at=datetime.now(UTC),
            consumer_endpoint=consumer_endpoint,
        )
        self._sessions[session.session_id] = session
        await self.persistence.save_session_snapshot(
            SessionSnapshot(
                session_id=session.session_id,
                principal_id=session.principal_id,
                equipment_name=session.equipment_name,
            )
        )
        await self._audit("session", "established", principal.principal_id, {"session_id_redacted": _redact(session.session_id)})
        return session

    async def _close_existing_sessions_for_principal(self, principal_id: str, equipment_name: str) -> None:
        existing_sessions = [
            session
            for session in self._sessions.values()
            if session.principal_id == principal_id and session.equipment_name == equipment_name
        ]
        for session in existing_sessions:
            owned_active = [p for p in self._plans.values() if p.owner_session_id == session.session_id and p.active]
            for plan in owned_active:
                await self.deactivate_plan(session.session_id, plan.plan_id)
            self._sessions.pop(session.session_id, None)
            await self._audit(
                "session",
                "closed",
                session.principal_id,
                {"session_id_redacted": _redact(session.session_id), "reason": "superseded"},
            )

    async def close_session(self, session_id: str) -> None:
        session = self._require_session(session_id, "session.close.self")
        # Cascade: deactivate all active plans owned by this session before removing it,
        # so generator tasks stop and DCPDeactivated notifications are published.
        owned_active = [p for p in self._plans.values() if p.owner_session_id == session_id and p.active]
        for plan in owned_active:
            await self.deactivate_plan(session_id, plan.plan_id)
        self._sessions.pop(session.session_id, None)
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
    ) -> PlanRecord:
        session = self._require_session(session_id, "dcp.define")
        known_parameters = {parameter.name for parameter in self.model.parameters}
        unknown = sorted(set(parameters) - known_parameters)
        if unknown:
            raise ValueError(f"unknown parameters: {', '.join(unknown)}")
        plan = PlanRecord(
            plan_id=str(uuid.uuid4()),
            plan_name=plan_name,
            equipment_name=session.equipment_name,
            parameters=tuple(parameters),
            sampling_interval_seconds=sampling_interval_seconds,
            owner_session_id=session.session_id,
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
        plan = self._require_plan(plan_id)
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
        return active_plan

    async def deactivate_plan(self, session_id: str, plan_id: str) -> None:
        self._require_session(session_id, "dcp.deactivate")
        plan = self._require_plan(plan_id)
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
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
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
        plan = self._require_plan(plan_id)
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
        return self._require_plan(plan_id)

    async def get_parameter_values(self, session_id: str) -> dict[str, float]:
        self._require_session(session_id, "data.read.current")
        return {parameter.name: parameter.nominal for parameter in self.model.parameters}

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
        return list(self._plans)

    async def list_active_plans(self, session_id: str) -> list[str]:
        self._require_session(session_id, "dcp.read")
        return [plan_id for plan_id, plan in self._plans.items() if plan.active]

    async def initialize(self) -> None:
        """Restore persisted sessions and plans on startup (SQLite persistence only)."""
        if hasattr(self.persistence, "initialize"):
            await self.persistence.initialize()
        if hasattr(self.persistence, "restore_sessions"):
            for snapshot, status in await self.persistence.restore_sessions():
                if status == "active":
                    session = SessionRecord(
                        session_id=snapshot.session_id,
                        principal_id=snapshot.principal_id,
                        equipment_name=snapshot.equipment_name,
                        established_at=datetime.now(UTC),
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
        await self._audit("session", "stream_disconnected", session.principal_id,
                          {"session_id_redacted": _redact(session_id), "grace_seconds": grace_seconds})

    async def cancel_pending_disconnect(self, session_id: str) -> None:
        """Cancel a pending grace-period close, e.g. when the client reconnects."""
        task = self._pending_disconnects.pop(session_id, None)
        if task:
            task.cancel()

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
        owned_active = [p for p in self._plans.values() if p.owner_session_id == session_id and p.active]
        for plan in owned_active:
            task = self._generator_tasks.pop(plan.plan_id, None)
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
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
        await self._audit("session", "closed_after_grace_period", session.principal_id,
                          {"session_id_redacted": _redact(session_id)})

    async def shutdown(self) -> None:
        for task in self._pending_disconnects.values():
            task.cancel()
        self._pending_disconnects.clear()
        tasks = list(self._generator_tasks.values())
        self._generator_tasks.clear()
        for task in tasks:
            task.cancel()
        if self._scenario_tick_task is not None:
            self._scenario_tick_task.cancel()
            self._scenario_tick_task = None
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _require_session(self, session_id: str, privilege: str) -> SessionRecord:
        session = self._sessions.get(session_id)
        if session is None:
            raise PermissionError("unknown or closed session")
        principal = self._auth.get_principal(session.principal_id)
        self._auth.require(principal, privilege)
        return session

    def _require_plan(self, plan_id: str) -> PlanRecord:
        plan = self._plans.get(plan_id)
        if plan is None:
            raise KeyError(f"unknown DCP plan: {plan_id}")
        return plan

    async def _generate_for_plan(self, plan: PlanRecord) -> None:
        tick = 0
        try:
            while True:
                await asyncio.sleep(plan.sampling_interval_seconds)
                tick += 1

                # Phase 4: collect emitted scenario events/exceptions (advance happens once per tick)
                scenario_emitted: list[dict] = []
                first_param = plan.parameters[0] if plan.parameters else None
                if first_param is not None:
                    if self._scenario_tick_task is None and self._scenario_engine.get_active_scenario() is not None:
                        scenario_emitted = self._scenario_engine.advance_tick(plan.sampling_interval_seconds)
                    else:
                        result = self._scenario_engine.apply_to_plan_generator(
                            first_param, tick, plan.sampling_interval_seconds
                        )
                        scenario_emitted = result.get("emitted", [])

                # Publish data records (scenario-driven values if available, else sinusoidal fallback)
                for parameter_name in plan.parameters:
                    await self._publish(self._make_data_record(plan, parameter_name, tick))

                # Publish scenario-emitted events and exceptions
                mfg_attrs = self._scenario_engine.get_mfg_attributes()
                for emitted in scenario_emitted:
                    kind = emitted.get("kind", "event")
                    name = emitted.get("name", "")
                    value = emitted.get("value", None)
                    attrs: dict[str, object] = {
                        "plan_name": plan.plan_name,
                        **mfg_attrs,
                        **emitted.get("attributes", {}),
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
        except asyncio.CancelledError:
            raise

    def _make_data_record(self, plan: PlanRecord, parameter_name: str, tick: int) -> GeneratedRecord:
        nominal_map = {parameter.name: parameter.nominal for parameter in self.model.parameters}
        nominal = nominal_map.get(parameter_name, 1.0)

        # Phase 4: use scenario-driven value if available
        scenario_value = self._scenario_engine.get_active_scenario() and self._scenario_engine.get_active_scenario().get_parameter_value(parameter_name)  # type: ignore[union-attr]
        if scenario_value is not None:
            value = scenario_value
        else:
            value = nominal + math.sin(tick / 2.0) * max(nominal * 0.02, 0.1)

        # Build attributes with manufacturing context
        mfg_attrs = self._scenario_engine.get_mfg_attributes()
        attrs: dict[str, object] = {"plan_name": plan.plan_name, **mfg_attrs}

        return GeneratedRecord(
            kind="data",
            equipment_name=plan.equipment_name,
            plan_id=plan.plan_id,
            name=parameter_name,
            value=round(value, 4),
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
            # Use any active plan_id for context, or empty string if no plans
            plan_id = next(iter(self._plans), "")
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

    def start_scenario(self, scenario_id: str, seed: int | None = None) -> dict[str, object]:
        """Start a named scenario.  Returns scenario status dict."""
        # Cancel any previous tick task
        if self._scenario_tick_task is not None:
            self._scenario_tick_task.cancel()
            self._scenario_tick_task = None
        self._scenario_engine.start_scenario(scenario_id, seed=seed)
        # Start the independent tick loop
        self._scenario_tick_task = asyncio.create_task(self._scenario_tick_loop())
        return self._scenario_engine.get_scenario_status()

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
        if "record_id" not in record.attributes:
            record = dataclasses.replace(record, attributes={**record.attributes, "record_id": str(uuid.uuid4())})
        await self.persistence.save_generated_record(record)
        self._delivery_metrics["generated_records_total"] += 1
        for consumer in list(self._consumers.values()):
            await consumer(record)
            self._delivery_metrics["delivered_records_total"] += 1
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
        active_plans = sum(1 for plan in self._plans.values() if plan.active)
        inactive_plans = len(self._plans) - active_plans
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
                "active": active_plans,
                "inactive": inactive_plans,
                "suspended": 0,
                "hibernated": 0,
                "failed": 0,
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
