# Part 1 — EDA Server Simulator

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - **01-eda-server-simulator.md** — Part 1: EDA Server Simulator *(this file)*
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)
> - [05-runtime-contracts.md](05-runtime-contracts.md) — Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) — Data Contract
> - [07-governance-contract.md](07-governance-contract.md) — Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) — Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) — SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) — Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) — Demo Web Applications

## 3.1 Objective

Build a software simulator in Python that implements the SEMI EDA gRPC services defined in E125, E132, and E134. The simulator emulates the behavior of a real semiconductor equipment's EDA server, enabling development and integration testing of AI clients without requiring access to physical equipment.

The simulator is the authoritative equipment-side state owner for sessions and DCPs during simulator-based tests. Its externally visible behavior follows the selected compatibility profile; simulator-only extensions are labeled and must not be treated as SEMI standard behavior by the SDK.

The simulator models a **Hybrid Bonding (Chip-to-Wafer)** equipment — a next-generation advanced packaging tool that performs direct Cu-Cu and dielectric-dielectric bonding. The simulated model focuses on two core modules: the Equipment Front-End Module (EFEM) for wafer handling and the Bonding Module for die-level chip-to-wafer bonding, providing a representative set of subsystems and parameters for validating the full EDA interface stack.

Phase 1 is intentionally smaller than the full simulator target. It implements full MVP access control, user authentication, ACL checks, and in-memory session/DCP authority, then pushes representative DCR/event/exception data to the SDK. Durable simulator persistence is represented by a reserved persistence port in Phase 1 and implemented in later phases. Historical per-phase design notes are archived under [./history/modules/simulator/](./history/modules/simulator/).

The simulator-side demo web application is a diagnostics surface over this runtime state and is designed in [11-web-demo-apps.md](11-web-demo-apps.md).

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

The `E125EquipmentMetadataManagement` gRPC servicer provides these capabilities:

- `GetEquipmentStructure`: Return the full equipment hierarchy conforming to the E120 standard. The response contains the tree rooted at the Equipment node, with child Modules (EFEM, BondingModule), their Subsystems, and leaf Components. Each node carries its `EquipmentElementId` (name + type) as defined in `semi_e120-02-1225.proto`.
- `GetParameters` / `GetStateMachines` / `GetSimpleEvents` / `GetExceptions`: Serve metadata definitions from the Equipment Model Store. Each query accepts a `Locator` that identifies the target equipment node in the hierarchy (e.g., `Equipment/BondingModule/BondHead/ForceController`).
- `GetTypeDefinitions` / `GetUnits`: Return the custom type definitions and engineering unit catalogs used by this equipment.
- Metadata revision tracking: Maintain an internal revision counter that increments on any metadata change. Support `EquipmentMetadataNotificationUsageStream` to push `MetadataRevisionChanged` notifications to subscribed clients when metadata is updated.

**Locator-Based Metadata Mounting:**

All metadata entities are associated to specific equipment nodes via the E125 Locator mechanism. The metadata mounting process works as follows:

- During initialization, the simulator reads the equipment model configuration and constructs the node tree.
- For each node, the simulator attaches the relevant metadata definitions: parameter definitions (with `ParameterType`, engineering units, value constraints, and transient nature flag), `SimpleEventType` definitions, `StateMachineType` definitions (with states and valid transitions), and `ExceptionType` definitions.
- The Locator path (e.g., `Equipment/EFEM/Aligner/RotationAxis`) uniquely identifies where each metadata entity is mounted, enabling clients to query metadata at any granularity level in the hierarchy.

#### 3.4.3.2 Authentication, Authorization, and Persistent Sessions (E132)

This module covers interface discovery, challenge-based authentication, ACL authorization, session lifecycle management, and Consumer endpoint confirmation. In production profiles, the simulator follows E132 security semantics instead of relying on a simple client-ID allow list.

**Interface Discovery (No Authentication Required):**

The `E132InterfaceDiscovery` servicer exposes the entry point used before a session exists:

- `GetInterfaces`: Returns the supported EDA interfaces (E125, E132, E134), their gRPC service endpoints, and version information without requiring an established session.

**Security Stores and Services:**

The E132 implementation separates security concerns into the following components:

| Component | Responsibility |
|---|---|
| `CredentialStore` | Persist principals, per-principal salt, password hash, hash algorithm version, password rotation timestamp, failed-attempt counters, and lockout state |
| `AclStore` | Persist roles, privileges, role assignments, and privilege assignments using the E132 `PrincipalType`, `RoleType`, `RoleAssignmentType`, and `PrivilegeAssignmentType` structures |
| `AuthService` | Implements `GetEquipmentInformation`, `GetNewSalt`, `ChangeACLPassword`, and `EstablishSession` challenge validation |
| `AuthorizationService` | Enforces per-RPC privilege requirements and creates `UnauthorizedOperationType` responses |
| `SessionRegistry` | Maintains active, disconnected, frozen/restored, and closing session records |
| `AuditLogger` | Writes append-only audit records for authentication, authorization, ACL changes, session lifecycle, DCP mutations, and security configuration changes |

Security stores are durable by design. SQLite is the default production backend for the simulator; file-backed YAML remains useful for local fixtures, but is not used for mutable production ACL state.

**Authentication Flow:**

1. The SDK calls `GetEquipmentInformation(equipment_id, client_id)`.
2. The simulator checks that the equipment ID is known and that the client ID resolves to a configured principal.
3. The response includes a per-request `challenge_token` and the principal's current salt. Challenge tokens are random, single-use, short-lived, and kept server-side until they are consumed or expire.
4. The SDK computes `challenge_password_hash` from the configured hash algorithm, returned salt, challenge token, and credential provider secret. The default derives `password_hash` with PBKDF2-HMAC-SHA-256/100000 and binds the challenge with HMAC-SHA-256.
5. The SDK calls `EstablishSession` with `client_id`, `challenge_password_hash`, operational/notification destinations, and endpoint information.
6. The simulator verifies the challenge token, password hash, client lockout state, session limit policy, endpoint validity, and destination validity.
7. If validation succeeds, the new session records the authenticated principal, resolved roles, effective privileges, endpoint, destinations, and authentication method.
8. If validation fails, the response carries the appropriate E132 `ErrorType` or `UnauthorizedOperationType`; failed-attempt counters and audit records are updated when applicable.

Hash algorithm names, iteration/work factor, challenge TTL, failed-attempt thresholds, and lockout durations are configuration-driven and versioned, so credential migration does not force all clients to rotate at the same time. Legacy `e132-sha256-v1` challenge handling is available only for explicitly configured compatibility paths.

**Authorization Model:**

Any RPC that exposes protected data or changes equipment state is checked against the privilege matrix before processing. If the authenticated principal lacks permission, the simulator returns `UnauthorizedOperationType` with the missing privilege IDs.

Minimum privilege IDs:

| Privilege | Applies To |
|---|---|
| `session.establish` | `EstablishSession` |
| `session.close.self` | Closing the caller's own session |
| `session.close.any` | Closing another client's session |
| `session.endpoint.change` | `InitiateChangeSessionEndpoint` |
| `metadata.read` | E125 metadata queries |
| `metadata.subscribe` | E125 metadata notification streams |
| `data.read.current` | `GetParameterValues`, `GetCurrentSetExceptions`, `GetCurrentDateTime` |
| `dcp.define` | `DefinePlan` |
| `dcp.activate` | `ActivatePlan` |
| `dcp.deactivate` | `DeactivatePlan` |
| `dcp.delete` | `DeletePlan` |
| `dcp.read` | `GetDefinedPlanIds`, `GetPlanDefinition`, `GetActivePlanIds`, `GetCurrentPerformanceStatus` |
| `objtype.read` | `GetObjTypeInstanceIds`, `GetObjTypeAttributes` |
| `security.read` | `GetDefinedPrivileges`, `GetACL`, `GetActiveSessions`, `GetMaxSessions`, `GetSessionPingSettings` |
| `security.admin` | `AddACLEntry`, `DeleteACLEntry`, `SetMaxSessions`, `SetSessionPingSettings` |
| `security.password.change.self` | `ChangeACLPassword` for the caller's own principal |
| `security.password.change.any` | Administrative password reset for another principal, if supported |

The default bootstrap configuration creates one emergency admin principal, disabled by default, plus one operator role. Bootstrap credentials are rotated before the simulator accepts non-local connections.

**Session State Machine:**

The `E132SessionManagement` servicer owns the full session lifecycle:

- `EstablishSession`: Accepts session requests from clients, validates the challenge password hash, verifies `session.establish`, checks endpoint and destination settings, enforces maximum session policy, creates a unique `SessionId`, records the client's endpoint information, and transitions the session to the `Established` state.
- `CloseSession`: Gracefully terminate a session, releasing associated resources and removing the session from the active session registry.
- `IsEquipmentServerAlive`: Respond to heartbeat checks, confirming that the simulator is operational.
- `GetEquipmentInformation`: Return equipment identity and capability information for the current session.
- `SessionUsageStream`: Maintain a bidirectional streaming RPC for session-level ping/pong keepalive and asynchronous session notifications. The simulator validates session metadata on stream creation, monitors stream health, and marks sessions as disconnected if the stream breaks.

**ACL and Security Administration:**

The `E132SecurityAdmin` servicer exposes ACL and security administration:

- `GetDefinedPrivileges`: Return the configured privilege catalog.
- `GetACL`: Return principal, role, role-assignment, and privilege-assignment entries for callers with `security.read`.
- `AddACLEntry`: Add role assignments or privilege assignments for callers with `security.admin`; reject unrecognized privileges via `UnrecognizedPrivilegeType`.
- `DeleteACLEntry`: Delete role or privilege assignments for callers with `security.admin`; prevent deleting the last active admin path unless an explicit break-glass override is configured.
- `GetActiveSessions`: Return active session records for callers with `security.read`.
- `SetMaxSessions` / `GetMaxSessions`: Manage global and optional per-principal session limits.
- `SetSessionPingSettings` / `GetSessionPingSettings`: Manage keepalive policy.
- `GetNewSalt`: Return a new salt for password rotation or credential provisioning.
- `ChangeACLPassword`: Rotate the caller's ACL password after authorization; write `AclPasswordChangedNotificationType` to affected session streams.

SecurityAdmin mutations are audited with before/after summaries and the authenticated principal ID. Audit records never store plaintext passwords or full password hashes.

**Transport Security:**

Production profiles use mTLS for inbound simulator gRPC services and outbound Consumer connections. Client certificates are validated against configured CA roots; subject/SAN values are matched against principal or endpoint policy, and certificate expiration is exported as a metric. Insecure gRPC is available only when `security.profile: local_dev` is explicitly set.

**gRPC Metadata Requirements:**

Session-bound unary and streaming RPCs carry session metadata. The simulator validates the session ID or session ID hash, according to the proto usage pattern, before authorization checks. Missing, expired, frozen, or unrecognized sessions are reported through the standard E132/E125/E134 error field for the target RPC.

**Persistent Storage for Session Recovery:**

- Use non-volatile storage, with SQLite as the default production backend.
- Persist ACL entries, credential metadata, active session records, DCP definitions, active DCP state, metadata revision, performance state, pending notifications, and buffered delivery records.
- On simulator restart, reload persisted records and mark previously active sessions as frozen/disconnected until the client re-establishes the `SessionUsageStream` or opens a new session.
- Persisted session data includes: session ID, client identity, authenticated principal, effective roles/privileges, client endpoint, session state, creation timestamp, last ping timestamp, and associated DCP references.

Session persistence and recovery semantics must satisfy [05-runtime-contracts.md §7.3](05-runtime-contracts.md#73-session-contract). On restart, the simulator must expose enough state for the SDK to reconcile projections before write operations resume.

**Orphan Session Detection and Cleanup:**

When a client (SDK/Consumer) restarts without closing its session, the simulator treats the old session as an orphan and cleans it up deterministically:

- `SessionUsageStream` health is monitored per session. If the stream breaks and no ping is received within the configured timeout (default: 3× ping interval), the session is marked `Disconnected`.
- A `Disconnected` session enters a grace period (configurable, default: 60 seconds). During this period, the client may reconnect and re-establish the `SessionUsageStream` under the same session ID to resume operations.
- If the grace period expires without reconnection, the orphan session is closed: associated DCPs targeting the disconnected client/consumer are deactivated, consumer push channels are closed, and the session record is removed from memory and persistent storage.
- When a client establishes a **new** session from the same client identity while an old session still exists (common after SDK restart), the old session is closed before the new one is accepted. This prevents repeated restarts from accumulating stale sessions.

**Consumer Reconnection Verification:**

When a Consumer endpoint becomes unreachable (stream break or failed `ConfirmConnection` during reconnect), the simulator follows the recovery path below:

- Active DCPs targeting that Consumer move to a suspended state: sampling continues internally, while delivery is paused and buffered up to a configurable limit.
- `ConfirmConnection` is retried with exponential backoff.
- If `ConfirmConnection` succeeds after the Consumer restarts, data push streams are re-established and buffered data is delivered.
- If the Consumer remains unreachable after the maximum retry window (configurable, default: 5 minutes), the affected DCPs are deactivated and a `dcp_deactivation_notification` with reason `consumer_unreachable` is sent to the client via the `DataCollectionNotificationUsageStream`.
- Buffered operational data is persisted with a monotonic per-plan sequence number. Replay preserves order per plan and marks records as replayed so the Consumer can suppress duplicates.
- If the buffer reaches its configured durable capacity, the plan's overflow policy is applied: `deactivate_plan`, `drop_oldest`, or `drop_newest`. Dropped data is counted, audited, and announced through a notification with a data-quality reason.

**Connection Confirmation to Consumer:**

- When the E132 session routes operational or notification messages to a Consumer, the Consumer endpoint is verified before the simulator depends on that route.
- The simulator acts as an outbound gRPC client and calls `ConfirmConnection` on the Consumer endpoint as a reachability check. The SEMI E132.2 `ConfirmConnectionRequestType` and `ConfirmConnectionResponseType` are empty messages, so identity is not inferred from payload fields.
- Production profiles require mTLS for Consumer connections. Equipment identity is validated from the TLS channel and matched to the endpoint recorded in the active session registry. Follow-up Consumer streams are checked against the same channel identity and session routing state.

#### 3.4.3.3 Data Collection Plan (DCP) Scheduling (E134)

This module manages the Data Collection Plan lifecycle and the internal trigger engine that starts and stops sampling.

**DCP Lifecycle State Model:**

A DCP moves through the following simulator-managed states:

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

The SDK projection model for these states is defined in [05-runtime-contracts.md §7.4](05-runtime-contracts.md#74-dcp-state-contract). The simulator remains authoritative; the SDK projection becomes `UNKNOWN` after notification gaps, mutation timeouts, or conflicting observations until reconciliation completes.

**DCP Management Interface:**

The `E134DataCollectionManagement` servicer provides the following operations:

- `DefinePlan`: Accepts a standard E134 `DataCollectionPlanType` from the client. The definition includes a unique plan name, optional plan ID, buffer time, persistence flag, description, and repeated request definitions (`EventRequest`, `ExceptionRequest`, `TraceRequest`, and when supported cached-data requests). It does not contain delivery destination; operational and notification routing is selected by the E132 session destinations. Referenced parameters must exist in the Equipment Model Store and Locators/source IDs must resolve to valid equipment nodes.
- `ActivatePlan`: Transitions a defined DCP to the active state. This hands the plan off to the internal trigger engine, which begins monitoring trigger conditions and scheduling data samples. If the active E132 session routes data to a Consumer, the Consumer route must be reachable before activation is treated as complete.
- `DeactivatePlan`: Stop an active DCP. The trigger engine ceases sampling for this plan, but the plan definition is retained and can be reactivated.
- `DeletePlan`: Removes a DCP definition entirely. Active plans are deactivated before deletion.
- `GetDefinedPlanIds` / `GetPlanDefinition` / `GetActivePlanIds` / `GetCurrentPerformanceStatus`: Query plan definitions, active plan IDs, and current DCP performance status.
- `GetParameterValues`: Return the current simulated values for a set of parameters, independent of any active DCP. This provides on-demand point-in-time reads.
- `GetObjTypeInstanceIds`: Return the instance IDs for a given SEMI object type within the equipment hierarchy.

**DCP Authorization and Quotas:**

DCP operations are controlled by both ACL privileges and resource quotas:

- `DefinePlan` requires `dcp.define`; `ActivatePlan` requires `dcp.activate`; `DeactivatePlan` requires `dcp.deactivate`; `DeletePlan` requires `dcp.delete`; read-only DCP inspection requires `dcp.read`.
- Quotas may be global, per principal, per role, or per session.
- Quota dimensions include maximum defined plans, maximum active plans, maximum parameters per plan, minimum sampling interval, maximum aggregate samples per second, maximum durable buffer size, and maximum Consumer reconnect window. Destination policy is enforced at the E132 session routing layer, not inside the E134 plan definition.
- Plan validation rejects over-quota requests with an E134 `ErrorType` or `UnauthorizedOperationType`, depending on whether the failure comes from resource policy or privilege policy.
- All successful and rejected DCP mutation attempts are audited.

**Trigger Engine:**

The trigger engine schedules sampling work for active DCPs:

- **Time-Frequency Triggers**: Support periodic sampling at configurable intervals (e.g., every 100ms, 1s, 10s). The engine uses an internal timer/scheduler to invoke the sampling routine at each interval tick. Collected values are timestamped and assembled into data reports.
- **Event-Based Triggers**: Support activation and deactivation of sampling based on simulated equipment events. For example, a DCP can be configured to begin sampling when a `ProcessStarted` event fires and stop when a `ProcessCompleted` event fires. The trigger engine subscribes to the simulation engine's event bus to receive these signals.
- **Composite Triggers**: Support combining time and event triggers — e.g., sample at 500ms intervals, but only while the equipment state machine is in the `Processing` state.
- The trigger engine maintains a per-DCP scheduling context that tracks: current trigger state (armed/active/stopped), accumulated sample buffer, and sample count. Output routing is resolved from the owning session's E132 operational and notification destinations.

**DCP Notification Types (E134 §DataCollectionNotificationUsageStream):**

DCP lifecycle notifications are pushed through bidirectional notification streams. The supported E134 notification types are:

| Notification | Trigger | Content |
|---|---|---|
| `dcp_defined_notification` | `DefinePlan` succeeds | Plan ID, definition timestamp |
| `dcp_activation_notification` | `ActivatePlan` succeeds | Plan ID, activation timestamp, activated parameters |
| `dcp_deactivation_notification` | `DeactivatePlan` called or plan completes | Plan ID, deactivation timestamp, reason |
| `dcp_deleted_notification` | `DeletePlan` succeeds | Plan ID |
| `dcp_hibernation_notification` | System performance drops below threshold | List of hibernated plan IDs with hibernation timestamps |
| `performance_warning_notification` | Performance threshold crossed (degraded) | `PerformanceStatusType`: timestamp, threshold flag, active plans, active jobs, affected systems |
| `performance_restored_notification` | Performance returns to acceptable level | `PerformanceStatusType`: same structure as warning |

Notifications are pushed through `DataCollectionNotificationUsageStream` (to Client) and `ConsumerDataCollectionNotificationUsageStream` (to Consumer), depending on the owning E132 session's notification destination.

**Performance Status Monitoring:**

The `GetCurrentPerformanceStatus` RPC returns a `PerformanceStatusType` that includes:

- `time_last_evaluated`: Timestamp of the last performance evaluation.
- `is_below_threshold`: Whether performance is currently degraded.
- `active_plans`: List of currently active DCPs.
- `active_jobs`: List of active process/control jobs affecting performance.
- `affected_systems`: List of equipment subsystems under performance stress.

The simulator maintains an internal performance model that can be driven by scenarios (e.g., too many active DCPs, high-frequency sampling causing resource contention) to trigger performance warnings and DCP hibernation.

**Operational Data Record Identity:**

Every generated DCR and notification carries enough identity for durable replay and duplicate suppression:

- `equipment_id`
- `session_id_hash` when applicable
- `plan_id`
- `report_id` or notification ID
- monotonic `sequence_number` per plan/stream
- equipment timestamp
- simulator send timestamp
- data quality marker: `good`, `late`, `replayed`, `dropped_before_delivery`, `simulated`, or `estimated`

#### 3.4.3.4 Operational Message Push

This module delivers collected data reports either to the Client that owns the session or to a designated external Consumer.

**Bidirectional Stream Push to Client:**

- When the owning E132 session's operational destination is the Client, the simulator pushes `NewData` operational messages through the `DataCollectionUsageStream` bidirectional streaming RPC.
- The `DataCollectionUsageStream` is established by the Client as part of the E134 service. The simulator writes `NewData` messages asynchronously into this stream whenever the trigger engine produces a completed data report for a Client-targeted DCP.
- Each `NewData` message contains: the DCP identifier, a timestamp, and the collected parameter values formatted as `DataCollectionReport` per E134 definitions.
- Stream backpressure is handled explicitly: if the Client is slow to consume messages, the simulator buffers up to a configurable limit and logs warnings as the buffer fills.

**Active Connection to Consumer:**

- When the owning E132 session's operational destination is a Consumer, the simulator operates as a gRPC client connecting outbound to the Consumer's endpoint.
- On DCP activation (after successful `ConfirmConnection`), the simulator establishes a persistent gRPC channel to the Consumer and pushes `NewData` messages directly to the Consumer's data ingestion RPC.
- The Consumer connection lifecycle covers channel establishment on DCP activation, periodic health checks, exponential-backoff reconnects after transient failures, and channel closure on DCP deactivation.
- If the Consumer becomes permanently unreachable, the simulator transitions the affected DCP to an error state and notifies the Client via the `DataCollectionUsageStream`.

**Observability:**

The simulator exposes production metrics and health status for:

- active sessions by state and principal
- authentication successes/failures/lockouts
- authorization denials by privilege
- active and hibernated DCP count
- DCR generation rate and delivery rate
- stream reconnect count and reconnect duration
- durable buffer depth and dropped record count
- pending notification count
- SQLite persistence errors
- TLS certificate expiration and handshake failures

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
| E157 (MPT) | Module | ModuleProcessState SM, EfemRcid/BmRcid, EfemStepId/BmStepId | EFEM, BondingModule |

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
| **EFEM** | EfemModuleProcessCurrState | string | — | state-driven | E157 |
| | EfemRcid | string | — | scenario-driven | E157 |
| | EfemStepId | string | — | scenario-driven | E157 |
| **BondingModule** | BmModuleProcessCurrState | string | — | state-driven | E157 |
| | BmRcid | string | — | scenario-driven | E157 |
| | BmStepId | string | — | scenario-driven | E157 |
| | BmProcessJobId | string | — | scenario-driven | E40 |
| | BmProcessJobCurrState | string | — | state-driven | E40 |
| | BmProcessJobPrevState | string | — | state-driven | E40 |

*Subsystem-Level Parameters (physical/process):*

> **Note:** Parameter names in the simulator use globally unique prefixed identifiers
> suitable for flat DCP parameter lists (e.g. `Lp1WaferPresent` instead of scope-relative `WaferPresent`).
> The table below shows the actual simulator parameter IDs.

| Subsystem | Parameter | Type | Unit | Sim Pattern |
|---|---|---|---|---|
| **WaferLoadPort_1/2/3** | Lp1WaferPresent / Lp2WaferPresent / Lp3WaferPresent | bool | — | static |
| | Lp1FoupDocked / Lp2FoupDocked / Lp3FoupDocked | bool | — | static |
| | Lp1SlotMap / Lp2SlotMap / Lp3SlotMap | string | — | static |
| | Lp1LoadPortTransferCurrState / Lp2… / Lp3… | string | — | state-driven |
| | Lp1AccessModeCurrState / Lp2… / Lp3… | string | — | state-driven |
| **AtmosphericRobot** | RobotArmExtend | double | mm | static |
| | RobotArmRotate | double | deg | static |
| | RobotArmZ | double | mm | static |
| | RobotWaferPresent | bool | — | static |
| | RobotTransferCount | uint64 | count | step |
| **PreAligner** | PreAligner_WaferNotchAngle | double | deg | static |
| | PreAligner_AlignmentStatus | string | — | static |
| **DiePickAndPlace** | PickForce | double | N | static |
| | PlacementForce | double | N | static |
| | PickVacuumLevel | double | kPa | static |
| | DieThickness | double | µm | static |
| | DieSizeX | double | mm | static |
| | DieSizeY | double | mm | static |
| | PickCycleTime | double | sec | static + noise |
| | DieShiftCompensationX | double | µm | random walk |
| | DieShiftCompensationY | double | µm | random walk |
| **AlignmentSystem** | AlignmentXOffset | double | µm | random walk |
| | AlignmentYOffset | double | µm | random walk |
| | AlignmentThetaOffset | double | µrad | random walk |
| | AlignmentAccuracy | double | nm | random walk |
| | AlignmentDuration | double | sec | static + noise |
| | PatternRecognitionScore | double | % | random walk |
| **BondHead** | BondForce | double | N | sinusoidal |
| | BondForce_Setpoint | double | N | static |
| | HeadTilt_X | double | µrad | random walk |
| | HeadTilt_Y | double | µrad | random walk |
| | BondHeadZPosition | double | µm | static |
| | HeadTemperature | double | °C | sinusoidal |
| **BondStage** | StageXPosition | double | mm | static |
| | StageYPosition | double | mm | static |
| | StageTheta | double | mrad | static |
| | ChuckVacuumLevel | double | kPa | static |
| | ChuckTemperature | double | °C | sinusoidal |
| | WaferWarpageCenter | double | µm | static |
| **PreBondInspection** | ParticleCountSurface | uint32 | count | random |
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
| ParticleContamination | Alarm | ParticleCountSurface > limit |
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
            - name: "Lp1WaferPresent"
              type: "bool"
              simulation: { pattern: "static", value: true }
        - name: "AtmosphericRobot"
          parameters:
            - name: "RobotArmExtend"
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
      - parameter: "AlignmentXOffset"
        pattern: "drift"
        rate: 0.5  # µm per minute
```

## 3.5 Implementation Phases

**Phase 1 — Smallest Simulator MVP:**
Proto compilation, static Hybrid Bonding equipment model, E132 interface discovery, user authentication, ACL authorization, in-memory session registry, in-memory DCP registry, representative DCR/event/exception generation, push to SDK Consumer, and a reserved `SimulatorPersistencePort` with in-memory/no-op implementation.

**Phase 2 — Durable Security and Metadata Baseline:**
Full E125 metadata query implementation with `metadata.read` / `metadata.subscribe` authorization. Equipment model store populated from configuration, metadata revision persistence, SQLite-backed ACL/credential/session/DCP storage, and audit records.

**Phase 3 — Data Collection Reliability:**
E134 DCP lifecycle hardening, DCP authorization, quota enforcement, parameter value reading, collected data streaming, DCP notification streams, durable buffering, replay, Consumer mTLS verification, and reconciliation behavior required by the runtime contract.

**Phase 4 — Simulation Richness:**
Dynamic parameter simulation, event/exception generation, scenario playback, state machine transitions, manufacturing context, data quality markers, and performance degradation/hibernation scenarios.
