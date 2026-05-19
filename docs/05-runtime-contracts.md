# Part 5 - Runtime Contracts

> **Document set navigation:**
> - [00-overview.md](00-overview.md) - Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) - Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) - Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) - Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) - Part 4: AI Agent Framework
> - **05-runtime-contracts.md** - Runtime Contracts *(this file)*
> - [06-data-contract.md](06-data-contract.md) - Data Contract
> - [07-governance-contract.md](07-governance-contract.md) - Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) - Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) - SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) - Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) - Demo Web Applications

## 7.1 Objective

This document defines the runtime contracts that keep the simulator, SDK, Consumer, adapters, and AI agents consistent during reconnects, retries, stream breaks, and partial failures.

The contract has one purpose: every component must make the same decision about session state, DCP state, data durability, replay, and duplicate suppression.

Phase 1 implements a reduced contract: simulator and SDK keep session, DCP projection, and received history in memory, while both components define persistence ports for later durable implementations. The durable queue, InfluxDB, restart replay, and hot-cache warming rules below are target-state requirements for later phases unless explicitly called out as Phase 1.

## 7.2 Authority Model

| Domain | Authoritative Component | Derived Components |
|---|---|---|
| Equipment session lifecycle | Simulator or physical equipment | SDK connection registry, adapters, agents |
| DCP definition and active state | Simulator or physical equipment | SDK `PlanStateProjection`, MCP resources, agents |
| Operational data delivery | Phase 1: equipment stream plus SDK in-memory history; target: equipment stream plus SDK durable queue | Hot cache, InfluxDB, query API |
| AI-facing permission decision | Governance layer | MCP adapter, agent wrappers, future REST/CLI |
| EDA protocol compliance | Proto definitions and compatibility profile | Simulator implementation, SDK transforms |

The SDK never treats locally inferred state as authoritative when an equipment RPC can resolve the truth. Local state is a projection used for latency, user feedback, and recovery.

## 7.3 Session Contract

### 7.3.1 Session Identity

Each established session has:

- `equipment_name`
- `equipment_id`
- `client_id`
- `session_id` or standard session hash representation
- `principal_id`
- `effective_privileges`
- `consumer_endpoint`
- `created_at`
- `last_confirmed_at`
- `state`

Phase 1 keeps SDK session state in memory and loses it on SDK restart. In later phases, the SDK persists only the minimum session checkpoint needed to recover after restart. Secrets are never stored in the session checkpoint.

### 7.3.2 Session States

| State | Owner | Meaning |
|---|---|---|
| `CONNECTING` | SDK | Authentication or session establishment is in progress |
| `ESTABLISHED` | Equipment | Session exists and session stream is healthy |
| `DISCONNECTED` | Equipment/SDK | Session stream broke but recovery is still allowed |
| `FROZEN` | Equipment | Persisted session restored after equipment restart, awaiting client reconnection |
| `CLOSING` | Equipment/SDK | Close is in progress; new mutations are rejected |
| `CLOSED` | Equipment | Session is no longer valid |

Adapters and agents must not expose `CONNECTING` or `CLOSING` as stable equipment states. They may show them as transient SDK states.

### 7.3.3 Reconnect Rules

1. SDK detects stream break or unary RPC transport failure.
2. SDK marks the local connection `DISCONNECTED` and stops new write/admin calls for that equipment.
3. SDK attempts reconnect with exponential backoff and jitter.
4. If the original session can be resumed, SDK reopens streams and refreshes projections.
5. If the equipment requires a new session, SDK closes or abandons the old session according to equipment response, then establishes a new session.
6. After reconnect, SDK reconciles DCP state before declaring the equipment ready for write operations.

Read-only operations may be allowed during degraded recovery only when they can be served from durable local storage and are labeled as local query results.

## 7.4 DCP State Contract

### 7.4.1 State Authority

Simulator or physical equipment is authoritative for:

- plan existence
- active plan membership
- hibernation/deactivation caused by equipment performance
- DCP mutation acceptance or rejection

SDK keeps a `PlanStateProjection` derived from RPC responses, notification streams, and reconciliation queries.

### 7.4.2 PlanStateProjection

Each projected plan state contains:

| Field | Purpose |
|---|---|
| `equipment_name` | Equipment connection key |
| `plan_id` | DCP plan identity |
| `projected_state` | SDK state: `DEFINED`, `ACTIVATING`, `ACTIVE`, `INACTIVE`, `HIBERNATED`, `DELETED`, `UNKNOWN` |
| `definition_revision` | Hash or version of the latest known definition |
| `source` | `rpc_response`, `notification`, `reconciliation`, or `local_request` |
| `source_event_id` | Notification ID, report ID, request ID, or reconciliation ID |
| `sequence_number` | Per-plan or per-stream sequence where available |
| `equipment_time` | Equipment timestamp where available |
| `observed_at` | SDK receive time |
| `confidence` | `authoritative`, `derived`, or `stale` |

`UNKNOWN` is required. It is used after reconnect, missing notification windows, or conflicting observations.

### 7.4.3 Mutation Idempotency

Every SDK DCP mutation carries a client-generated `request_id` when the target profile supports it. If the target equipment does not support request IDs, the SDK records a local idempotency key:

```
(equipment_name, operation, plan_id, normalized_plan_definition_hash)
```

The SDK retry policy is:

- retry transport failures only when the operation is idempotent or can be reconciled;
- never blindly retry `DefinePlan`, `ActivatePlan`, `DeactivatePlan`, or `DeletePlan` after an unknown server outcome;
- after unknown outcome, reconcile with `GetDefinedPlanIds`, `GetActivePlanIds`, and `GetPlanDefinition`.

### 7.4.4 Reconciliation

SDK must reconcile DCP projection after:

- SDK startup
- equipment reconnect
- Consumer reconnect
- missed notification sequence
- write operation timeout
- duplicate notification detection

Reconciliation reads equipment state, updates projections, and emits a local projection event. It does not create synthetic equipment notifications.

## 7.5 Consumer Stream Contract

### 7.5.1 Connection Establishment

For Consumer-targeted DCPs:

1. SDK starts the Consumer gRPC server before session establishment completes.
2. SDK provides Consumer endpoint and identity during session establishment.
3. Equipment calls `ConfirmConnection` as a reachability check. E132.2 defines empty request and response messages for this call.
4. SDK validates equipment identity from mTLS channel identity and the local connection registry. Session correlation is derived from the E132 session routing state and subsequent Consumer stream context, not from `ConfirmConnection` payload fields.
5. When the owning E132 session routes operational or notification messages to the Consumer, DCP activation may proceed only after the Consumer route is reachable.

### 7.5.2 Stream Failure

When a Consumer stream fails:

- equipment buffers or deactivates according to its configured profile;
- SDK marks Consumer status degraded;
- SDK does not assume data loss until reconciliation confirms the gap;
- replayed records must carry replay quality markers.

## 7.6 Ingestion Acknowledgement Contract

For Phase 1 SDK Consumer ingestion, a record is accepted after it is parsed, normalized, and appended to the in-memory history store. This means Phase 1 does not provide restart durability.

For the target durable SDK Consumer ingestion model, a record is accepted only after it is written to the durable queue.

| Step | Required Before Ack? | Notes |
|---|---|---|
| Parse protobuf message | Yes | Invalid messages are rejected and counted |
| Normalize to domain record | Yes | Includes record ID, timestamps, quality, sequence |
| Write durable queue | Yes | This is the durability boundary |
| Write hot cache | No | Failure degrades low-latency reads but does not lose data |
| Write InfluxDB | No | Async persistent query store |

If durable queue write fails, SDK must reject or fail the stream according to overflow policy. It must not expose the record through hot cache first.

## 7.7 Ordering and Replay

Ordering is guaranteed per `(equipment_name, stream_id, plan_id)` when the equipment provides sequence numbers.

The SDK does not guarantee global ordering across equipment, plans, streams, or notification classes. Query APIs may sort by equipment timestamp, ingestion timestamp, or sequence number, but must expose which ordering was used.

Replay rules:

- replay uses durable queue order within the same stream key;
- duplicate records are suppressed or updated using the data contract identity key;
- replayed records keep original equipment timestamp and receive a new `replayed_at`;
- replay quality marker must be visible to query callers.

## 7.8 Failure Mode Requirements

| Failure | Required Behavior |
|---|---|
| SDK restart | Phase 1: lose in-memory history and establish a new session; target: reload session checkpoint, warm hot cache, reconcile DCP state |
| Equipment restart | Re-establish session, detect frozen/closed sessions, reconcile plans |
| InfluxDB outage | Continue ingestion until durable queue capacity is reached |
| Durable queue full | Apply configured overflow policy and emit metric/audit event |
| Notification gap | Mark affected projection `UNKNOWN`, reconcile before writes |
| Duplicate replay | Suppress or update deterministically according to conflict policy |
| Clock drift | Preserve equipment timestamp and ingestion timestamp |

## 7.9 Test Obligations

Runtime tests must cover:

- reconnect after stream break
- reconnect after equipment restart
- DCP mutation timeout with unknown outcome
- notification gap and projection reconciliation
- Consumer stream failure and replay
- durable queue full behavior
- duplicate suppression
- query result ordering after replay
