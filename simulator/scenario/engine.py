"""Scenario engine for Phase 4 scenario richness.

Loads declarative YAML/JSON scenario definitions and provides runtime
state that the Phase1Simulator uses to drive parameter values, events,
exceptions, and manufacturing context.

Key classes
-----------
ScenarioDefinition  - Parsed, validated scenario configuration.
ScenarioRuntime     - Mutable runtime state for a running scenario.
ScenarioEngine      - Manages loading and lifecycle of scenarios.
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from simulator.scenario.exceptions_runtime import ExceptionRuntime
from simulator.scenario.manufacturing_context import ManufacturingContext
from simulator.scenario.patterns import ParameterPattern
from simulator.scenario.state_machines import StateMachineRegistry


# ---------------------------------------------------------------------------
# ScenarioDefinition - immutable parsed config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TimelineAction:
    """A single action in the scenario timeline."""

    at_second: float
    action: str
    params: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TimelineAction":
        at_second = float(data.get("at_second", 0))
        action = str(data.get("action", ""))
        params = {k: v for k, v in data.items() if k not in ("at_second", "action")}
        return cls(at_second=at_second, action=action, params=params)


@dataclass
class ScenarioDefinition:
    """Parsed scenario configuration (immutable content from YAML/JSON)."""

    scenario_id: str
    name: str
    duration_seconds: float
    seed: int
    initial_state: dict[str, Any]
    parameter_configs: dict[str, dict[str, Any]]
    exception_configs: dict[str, dict[str, Any]]
    timeline: list[TimelineAction]
    tags: list[str]
    profile: str
    # When true the scenario restarts its timeline instead of stopping once
    # duration_seconds elapses, so a demo left running keeps producing data.
    loop: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScenarioDefinition":
        timeline = [TimelineAction.from_dict(a) for a in data.get("timeline", [])]
        return cls(
            scenario_id=str(data.get("scenario_id", "")),
            name=str(data.get("name", "")),
            duration_seconds=float(data.get("duration_seconds", 300)),
            seed=int(data.get("seed", 0)),
            initial_state=dict(data.get("initial_state", {})),
            parameter_configs=dict(data.get("parameters", {})),
            exception_configs=dict(data.get("exceptions", {})),
            timeline=timeline,
            tags=list(data.get("tags", [])),
            profile=str(data.get("profile", "simulator_extended")),
            loop=bool(data.get("loop", False)),
        )

    @classmethod
    def load(cls, path: str | Path) -> "ScenarioDefinition":
        """Load a scenario definition from a YAML or JSON file."""
        path = Path(path)
        text = path.read_text(encoding="utf-8")
        if path.suffix in (".yaml", ".yml"):
            data = yaml.safe_load(text)
        else:
            data = json.loads(text)
        return cls.from_dict(data)

    def validate(self) -> list[str]:
        """Return a list of validation errors (empty if valid)."""
        errors: list[str] = []
        if not self.scenario_id:
            errors.append("scenario_id is required")
        if not self.name:
            errors.append("name is required")
        if self.duration_seconds <= 0:
            errors.append("duration_seconds must be positive")
        return errors


# ---------------------------------------------------------------------------
# ScenarioRuntime - mutable runtime state
# ---------------------------------------------------------------------------


@dataclass
class ScenarioRuntime:
    """Mutable runtime state for an active scenario.

    Attributes
    ----------
    definition       - The scenario being executed.
    tick             - Current simulation tick counter.
    elapsed_seconds  - Simulated elapsed seconds (tick * sampling_interval).
    rng              - Seeded random number generator for determinism.
    patterns         - Parameter name -> ParameterPattern.
    exceptions       - Exception runtime tracking set/cleared state.
    state_machines   - Registry of state-machine instances.
    mfg_context      - Current manufacturing context.
    active           - Whether this scenario is currently running.
    pending_events   - Events to emit on the next tick.
    """

    definition: ScenarioDefinition
    tick: int = 0
    elapsed_seconds: float = 0.0
    rng: random.Random = field(default_factory=random.Random)
    patterns: dict[str, ParameterPattern] = field(default_factory=dict)
    exceptions: ExceptionRuntime = field(default_factory=ExceptionRuntime)
    state_machines: StateMachineRegistry = field(default_factory=StateMachineRegistry)
    mfg_context: ManufacturingContext = field(default_factory=ManufacturingContext)
    active: bool = False
    pending_events: list[dict[str, Any]] = field(default_factory=list)
    loops_completed: int = 0
    _processed_timeline_indices: set[int] = field(default_factory=set)

    def advance(self, sampling_interval_seconds: float) -> list[dict[str, Any]]:
        """Advance one tick and process any timeline actions due.

        Returns a list of event/exception dicts to publish as records.
        """
        self.tick += 1
        self.elapsed_seconds += sampling_interval_seconds

        emitted: list[dict[str, Any]] = []

        # Process timeline actions whose at_second has been reached
        for idx, action in enumerate(self.definition.timeline):
            if idx in self._processed_timeline_indices:
                continue
            if self.elapsed_seconds >= action.at_second:
                self._processed_timeline_indices.add(idx)
                result = self._execute_action(action)
                if result:
                    emitted.append(result)

        # Replay or stop once the scenario has run its full duration.
        if self.elapsed_seconds >= self.definition.duration_seconds:
            if self.definition.loop:
                self._restart_timeline()
            else:
                self.active = False

        return emitted

    def _restart_timeline(self) -> None:
        """Rewind the timeline so its actions fire again on the next pass.

        ``tick`` deliberately keeps counting. The parameter patterns are
        functions of it, so leaving it monotonic means a sinusoid continues
        through the seam and a random walk keeps its accumulated position,
        instead of every signal snapping back to its starting value once a
        cycle. Only the timeline clock rewinds.
        """
        self.elapsed_seconds = 0.0
        self._processed_timeline_indices.clear()
        self.loops_completed += 1

    def _execute_action(self, action: TimelineAction) -> dict[str, Any] | None:
        """Execute a timeline action and return an event dict if applicable."""
        act = action.action

        if act == "state_transition":
            sm_name = str(action.params.get("state_machine", "ControlState"))
            transition_num = int(action.params.get("transition", 1))
            to_state = str(action.params.get("to_state", "PROCESSING"))
            from_state = str(action.params.get("from_state", "STANDBY"))
            instance = self.state_machines.ensure(sm_name, from_state)
            event_id = instance.transition(transition_num, to_state)
            return {
                "kind": "event",
                "name": event_id,
                "attributes": {
                    "state_machine": sm_name,
                    "from_state": from_state,
                    "to_state": to_state,
                    "transition_number": transition_num,
                    "profile": self.definition.profile,
                },
            }

        if act == "emit_event":
            event_name = str(action.params.get("event_name", "UnknownEvent"))
            return {
                "kind": "event",
                "name": event_name,
                "attributes": {
                    "scenario_id": self.definition.scenario_id,
                    "profile": self.definition.profile,
                },
            }

        if act == "set_exception":
            exc_name = str(action.params.get("exception_name", ""))
            severity = str(action.params.get("severity", "warning"))
            exc_state = self.exceptions.set_exception(exc_name, severity)
            return {
                "kind": "exception",
                "name": exc_name,
                "value": True,
                "attributes": {
                    "severity": severity,
                    "state": "set",
                    "quality": "simulated",
                    "scenario_id": self.definition.scenario_id,
                },
            }

        if act == "clear_exception":
            exc_name = str(action.params.get("exception_name", ""))
            exc_state = self.exceptions.clear_exception(exc_name)
            return {
                "kind": "exception",
                "name": exc_name,
                "value": False,
                "attributes": {
                    "severity": exc_state.severity if exc_state else "warning",
                    "state": "cleared",
                    "quality": "simulated",
                    "scenario_id": self.definition.scenario_id,
                },
            }

        if act == "update_context":
            self.mfg_context.update(action.params)
            return None

        return None

    def get_parameter_value(self, parameter_name: str, tick: int | None = None) -> float | None:
        """Return the scenario-driven value for a parameter, or None if not configured."""
        pattern = self.patterns.get(parameter_name)
        if pattern is None:
            return None
        t = tick if tick is not None else self.tick
        return pattern.value(t)

    def get_mfg_attributes(self) -> dict[str, object]:
        """Return manufacturing context attributes for record injection."""
        return self.mfg_context.as_attributes()


# ---------------------------------------------------------------------------
# ScenarioEngine - lifecycle management
# ---------------------------------------------------------------------------


class ScenarioEngine:
    """Loads, starts, and stops scenarios; provides parameter values to the simulator."""

    def __init__(self) -> None:
        self._definitions: dict[str, ScenarioDefinition] = {}
        self._active_runtime: ScenarioRuntime | None = None

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def load_scenario(self, path: str | Path) -> ScenarioDefinition:
        """Load a scenario definition from a YAML or JSON file and register it."""
        defn = ScenarioDefinition.load(path)
        errors = defn.validate()
        if errors:
            raise ValueError(f"Scenario {path} validation errors: {errors}")
        self._definitions[defn.scenario_id] = defn
        return defn

    def load_scenarios_from_directory(self, directory: str | Path) -> list[ScenarioDefinition]:
        """Load all .yaml and .json files from a directory."""
        directory = Path(directory)
        loaded: list[ScenarioDefinition] = []
        for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.json")):
            try:
                defn = self.load_scenario(path)
                loaded.append(defn)
            except Exception as exc:
                # Log but continue so one bad file doesn't block others
                import logging
                logging.getLogger(__name__).warning("Failed to load scenario %s: %s", path, exc)
        return loaded

    def list_definitions(self) -> list[ScenarioDefinition]:
        return list(self._definitions.values())

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start_scenario(
        self,
        scenario_id: str,
        seed: int | None = None,
        loop: bool | None = None,
    ) -> ScenarioRuntime:
        """Start a scenario, replacing any currently active scenario.

        ``loop`` overrides the definition's own ``loop`` flag, which lets a demo
        config keep a short reference scenario running all day without editing
        the scenario file that the tests pin.
        """
        defn = self._definitions.get(scenario_id)
        if defn is None:
            raise KeyError(f"Unknown scenario: {scenario_id!r}")

        if loop is not None and loop != defn.loop:
            defn = replace(defn, loop=loop)

        effective_seed = seed if seed is not None else defn.seed
        rng = random.Random(effective_seed)

        # Build pattern instances
        patterns: dict[str, ParameterPattern] = {}
        for param_name, config in defn.parameter_configs.items():
            patterns[param_name] = ParameterPattern.from_config(config)

        # Build manufacturing context
        mfg_data = defn.initial_state.get("manufacturing_context", {})
        mfg_context = ManufacturingContext.from_dict(mfg_data)  # type: ignore[arg-type]

        # Build state machine registry with initial equipment state
        sm_registry = StateMachineRegistry()
        initial_state_str = str(defn.initial_state.get("equipment_state", "STANDBY"))
        sm_registry.ensure("ControlState", initial_state_str)

        runtime = ScenarioRuntime(
            definition=defn,
            tick=0,
            elapsed_seconds=0.0,
            rng=rng,
            patterns=patterns,
            exceptions=ExceptionRuntime(),
            state_machines=sm_registry,
            mfg_context=mfg_context,
            active=True,
            pending_events=[],
            _processed_timeline_indices=set(),
        )

        self._active_runtime = runtime
        return runtime

    def stop_scenario(self, scenario_id: str | None = None) -> None:
        """Stop the active scenario.

        Parameters
        ----------
        scenario_id : str | None
            If provided, only stop if this is the currently active scenario.
            If None, stop whatever is active.
        """
        if self._active_runtime is None:
            return
        if scenario_id is not None and self._active_runtime.definition.scenario_id != scenario_id:
            return
        self._active_runtime.active = False
        self._active_runtime = None

    def get_active_scenario(self) -> ScenarioRuntime | None:
        return self._active_runtime

    # ------------------------------------------------------------------
    # Integration with plan generator
    # ------------------------------------------------------------------

    def advance_tick(self, sampling_interval_seconds: float) -> list[dict[str, Any]]:
        """Advance the active scenario by one tick.

        Called by Phase1Simulator's standalone tick loop, independent of DCP plans.
        Returns emitted event/exception dicts for the caller to publish.
        """
        runtime = self._active_runtime
        if runtime is None or not runtime.active:
            return []
        emitted = runtime.advance(sampling_interval_seconds)
        if not runtime.active:
            self._active_runtime = None
        return emitted

    def apply_to_plan_generator(
        self,
        parameter_name: str,
        tick: int,
        sampling_interval_seconds: float,
    ) -> dict[str, Any]:
        """Return the current scenario-driven value for a parameter.

        No longer advances the runtime — advancement is handled exclusively by
        Phase1Simulator._scenario_tick_loop so the scenario ticks independently
        of whether any DCP plan is active.
        """
        runtime = self._active_runtime
        if runtime is None or not runtime.active:
            return {"value": None, "emitted": []}
        value = runtime.get_parameter_value(parameter_name, runtime.tick)
        return {"value": value, "emitted": []}

    def get_mfg_attributes(self) -> dict[str, object]:
        """Return current manufacturing context attributes for record injection."""
        runtime = self._active_runtime
        if runtime is None:
            return {}
        return runtime.get_mfg_attributes()

    def get_current_exceptions(self) -> list[dict[str, str]]:
        """Return currently set exceptions from the active scenario."""
        runtime = self._active_runtime
        if runtime is None:
            return []
        return runtime.exceptions.get_current_set()

    def get_scenario_status(self) -> dict[str, object]:
        """Return a status dict for the active scenario (diagnostic use)."""
        runtime = self._active_runtime
        if runtime is None:
            return {"active": False}
        return {
            "active": True,
            "scenario_id": runtime.definition.scenario_id,
            "name": runtime.definition.name,
            "tick": runtime.tick,
            "elapsed_seconds": runtime.elapsed_seconds,
            "duration_seconds": runtime.definition.duration_seconds,
            "loop": runtime.definition.loop,
            "loops_completed": runtime.loops_completed,
            "profile": runtime.definition.profile,
            "state_machines": runtime.state_machines.all_states(),
            "current_exceptions": runtime.exceptions.get_current_set(),
            "mfg_context": runtime.mfg_context.as_attributes(),
        }
