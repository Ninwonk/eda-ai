# Part 11 - Demo Web Applications

> Current user workflow lives in [alpha-user-guide.md](alpha-user-guide.md).
> This file is retained as design history and target context; older sections may
> describe an earlier two-demo design rather than the current three-demo alpha path.

> **Document set navigation:**
> - [00-overview.md](00-overview.md) - Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) - Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) - Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) - Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) - Part 4: AI Agent Framework
> - [05-runtime-contracts.md](05-runtime-contracts.md) - Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) - Data Contract
> - [07-governance-contract.md](07-governance-contract.md) - Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) - Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) - SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) - Language-Neutral SDK Contract
> - **11-web-demo-apps.md** - Demo Web Applications *(this file)*

## 13.1 Objective

This document originally defined two demo web applications used to demonstrate and inspect the simulator-to-SDK loop:

- **Simulator Web App**: a simulator-side diagnostics UI that displays the current equipment model, current parameter values, and the events/exceptions generated during the current simulator run.
- **SDK Web App**: an SDK-side operator/demo UI that connects to a simulator gRPC endpoint by IP and port, performs EDA operations through the SDK, sends DCPs, receives and displays DCRs, keeps parameter/event/exception history in memory, and supports history queries.

The two web applications are intentionally separate because they represent different viewpoints:

| Web App | Viewpoint | Authority | Primary Use |
|---|---|---|---|
| Simulator Web App | Equipment-side runtime inspection | Simulator runtime state | Show what the simulated equipment is currently producing |
| SDK Web App | Client/host-side EDA interaction | SDK facade and SDK in-memory history | Demonstrate connection, DCP operations, DCR reception, and query |

Both applications are demo surfaces. They must not redefine SEMI behavior, SDK contracts, runtime contracts, or data contracts.

## 13.2 Scope and Non-Goals

### Phase 1 Scope

| Area | Simulator Web App | SDK Web App |
|---|---|---|
| Connection | Attach to the local simulator process or simulator diagnostics API | Enter simulator gRPC host/IP and port, then call SDK `connect` |
| Equipment model | Show E120/E164 model tree and parameter metadata | Query metadata through SDK when available |
| Current values | Show current simulator parameter values directly from the simulation engine/model store | Show latest SDK-observed values from `read_parameters` and received DCR history |
| DCP | Read-only display of simulator in-memory DCP/session state for diagnostics | Define, activate, deactivate, delete, list, and inspect DCPs through SDK methods |
| DCR | Show generated records from simulator current run for debugging | Receive DCRs through SDK Consumer, display latest stream and historical query results |
| Events/exceptions | Show current-run generated event and exception lists | Query SDK in-memory `EventRecord` and `ExceptionRecord` history |
| Persistence | In-process memory only | SDK `InMemorySdkPersistence` only |
| Live updates | WebSocket or Server-Sent Events from web backend to browser | WebSocket or Server-Sent Events from web backend to browser |

### Non-Goals

- Browser clients do not call SEMI gRPC services directly.
- The simulator web app does not manage production equipment sessions or DCPs.
- The SDK web app does not bypass `EdaService` or `GovernedEdaService`.
- MCP remains a separate adapter; the SDK web app is not an MCP replacement.
- Durable storage, InfluxDB, replay, and restart recovery are later-phase features.
- User management, production authorization UI, and certificate lifecycle management are outside Phase 1 demo scope.

## 13.3 Recommended Technology Shape

The project is Python-first, so both demo apps should use a Python backend-for-frontend (BFF) and a browser UI:

| Layer | Recommendation | Reason |
|---|---|---|
| Web backend | FastAPI or equivalent ASGI framework | Works well with async Python, gRPC clients, and WebSocket/SSE |
| Frontend | React + Vite + TypeScript or an equivalent lightweight SPA | Useful for live tables, filters, charts, and DCP form state |
| Realtime transport | WebSocket for bidirectional status/control, SSE for simple push-only streams | Keeps browser code independent from gRPC streaming |
| Shared schemas | JSON models aligned with SDK domain records | Avoids exposing protobuf messages to UI components |
| Charts/tables | Standard frontend table and chart components | DCRs and parameter values need sortable/filterable displays |

Suggested implementation locations:

```text
simulator/
  web/
    backend/            # simulator diagnostics BFF
    frontend/           # simulator demo UI

sdks/python/
  web/
    backend/            # SDK web BFF using eda_sdk
    frontend/           # SDK demo UI

sdks/contract/
  web-demo-schemas/     # optional shared JSON examples and UI-facing schema fixtures
```

If the repository later chooses a monorepo frontend workspace, the two frontends may share UI components, but backend ownership should remain with the module whose state is being exposed.

## 13.4 System Context

```text
Engineer Browser
  |
  | HTTP + WebSocket/SSE
  v
Simulator Web Backend
  |
  | Phase 1 embedded diagnostics service calls
  v
Simulator Runtime
  |  E132/E125/E134 gRPC
  v
SDK Runtime
  ^
  | eda_sdk EdaService / GovernedEdaService
  |
SDK Web Backend
  ^
  | HTTP + WebSocket/SSE
  |
Engineer Browser
```

The simulator web backend and SDK web backend may run independently. In a local demo, all processes can run on one workstation:

| Process | Example Port | Purpose |
|---|---:|---|
| Simulator SEMI gRPC server | `50051` | E125/E132/E134 equipment-facing services |
| Simulator web backend | `51080` | Simulator runtime diagnostics API and live updates |
| SDK Consumer gRPC server | `50100` | Receives simulator-pushed DCRs and notifications |
| SDK web backend | `52080` | SDK facade API and live updates |
| Simulator frontend dev server | `5173` | Optional local frontend dev server |
| SDK frontend dev server | `5174` | Optional local frontend dev server |

Ports are examples only and should be configurable.

### 13.4.1 Phase 1 Deployment Choice

Phase 1 should use an embedded simulator web backend by default: the simulator process hosts the diagnostics backend and reads runtime services through internal, read-only interfaces. This avoids a second diagnostics authority, reduces synchronization risk, and makes localhost demos easier to run.

A sidecar simulator diagnostics API may be added later, but it must use the same snapshot contract and redaction rules as the embedded backend.

The SDK web backend remains a separate process because it hosts browser-facing SDK operations and coordinates with the SDK Consumer endpoint.

### 13.4.2 UI API Conventions

Both web backends should use the same UI-facing conventions:

| Concern | Rule |
|---|---|
| Time format | ISO 8601 timestamps with timezone; UTC is preferred for serialized API responses |
| Response envelope | `{ "request_id": "...", "status": "ok", "data": ... }` on success |
| Error envelope | `{ "request_id": "...", "status": "error", "error": { "code": "...", "message": "...", "details": ... } }` |
| Pagination | list endpoints accept `limit` and optional `cursor`; responses include `next_cursor` when more records exist |
| Request identity | mutating requests carry a client-generated `request_id`; repeated requests with the same ID are idempotent within the backend retention window |
| Snapshot identity | simulator snapshot responses include `snapshot_id`, `run_id`, `sequence_cursor`, and `created_at` |
| WebSocket envelope | live messages use `{ "type": "...", "sequence": n, "sent_at": "...", "payload": ... }` |
| Reconnect | browser reconnects provide the last seen `sequence`; backend either resumes from buffer or instructs the UI to refresh the snapshot |
| Result caps | every query endpoint has a configured maximum result size and returns a truncation indicator when capped |

These conventions are UI/API design constraints, not SDK domain model changes.

## 13.5 Simulator Web App Design

### 13.5.1 Responsibilities

The simulator web app exposes a read-mostly operator/diagnostics view over simulator runtime state:

- current simulator run identity, scenario, uptime, tick time, and generation status;
- E120 equipment tree, module/subsystem hierarchy, and parameter definitions;
- current parameter values for the model, including unit, locator, quality, and last update time;
- current-run DCR/event/exception lists generated by the simulation engine;
- in-memory session and DCP summaries for debugging the SDK integration;
- simulator health and basic counters.

The simulator web app is a simulator extension. Its APIs must be labeled as diagnostics/demo APIs and must not be treated as SEMI-standard APIs by SDKs.

### 13.5.2 Backend Components

| Component | Responsibility |
|---|---|
| `SimulatorWebServer` | Hosts HTTP and realtime endpoints |
| `RuntimeSnapshotService` | Builds consistent snapshots from model store, simulation engine, session registry, and DCP registry |
| `RunHistoryBuffer` | Keeps current-run generated events, exceptions, and optional generated DCR summaries |
| `RuntimeEventPublisher` | Publishes parameter/event/exception/session/DCP changes to WebSocket/SSE clients |
| `DiagnosticsAuth` | Optional local-only access guard; Phase 1 may bind to localhost |

The backend should read from existing simulator components instead of duplicating state:

| Source | Data Used By Web App |
|---|---|
| Equipment Model Store | model tree, locators, parameter metadata, event definitions, exception definitions |
| Simulation Engine | current parameter values, active scenario, tick state |
| Session Registry | active session summaries |
| DCP Registry | defined/active plan summaries |
| `SimulatorPersistencePort` or runtime buffer | current-run generated records |

`RuntimeSnapshotService` must build a consistent diagnostics snapshot. A snapshot response should not mix parameter values from one simulation tick with event, exception, session, or DCP state from a later tick unless that partial state is explicitly marked.

Phase 1 snapshot rules:

| Rule | Requirement |
|---|---|
| Snapshot ID | Generate a monotonic `snapshot_id` for every full snapshot response |
| Run ID | Include the simulator `run_id` in every snapshot and generated-record response |
| Sequence cursor | Include the latest generated-record `sequence_cursor` represented by the snapshot |
| Creation time | Include `created_at` from the simulator host clock |
| Consistency | Copy or lock runtime state long enough to serialize a coherent response |
| Staleness | If a value is stale or skipped due to contention, mark it with `quality: "partial"` or equivalent diagnostics metadata |
| Live update ordering | WebSocket/SSE events carry monotonic sequence numbers per simulator run |

### 13.5.3 Current Run Semantics

The simulator web app needs a stable concept of "single run" because the user wants to inspect one simulator execution:

| Field | Meaning |
|---|---|
| `run_id` | Generated when the simulator process starts or a scenario run is explicitly reset |
| `scenario_name` | Active scenario, if any |
| `started_at` | Simulator run start time |
| `last_tick_at` | Most recent simulation tick time |
| `snapshot_id` | Monotonic diagnostics snapshot identity for full snapshot responses |
| `sequence_cursor` | Last generated sequence number visible to the diagnostics layer |
| `retention` | In-memory record cap/window for current-run display |

Resetting the web view should clear only the diagnostics buffer unless the user explicitly starts a new simulator scenario. It must not silently reset SEMI sessions or DCP state.

### 13.5.4 UI Views

| View | Main Content | Notes |
|---|---|---|
| Runtime Overview | run ID, scenario, health, uptime, active sessions, active DCP count, generated record counters | First screen for simulator diagnostics |
| Equipment Model | tree of equipment/modules/subsystems; parameter/event/exception metadata for selected node | Uses E120/E164 terminology |
| Current Parameters | searchable table of current values, type, unit, locator, quality, last update time | Values come from simulator runtime, not SDK history |
| Run Events | current-run event list and timeline | Filters by event ID, locator, source, time range |
| Run Exceptions | current-run exception list | Filters by severity, set/cleared state, locator |
| DCP/Session Debug | in-memory session and DCP registry summaries | Debug-only, not a production operator console |

### 13.5.5 Simulator Web API

The exact framework can vary, but the backend should expose UI-oriented JSON endpoints like these:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/runtime/summary` | `GET` | Run ID, scenario, health, counters, active sessions, active DCP count |
| `/api/model/tree` | `GET` | Equipment tree with node IDs and locators |
| `/api/model/parameters` | `GET` | Parameter definitions, optionally filtered by locator |
| `/api/parameters/current` | `GET` | Current parameter values with filters for locator, name, and update time |
| `/api/run/events` | `GET` | Current-run generated events |
| `/api/run/exceptions` | `GET` | Current-run generated exceptions |
| `/api/run/dcrs` | `GET` | Optional generated DCR summaries for diagnostics |
| `/api/debug/sessions` | `GET` | Active session summaries |
| `/api/debug/dcps` | `GET` | Defined and active DCP summaries |
| `/ws/runtime` | `WS` | Live parameter/event/exception/status updates |

Responses should use stable JSON names aligned with [06-data-contract.md](06-data-contract.md) where possible: `equipment_name`, `equipment_id`, `equipment_time`, `received_at` where applicable, `quality`, `sequence_number`, `locator`, `parameter_name`, `event_id`, `exception_id`, and `state`.

Debug endpoints must be explicitly protected:

- bind to localhost by default;
- require a demo token when remote binding is enabled;
- redact or hash session IDs, session hashes, principal IDs, credential references, client endpoint secrets, and TLS material;
- return DCP definitions without credential material or transport secrets;
- never include plaintext passwords, challenge hashes, private keys, or complete bearer/session tokens in responses, logs, or WebSocket messages.

## 13.6 SDK Web App Design

### 13.6.1 Responsibilities

The SDK web app is the main interactive EDA demo surface. It must:

- accept a simulator gRPC IP/host and port from the user;
- create or update an SDK equipment connection configuration in memory;
- start or reuse the SDK Consumer endpoint;
- connect to the simulator through `EdaService.connect` or `GovernedEdaService.connect`;
- run health, discovery, metadata, parameter read, DCP, and query operations through SDK APIs;
- define and activate DCPs from a UI form;
- receive DCRs through the SDK Consumer path, not through the web backend directly;
- display live DCRs, latest parameter values, events, exceptions, notifications, and Consumer status;
- query SDK in-memory history by time range, plan, parameter, event, exception severity, and quality.

### 13.6.2 Backend Components

| Component | Responsibility |
|---|---|
| `SdkWebServer` | Hosts HTTP and realtime endpoints for the browser |
| `SdkConnectionController` | Converts UI connection forms into SDK config and calls `connect` / `disconnect` |
| `DcpController` | Validates DCP form input and calls SDK DCP methods |
| `HistoryQueryController` | Calls SDK query APIs and serializes domain records |
| `LiveUpdateBridge` | Subscribes to SDK Consumer/history events and pushes UI updates |
| `DemoCredentialProvider` | Resolves local demo credentials without exposing secrets in frontend logs |

The SDK web backend must depend on SDK public APIs:

```text
SDK Web Backend
  -> GovernedEdaService when governance is enabled
  -> EdaService for local Phase 1 demo mode
  -> SdkPersistencePort query methods only through SDK facade/query service
```

It must not import protobuf modules directly except in narrow adapter tests. DCP input from the UI should be converted into SDK `PlanDefinition` domain objects, and the SDK transforms those objects to E134 protobuf requests.

### 13.6.3 Connection Form

Minimum fields:

| Field | Required | Description |
|---|---:|---|
| `equipment_name` | Yes | SDK connection key, for example `HB-C2W-9000-A` |
| `equipment_id` | Yes | Expected simulator equipment ID |
| `grpc_host` | Yes | Simulator gRPC IP or hostname |
| `grpc_port` | Yes | Simulator EDA gRPC port |
| `client_id` | Yes | E132 client/principal ID |
| `credential_mode` | Yes | `local_demo`, `env`, `file`, or future vault provider |
| `credential_ref` | Conditional | Provider reference; plaintext passwords should be local-demo only |
| `compatibility_profile` | Yes | Usually `simulator_extended` or `local_dev` for demo |
| `tls_enabled` | Yes | Disabled only for explicit local development profile |
| `consumer_host` | Yes | Host/IP simulator can use to reach SDK Consumer |
| `consumer_port` | Yes | SDK Consumer gRPC port |

The UI may offer a "Local Simulator" preset that fills host, port, profile, and default demo credential references.

### 13.6.4 Connection Lifecycle and Idempotency

The SDK web backend owns browser-facing connection lifecycle semantics. It should make repeated browser actions safe instead of letting refreshes or retries create duplicate sessions or DCP mutations.

| Case | Required Behavior |
|---|---|
| Repeated `connect` with same `request_id` | Return the original result or current equivalent connection status |
| `connect` for existing connected `equipment_name` and same endpoint | Treat as idempotent status refresh unless `force_reconnect` is true |
| `connect` for existing `equipment_name` and different endpoint | Reject with a conflict error unless the request explicitly updates the connection |
| Consumer port already in use | Return a typed port conflict error and do not partially establish a session |
| Browser refresh | Reload backend state through `list_connections`; do not re-submit DCP mutations automatically |
| Reconnect after transport break | Mark connection degraded, stop new DCP writes, reconnect through SDK lifecycle, then refresh DCP projection |
| Duplicate DCP mutation | Use the request `request_id` plus plan ID and normalized plan hash as the UI idempotency key |

Connection states exposed to the UI should include at least `DISCONNECTED`, `CONNECTING`, `CONNECTED`, `DEGRADED`, `RECONNECTING`, and `ERROR`. These are UI/backend states and must not be confused with SEMI session states.

### 13.6.5 SDK Web API

| Endpoint | Method | SDK Call | Purpose |
|---|---|---|---|
| `/api/connections` | `GET` | `list_connections` | Show known/active connections |
| `/api/connections` | `POST` | `connect` | Create in-memory connection config and establish session |
| `/api/connections/{equipment_name}` | `PATCH` | connection update + optional reconnect | Update in-memory endpoint/profile config when disconnected or explicitly forced |
| `/api/connections/{equipment_name}` | `DELETE` | `disconnect` | Close session and stop connection |
| `/api/connections/{equipment_name}/reconnect` | `POST` | SDK reconnect lifecycle | Re-establish session and refresh projections after degraded state |
| `/api/connections/{equipment_name}/health` | `POST` | `health_check` | Verify simulator is alive |
| `/api/connections/{equipment_name}/interfaces` | `GET` | `discover_interfaces` | Show E125/E132/E134 availability |
| `/api/connections/{equipment_name}/metadata/structure` | `GET` | `get_equipment_structure` | Show equipment tree |
| `/api/connections/{equipment_name}/metadata/parameters` | `GET` | `get_parameters` | Show parameter definitions |
| `/api/connections/{equipment_name}/parameters/read` | `POST` | `read_parameters` | Read current values from simulator |
| `/api/connections/{equipment_name}/dcps` | `GET` | `list_defined_plans` + `list_active_plans` | Show DCP inventory |
| `/api/connections/{equipment_name}/dcps` | `POST` | `define_plan` | Define DCP from UI plan form |
| `/api/connections/{equipment_name}/dcps/{plan_id}/activate` | `POST` | `activate_plan` | Activate DCP |
| `/api/connections/{equipment_name}/dcps/{plan_id}/deactivate` | `POST` | `deactivate_plan` | Deactivate DCP |
| `/api/connections/{equipment_name}/dcps/{plan_id}` | `GET` | `get_plan_definition` | Show DCP detail |
| `/api/connections/{equipment_name}/dcps/{plan_id}` | `DELETE` | `delete_plan` | Delete inactive DCP |
| `/api/connections/{equipment_name}/consumer/status` | `GET` | `get_consumer_status` | Show receive path health |
| `/api/history/data` | `GET` | `query_collected_data` | Query DCR/data history |
| `/api/history/events` | `GET` | `query_events` | Query event history |
| `/api/history/exceptions` | `GET` | `query_exceptions` | Query exception history |
| `/api/history/notifications` | `GET` | `query_notifications` | Query DCP/session notification history |
| `/ws/sdk` | `WS` | live update bridge | Push connection, DCP, DCR, event, exception, and notification updates |

### 13.6.6 DCP Builder

The Phase 1 DCP builder should be constrained enough to avoid invalid E134 combinations:

| UI Field | Plan Field | Phase 1 Rule |
|---|---|---|
| Plan name | `plan_name` | Required, unique per equipment unless overwrite is explicit |
| Trigger type | DCP trigger model | Default to periodic collection |
| Sampling interval | collection interval | Default `1s`; enforce simulator-supported minimum |
| Parameter selector | parameter list | Choose from SDK metadata when available; allow manual entry for early Phase 1 |
| Event selector | event trigger/list | Phase 1 uses the simulator-extension event envelope defined in [history/phase1-e2e-validation.md](history/phase1-e2e-validation.md#51-phase-1-event-and-exception-delivery-contract) |
| Exception selector | exception trigger/list | Phase 1 uses the simulator-extension exception envelope defined in [history/phase1-e2e-validation.md](history/phase1-e2e-validation.md#51-phase-1-event-and-exception-delivery-contract) |
| Destination | E132 route | Consumer destination in Phase 1 |
| Auto-activate | lifecycle option | Optional convenience after successful define |

The UI should show the normalized SDK `PlanDefinition` before submission. It should not expose raw protobuf fields unless a developer debug mode is enabled.

### 13.6.7 DCR and History Display

The SDK web app should have two complementary views:

| View | Source | Purpose |
|---|---|---|
| Live Stream | SDK Consumer ingestion events | Show newly received DCRs/events/exceptions immediately |
| History Query | SDK in-memory history query APIs | Filter, sort, and inspect cached records |

DCR display should support both report-level and parameter-level layouts:

| Field | Display Use |
|---|---|
| `record_id` | Debug identity and duplicate detection |
| `run_id` | Local demo correlation between simulator diagnostics and SDK-received records when available |
| `equipment_name` | Multi-equipment filter |
| `plan_id` | DCP filter and grouping |
| `report_id` | Report-level grouping |
| `parameter_name` | Parameter filter |
| `value` and typed value fields | Main measurement display |
| `unit` | Measurement context |
| `locator` or `node_id` | Equipment model context |
| `equipment_time` | Default time-series axis |
| `received_at` | Ingestion diagnostics |
| `sequence_number` | Ordering diagnostics |
| `quality` | Data quality label |

Latest parameter cards/tables should be derived from the most recent `DataRecord` per `(equipment_name, parameter_name, locator)` plus explicit `read_parameters` results. The UI must distinguish "latest observed by SDK" from "current value read from equipment".

Event and exception rows produced by the Phase 1 simulator-extension envelope must display `raw_type` and `source_profile` so the user can see that they came from the simulator demo profile rather than strict SEMI behavior.

### 13.6.8 In-Memory Query Behavior

The SDK web app delegates all history reads to the SDK query APIs. Phase 1 query filters:

| Record Class | Filters |
|---|---|
| `DataRecord` | equipment, plan ID, parameter names, time range, time basis, quality |
| `EventRecord` | equipment, event ID/type, locator, time range, quality |
| `ExceptionRecord` | equipment, exception ID/name, severity, set/cleared state, time range, quality |
| `NotificationRecord` | equipment, plan ID, notification type, time range, quality |

Default behavior:

- sort by `equipment_time` ascending unless the user selects ingestion order;
- cap result size and show whether more records exist;
- expose retention settings from SDK `get_consumer_status`;
- show "memory only" state after SDK startup and after any history reset;
- never merge simulator diagnostics buffers into SDK history.

## 13.7 End-to-End Demo Flows

### 13.7.1 Simulator Inspection Flow

1. Start simulator.
2. Start simulator web backend and frontend.
3. Browser opens simulator runtime overview.
4. UI loads equipment tree and current parameter table.
5. Simulation engine ticks and emits parameter updates.
6. Web backend publishes updates through `/ws/runtime`.
7. Event and exception lists update for the current run.

### 13.7.2 SDK Connection Flow

1. Start simulator gRPC server.
2. Start SDK web backend; backend starts or prepares SDK Consumer.
3. Browser opens SDK web app and enters simulator host/IP and gRPC port.
4. SDK web backend creates in-memory equipment config.
5. Backend calls `EdaService.connect`.
6. SDK performs E132 discovery, authentication, session establishment, and Consumer route setup.
7. UI displays connection, session, and Consumer status.

### 13.7.3 DCP to DCR Flow

1. User creates a DCP in the SDK web DCP builder.
2. SDK web backend validates the form and calls `define_plan`.
3. User activates the DCP, or auto-activate runs after define.
4. Simulator records the active DCP in memory.
5. Simulator generates DCRs for selected parameters.
6. Simulator pushes DCRs to SDK Consumer over E134 Consumer stream.
7. SDK normalizes protobuf payloads into `DataRecord` objects.
8. SDK appends records to `InMemorySdkPersistence`.
9. SDK web backend live bridge pushes new records to the browser.
10. History query endpoints return the same records from SDK memory.

### 13.7.4 Event and Exception Flow

1. Simulator scenario or parameter threshold creates an event or exception.
2. Simulator pushes the record using the Phase 1 simulator-extension envelope defined in [history/phase1-e2e-validation.md §5.1](history/phase1-e2e-validation.md#51-phase-1-event-and-exception-delivery-contract).
3. SDK Consumer normalizes it into `EventRecord` or `ExceptionRecord`.
4. SDK stores it in memory.
5. SDK web app displays it in live lists and history query results.
6. Simulator web app independently shows the same generated event/exception in current-run diagnostics.

## 13.8 State and Ownership Rules

| State | Owner | Web App Access |
|---|---|---|
| Equipment model definitions | Simulator | Simulator web reads directly; SDK web reads through SDK metadata APIs |
| Current simulator parameter values | Simulator | Simulator web reads directly; SDK web reads through `read_parameters` or latest SDK-observed DCR |
| Session state | Simulator authoritative, SDK projection | Simulator web may show diagnostics; SDK web shows SDK connection status |
| DCP state | Simulator authoritative, SDK projection | SDK web mutates through SDK; simulator web may show read-only registry state |
| DCR/event/exception history | SDK memory for client-side query | SDK web queries SDK memory; simulator web shows only current-run diagnostics |
| Notification history | SDK memory | SDK web queries SDK memory |
| Web UI view state | Browser | Local UI only |

The SDK web app must make projection confidence visible when relevant, especially after reconnect or failed DCP mutations. Phase 1 may show simpler states, but the field names should leave room for `confidence`, `source`, and `observed_at`.

For local simulator demos, generated records should carry `run_id` when available. If `run_id` cannot be represented in strict SDK domain fields, it may be carried as profile-labeled diagnostics metadata and must not become a required field for non-simulator equipment.

## 13.9 Security and Demo Profiles

Phase 1 can support a local demo profile, but the documentation should keep production direction clear:

| Concern | Phase 1 Demo | Later Production Direction |
|---|---|---|
| Browser auth | localhost-only or simple dev token | authenticated users and role-based access |
| Simulator gRPC security | explicit `local_dev` insecure mode allowed | mTLS and E132 auth |
| SDK credentials | local demo provider or environment reference | vault/file/env provider abstraction; no plaintext in browser |
| CORS | disabled or narrow local origins | explicit deployment allowlist |
| Write operations | DCP writes only through SDK web backend | governed facade, approval hooks, audit |
| Audit | structured logs | governance and simulator audit sinks |

Secrets must not be sent back to the browser in connection summaries, logs, WebSocket events, or exported debug bundles.

## 13.10 Observability

Both apps should expose enough status to debug the demo without reading logs first:

| Metric/Status | Simulator Web | SDK Web |
|---|---|---|
| process health | Yes | Yes |
| simulator run ID | Yes | No |
| current scenario | Yes | Optional through metadata/status |
| active sessions | Yes, debug only | current SDK session summary |
| active DCPs | Yes, debug only | defined/active plan views |
| generated DCR/event/exception count | Yes | No |
| received DCR/event/exception count | No | Yes |
| Consumer stream status | No | Yes |
| latest snapshot ID / sequence | Yes | Optional live update sequence |
| history retention window/count | Optional | Yes |
| last error | Yes | Yes |

## 13.11 Implementation Phases

### Phase 1 - Local Demo Web

- Add simulator diagnostics backend and UI.
- Add SDK web backend and UI.
- Support local simulator connection by host/IP and port.
- Support DCP define/activate/deactivate/delete from SDK web.
- Show live DCR/event/exception updates.
- Query SDK in-memory history.
- Clearly display memory-only retention and restart limitations.

### Phase 2 - Metadata and Query Usability

- Add richer metadata-driven parameter selection.
- Add locator/node filters and saved DCP templates.
- Add charts for parameter trends and event/exception timelines.
- Add CSV/JSON export of query results for local demo use.
- Add shared UI schema fixtures under `sdks/contract`.

### Phase 3 - Reliability and Governance

- Route SDK web writes through `GovernedEdaService` by default.
- Add approval prompts for DCP write operations.
- Surface DCP projection confidence and reconciliation states.
- Add durable SDK storage status after durable persistence is implemented.

### Phase 4 - Multi-Equipment Demo

- Support multiple simulator/equipment connections in one SDK web app.
- Compare parameter trends and alarm histories across equipment.
- Add scenario controls for simulator demo environments when authorized.

## 13.12 Acceptance Criteria

The demo web design is implemented correctly when:

- Simulator web app displays the Hybrid Bonding equipment tree and current parameter values from simulator runtime state.
- Simulator web app displays current-run generated events and exceptions.
- SDK web app accepts a simulator gRPC host/IP and port and establishes an SDK connection.
- SDK web app can run health/discovery and show connection/Consumer status.
- SDK web app can define and activate a DCP through SDK APIs.
- Simulator pushes DCRs to SDK Consumer after DCP activation.
- SDK web app displays live DCRs and queryable historical `DataRecord` values from SDK memory.
- SDK web app displays event and exception history from SDK memory.
- Restarting SDK clears in-memory history and the UI makes that limitation explicit.
- Restarting simulator clears in-memory sessions/DCP state in Phase 1 and the UI makes that limitation explicit.
- No browser code imports protobuf-generated modules or opens SEMI gRPC channels directly.

## 13.13 Test Obligations

| Test | Expected Result |
|---|---|
| Simulator web loads without SDK running | Runtime overview, model tree, and parameter table are visible |
| SDK web connects to simulator by host and port | Session established, Consumer ready, health OK |
| Invalid simulator port | Connection error is shown without crashing backend |
| Unauthorized credentials | E132 authentication/authorization error is surfaced clearly |
| Repeated connect request | Same `request_id` does not create duplicate sessions |
| Consumer port conflict | SDK web reports typed conflict and does not partially connect |
| Define and activate default DCP | Plan appears active in SDK web and simulator diagnostics |
| Duplicate DCP submit | Same `request_id` does not create duplicate plans or activations |
| Receive DCR stream | Live DCR table updates and history query returns records |
| Event/exception scenario | Live and queried event/exception lists show expected records |
| Simulator snapshot consistency | Snapshot response includes `snapshot_id`, `run_id`, `sequence_cursor`, and coherent parameter/event/exception state |
| Debug endpoint protection | Remote debug access requires demo token and redacts sensitive session/credential fields |
| SDK restart | Prior in-memory history disappears and status explains memory-only retention |
| Simulator restart | Sessions/DCPs reset and SDK connection becomes disconnected until reconnect |
| Browser refresh | UI reloads current backend state without duplicating DCP mutations |

