# Part 1 — EDA Server Simulator

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - **01-eda-server-simulator.md** — Part 1: EDA Server Simulator *(this file)*
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: EDA SDK
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)

## 3.1 Objective

Build a software simulator in Python that implements the SEMI EDA gRPC services defined in E125, E132, and E134. The simulator emulates the behavior of a real semiconductor equipment's EDA server, enabling development and integration testing of AI clients without requiring access to physical equipment.

The simulator models a **Hybrid Bonding (Chip-to-Wafer)** equipment — a next-generation advanced packaging tool that performs direct Cu-Cu and dielectric-dielectric bonding. The simulated model focuses on two core modules: the Equipment Front-End Module (EFEM) for wafer handling and the Bonding Module for die-level chip-to-wafer bonding, providing a representative set of subsystems and parameters for validating the full EDA interface stack.

## 3.2 Technology Stack

| Component | Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Rapid prototyping, strong gRPC tooling, alignment with AI ecosystem |
| gRPC Framework | `grpcio` + `grpcio-tools` | Official Python gRPC implementation with proto compilation |
| Configuration | YAML or JSON | Equipment model and simulation scenarios defined declaratively |
| Logging | Python `logging` | Standard library, structured output |
| Testing | `pytest` + `grpcio-testing` | Unit and integration tests |

## 3.3 Architecture

```
┌──────────────────────────────────────────────────────┐
│                 EDA Server Simulator                 │
│                                                      │
│  ┌───────────────┐  ┌──────────────┐  ┌───────────┐  │
│  │  E132 Session │  │ E125 Metadata│  │ E134 Data │  │
│  │  Management   │  │ Management   │  │ Collection│  │
│  │  & Security   │  │              │  │           │  │
│  └──────┬────────┘  └──────┬───────┘  └─────┬─────┘  │
│         │                  │                │        │
│  ┌──────┴──────────────────┴────────────────┴─────┐  │
│  │            Equipment Model Store               │  │
│  │   (In-memory representation of E120 model)     │  │
│  └────────────────────┬───────────────────────────┘  │
│                       │                              │
│  ┌────────────────────┴───────────────────────────┐  │
│  │           Simulation Engine                    │  │
│  │  - Parameter value generation (static/dynamic) │  │
│  │  - Event/exception triggering                  │  │
│  │  - State machine transitions                   │  │
│  │  - Scenario playback                           │  │
│  └────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────┘
```

## 3.4 Core Components

### 3.4.1 Proto Compilation & Code Generation

Compile the provided `.proto` files (E179, E120, E125, E132, E134) into Python modules using `grpcio-tools`. The generated code provides message classes and service stubs/servicers.

### 3.4.2 Equipment Model Store

An in-memory representation of the E120 equipment hierarchy, populated from a configuration file at startup. This store holds:

- Equipment structure (Equipment → Modules → Subsystems → Components)
- Parameter definitions with metadata (type, unit, constraints, transient nature)
- State machine definitions and current states
- Event and exception definitions
- Type definitions and units

### 3.4.3 Core Functional Modules

The simulator implements four core functional modules under the gRPC framework. Each module corresponds to a specific EDA standard responsibility and is realized as one or more gRPC servicers.

#### 3.4.3.1 Equipment Self-Description and Metadata Management (E125)

This module enables clients to discover the equipment's physical/logical structure and the metadata (parameters, events, state machines, exceptions) attached to each node.

**EquipmentMetadataManager Interface:**

Implement the `E125EquipmentMetadataManagement` gRPC servicer with the following capabilities:

- `GetEquipmentStructure`: Return the full equipment hierarchy conforming to the E120 standard. The response contains the tree rooted at the Equipment node, with child Modules (EFEM, BondingModule), their Subsystems, and leaf Components. Each node carries its `EquipmentElementId` (name + type) as defined in `semi_e120-02-1225.proto`.
- `GetParameters` / `GetStateMachines` / `GetSimpleEvents` / `GetExceptions`: Serve metadata definitions from the Equipment Model Store. Each query accepts a `Locator` that identifies the target equipment node in the hierarchy (e.g., `Equipment/BondingModule/BondHead/ForceController`).
- `GetTypeDefinitions` / `GetUnits`: Return the custom type definitions and engineering unit catalogs used by this equipment.
- Metadata revision tracking: Maintain an internal revision counter that increments on any metadata change. Support `EquipmentMetadataNotificationUsageStream` to push `MetadataRevisionChanged` notifications to subscribed clients when metadata is updated.

**Locator-Based Metadata Mounting:**

All metadata entities are associated to specific equipment nodes via the E125 Locator mechanism. The metadata mounting process works as follows:

- During initialization, the simulator reads the equipment model configuration and constructs the node tree.
- For each node, the simulator attaches the relevant metadata definitions: parameter definitions (with `ParameterType`, engineering units, value constraints, and transient nature flag), `SimpleEventType` definitions, `StateMachineType` definitions (with states and valid transitions), and `ExceptionType` definitions.
- The Locator path (e.g., `Equipment/EFEM/Aligner/RotationAxis`) uniquely identifies where each metadata entity is mounted, enabling clients to query metadata at any granularity level in the hierarchy.

#### 3.4.3.2 Authentication and Persistent Sessions (E132)

This module handles interface discovery, session establishment with ACL verification, session lifecycle management, and connection confirmation to Consumer endpoints.

**Interface Discovery (No Authentication Required):**

Implement the `E132InterfaceDiscovery` gRPC servicer:

- `GetInterfaces`: Allow clients to query the list of supported EDA interfaces (E125, E132, E134) along with their gRPC service endpoints and version information, without requiring an established session. This is the entry point for any client connecting to the simulator for the first time.

**Session State Machine:**

Implement the `E132SessionManagement` gRPC servicer with full session lifecycle support:

- `EstablishSession`: Accept session requests from clients. The simulator performs the following steps: (1) validate the client identity against a simulated ACL (Access Control List) that defines allowed client IDs and their permission levels; (2) check whether the maximum concurrent session limit has been reached; (3) if validation passes, create a new session record with a unique `SessionId`, record the client's endpoint information, and transition the session to the `Established` state; (4) return the session token and equipment information to the client.
- `CloseSession`: Gracefully terminate a session, releasing associated resources and removing the session from the active session registry.
- `IsEquipmentServerAlive`: Respond to heartbeat checks, confirming that the simulator is operational.
- `GetEquipmentInformation`: Return equipment identity and capability information for the current session.
- `SessionUsageStream`: Maintain a bidirectional streaming RPC for session-level ping/pong keepalive and asynchronous session notifications. The simulator monitors stream health and marks sessions as disconnected if the stream breaks.

**ACL and Security Administration:**

Implement the `E132SecurityAdmin` gRPC servicer:

- Provide simplified ACL management suitable for development and testing scenarios. The ACL configuration defines which client identifiers are authorized to establish sessions and what permission levels they hold.
- Support configurable maximum concurrent session count. Reject `EstablishSession` requests that would exceed this limit with an appropriate error response.

**Persistent Storage for Session Recovery:**

- Implement a simulated "non-volatile storage" mechanism (file-based or SQLite) that persists active session records to disk.
- On simulator restart, reload persisted session records so that previously established sessions can be recovered without requiring clients to re-authenticate. This simulates the E132 requirement that equipment must maintain session state across power cycles.
- Persisted data includes: session ID, client identity, client endpoint, session state, creation timestamp, and associated DCP references.

**Orphan Session Detection and Cleanup:**

When a client (SDK/Consumer) restarts without closing its session, the simulator must detect and clean up the orphan:

- The simulator monitors `SessionUsageStream` health per session. If the stream breaks and no ping is received within the configured timeout (default: 3× ping interval), the simulator marks the session as `Disconnected`.
- A `Disconnected` session enters a grace period (configurable, default: 60 seconds). During this period, the client may reconnect and re-establish the `SessionUsageStream` under the same session ID to resume operations.
- If the grace period expires without reconnection, the simulator closes the orphan session: associated DCPs targeting the disconnected client/consumer are deactivated, consumer push channels are closed, and the session record is removed from both memory and persistent storage.
- When a client establishes a **new** session from the same client identity while an old session still exists (common after SDK restart), the simulator closes the old session automatically before accepting the new one. This prevents session accumulation from repeated restarts.

**Consumer Reconnection Verification:**

When the simulator detects that a Consumer endpoint has become unreachable (stream broken or `ConfirmConnection` fails during reconnection):

- Active DCPs targeting that Consumer are transitioned to a suspended state — sampling continues internally but data delivery is paused and buffered up to a configurable limit.
- The simulator periodically re-attempts `ConfirmConnection` on the Consumer endpoint with exponential backoff.
- If `ConfirmConnection` succeeds (Consumer has restarted and is accepting connections), the simulator re-establishes the data push streams and delivers any buffered data.
- If the Consumer remains unreachable after the maximum retry window (configurable, default: 5 minutes), the affected DCPs are deactivated and a `dcp_deactivation_notification` with reason `consumer_unreachable` is sent to the client via the `DataCollectionNotificationUsageStream`.

**Connection Confirmation to Consumer:**

- When a DCP specifies a Consumer as the data recipient (rather than the Client itself), the simulator must verify that the Consumer endpoint is reachable before activating the plan.
- Implement outbound gRPC client logic: the simulator calls `ConfirmConnection` on the Consumer's gRPC endpoint, passing its own identity and session context. Only if the Consumer responds successfully does the simulator proceed with DCP activation targeting that Consumer.

#### 3.4.3.3 Data Collection Plan (DCP) Scheduling (E134)

This module manages the full lifecycle of Data Collection Plans and provides the internal trigger engine that controls when data sampling starts and stops.

**DCP Lifecycle State Model:**

A DCP transitions through the following states, managed by the simulator:

```
  DefinePlan        ActivatePlan       (trigger met)       DeactivatePlan
───────────► DEFINED ──────────► ACTIVATING ──────────► ACTIVE ──────────► INACTIVE
                │                                          │                  │
                │ DeletePlan                               │ (perf warning)   │ ActivatePlan
                ▼                                          ▼                  │ (re-activate)
             DELETED                                   HIBERNATED ◄───────────┘
                                                        (auto, when performance
                                                         drops below threshold)
```

- **DEFINED**: Plan accepted and validated, not yet active.
- **ACTIVE**: Trigger engine is sampling data per the plan's schedule.
- **INACTIVE**: Sampling stopped; plan definition retained for re-activation.
- **HIBERNATED**: Automatically deactivated by the equipment when system performance drops below threshold. Can be re-activated when performance is restored.
- **DELETED**: Plan definition removed.

**DCP State Observability Mapping:**

The following table clarifies how each internal DCP state maps to E134 RPC responses and notification types. This prevents confusion between internal state-machine states and what clients can actually observe through the standard interface:

| Internal State | `GetDefinedPlanIds` | `GetActivePlanIds` | Observable via Notification | Notes |
|---|---|---|---|---|
| DEFINED | ✓ included | ✗ not included | `dcp_defined_notification` | Stable state after successful `DefinePlan` |
| ACTIVATING | ✓ included | ✗ not yet | — (transient) | Short-lived transition; SDK may derive this from request-in-flight |
| ACTIVE | ✓ included | ✓ included | `dcp_activation_notification` | Steady-state during sampling |
| INACTIVE | ✓ included | ✗ not included | `dcp_deactivation_notification` | Retains definition; distinguishable from DEFINED by prior notification history |
| HIBERNATED | ✓ included | ✗ not included | `dcp_hibernation_notification` | Equipment-initiated; re-activatable when performance restores |
| DELETED | ✗ not included | ✗ not included | `dcp_deleted_notification` | Definition removed entirely |

> **Implementation note**: ACTIVATING and HIBERNATED are not E134-defined enumeration values — they are simulator-internal states. The SDK can derive them from a combination of RPC responses and received notifications. For example, HIBERNATED is inferred when `dcp_hibernation_notification` has been received for a plan that is no longer in `GetActivePlanIds` but remains in `GetDefinedPlanIds`.

**DCP Management Interface:**

Implement the `E134DataCollectionManagement` gRPC servicer with the following operations:

- `DefinePlan`: Accept a DCP definition from the client. The definition specifies: a unique plan name, the list of parameters to collect (each identified by Locator + parameter name), the sampling method and frequency, trigger conditions for activation/deactivation, and the data destination (Client via stream, or a designated Consumer endpoint). Validate that all referenced parameters exist in the Equipment Model Store and that Locators resolve to valid equipment nodes.
- `ActivatePlan`: Transition a defined DCP to the active state. This hands the plan off to the internal trigger engine, which begins monitoring trigger conditions and scheduling data samples. If the plan targets a Consumer, `ConfirmConnection` (see 3.4.3.2) must succeed before activation completes.
- `DeactivatePlan`: Stop an active DCP. The trigger engine ceases sampling for this plan, but the plan definition is retained and can be reactivated.
- `DeletePlan`: Remove a DCP definition entirely. If the plan is currently active, it must be deactivated first.
- `GetDefinedPlanIds` / `GetPlanDefinition` / `GetActivePlanIds` / `GetCurrentPerformanceStatus`: Query plan definitions, active plan IDs, and current DCP performance status.
- `GetParameterValues`: Return the current simulated values for a set of parameters, independent of any active DCP. This provides on-demand point-in-time reads.
- `GetObjTypeInstanceIds`: Return the instance IDs for a given SEMI object type within the equipment hierarchy.

**Trigger Engine:**

The trigger engine is an internal scheduling component that drives the data sampling lifecycle for active DCPs:

- **Time-Frequency Triggers**: Support periodic sampling at configurable intervals (e.g., every 100ms, 1s, 10s). The engine uses an internal timer/scheduler to invoke the sampling routine at each interval tick. Collected values are timestamped and assembled into data reports.
- **Event-Based Triggers**: Support activation and deactivation of sampling based on simulated equipment events. For example, a DCP can be configured to begin sampling when a `ProcessStarted` event fires and stop when a `ProcessCompleted` event fires. The trigger engine subscribes to the simulation engine's event bus to receive these signals.
- **Composite Triggers**: Support combining time and event triggers — e.g., sample at 500ms intervals, but only while the equipment state machine is in the `Processing` state.
- The trigger engine maintains a per-DCP scheduling context that tracks: current trigger state (armed/active/stopped), accumulated sample buffer, sample count, and the designated output destination.

**DCP Notification Types (E134 §DataCollectionNotificationUsageStream):**

The simulator pushes DCP lifecycle notifications through bidirectional notification streams. The following notification types are defined in E134 and must be supported:

| Notification | Trigger | Content |
|---|---|---|
| `dcp_defined_notification` | `DefinePlan` succeeds | Plan ID, definition timestamp |
| `dcp_activation_notification` | `ActivatePlan` succeeds | Plan ID, activation timestamp, activated parameters |
| `dcp_deactivation_notification` | `DeactivatePlan` called or plan completes | Plan ID, deactivation timestamp, reason |
| `dcp_deleted_notification` | `DeletePlan` succeeds | Plan ID |
| `dcp_hibernation_notification` | System performance drops below threshold | List of hibernated plan IDs with hibernation timestamps |
| `performance_warning_notification` | Performance threshold crossed (degraded) | `PerformanceStatusType`: timestamp, threshold flag, active plans, active jobs, affected systems |
| `performance_restored_notification` | Performance returns to acceptable level | `PerformanceStatusType`: same structure as warning |

Notifications are pushed through `DataCollectionNotificationUsageStream` (to Client) and `ConsumerDataCollectionNotificationUsageStream` (to Consumer), depending on the DCP's configured notification destination.

**Performance Status Monitoring:**

The `GetCurrentPerformanceStatus` RPC returns a `PerformanceStatusType` that includes:

- `time_last_evaluated`: Timestamp of the last performance evaluation.
- `is_below_threshold`: Whether performance is currently degraded.
- `active_plans`: List of currently active DCPs.
- `active_jobs`: List of active process/control jobs affecting performance.
- `affected_systems`: List of equipment subsystems under performance stress.

The simulator maintains an internal performance model that can be driven by scenarios (e.g., too many active DCPs, high-frequency sampling causing resource contention) to trigger performance warnings and DCP hibernation.

#### 3.4.3.4 Operational Message Push

This module handles the delivery of collected data reports to the appropriate recipient — either the Client that owns the session, or a designated external Consumer.

**Bidirectional Stream Push to Client:**

- When a DCP's data destination is the Client itself, the simulator pushes `NewData` operational messages through the `DataCollectionUsageStream` bidirectional streaming RPC.
- The `DataCollectionUsageStream` is established by the Client as part of the E134 service. The simulator writes `NewData` messages asynchronously into this stream whenever the trigger engine produces a completed data report for a Client-targeted DCP.
- Each `NewData` message contains: the DCP identifier, a timestamp, and the collected parameter values formatted as `DataCollectionReport` per E134 definitions.
- The simulator must handle stream backpressure gracefully: if the Client is slow to consume messages, the simulator buffers up to a configurable limit and logs warnings if the buffer fills.

**Active Connection to Consumer:**

- When a DCP designates an external Consumer as the data recipient, the simulator operates as a gRPC client connecting outbound to the Consumer's endpoint.
- On DCP activation (after successful `ConfirmConnection`), the simulator establishes a persistent gRPC channel to the Consumer and pushes `NewData` messages directly to the Consumer's data ingestion RPC.
- The simulator manages the Consumer connection lifecycle: establish on DCP activation, monitor connection health with periodic checks, attempt reconnection with exponential backoff on transient failures, and close the channel on DCP deactivation.
- If the Consumer becomes permanently unreachable, the simulator transitions the affected DCP to an error state and notifies the Client via the `DataCollectionUsageStream`.

### 3.4.4 Simulation Engine

The simulation engine makes the simulator behave like real equipment:

- **Parameter Value Simulation**: Generate realistic parameter values with configurable patterns (static, sinusoidal, random walk, step changes, drift). Support value types defined in E179 (`ParameterValueType`).
- **Event Generation**: Emit events at configured intervals or on trigger conditions. Map to E125 `SimpleEventType` definitions.
- **Exception Simulation**: Raise and clear exceptions based on parameter threshold conditions. Track exception states (`ExceptionState` from E134).
- **State Machine Transitions**: Simulate state transitions based on timers or external triggers. Track current state per `StateMachineInstanceType`.
- **Scenario Playback**: Load predefined scenarios (e.g., normal operation, chamber degradation, alarm storm) from configuration to produce realistic time-series behavior.

### 3.4.5 E164 Compliance — Common Metadata Guidelines

The simulator's metadata model follows the SEMI E164 (EDA Common Metadata) specification to ensure standardized, interoperable metadata across the equipment hierarchy. E164 does not define gRPC services itself; instead, it specifies naming conventions, required parameters, state machines, and event formats that E125 metadata must conform to.

**Naming and Format Rules:**

- **CamelCase naming**: All parameter names, state machine names, event IDs, and equipment node names use CamelCase format (e.g., `BondForceSetpoint`, `ProcessJobCurrState`).
- **No empty or placeholder values**: String-typed metadata elements must never contain zero-length strings or placeholder values such as "Unknown", "NA", "N/A", or "None". If a value is not applicable, the parameter should be omitted from the model rather than populated with a sentinel.
- **No unbounded arrays**: Parameters must not be defined as unbounded arrays. All array-typed parameters specify a finite `MaxElements`.
- **E145 unit symbols**: Engineering units follow SEMI E145 naming conventions (e.g., `mm`, `µm`, `N`, `°C`, `kPa`).

**State-Machine Event ID Format (E164 §4.2):**

Events generated by state machine transitions follow the E164 canonical format:

```
<StateMachineName>:<TransitionNumber>:<SourceState>-<TargetState>
```

For example: `ProcessJobState:3:SETTING_UP-PROCESSING`, `ControlState:2:ATTEMPTING_ONLINE-ONLINE_REMOTE`.

**Required Standard Object Metadata:**

E164 mandates specific parameters and state machines for core SEMI standard objects. The simulator implements the following subset relevant to a Hybrid Bonding C2W equipment:

| Standard | Object | Required Metadata | Scope |
|---|---|---|---|
| E30 (GEM) | Equipment | ControlState state machine, ProcessingState state machine | Equipment node |
| E40 (PJ) | Process Job | ProcessJobState SM, ProcessJobId, ProcessJobCurrState, ProcessJobPrevState | BondingModule |
| E94 (CJ) | Control Job | ControlJobState SM, ControlJobId, ControlJobCurrState | Equipment node |
| E87 (Carrier) | Load Port | LoadPortTransferState SM, AccessModeState SM, LoadPortTransferCurrState, AccessModeCurrState | WaferLoadPort nodes |
| E157 (MPT) | Module | ModuleProcessState SM, RCID, StepID | EFEM, BondingModule |

> **Out of scope for initial implementation**: E90 (Substrate Tracking — MaterialStatus, SubstDestination) and E116 (EPT — EPTTracker, EPTState, BlockedReason) are deferred to a future phase. The model is designed to accommodate these extensions without structural changes.

### 3.4.6 Hybrid Bonding (C2W) Equipment Model

The simulator models a Hybrid Bonding Chip-to-Wafer (C2W) equipment. The equipment hierarchy follows the E120 structure, focusing on two core modules that represent the key functional areas of a bonding tool.

**Equipment Overview:**

```
Equipment: HB-C2W-9000 (Hybrid Bonder — Chip to Wafer)
│
├── Module: EFEM (Equipment Front-End Module)
│   ├── Subsystem: WaferLoadPort_1
│   ├── Subsystem: WaferLoadPort_2
│   ├── Subsystem: WaferLoadPort_3 (for carrier wafers)
│   ├── Subsystem: AtmosphericRobot
│   └── Subsystem: PreAligner
│
└── Module: BondingModule
    ├── Subsystem: DiePickAndPlace (high-accuracy pick head)
    ├── Subsystem: AlignmentSystem (IR/visible optics, pattern recognition)
    ├── Subsystem: BondHead (force, tilt, and Z-axis control)
    ├── Subsystem: BondStage (wafer chuck, XY-theta stage, vacuum)
    └── Subsystem: PreBondInspection (particle detection, surface scan)
```

**Parameter Catalog (representative selection per subsystem):**

*Equipment-Level Parameters (E30/E94/E164):*

| Scope | Parameter | Type | Unit | Sim Pattern | E164 Source |
|---|---|---|---|---|---|
| **Equipment** | ControlStateCurrState | string | — | state-driven | E30 |
| | ProcessingStateCurrState | string | — | state-driven | E30 |
| | ControlJobId | string | — | scenario-driven | E94 |
| | ControlJobCurrState | string | — | state-driven | E94 |

*Module-Level Parameters (E157/E164):*

| Scope | Parameter | Type | Unit | Sim Pattern | E164 Source |
|---|---|---|---|---|---|
| **EFEM** | ModuleProcessCurrState | string | — | state-driven | E157 |
| | RCID | string | — | scenario-driven | E157 |
| | StepID | string | — | scenario-driven | E157 |
| **BondingModule** | ModuleProcessCurrState | string | — | state-driven | E157 |
| | RCID | string | — | scenario-driven | E157 |
| | StepID | string | — | scenario-driven | E157 |
| | ProcessJobId | string | — | scenario-driven | E40 |
| | ProcessJobCurrState | string | — | state-driven | E40 |
| | ProcessJobPrevState | string | — | state-driven | E40 |

*Subsystem-Level Parameters (physical/process):*

| Subsystem | Parameter | Type | Unit | Sim Pattern |
|---|---|---|---|---|
| **WaferLoadPort_1/2/3** | WaferPresent | bool | — | static |
| | FoupDocked | bool | — | static |
| | SlotMap | string | — | static |
| | LoadPortTransferCurrState | string | — | state-driven |
| | AccessModeCurrState | string | — | state-driven |
| **AtmosphericRobot** | RobotArm_Extend | double | mm | static |
| | RobotArm_Rotate | double | deg | static |
| | RobotArm_Z | double | mm | static |
| | WaferPresent | bool | — | static |
| | TransferCount | uint64 | count | step |
| **PreAligner** | WaferNotchAngle | double | deg | static |
| | AlignmentStatus | string | — | static |
| **DiePickAndPlace** | PickForce | double | N | static |
| | PlacementForce | double | N | static |
| | PickVacuumLevel | double | kPa | static |
| | DieThickness | double | µm | static |
| | DieSize_X | double | mm | static |
| | DieSize_Y | double | mm | static |
| | PickCycleTime | double | sec | static + noise |
| | DieShiftCompensation_X | double | µm | random walk |
| | DieShiftCompensation_Y | double | µm | random walk |
| **AlignmentSystem** | Alignment_X_Offset | double | µm | random walk |
| | Alignment_Y_Offset | double | µm | random walk |
| | Alignment_Theta_Offset | double | µrad | random walk |
| | AlignmentAccuracy | double | nm | random walk |
| | AlignmentDuration | double | sec | static + noise |
| | PatternRecognitionScore | double | % | random walk |
| **BondHead** | BondForce | double | N | sinusoidal |
| | BondForce_Setpoint | double | N | static |
| | HeadTilt_X | double | µrad | random walk |
| | HeadTilt_Y | double | µrad | random walk |
| | Z_Position | double | µm | static |
| | HeadTemperature | double | °C | sinusoidal |
| **BondStage** | Stage_X_Position | double | mm | static |
| | Stage_Y_Position | double | mm | static |
| | Stage_Theta | double | mrad | static |
| | ChuckVacuumLevel | double | kPa | static |
| | ChuckTemperature | double | °C | sinusoidal |
| | WaferWarpageCenter | double | µm | static |
| **PreBondInspection** | ParticleCount_Surface | uint32 | count | random |
| | MaxParticleSize | double | nm | random |
| | SurfaceScanArea | double | mm² | static |
| | InspectionDuration | double | sec | static |

**State Machines:**

*E164-Mandated Standard State Machines:*

| State Machine | States | Scope | E164 Source |
|---|---|---|---|
| ControlState | OFFLINE / ATTEMPTING_ONLINE / ONLINE_LOCAL / ONLINE_REMOTE | Equipment | E30 |
| ProcessingState | IDLE / SETUP / READY / EXECUTING / PAUSE | Equipment | E30 |
| ProcessJobState | QUEUED / SETTING_UP / WAIT_FOR_START / PROCESSING / PROCESS_COMPLETE / STOPPING / PAUSING / PAUSED / ABORTING / STOPPED / ABORTED | BondingModule | E40 |
| ControlJobState | QUEUED / SELECTED / WAIT_FOR_START / EXECUTING / PAUSED / COMPLETED / STOPPED / ABORTED | Equipment | E94 |
| LoadPortTransferState | OUT_OF_SERVICE / TRANSFER_BLOCKED / READY_TO_LOAD / READY_TO_UNLOAD / IN_SERVICE | WaferLoadPort | E87 |
| AccessModeState | MANUAL / AUTO | WaferLoadPort | E87 |
| ModuleProcessState | IDLE / SETUP / EXECUTING / IDLE_HOLD | EFEM, BondingModule | E157 |

*Equipment-Specific State Machines:*

| State Machine | States | Scope |
|---|---|---|
| BondCycleState | WAITING → PICKING → ALIGNING → BONDING → INSPECTING → WAITING | BondingModule |
| RobotState | IDLE → EXTENDING → RETRACTING → ROTATING → IDLE | AtmosphericRobot |

**Events:**

Events are categorized by source. State-machine-transition events follow the E164 canonical ID format `<SM>:<No>:<Source>-<Target>`.

*State Machine Transition Events (E164 format):*

| Event ID | Description |
|---|---|
| `ControlState:1:OFFLINE-ATTEMPTING_ONLINE` | Equipment going online |
| `ControlState:2:ATTEMPTING_ONLINE-ONLINE_REMOTE` | Equipment now online (remote) |
| `ControlState:3:ONLINE_REMOTE-ONLINE_LOCAL` | Switched to local control |
| `ControlState:4:ONLINE_REMOTE-OFFLINE` | Equipment going offline |
| `ProcessingState:1:IDLE-SETUP` | Processing setup started |
| `ProcessingState:2:SETUP-EXECUTING` | Processing execution started |
| `ProcessingState:3:EXECUTING-IDLE` | Processing completed |
| `ProcessJobState:1:QUEUED-SETTING_UP` | PJ setup begins |
| `ProcessJobState:2:SETTING_UP-PROCESSING` | PJ processing starts |
| `ProcessJobState:3:PROCESSING-PROCESS_COMPLETE` | PJ processing completed |
| `ProcessJobState:4:PROCESSING-ABORTING` | PJ abort initiated |
| `ProcessJobState:5:ABORTING-ABORTED` | PJ aborted |
| `ControlJobState:1:QUEUED-SELECTED` | CJ selected for execution |
| `ControlJobState:2:SELECTED-EXECUTING` | CJ execution starts |
| `ControlJobState:3:EXECUTING-COMPLETED` | CJ completed normally |
| `ControlJobState:4:EXECUTING-STOPPED` | CJ stopped by operator |
| `LoadPortTransferState:1:TRANSFER_BLOCKED-READY_TO_LOAD` | LP ready for loading |
| `LoadPortTransferState:2:READY_TO_LOAD-IN_SERVICE` | Carrier loaded, LP in service |
| `LoadPortTransferState:3:IN_SERVICE-READY_TO_UNLOAD` | LP ready for unloading |
| `ModuleProcessState:1:IDLE-SETUP` | Module entering setup |
| `ModuleProcessState:2:SETUP-EXECUTING` | Module executing process |
| `ModuleProcessState:3:EXECUTING-IDLE` | Module returned to idle |

*Equipment-Specific Simple Events:*

| Event | Trigger Condition |
|---|---|
| WaferLoaded | Wafer placed on load port |
| WaferUnloaded | Wafer removed from load port |
| DiePickComplete | Die successfully picked |
| AlignmentComplete | Alignment converged within tolerance |
| BondComplete | Bond force applied and released |
| PreBondInspectionComplete | Pre-bond surface scan finished |
| RecipeChanged | Active recipe switched |

**Exceptions:**

| Exception | Severity | Condition |
|---|---|---|
| AlignmentOutOfTolerance | Warning | AlignmentAccuracy > threshold |
| BondForceDeviation | Warning | BondForce deviates from setpoint |
| ParticleContamination | Alarm | ParticleCount_Surface > limit |
| DiePickFailure | Alarm | Die not detected after pick attempt |
| ChuckVacuumLoss | Alarm | ChuckVacuumLevel drops below threshold |
| HeadTiltExcessive | Warning | HeadTilt_X or HeadTilt_Y > limit |
| WaferTransferError | Alarm | Robot transfer failed or wafer misplaced |

**Simulation Scenarios:**

| Scenario | Description | Duration |
|---|---|---|
| NormalOperation | Steady-state C2W bonding, all parameters nominal | 60 min |
| AlignmentDrift | Gradual alignment offset drift over time | 30 min |
| ParticleEvent | Sudden particle contamination spike during bonding | 15 min |
| FullWaferBonding | Complete wafer bond cycle: load → pick N dies → align → bond → inspect → unload | 90 min |
| BondForceAnomaly | Bond force deviates from setpoint, triggering warning and compensation | 20 min |
| MultipleAlarms | Rapid succession of different alarm types | 10 min |

### 3.4.7 Configuration Schema

Equipment model and simulation behavior are defined in a YAML configuration file. The Hybrid Bonding equipment model above is the default configuration. Below is a condensed example showing the schema structure:

```yaml
equipment:
  name: "HB-C2W-9000"
  vendor: "EDA-AI-Project"
  model: "HybridBonder-C2W"
  description: "Hybrid Bonding Chip-to-Wafer Equipment Simulator"
  modules:
    - name: "EFEM"
      subsystems:
        - name: "WaferLoadPort_1"
          parameters:
            - name: "WaferPresent"
              type: "bool"
              simulation: { pattern: "static", value: true }
        - name: "AtmosphericRobot"
          parameters:
            - name: "RobotArm_Extend"
              type: "double"
              unit: "mm"
              simulation: { pattern: "static", value: 0.0 }
          state_machines:
            - name: "RobotState"
              states: ["IDLE", "EXTENDING", "RETRACTING", "ROTATING"]
              initial: "IDLE"
          events:
            - name: "WaferLoaded"
              trigger: "state_transition"
              condition: "RobotState == RETRACTING"
    - name: "BondingModule"
      subsystems:
        - name: "AlignmentSystem"
          parameters:
            - name: "AlignmentAccuracy"
              type: "double"
              unit: "nm"
              simulation:
                pattern: "random_walk"
                base: 150.0
                step_size: 5.0
                min: 50.0
                max: 500.0
          exceptions:
            - name: "AlignmentOutOfTolerance"
              severity: "WARNING"
              condition: "AlignmentAccuracy > 300"
        - name: "BondHead"
          parameters:
            - name: "BondForce"
              type: "double"
              unit: "N"
              simulation:
                pattern: "sinusoidal"
                base: 50.0
                amplitude: 2.0
                period_seconds: 30
    # ... (remaining subsystems follow the same schema)

scenarios:
  - name: "NormalOperation"
    duration_seconds: 3600
    description: "Steady-state C2W bonding, all parameters nominal"
  - name: "AlignmentDrift"
    duration_seconds: 1800
    description: "Gradual alignment offset drift"
    overrides:
      - parameter: "BondingModule.AlignmentSystem.Alignment_X_Offset"
        pattern: "drift"
        rate: 0.5  # µm per minute
```

## 3.5 Implementation Phases

**Phase 1 — Foundation:**
Proto compilation, E132 session management (establish/close/alive), E132 interface discovery, and basic equipment model loading.

**Phase 2 — Metadata Services:**
Full E125 metadata query implementation. Equipment model store populated from configuration.

**Phase 3 — Data Collection:**
E134 DCP lifecycle (define, activate, deactivate, delete). Parameter value reading. Collected data streaming.

**Phase 4 — Simulation Richness:**
Dynamic parameter simulation, event/exception generation, scenario playback, state machine transitions.
