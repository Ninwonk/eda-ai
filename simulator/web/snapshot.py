"""RuntimeSnapshotService - collects read-only diagnostic snapshots from Phase1Simulator."""
from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from simulator.persistence.ports import SimulatorRecordQuery
from simulator.services.eda_simulator import Phase1Simulator


class RuntimeSnapshotService:
    """Read-only view over a running Phase1Simulator instance."""

    def __init__(self, simulator: Phase1Simulator, run_id: str, started_at: datetime) -> None:
        self._sim = simulator
        self._run_id = run_id
        self._started_at = started_at

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    async def get_summary(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        uptime_seconds = (now - self._started_at).total_seconds()

        records = await self._sim.persistence.query_generated_records()
        counts: dict[str, int] = {}
        for r in records:
            counts[r.kind] = counts.get(r.kind, 0) + 1

        active_sessions = self._sim.list_active_sessions()
        active_plans = [p for p in self._sim._plans.values() if p.active]

        return {
            "run_id": self._run_id,
            "equipment_name": self._sim.model.equipment_name,
            "started_at": self._started_at.isoformat(),
            "uptime_seconds": round(uptime_seconds, 1),
            "active_sessions_count": len(active_sessions),
            "active_plans_count": len(active_plans),
            "generated_record_counts": {
                "data": counts.get("data", 0),
                "event": counts.get("event", 0),
                "exception": counts.get("exception", 0),
                "notification": counts.get("notification", 0),
                "total": len(records),
            },
            "scenario_status": self.get_scenario_status(),
            "readiness": await self._sim.get_readiness(),
            "compatibility_profile": self._sim.get_compatibility_profile_diagnostics(),
        }

    # ------------------------------------------------------------------
    # Equipment model
    # ------------------------------------------------------------------

    def get_model_tree(self) -> dict[str, Any]:
        model = self._sim.model
        return {
            "equipment_name": model.equipment_name,
            "revision": model.revision,
            "parameters": [
                {"name": p.name, "unit": p.unit, "nominal": p.nominal}
                for p in model.parameters
            ],
            "events": list(model.simple_events),
            "exceptions": list(model.exceptions),
        }

    def get_model_extended(self) -> dict[str, Any]:
        model = self._sim.model
        return {
            "units": list(getattr(model, "units", ())),
            "type_definitions": list(getattr(model, "type_definitions", ())),
            "modules": list(getattr(model, "modules", ())),
        }

    # ------------------------------------------------------------------
    # Phase 4: Scenario status and list
    # ------------------------------------------------------------------

    def get_scenario_status(self) -> dict[str, Any]:
        """Return current scenario runtime status (Phase 4 diagnostic)."""
        return self._sim.get_scenario_status()

    def get_scenario_list(self) -> list[dict[str, Any]]:
        """Return all loaded scenario definitions."""
        engine = self._sim._scenario_engine
        definitions = engine.list_definitions()
        return [
            {
                "scenario_id": d.scenario_id,
                "name": d.name,
                "tags": d.tags,
                "profile": d.profile,
                "duration_seconds": d.duration_seconds,
                "seed": d.seed,
                "parameter_count": len(d.parameter_configs),
                "exception_count": len(d.exception_configs),
                "timeline_action_count": len(d.timeline),
            }
            for d in definitions
        ]

    def get_current_exceptions(self) -> list[dict[str, Any]]:
        """Return the currently set exceptions from the active scenario engine."""
        engine = self._sim._scenario_engine
        return engine.get_current_exceptions()

    # ------------------------------------------------------------------
    # Current parameter values (nominal + small simulated drift)
    # ------------------------------------------------------------------

    def get_current_parameters(self) -> list[dict[str, Any]]:
        now_ts = datetime.now(UTC).timestamp()
        engine = self._sim._scenario_engine
        active_scenario = engine.get_active_scenario()
        result = []
        for i, p in enumerate(self._sim.model.parameters):
            quality = "good"
            # Phase 4: use scenario-driven value when a scenario is active
            scenario_value: float | None = None
            if active_scenario is not None:
                scenario_value = active_scenario.get_parameter_value(p.name)
                quality = "scenario"
            if scenario_value is not None:
                current_value = round(scenario_value, 4)
            else:
                drift = math.sin(now_ts / 7.0 + i * 1.3) * max(p.nominal * 0.02, 0.1)
                current_value = round(p.nominal + drift, 4)
            result.append(
                {
                    "name": p.name,
                    "unit": p.unit,
                    "nominal": p.nominal,
                    "current_value": current_value,
                    "quality": quality,
                    "sampled_at": datetime.now(UTC).isoformat(),
                }
            )
        return result

    # ------------------------------------------------------------------
    # Run records
    # ------------------------------------------------------------------

    async def get_events(self, limit: int = 100) -> list[dict[str, Any]]:
        query = SimulatorRecordQuery(kind="event", limit=limit)
        records = await self._sim.persistence.query_generated_records(query)
        return [_record_to_dict(r) for r in reversed(records)]

    async def get_exceptions(self, limit: int = 100) -> list[dict[str, Any]]:
        query = SimulatorRecordQuery(kind="exception", limit=limit)
        records = await self._sim.persistence.query_generated_records(query)
        return [_record_to_dict(r) for r in reversed(records)]

    async def get_dcrs(self, limit: int = 50) -> list[dict[str, Any]]:
        query = SimulatorRecordQuery(kind="data", limit=limit)
        records = await self._sim.persistence.query_generated_records(query)
        return [_record_to_dict(r) for r in reversed(records)]

    # ------------------------------------------------------------------
    # Debug
    # ------------------------------------------------------------------

    async def get_audit_records(self, limit: int = 100, category: str | None = None) -> list[dict[str, Any]]:
        records = await self._sim.persistence.query_audit_records(category=category)
        records = list(reversed(records))[:limit]
        return [
            {
                "category": r.category,
                "action": r.action,
                "principal_id": r.principal_id,
                "timestamp": r.created_at,
                "details": r.details,
            }
            for r in records
        ]

    def get_sessions(self) -> list[dict[str, Any]]:
        sessions = self._sim.list_active_sessions()
        result = []
        for s in sessions:
            sid = s.session_id
            redacted = sid[:8] + "..." if len(sid) > 8 else sid
            result.append(
                {
                    "session_id_redacted": redacted,
                    "principal_id": s.principal_id,
                    "equipment_name": s.equipment_name,
                    "established_at": s.established_at.isoformat(),
                    "consumer_endpoint": s.consumer_endpoint,
                }
            )
        return result

    def get_delivery_metrics(self) -> dict[str, Any]:
        """Get delivery buffer metrics if Phase 3 delivery is available."""
        sim = self._sim
        if hasattr(sim, "get_delivery_metrics"):
            metrics: dict[str, Any] = sim.get_delivery_metrics()
        else:
            consumers = getattr(sim, "_consumers", {})
            metrics = {
                "active_consumers": len(consumers),
                "buffering_consumers": 0,
                "buffer_depths": {},
            }
        return metrics

    async def get_readiness(self) -> dict[str, Any]:
        return await self._sim.get_readiness()

    async def get_metrics(self) -> dict[str, Any]:
        return await self._sim.get_metrics()

    async def get_conformance_evidence(self) -> dict[str, Any]:
        return await self._sim.get_conformance_evidence()

    def get_compatibility_profile(self) -> dict[str, Any]:
        return self._sim.get_compatibility_profile_diagnostics()

    def get_security_diagnostics(self) -> dict[str, Any]:
        return self._sim.get_security_diagnostics()

    def get_dcps(self) -> list[dict[str, Any]]:
        result = []
        for plan in self._sim._plans.values():
            result.append(
                {
                    "plan_id": plan.plan_id[:8] + "...",
                    "plan_name": plan.plan_name,
                    "equipment_name": plan.equipment_name,
                    "parameters": list(plan.parameters),
                    "sampling_interval_seconds": plan.sampling_interval_seconds,
                    "active": plan.active,
                    "events": list(plan.events),
                    "exceptions": list(plan.exceptions),
                }
            )
        return result


def _record_to_dict(r: Any) -> dict[str, Any]:
    return {
        "sequence": r.sequence,
        "kind": r.kind,
        "equipment_name": r.equipment_name,
        "plan_id": r.plan_id,
        "name": r.name,
        "value": r.value,
        "equipment_time": r.equipment_time,
        "attributes": r.attributes,
    }
