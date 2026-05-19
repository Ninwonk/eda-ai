# Python SDK Phase 4 - Runtime Reliability Design

## 1. Goal

Phase 4 hardens the Python SDK runtime around reconnects, DCP projection reconciliation, Consumer stream recovery, replay visibility, clock drift diagnostics, and multi-equipment operation. The SDK must follow the runtime contract consistently when equipment state is uncertain.

Phase 4 builds on Phase 3 durable persistence. It does not add new AI governance semantics; those are completed in Phase 5.

## 2. Scope

| Area | Included in Phase 4 | Deferred |
|---|---|---|
| Session recovery | Reconnect, degraded state, ready-state gating, and cleanup behavior | Vendor-specific persistent session resume beyond profile support |
| DCP projection | Projection states, reconciliation after reconnect/gap/timeout, mutation idempotency | Autonomous DCP optimization |
| Consumer recovery | Stream failure handling, replay markers, gap diagnostics, status reporting | Equipment-side delivery buffer implementation |
| Multi-equipment | Independent connection registries, per-equipment state, aggregate status | Cross-equipment transaction semantics |
| Diagnostics | Clock drift, queue lag, stream lag, projection confidence, duplicate/replay counts | Full observability backend deployment |
| Notify-then-query readiness | Metadata/DCP notification state that can drive later workflows | Agent runtime ownership of proactive workflows |

## 3. Design Points

### 3.1 Connection State Machine

Each equipment connection maintains a local SDK state derived from the runtime contract:

| State | SDK Meaning |
|---|---|
| `CONNECTING` | Authentication or channel setup is in progress |
| `ESTABLISHED` | Session and required streams are healthy |
| `DEGRADED_READ_ONLY` | Live equipment state is uncertain; local durable reads may continue |
| `RECONCILING` | SDK is refreshing session, DCP, and Consumer projections |
| `DISCONNECTED` | Transport/session is down and reconnect is pending |
| `CLOSING` | Close is in progress and new operations are rejected |
| `CLOSED` | No active session exists |

Adapters must not treat transitional states as authoritative equipment states. Write/admin operations are blocked while the target equipment is `DISCONNECTED`, `RECONCILING`, or `DEGRADED_READ_ONLY`.

### 3.2 Reconnect Flow

On session stream break, Consumer stream break, or unary transport failure:

1. Mark affected equipment state degraded.
2. Stop new write/admin operations for that equipment.
3. Continue local durable read queries when configured and label them `local_only`.
4. Re-establish channel and session according to compatibility profile.
5. Reopen Consumer routes and wait for reachability confirmation.
6. Reconcile DCP projection with `GetDefinedPlanIds`, `GetActivePlanIds`, and `GetPlanDefinition`.
7. Reconcile Consumer sequence state and queue replay state.
8. Mark equipment ready only after projections are no longer `UNKNOWN`.

### 3.3 DCP Projection and Mutation Handling

The SDK implements `PlanStateProjection` with:

- `projected_state`
- `definition_revision`
- `source`
- `source_event_id`
- `sequence_number`
- `equipment_time`
- `observed_at`
- `confidence`

Unknown mutation outcomes are reconciled before retry or follow-up writes. The SDK must not blindly retry `DefinePlan`, `ActivatePlan`, `DeactivatePlan`, or `DeletePlan` after timeout unless the operation is proven idempotent by the target profile.

### 3.4 Consumer Stream Recovery

Consumer status tracks operational, notification, session, and metadata streams independently:

| Field | Meaning |
|---|---|
| `stream_state` | `starting`, `healthy`, `degraded`, `replaying`, `stopped` |
| `last_message_at` | SDK receive time of the last message |
| `last_sequence_number` | Latest sequence per stream key where available |
| `gap_detected` | Whether sequence or time-window gap was observed |
| `replay_count` | Records replayed from durable queue |
| `dropped_count` | Known dropped diagnostic count |

The SDK does not assume data loss until reconciliation or explicit equipment diagnostics confirm the gap.

### 3.5 Clock Drift and Ordering Diagnostics

Phase 4 exposes clock drift as an operational diagnostic:

- `equipment_time` minus `received_at`;
- per-equipment drift summary;
- warning threshold configuration;
- query metadata showing sort key and time basis.

The SDK still does not correct equipment time during ingestion. It preserves both timestamps.

### 3.6 Multi-Equipment Isolation

All runtime state is scoped by `equipment_name`. A failure in one equipment connection must not block reads, writes, streams, or queue replay for another equipment unless they share an explicitly configured resource that is unavailable.

Multi-equipment APIs must handle ambiguity:

- if one equipment is configured, an omitted equipment name may use it as default;
- if multiple equipment connections are configured, omitted equipment name raises `AmbiguousEquipmentError`;
- aggregate status calls may return all equipment states.

## 4. Interface and State Impact

### 4.1 Public API Additions

Phase 4 may add read-only diagnostics:

- `get_runtime_status(equipment_name=None)`
- `get_plan_projection(equipment_name, plan_id=None)`
- `reconcile(equipment_name, scope=None)`
- `get_stream_status(equipment_name=None)`
- `get_clock_drift(equipment_name=None)`

`reconcile` is diagnostic/admin-adjacent but does not mutate equipment state. In production governance it is classified as `diagnostic` unless a future implementation adds equipment mutations.

### 4.2 Error and Status Impact

The SDK adds or completes typed errors:

- `EdaRecoveryInProgressError`
- `EdaProjectionUnknownError`
- `EdaAmbiguousEquipmentError`
- `EdaConsumerStreamError`
- `EdaMutationOutcomeUnknownError`

These errors must preserve enough context for adapters to return actionable messages without exposing secrets.

### 4.3 Persistence Impact

Durable queue replay and query-store writes continue during runtime recovery when safe. Replayed records must carry quality markers and `replayed_at`; local durable reads during degraded recovery must be labeled `local_only`.

## 5. Test and Acceptance Criteria

- Session stream break moves the equipment into degraded/reconnect state and blocks writes until reconciliation completes.
- Equipment restart creates a new valid session or resumes the prior one only when the compatibility profile allows it.
- DCP mutation timeout triggers reconciliation before retry or follow-up mutation.
- Notification sequence gaps mark affected plan projections `UNKNOWN` until reconciled.
- Consumer stream failures expose degraded status, preserve accepted records, and mark replayed records.
- Multi-equipment tests prove one failed equipment does not block unrelated equipment connections.
- Query results expose time basis, ordering, replay markers, and local-only markers during degraded reads.
- Runtime reliability tests cover reconnect, mutation ambiguity, Consumer replay, duplicate suppression, queue lag, and clock drift diagnostics.
