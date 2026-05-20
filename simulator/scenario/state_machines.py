"""E164-aligned state machine support for Phase 4 scenario richness.

State-machine transition event IDs follow the canonical E164 format:
    <StateMachineName>:<TransitionNumber>:<SourceState>-<TargetState>

Supported state machines
-------------------------
ControlState        - Equipment-level control state (STANDBY, PROCESSING, PAUSED, ERROR)
ProcessingState     - Sub-equipment processing state (IDLE, PROCESSING, COMPLETED)
ProcessJobState     - Process-job state (QUEUED, SETUP, PROCESSING, COMPLETED, ABORTED)

Usage
-----
sm = StateMachineInstance("ControlState", "STANDBY")
event_id = sm.transition(1, "PROCESSING")
# event_id -> "ControlState:1:STANDBY-PROCESSING"
"""

from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Valid states per state machine
# ---------------------------------------------------------------------------

_VALID_STATES: dict[str, frozenset[str]] = {
    "ControlState": frozenset({"STANDBY", "PROCESSING", "PAUSED", "ERROR", "INITIALIZING", "IDLE"}),
    "ProcessingState": frozenset({"IDLE", "PROCESSING", "COMPLETED", "ABORTED", "PAUSED"}),
    "ProcessJobState": frozenset({"QUEUED", "SETUP", "PROCESSING", "COMPLETED", "ABORTED", "PAUSED"}),
    "ControlJobState": frozenset({"QUEUED", "SELECTED", "WAITING_FOR_START", "EXECUTING", "PAUSED", "COMPLETED", "ABORTED"}),
    "LoadPortTransferState": frozenset({"IDLE", "TRANSFERRING_IN", "READY_TO_UNLOAD", "TRANSFERRING_OUT"}),
    "AccessModeState": frozenset({"AUTO", "MANUAL", "MAINTENANCE"}),
    "ModuleProcessState": frozenset({"IDLE", "PROCESSING", "COMPLETED", "ABORTED", "MAINTENANCE"}),
    "BondCycleState": frozenset({"IDLE", "ALIGNING", "BONDING", "INSPECTING", "COMPLETED", "ABORTED"}),
    "RobotState": frozenset({"IDLE", "MOVING", "TRANSFERRING", "ERROR"}),
}


def format_event_id(state_machine: str, transition_number: int, from_state: str, to_state: str) -> str:
    """Format an E164 state-transition event ID.

    Format: <StateMachineName>:<TransitionNumber>:<SourceState>-<TargetState>
    """
    return f"{state_machine}:{transition_number}:{from_state}-{to_state}"


def validate_event_id_format(event_id: str) -> bool:
    """Return True if event_id matches the E164 format."""
    parts = event_id.split(":")
    if len(parts) != 3:
        return False
    sm_name, transition_str, state_pair = parts
    if not sm_name:
        return False
    try:
        int(transition_str)
    except ValueError:
        return False
    states = state_pair.split("-")
    if len(states) != 2 or not states[0] or not states[1]:
        return False
    return True


@dataclass
class StateMachineInstance:
    """Runtime instance of a named state machine.

    Attributes
    ----------
    name:            The state machine name (e.g. "ControlState").
    current_state:   The current state label.
    previous_state:  The state before the last transition (None if no transition yet).
    transition_seq:  Cumulative transition counter for this instance.
    """

    name: str
    current_state: str
    previous_state: str | None = None
    transition_seq: int = 0

    def transition(self, transition_number: int, to_state: str) -> str:
        """Execute a transition and return the E164 event ID.

        Parameters
        ----------
        transition_number:  The transition number from the scenario timeline.
        to_state:           The target state label.

        Returns
        -------
        str
            The E164 event ID: ``<name>:<transition_number>:<from>-<to>``
        """
        valid = _VALID_STATES.get(self.name)
        if valid is not None and to_state not in valid:
            raise ValueError(f"State {to_state!r} is not valid for state machine {self.name!r}")
        from_state = self.current_state
        self.previous_state = from_state
        self.current_state = to_state
        self.transition_seq += 1
        return format_event_id(self.name, transition_number, from_state, to_state)

    @property
    def state_summary(self) -> dict[str, object]:
        return {
            "state_machine": self.name,
            "current_state": self.current_state,
            "previous_state": self.previous_state,
            "transition_seq": self.transition_seq,
        }


class StateMachineRegistry:
    """Manages a collection of state machine instances for a scenario."""

    def __init__(self) -> None:
        self._instances: dict[str, StateMachineInstance] = {}

    def ensure(self, name: str, initial_state: str = "STANDBY") -> StateMachineInstance:
        """Get or create a state machine instance."""
        if name not in self._instances:
            self._instances[name] = StateMachineInstance(name=name, current_state=initial_state)
        return self._instances[name]

    def get(self, name: str) -> StateMachineInstance | None:
        return self._instances.get(name)

    def transition(self, name: str, transition_number: int, to_state: str, initial_state: str = "STANDBY") -> str:
        """Transition a named state machine, creating it if needed."""
        instance = self.ensure(name, initial_state)
        return instance.transition(transition_number, to_state)

    def all_states(self) -> dict[str, dict[str, object]]:
        return {name: inst.state_summary for name, inst in self._instances.items()}
