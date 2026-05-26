# Simulator Phase 4 - Scenario Richness Design

## 1. Goal

Phase 4 makes the simulator useful for realistic monitoring, root-cause analysis, and AI-facing demonstrations by adding scenario playback, richer equipment dynamics, state-machine transitions, exceptions, manufacturing context, and notify-then-query workflows.

The simulator remains standards-aligned: scenario-specific details are emitted as E125/E134 metadata, collected data, events, exceptions, or profile-labeled simulator extensions rather than new SEMI message shapes.

## 2. Phase 4 Scope

| Area | Included in Phase 4 | Deferred |
|---|---|---|
| Scenario runner | Declarative scenario loading, scheduling, deterministic seeds, start/stop controls | Graphical scenario authoring UI |
| Parameter dynamics | Static, random walk, sinusoidal, drift, step, threshold, and scripted patterns | Physics-grade equipment modeling |
| State machines | E164-aligned standard state transitions plus equipment-specific transitions | Complete E90/E116 implementation unless separately scoped |
| Events | State-transition events and equipment-specific simple events | Vendor-private event catalogs |
| Exceptions | Threshold-driven set/clear behavior with severity and current-set queries | Advanced fault diagnosis engine |
| Manufacturing context | Lot, carrier, slot, wafer/substrate, die, job, recipe, step fields in simulated records | Production MES integration |
| Notify-then-query | Metadata/DCP/data notifications that lead SDK or adapter callers to query details | Autonomous agent runtime ownership |
| Performance scenarios | High DCP load, delivery lag, hibernation, degraded module performance | Full capacity planning model |

## 3. Design Points

### 3.1 Scenario Definition Model

Scenarios are declared in YAML or JSON and loaded through the simulator config layer.

Core fields:

| Field | Purpose |
|---|---|
| `scenario_id` | Stable scenario identity |
| `name` | Human-readable name |
| `duration_seconds` | Default runtime duration |
| `seed` | Deterministic random seed |
| `initial_state` | Equipment, module, state-machine, and context initialization |
| `timeline` | Ordered actions, parameter overrides, events, and exception triggers |
| `tags` | Capability labels such as `normal`, `alarm`, `performance`, `context` |
| `profile` | Compatibility profile constraints |

Scenario playback must be deterministic when the same scenario, seed, and simulator version are used.

### 3.2 Required Scenario Set

Phase 4 includes these baseline scenarios:

| Scenario | Purpose |
|---|---|
| `NormalOperation` | Nominal C2W bonding flow with periodic data and standard state transitions |
| `FullWaferBonding` | Load carrier, process jobs, die-level bonding cycle, inspection, unload |
| `AlignmentDrift` | Gradual alignment offset degradation leading to warning exceptions |
| `ParticleEvent` | Sudden contamination spike with alarm and recovery |
| `BondForceAnomaly` | Bond force deviation, compensation, and possible hibernation |
| `MultipleAlarms` | Rapid alarm storm for notification and query stress testing |
| `ConsumerOutageDuringRun` | Scenario-controlled delivery outage for Phase 3 replay tests |
| `HighDcpLoad` | Performance degradation and DCP hibernation behavior |

### 3.3 State Machine and Event Model

State-machine transitions follow the E164 event ID format:

```text
<StateMachineName>:<TransitionNumber>:<SourceState>-<TargetState>
```

The scenario engine updates state-machine instances and emits corresponding simple events. Required state machines include ControlState, ProcessingState, ProcessJobState, ControlJobState, LoadPortTransferState, AccessModeState, ModuleProcessState, BondCycleState, and RobotState.

Event emission must include:

- event ID;
- source locator or node ID;
- equipment timestamp;
- sequence number when stream context exists;
- scenario ID when the `simulator_extended` profile exposes diagnostics.

### 3.4 Exception Model

Exceptions are driven by thresholds, scripted triggers, or state transitions.

Required behavior:

- set and clear exception state deterministically;
- expose current set exceptions through `GetCurrentSetExceptions`;
- include severity and source locator;
- emit exception records through active plans that request exception data;
- mark generated exception records with quality `simulated`.

### 3.5 Manufacturing Context

Simulated data can include manufacturing context fields:

- `lot_id`
- `carrier_id`
- `slot_id`
- `wafer_id`
- `substrate_id`
- `die_id`
- `job_id`
- `recipe_id`
- `step_id`

These fields follow the data contract expectation that high-cardinality context is stored as fields by default in SDK persistence. The simulator provides the values; it does not force them to become query-store tags.

E90 and E116 remain planned standards extensions unless explicitly implemented. Context fields must therefore be labeled as simulator scenario context when they are not backed by a standard object model.

### 3.6 Notify-Then-Query Workflow

Phase 4 adds richer notifications that enable clients to react by querying standard services:

| Notification | Follow-up Query |
|---|---|
| Metadata revision changed | `GetLatestRevision`, metadata read RPCs |
| DCP activated/deactivated/hibernated | `GetActivePlanIds`, `GetPlanDefinition`, `GetCurrentPerformanceStatus` |
| Exception set/cleared | `GetCurrentSetExceptions`, active DCP data stream |
| Performance degraded | `GetCurrentPerformanceStatus` |
| Scenario transition | Simulator diagnostics only, profile-labeled extension |

The simulator should not assume MCP or Agent runtime ownership. It emits equipment-side notifications; SDK, MCP, or Agent layers decide how to consume them.

## 4. Interface and State Impact

### 4.1 Service Interface Impact

Phase 4 broadens data returned by existing E125 and E134 services:

- richer E125 metadata definitions for state machines, events, exceptions, and parameters;
- E134 current parameter values driven by active scenario state;
- E134 current exceptions reflecting threshold and scripted exception state;
- data collection streams carrying scenario-driven reports.

Scenario control APIs, if implemented, are simulator diagnostics/admin extensions and must not be required by strict SEMI tests.

### 4.2 State Model Impact

New state:

| State | Meaning |
|---|---|
| `ScenarioRuntimeState` | Running scenario, seed, clock, progress, status |
| `ParameterRuntimeState` | Current parameter value, pattern, last update time |
| `StateMachineRuntimeState` | Current state, previous state, transition sequence |
| `ExceptionRuntimeState` | Current set/cleared state and severity |
| `ManufacturingContextState` | Current lot/carrier/wafer/die/job/recipe/step context |
| `PerformanceRuntimeState` | Current simulated performance pressure and hibernation triggers |

These states are persisted when Phase 2 persistence is available, at least as checkpoints sufficient for deterministic restart or documented restart reset behavior.

## 5. Testing and Acceptance Criteria

Phase 4 is accepted when these tests pass:

- Baseline scenarios load from config, validate schema, and run deterministically with a fixed seed.
- `NormalOperation` emits expected state transitions, DCRs, events, and no unexpected active exceptions.
- `AlignmentDrift`, `ParticleEvent`, and `BondForceAnomaly` set and clear the expected exceptions.
- State-transition event IDs follow the E164 canonical format.
- `GetCurrentSetExceptions` reflects scenario exception state.
- Manufacturing context fields appear on relevant generated records without becoming required SEMI fields.
- Notify-then-query flows are demonstrated for metadata revision, DCP lifecycle, exception state, and performance degradation.
- `HighDcpLoad` can trigger performance degradation or DCP hibernation according to the configured profile.
- Scenario-specific simulator extensions are labeled with the active compatibility profile.

