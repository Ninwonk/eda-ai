# Part 2 — Python EDA SDK Reference Implementation (`sdks/python/`)

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - **02-eda-sdk.md** — Part 2: Python SDK Reference Implementation *(this file)*
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) — Part 4: AI Agent Framework (Conceptual)
> - [05-runtime-contracts.md](05-runtime-contracts.md) — Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) — Data Contract
> - [07-governance-contract.md](07-governance-contract.md) — Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) — Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) — SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) — Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) — Demo Web Applications

## 4.1 Objective

Build the first **Python reference implementation** of the language-neutral EDA SDK contract defined in [10-sdk-contract.md](10-sdk-contract.md). The Python package packages EDA Client, Consumer, governance facade, and data history behavior into a standalone library, without coupling it to any upper-layer protocol.

Phase 1 deliberately limits SDK storage to an in-memory history store. SDK-side durable persistence remains part of the target architecture, but the first MVP only defines the persistence port and ships an in-memory implementation. Historical per-phase design notes are archived under [./history/modules/sdk-python/](./history/modules/sdk-python/).

This boundary keeps the integration model simple:

- MCP, REST, CLI, and direct Python callers reuse the same Python SDK implementation.
- Adding a new protocol surface, such as a REST API or LangChain tool wrapper, means writing a thin adapter rather than reimplementing EDA interactions.
- The `agent/` module in Part 4 can import `eda-sdk` directly when protocol overhead is not needed.
- Future C# and C++ SDKs implement the same contract instead of copying Python internals.

Production-facing adapters call `GovernedEdaService`, a policy-enforcing wrapper around `EdaService`, instead of duplicating policy logic in each adapter. The pure `EdaService` remains the protocol-agnostic EDA domain facade.

The SDK-side demo web application is a thin web adapter over the SDK facade for simulator connection, DCP operations, DCR display, and in-memory history query. Its design is defined in [11-web-demo-apps.md](11-web-demo-apps.md).

## 4.2 Technology Stack

| Component | Python Reference Choice | Rationale |
|---|---|---|
| Language | Python 3.11+ | Consistent with Part 1; strong async/gRPC support |
| gRPC | `grpcio` | Matches the EDA proto definitions |
| Phase 1 History Store | In-memory implementation of `SdkPersistencePort` | Keeps the first MVP small while preserving the future storage boundary |
| Target Time-Series DB | InfluxDB 2.x + `influxdb-client` | Planned durable query backend behind `SdkPersistencePort`; not part of Phase 1 |
| Data Models | `dataclasses` or `pydantic` | Typed, serializable domain objects independent of protobuf |
| Credential Store | Vault/env/file provider abstraction | Keeps passwords, tokens, and certificate references out of business logic |
| Target Durable Queue | SQLite-backed write/replay queue | Planned durable ingestion boundary for later phases; not part of Phase 1 |

C# and C++ implementations are peer SDKs under the language-neutral contract. They should use native gRPC, async, TLS, storage, and type-system patterns for their ecosystems.

## 4.3 Architecture

### 4.3.1 Layered Architecture Overview

The system uses a three-layer structure. The Python SDK reference implementation sits in the middle for the initial product path; future C# and C++ SDKs occupy the same contract layer for their runtimes:

```
┌──────────────────────────────────────────────────────────────────┐
│                        Adapter Layer                             │
│                                                                  │
│  ┌───────────────┐  ┌──────────────┐  ┌────────────────────────┐ │
│  │  MCP Adapter  │  │  REST Adapter│  │  Agent Tool Wrappers   │ │
│  │  (mcp-server/)│  │  (future)    │  │  (agent/tools/)        │ │
│  └──────┬────────┘  └──────┬───────┘  └──────────┬─────────────┘ │
└─────────┼──────────────────┼────────────────────┼────────────────┘
          │                  │                    │
          ▼                  ▼                    ▼
┌──────────────────────────────────────────────────────────────────┐
│                Governance Facade (production)                    │
│  GovernedEdaService: policy, approval, rate limit, audit         │
└──────────────────────────────┬───────────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────────┐
│               Python EDA SDK Reference (sdks/python/)            │
│                                                                  │
│  ┌───────────────────────────────────────────────────┐           │
│  │               Service Façade                      │           │
│  │   High-level async Python API                     │           │
│  │   (connect, get_structure, define_plan,           │           │
│  │    query_collected_data, ...)                     │           │
│  └──────────┬───────────────────────┬────────────────┘           │
│             │                       │                            │
│  ┌──────────┴──────────┐  ┌─────────┴──────────────┐             │
│  │   EDA Client        │  │   EDA Consumer         │             │
│  │   (gRPC client)     │  │   (gRPC server)        │             │
│  │   - E132 Session    │  │   - E134 Consumer      │             │
│  │   - E125 Metadata   │  │   - E132 Consumer      │             │
│  │   - E134 DCP Mgmt   │  │   - E125 Consumer      │             │
│  └──────────┬──────────┘  └─────────┬──────────────┘             │
│             │                       │                            │
│             │    ┌──────────────────┘                            │
│             │    │                                               │
│  ┌──────────┴────┴──────────────┐                                │
│  │ SDK Persistence Port         │                                │
│  │ Phase 1 memory; target durable│                                │
│  └──────────────────────────────┘                                │
│                                                                  │
│  ┌──────────────────────────────┐                                │
│  │         Data Models          │─── gRPC ──────► EDA Equipment  │
│  │  (domain objects, transforms)│                (or Simulator)  │
│  └──────────────────────────────┘                                │
└──────────────────────────────────────────────────────────────────┘
```

### 4.3.2 Key Design Principles

- **Implements the language-neutral SDK contract**: Public methods follow [10-sdk-contract.md](10-sdk-contract.md), while Python exposes them as async functions returning typed dataclass/pydantic objects.
- **Protobuf isolation**: Protobuf message construction/parsing is encapsulated inside the SDK. Adapters and external callers never touch `_pb2` modules directly.
- **Adapter is a mapping layer**: Each adapter maps its protocol request format (MCP tool call, HTTP request, function call) to an SDK method, then maps SDK return objects back to that protocol's response format.
- **Configuration injection**: The SDK accepts a configuration dict/object at initialization. Adapters load their own protocol-specific config and pass the SDK portion through.
- **Contract-driven runtime behavior**: Session recovery, DCP projection, Consumer stream recovery, ingestion acknowledgements, ordering, and replay follow [05-runtime-contracts.md](05-runtime-contracts.md).
- **Storage implementation is not the public contract**: Query APIs return SDK domain records governed by [06-data-contract.md](06-data-contract.md). Phase 1 serves them from memory; later phases can use SQLite/InfluxDB behind the same persistence port.
- **Compatibility is explicit**: Each equipment connection selects a profile from [08-compatibility-profile.md](08-compatibility-profile.md) so simulator extensions and vendor behavior do not become implicit SDK assumptions.

## 4.4 Service Facade API

The Python SDK's public interface is a single `EdaService` class that provides high-level async methods. All methods return plain Python objects (dataclasses or pydantic models), not protobuf messages.

For production AI-facing callers, the public entry point is `GovernedEdaService`. It exposes the same domain operations but evaluates the shared governance contract before forwarding allowed calls to `EdaService`.

### 4.4.1 Connection & Session Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `connect(equipment_name)` | equipment name or config | `SessionInfo` | Establish authenticated E132 session, start Consumer, confirm connection |
| `disconnect(equipment_name)` | equipment name | `None` | Close session, stop Consumer streams for this equipment |
| `health_check(equipment_name)` | equipment name | `HealthStatus` | Call `IsEquipmentServerAlive` |
| `get_equipment_info(equipment_name)` | equipment name | `EquipmentInfo` | Equipment identification details |
| `discover_interfaces(equipment_name)` | equipment name | `list[InterfaceInfo]` | Supported EDA interfaces |
| `list_connections()` | — | `list[ConnectionStatus]` | All configured equipment and their status |
| `rotate_acl_password(equipment_name, credential_ref)` | equipment name + new credential reference | `None` | Call `ChangeACLPassword` using configured credential provider |

### 4.4.2 Metadata Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `get_equipment_structure(equipment_name)` | equipment name | `EquipmentNode` (tree) | Full E120 hierarchy |
| `get_node_descriptions(equipment_name, locators)` | equipment name, locator paths | `list[NodeDescription]` | Descriptions for specific nodes |
| `get_parameters(equipment_name, locator?)` | equipment name, optional locator | `list[ParameterDef]` | Parameter definitions |
| `get_state_machines(equipment_name, locator?)` | equipment name, optional locator | `list[StateMachineDef]` | State machine definitions |
| `get_events(equipment_name, locator?)` | equipment name, optional locator | `list[EventDef]` | Event definitions |
| `get_exceptions(equipment_name, locator?)` | equipment name, optional locator | `list[ExceptionDef]` | Exception definitions |
| `get_type_definitions(equipment_name)` | equipment name | `list[TypeDef]` | Custom type definitions |
| `get_units(equipment_name)` | equipment name | `list[UnitDef]` | Unit definitions |

### 4.4.3 Data Collection Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `read_parameters(equipment_name, param_names)` | equipment name, parameter names | `list[ParameterValue]` | Current parameter values |
| `define_plan(equipment_name, plan_def)` | equipment name, plan definition | `PlanId` | Define a new DCP |
| `activate_plan(equipment_name, plan_id)` | equipment name, plan ID | `PlanStatus` | Activate a DCP |
| `deactivate_plan(equipment_name, plan_id)` | equipment name, plan ID | `PlanStatus` | Deactivate a DCP |
| `delete_plan(equipment_name, plan_id)` | equipment name, plan ID | `None` | Delete a DCP |
| `list_defined_plans(equipment_name)` | equipment name | `list[PlanId]` | All defined plan IDs |
| `list_active_plans(equipment_name)` | equipment name | `list[PlanId]` | All active plan IDs |
| `get_plan_definition(equipment_name, plan_id)` | equipment name, plan ID | `PlanDefinition` | Full plan details |
| `get_current_performance_status(equipment_name)` | equipment name | `PerformanceStatus` | DCP performance status: threshold flag, active plans, active jobs, affected systems |
| `get_current_exceptions(equipment_name)` | equipment name | `list[ExceptionInstance]` | Currently set exceptions |
| `get_equipment_time(equipment_name)` | equipment name | `datetime` | Equipment clock |

### 4.4.4 Data Query Operations

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `query_collected_data(equipment_name, plan_id?, time_range?, param_names?)` | equipment name + filters | `list[DataRecord]` | Query historical DCRs from the configured SDK history store |
| `query_events(equipment_name, time_range?, event_type?)` | equipment name + filters | `list[EventRecord]` | Query historical events from the configured SDK history store |
| `query_exceptions(equipment_name, time_range?, severity?)` | equipment name + filters | `list[ExceptionRecord]` | Query historical exceptions from the configured SDK history store |
| `query_notifications(equipment_name, time_range?, type?)` | equipment name + filters | `list[NotificationRecord]` | Query historical notifications from the configured SDK history store |
| `get_consumer_status(equipment_name?)` | optional equipment name | `ConsumerStatus` | Store depth, stream health, message rates |

## 4.5 EDA Client Module

The Client module manages outbound gRPC connections to equipment EDA servers. It is internal to the SDK — the Service Facade delegates to it, but adapters never call it directly.

**Responsibilities:**

- Maintain a connection registry mapping equipment names to gRPC channels and session state.
- Implement E132 session lifecycle: challenge authentication, establish, keepalive (SessionUsageStream ping), close, reconnect on failure.
- Load client credentials and TLS material through provider interfaces.
- Implement E125 metadata queries: translate Facade calls into protobuf requests, parse responses into domain objects.
- Implement E134 DCP management: plan CRUD, parameter reads.
- Handle gRPC errors and translate them into typed SDK exceptions (`EdaSessionError`, `EdaTimeoutError`, etc.).

**Credential and Authentication Flow:**

Callers do not pass plaintext credentials through tool arguments. Credentials are resolved from configuration:

| Config Item | Purpose |
|---|---|
| `client_id` | E132 principal/client identity |
| `equipment_id` | Expected equipment identity |
| `credential_provider` | `env`, `file`, `vault`, or custom provider |
| `credential_ref` | Provider-specific reference to the ACL password/secret |
| `hash_algorithm` | Algorithm and version used to compute E132 password/challenge hashes; defaults to `pbkdf2-hmac-sha256-100000` |
| `tls_profile` | CA bundle, client certificate, client key, server name, and mTLS policy |

`connect()` runs the E132 challenge sequence:

1. Call `GetEquipmentInformation(equipment_id, client_id)`.
2. Resolve the ACL password through the credential provider.
3. Compute `challenge_password_hash` from the returned salt, challenge token, password, and configured algorithm. The default derives `password_hash` with PBKDF2-HMAC-SHA-256/100000 and then computes `HMAC-SHA-256(password_hash, challenge_token)`.
4. Call `EstablishSession` with the computed challenge hash and destination settings.
5. Store the returned session ID in memory and attach `sessionidhash` and `clientidhash` metadata to all session-bound unary and streaming RPCs.
6. Start `SessionUsageStream` and Consumer services.

Authentication failures map to typed exceptions such as `EdaAuthenticationError`, `EdaAuthorizationError`, `EdaCredentialExpiredError`, and `EdaAccountLockedError` when the returned error information supports that distinction.

**Secure Transport:**

Production SDK profiles use mTLS by default. The SDK validates the equipment server certificate chain, expected server name/SAN, certificate expiry, and configured CA roots. Consumer gRPC endpoints also support mTLS so equipment can authenticate the SDK's Consumer endpoint during `ConfirmConnection` reachability checks and stream establishment. Because E132.2 `ConfirmConnection` messages are empty, identity validation comes from the TLS channel and local connection registry, not from request payload fields. Insecure transport is limited to an explicit `local_dev` profile.

**Multi-Equipment Support:**

- The Client module holds one `EquipmentConnection` per configured equipment, each with its own gRPC channel and session.
- All Facade methods accept `equipment_name` as the first parameter. If omitted and only one equipment is connected, it is used as default; if multiple are connected, an `AmbiguousEquipmentError` is raised.
- Equipment connections can be added/removed at runtime via `connect()` / `disconnect()`.

**Session Lifecycle:**

1. **Auto-connect on first call**: If no session exists for the target equipment when a Facade method is called, automatically establish one.
2. **Connection confirmation**: After session establishment, if a Consumer endpoint is configured, the equipment calls `ConfirmConnection` on the Consumer.
3. **Session keep-alive**: Background task maintains `SessionUsageStream` ping per connection.
4. **Reconnection**: Detect lost connections and re-establish sessions automatically with exponential backoff.
5. **Graceful shutdown**: Close all sessions and channels on SDK shutdown.

Session state and reconnection behavior are governed by [05-runtime-contracts.md §7.3](05-runtime-contracts.md#73-session-contract). After reconnect, the SDK reconciles DCP projections before allowing write operations for the affected equipment.

**Reconnection Strategy (Equipment Restart):**

When `SessionUsageStream` breaks because of equipment restart or network failure, the SDK reconnects as follows:

1. The SDK attempts to re-establish the gRPC channel with exponential backoff.
2. Once the channel is restored, the SDK first checks whether the prior session can be safely resumed according to the configured equipment profile. If not, it calls `EstablishSession` to create a new authenticated session.
3. If a Consumer endpoint is configured, the equipment will re-issue `ConfirmConnection` to verify the Consumer is reachable.
4. All previously active DCP references held by the SDK are invalidated. The SDK queries `GetDefinedPlanIds` and `GetActivePlanIds` after reconnection to rebuild its internal view of plan states.
5. If DCPs were active before disconnection and the equipment preserved them across restart, the SDK resumes receiving data through the Consumer streams without needing to re-activate those plans.

**SDK Restart Recovery:**

By default, the SDK does not persist raw session credentials or plaintext session state to disk. For deployments that need continuity, an optional encrypted checkpoint store can persist non-secret session metadata, known active DCP IDs, last received sequence numbers, and Consumer endpoint identity. Recovery then follows this sequence:

1. The Consumer gRPC server restarts and begins accepting connections on its configured port.
2. On the first Facade method call (or if `auto_connect: true` is configured), the SDK establishes a **new** session with the equipment via `EstablishSession`.
3. The equipment detects the new Consumer endpoint (or the same endpoint now accepting connections again) and calls `ConfirmConnection`.
4. The SDK queries the equipment for pre-existing DCPs that may still be active from the previous session. If any are found, the equipment resumes pushing data to the Consumer after the notification/operational streams are re-established.
5. **Orphan session cleanup on equipment side**: The old session (from before SDK restart) will eventually time out on the equipment when the `SessionUsageStream` ping fails. The equipment is responsible for closing orphan sessions after the configured ping timeout. See Simulator documentation §3.4.3.2 for details.

> **Design decision**: The SDK does not persist ACL passwords, derived challenge hashes, or private keys. Optional checkpoint persistence stores only non-secret operational state and is encrypted at rest when enabled.

## 4.6 EDA Consumer Module

The Consumer module hosts a gRPC server that equipment connects to for pushing operational data. Like the Client module, it is internal to the SDK.

**Consumer gRPC Services:**

| Consumer Service | Streams | Purpose |
|---|---|---|
| `E134DataCollectionConsumer` | `ConsumerDataCollectionUsageStream` | Receives collected data reports (DCRs) and operational data pushed for sessions whose E132 operational destination is the Consumer |
| | `ConsumerDataCollectionNotificationUsageStream` | Receives DCP lifecycle notifications (plan activated, deactivated, etc.) |
| `E132SessionConsumer` | `ConsumerSessionUsageStream` | Receives session-related notifications from equipment |
| | `ConfirmConnection` | Equipment calls this to verify the Consumer endpoint is reachable |
| `E125EquipmentMetadataConsumer` | `ConsumerEquipmentMetadataNotificationUsageStream` | Receives metadata revision change notifications |

**Data Flow:**

1. **Session establishment**: The Client module calls `E132.EstablishSession` on the equipment, providing the Consumer's gRPC endpoint plus E132 operational and notification destination selections.
2. **Connection confirmation**: The equipment calls `ConfirmConnection` on the Consumer endpoint to verify reachability. This call carries no identity payload in E132.2; identity is verified from mTLS and the local session routing registry.
3. **DCP activation**: The Client module defines and activates a DCP on the equipment.
4. **Data push**: The equipment opens `ConsumerDataCollectionUsageStream` on the Consumer endpoint and pushes `NewData` messages containing DCRs.
5. **Data history write**: The Consumer parses incoming protobuf messages into domain objects and writes them through `SdkPersistencePort`. Phase 1 uses the in-memory implementation.
6. **Query**: Any caller (adapter or direct Python) invokes Facade query methods, which read from the configured SDK history store.

**Consumer Security:**

The Consumer server supports mTLS and checks inbound equipment connections against the equipment identity associated with the active session route. `ConfirmConnection` requests and Consumer streams are rejected when the TLS channel identity or connection endpoint does not match the local connection registry. Session correlation is derived from the established E132 session routing state and stream-specific standard fields, not from `ConfirmConnection` payload fields.

**DCP Notification Path:**

DCP lifecycle notifications (plan defined/activated/deactivated/deleted, hibernation, performance warnings) arrive through `ConsumerDataCollectionNotificationUsageStream`. No separate subscribe API is needed because the notification stream is established by equipment when the E132 notification destination points to the Consumer.

Incoming notifications are parsed into domain objects and written through `SdkPersistencePort`. Phase 1 stores them in memory. Later durable implementations may map them to an InfluxDB `eda_notifications` bucket plus hot cache. Upper layers query them through `query_notifications(equipment_name, type?, time_range?)`, filtering by notification type such as `dcp_activation_notification` or `dcp_hibernation_notification` and by time range. The SDK does not expose `subscribe_collection_notifications()`; the Consumer owns that lifecycle as part of session management.

## 4.7 Data Store and Persistence Port

The SDK Data Store is exposed internally as `SdkPersistencePort`. It is consumed by both the Consumer (writes) and the Service Facade (reads).

The data store implements [06-data-contract.md](06-data-contract.md). Phase 1 uses a bounded in-memory implementation. Durable implementations such as SQLite-backed queues and InfluxDB query storage are planned for later phases and are not exposed as the public data model.

### 4.7.1 Target Durable Backend: Why InfluxDB

EDA equipment data is inherently time-series — parameter values sampled at regular intervals, events timestamped to microsecond precision, DCPs producing periodic data reports. InfluxDB is purpose-built for this pattern and provides native support for retention policies (auto-expire old data), continuous downsampling (aggregate high-frequency data into lower-resolution summaries), and Flux queries optimized for time-window aggregation, filtering, and grouping.

### 4.7.2 Target InfluxDB Data Model

| Bucket | Measurement | Tags | Fields | Retention |
|---|---|---|---|---|
| `eda_dcr` | `collected_data` | `equipment_name`, `plan_id`, `parameter_name`, `locator`, `quality` | `value_float`, `value_int`, `value_string`, `value_bool`, `unit`, `sequence_number`, `report_id`, `received_at`, `is_replay` | Configurable (default: 30 days) |
| `eda_events` | `equipment_events` | `equipment_name`, `event_id`, `event_type`, `scope`, `quality` | `description`, `source_state`, `target_state`, `sequence_number`, `received_at` | Configurable (default: 90 days) |
| `eda_exceptions` | `equipment_exceptions` | `equipment_name`, `exception_name`, `severity`, `quality` | `condition`, `state` (set/cleared), `sequence_number`, `received_at` | Configurable (default: 90 days) |
| `eda_notifications` | `dcp_notifications` | `equipment_name`, `plan_id`, `notification_type`, `quality` | `details`, `sequence_number`, `notification_id`, `received_at` | Configurable (default: 30 days) |

Tags are reserved for fast filtering. Fields carry measurement values and high-cardinality metadata. InfluxDB timestamps use the equipment clock to preserve event timing, while `received_at` stays a field to avoid high-cardinality tag growth.

Each data point populates only the applicable typed value field; the other value fields remain null. Records carry dual timestamps: `_time` from the equipment clock, used as InfluxDB's primary timestamp, and `received_at` from SDK/Consumer ingestion time. This makes clock drift between equipment and host visible.

High-cardinality manufacturing context fields such as lot, carrier, slot, wafer, substrate, die, job, recipe, and step are fields by default. They become tags only through an explicit per-deployment whitelist. Locator paths are stored as fields and normalized to stable `node_id` tags when the equipment model provides stable node identities.

### 4.7.3 Phase 1 In-Memory History and Target Hot Cache

Phase 1 uses `InMemorySdkPersistence` as the only SDK history backend. It keeps bounded historical DCRs, events, exceptions, and notifications in process memory and loses them on SDK restart.

The later production hot cache is a read optimization in front of durable storage:

A bounded in-memory cache sits in front of InfluxDB for the most recent data window:

- Holds the latest N minutes of DCRs, events, and notifications (configurable, default: 5 minutes).
- Serves queries that target very recent data without hitting InfluxDB, reducing latency for real-time monitoring.
- Implements FIFO eviction when the cache window is exceeded.
- On SDK startup, the hot cache is warmed from InfluxDB by replaying the last N minutes of stored data.

### 4.7.4 Write Path

Phase 1 write path:

1. Consumer receives `NewData` / event / notification from the equipment stream.
2. Data is normalized into domain records with sequence number, record ID, equipment timestamp, `received_at`, and quality marker.
3. Data is appended to `InMemorySdkPersistence`.
4. Query APIs read the in-memory records until retention count/window evicts them or the SDK process restarts.

Target durable write path:

1. Consumer receives `NewData` / event / notification from the equipment stream.
2. Data is normalized into domain records with sequence number, record ID, equipment timestamp, `received_at`, and quality marker.
3. Data is written to a durable SQLite-backed write queue before being acknowledged to the in-memory hot cache.
4. Data is written to the in-memory hot cache for instant query availability.
5. Data is asynchronously batched and written to InfluxDB via the `influxdb-client` write API with configurable batch size and flush interval.
6. Write failures are retried with exponential backoff. If InfluxDB is unavailable, the durable queue preserves records across SDK restarts up to the configured capacity.
7. Queue overflow follows a configured policy: pause ingestion, drop oldest with quality notification, or fail the affected Consumer stream.

Writes are idempotent on `(equipment_name, plan_id, parameter_name, sequence_number, report_id)`. Replayed records either update existing points or are suppressed as duplicates, depending on the configured conflict policy.

The durable queue is the ingestion acknowledgement boundary. A record must not be acknowledged or exposed through hot cache until it has been accepted by the durable queue. Hot cache and InfluxDB failures degrade query behavior but do not change ingestion acknowledgement semantics.

### 4.7.5 Query Path

Phase 1 query path:

1. Query methods read from `InMemorySdkPersistence`.
2. Results are filtered by equipment, time range, plan, parameter, event type, or exception severity as supported by the method.
3. Results are returned as typed domain objects.

Target durable query path:

1. Query methods determine if the requested time range falls entirely within the hot cache window.
2. If yes → serve from hot cache (fast path).
3. If no → query InfluxDB using Flux, optionally merging with hot cache data for the most recent portion of the range.
4. Results are returned as typed domain objects (`DataRecord`, `EventRecord`, etc.).

### 4.7.6 Downsampling and Aggregation

InfluxDB tasks can be configured to continuously downsample high-frequency data:

- Raw data (e.g., 100ms samples) retained for a short window (e.g., 7 days).
- Downsampled summaries (e.g., 1-minute averages, min, max, stddev) retained for a longer window (e.g., 90 days).
- This allows queries against both high-resolution recent data and long-term trends without unbounded storage growth.

## 4.8 Data Models & Transformation

The language-neutral SDK contract defines the domain model semantics. The Python reference implementation represents those models as dataclasses or pydantic models. These models are independent of both protobuf and any upper-layer protocol:

- `EquipmentNode` — Equipment hierarchy tree node (name, type, children)
- `ParameterDef` / `ParameterValue` — Parameter definition and runtime value
- `StateMachineDef` / `StateMachineState` — State machine definition and current state
- `EventDef` / `EventRecord` — Event definition and stored event instance
- `ExceptionDef` / `ExceptionRecord` — Exception definition and stored exception instance
- `PlanDefinition` / `PlanStatus` — E134 DCP definition and runtime status. Delivery routing is not part of `PlanDefinition`; it is resolved from the owning E132 session destinations.
- `PerformanceStatus` — DCP performance status (threshold flag, active plans, active jobs, affected systems)
- `DataRecord` — Collected data report (timestamp, parameter name, value, unit)
- `SessionInfo` / `ConnectionStatus` / `ConsumerStatus` — Session and connection metadata

**Protobuf ↔ Domain transformation** is handled by internal converter modules:

- `ParameterValueType` (protobuf) → `ParameterValue` (domain) → JSON/dict (adapter output)
- Equipment structure (protobuf) → `EquipmentNode` tree (domain) → nested JSON (adapter output)
- DCP reports (protobuf) → `DataRecord` list (domain) → tabular JSON (adapter output)
- Error types (protobuf) → SDK exceptions → adapter error format (MCP error, HTTP status, etc.)

## 4.9 SDK Configuration

```yaml
eda_sdk:
  equipment_connections:
    - name: "HB-C2W-9000-A"
      equipment_id: "HB-C2W-9000"
      compatibility_profile: "simulator_extended"
      hash_algorithm: "pbkdf2-hmac-sha256-100000"
      host: "localhost"
      port: 50051
      security_profile: "production"
      client_id: "eda-sdk-client-a"
      credential_provider:
        type: "vault"
        ref: "secret/eda/hb-c2w-9000/client-a"
      tls:
        enabled: true
        mtls: true
        ca_cert: "${EDA_CA_CERT}"
        client_cert: "${EDA_CLIENT_CERT}"
        client_key: "${EDA_CLIENT_KEY}"
        server_name: "hb-c2w-9000.local"
      auto_connect: true
      session:
        notification_destination: "CONSUMER"
        operational_destination: "CONSUMER"
        ping_interval_seconds: 30
    - name: "HB-C2W-9000-B"
      equipment_id: "HB-C2W-9000-B"
      compatibility_profile: "local_dev"
      host: "localhost"
      port: 50052
      security_profile: "local_dev"
      tls:
        enabled: false
      auto_connect: false

  consumer:
    grpc_server:
      host: "0.0.0.0"
      port: 50100
      tls:
        enabled: true
        mtls: true
        ca_cert: "${EDA_CA_CERT}"
        server_cert: "${EDA_CONSUMER_CERT}"
        server_key: "${EDA_CONSUMER_KEY}"

  session_checkpoint:
    enabled: true
    path: "./state/session_checkpoint.sqlite"
    encryption_key_ref: "secret/eda/sdk/session-checkpoint-key"

  influxdb:
    url: "http://localhost:8086"
    org: "eda-ai"
    token: "${INFLUXDB_TOKEN}"
    buckets:
      dcr: "eda_dcr"
      events: "eda_events"
      exceptions: "eda_exceptions"
      notifications: "eda_notifications"
    retention:
      dcr_raw_days: 7
      dcr_downsampled_days: 90
      events_days: 90
      exceptions_days: 90
      notifications_days: 30
    write:
      batch_size: 500
      flush_interval_ms: 1000
    downsampling:
      enabled: true
      interval: "1m"
      aggregates: ["mean", "min", "max", "stddev"]

  durable_queue:
    enabled: true
    path: "./state/write_queue.sqlite"
    max_records: 1000000
    overflow_policy: "pause_ingestion"
    replay_batch_size: 1000

  hot_cache:
    window_minutes: 5
    warm_on_startup: true

  logging:
    level: "INFO"
    format: "json"

  governance:
    enabled: true
    default_decision: "deny"
    approval_required_for:
      - "data_collection_write"
      - "admin"
    rate_limits:
      read_per_minute: 120
      write_per_minute: 10
```

## 4.10 Implementation Phases

**Phase 1 — Smallest SDK MVP:**
`sdks/python/eda_sdk` package scaffold, Python domain model classes, SDK configuration loading, E132 challenge authentication, session lifecycle, health check, interface discovery, E134 DCP management, E134 Consumer receive path, in-memory historical data/event/exception/notification store, and `SdkPersistencePort` with an in-memory implementation. No SDK durable queue, InfluxDB, or disk persistence is implemented in this phase.

**Phase 2 — SDK Metadata:**
E125 metadata operations in the Client module. Protobuf ↔ domain model transformers for equipment structure, parameters, state machines, events, exceptions.

**Phase 3 — SDK Data Collection:**
E134 DCP management in the Client module: define, activate, deactivate, delete, parameter reads, and performance status. The Service Facade is wired to Client operations with authorization error mapping, idempotent mutation handling, and DCP state projection/reconciliation.

**Phase 4 — SDK Durable Data Store:**
Durable write queue, InfluxDB or equivalent time-series query store, in-memory hot cache, idempotent replay, startup warming, and downsampling tasks behind `SdkPersistencePort`.

**Phase 5 — Shared Governance Facade:**
`GovernedEdaService`, shared policy engine, approval provider, rate limiter, and audit sink used by MCP, direct agent integration, and future adapters.
