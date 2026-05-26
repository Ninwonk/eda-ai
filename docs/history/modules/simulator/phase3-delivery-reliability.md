# Simulator Phase 3 - Delivery Reliability Design

## 1. Goal

Phase 3 makes simulator operational data delivery predictable under stream breaks, Consumer restarts, backpressure, and simulator restarts.

The key outcome is a simulator that can exercise the runtime contract for DCP reconciliation, bounded buffering, replay markers, duplicate suppression inputs, delivery state notifications, and Consumer reconnect behavior.

## 2. Phase 3 Scope

| Area | Included in Phase 3 | Deferred |
|---|---|---|
| Delivery identity | Per-plan or per-stream sequence numbers and stable record IDs | Global total ordering across all streams |
| Buffering | Durable bounded delivery buffer per stream key | Infinite retention or archival storage |
| Replay | Replay pending buffered records after reconnect with replay quality markers | SDK-side duplicate suppression implementation |
| Consumer reconnect | ConfirmConnection retry, stream re-establishment, suspended DCP routing | Agent proactive runtime |
| Backpressure | Buffer depth, high-watermark handling, overflow policy, metrics | Auto-scaling delivery workers |
| Notifications | DCP lifecycle and delivery-state notifications | Non-standard business workflow notifications |
| Reconciliation | Queryable plan state and delivery status for SDK recovery | Blind retry of unknown DCP mutations |
| Transport hardening | Consumer identity validation through configured TLS/mTLS profile | Full certificate lifecycle automation |

## 3. Design Points

### 3.1 Delivery Stream Keys

Every generated and delivered record must carry enough identity for replay and duplicate handling:

```text
(equipment_id, session_id_hash, destination_id, plan_id, stream_kind, sequence_number)
```

`stream_kind` distinguishes operational data, data-collection notifications, metadata notifications, and session notifications. Sequence numbers are monotonic within a stream key and are persisted before delivery is attempted.

### 3.2 Durable Delivery Buffer

The delivery buffer is a Phase 3 extension of `SimulatorPersistencePort`.

Required operations:

```python
class SimulatorPersistencePort:
    async def enqueue_delivery_record(self, record: DeliveryRecord) -> None: ...
    async def mark_delivery_attempt(self, record_id: str, attempt: DeliveryAttempt) -> None: ...
    async def mark_delivered(self, record_id: str, delivered_at: datetime) -> None: ...
    async def query_pending_delivery(self, stream_key: StreamKey, limit: int) -> list[DeliveryRecord]: ...
    async def mark_dropped(self, record_id: str, reason: str) -> None: ...
```

The simulator acknowledges its internal generation step only after the record has been accepted into the durable delivery buffer. This makes simulator replay deterministic after process restart.

### 3.3 Buffer Limits and Overflow Policy

Buffer limits are configured per destination and per plan:

| Policy | Behavior |
|---|---|
| `block_generation` | Pause generation for affected plan when buffer is full |
| `drop_oldest` | Drop oldest undelivered records and emit dropped diagnostics |
| `drop_newest` | Reject new records while retaining older buffered records |
| `deactivate_plan` | Deactivate affected plan and emit DCP notification |

The default production-like policy is `deactivate_plan` for long outages and `block_generation` for short backpressure. Local development may use smaller buffers with `drop_oldest`.

Dropped records are never silently discarded. A diagnostic or notification record with quality `dropped_before_delivery` is emitted when the profile supports simulator extensions.

### 3.4 Consumer Reconnect Flow

When a Consumer stream fails:

1. mark the Consumer route `DEGRADED`;
2. move affected active plans to delivery-suspended state while keeping DCP authority intact;
3. continue generation only if the configured buffer policy allows it;
4. retry `ConfirmConnection` with exponential backoff and jitter;
5. verify Consumer identity from the configured transport profile;
6. re-open Consumer data and notification streams;
7. replay buffered records in stream-key order with quality `replayed`;
8. emit delivery-recovered notification and update plan performance state.

If reconnect exceeds the configured window, the affected plans follow the selected overflow policy and the SDK must be able to reconcile through standard E134 plan queries.

### 3.5 DCP Mutation Reliability

Phase 3 hardens E134 DCP lifecycle behavior:

- `DefinePlan`, `ActivatePlan`, `DeactivatePlan`, and `DeletePlan` persist state before returning success.
- Unknown outcomes caused by server-side cancellation are avoided where possible by atomic state transitions.
- Activation validates Consumer reachability when the E132 session routes operational data to Consumer.
- Active plan IDs and plan definitions reflect durable equipment authority.
- Hibernation or suspension caused by performance/backpressure is exposed through standard notification paths where possible and simulator-labeled diagnostics where not.

### 3.6 Metrics and Diagnostics

Required metrics:

- active delivery streams by destination and state;
- per-plan generated, delivered, replayed, dropped, and failed record counts;
- delivery buffer depth and age of oldest pending record;
- Consumer reconnect count and duration;
- delivery attempt latency;
- stream backpressure high-watermark count;
- DCP suspended/hibernated count.

Diagnostics must preserve enough detail for tests without logging high-volume payload bodies.

## 4. Interface and State Impact

### 4.1 Service Interface Impact

No SEMI protobuf message shape is redefined. Phase 3 uses standard E134 streams and notifications where available.

Simulator-specific delivery diagnostics are profile-labeled extensions. SDK and MCP callers must not depend on them for strict SEMI behavior.

### 4.2 State Model Impact

New state:

| State | Meaning |
|---|---|
| `DeliveryRecord` | Durable queued operational or notification payload plus identity |
| `DeliveryAttempt` | Attempt timestamp, destination, outcome, error class |
| `DestinationState` | `READY`, `DEGRADED`, `RECONNECTING`, `FAILED`, `CLOSED` |
| `PlanDeliveryState` | `DELIVERING`, `SUSPENDED`, `REPLAYING`, `DROPPED`, `DEACTIVATED` |
| `StreamSequenceState` | Last allocated and last delivered sequence per stream key |

Plan delivery state is not a replacement for standard DCP active/inactive authority. It is a simulator runtime state used to explain delivery health.

### 4.3 Runtime Contract Impact

Phase 3 fulfills the simulator side of:

- per-stream ordering;
- replay after Consumer reconnect;
- duplicate-suppression inputs through stable IDs and sequence numbers;
- bounded delivery and explicit overflow behavior;
- DCP reconciliation after notification gaps and delivery failures.

## 5. Testing and Acceptance Criteria

Phase 3 is accepted when these tests pass:

- Sequence numbers are monotonic per stream key and persist across simulator restart.
- Generated records are written to the durable delivery buffer before first delivery attempt.
- Consumer stream break moves route state to degraded and affected plans to suspended/reconnecting delivery state.
- Reconnected Consumer receives buffered records in order with `replayed` quality markers.
- Duplicate delivery attempts preserve the same record identity.
- Buffer overflow follows the configured policy and emits explicit dropped/deactivated diagnostics.
- `GetDefinedPlanIds`, `GetActivePlanIds`, `GetPlanDefinition`, and `GetCurrentPerformanceStatus` allow SDK reconciliation after delivery failure.
- DCP lifecycle notifications are emitted for activation, deactivation, deletion, hibernation, and delivery-affecting state changes where the profile supports them.
- Metrics expose buffer depth, replay count, dropped count, reconnect duration, and delivery lag.
- mTLS-enabled profile rejects Consumer endpoints with invalid identity before activating Consumer-routed plans.

