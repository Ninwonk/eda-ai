# Python SDK Phase 3 - Durable Persistence Design

## 1. Goal

Phase 3 turns `SdkPersistencePort` from a Phase 1 in-memory boundary into a restart-tolerant persistence layer. The SDK must accept Consumer records only after the durable ingestion boundary is satisfied, preserve public query APIs, and provide a query-store implementation suitable for operational history.

The reference implementation uses a SQLite-backed durable queue/checkpoint store and an InfluxDB-compatible time-series query store, but callers continue to interact only with SDK domain models.

## 2. Scope

| Area | Included in Phase 3 | Deferred |
|---|---|---|
| Durable queue | SQLite-backed append queue for DCRs, events, exceptions, and notifications | Distributed queue implementations |
| Query store | InfluxDB or equivalent adapter behind `SdkPersistencePort` | Vendor-specific analytical warehouses |
| Hot cache | Recent-window in-memory cache populated after durable acceptance | Advanced cache partitioning |
| Startup recovery | Queue replay, hot-cache warming, non-secret checkpoint reload | Session resumption beyond runtime-contract limits |
| Idempotency | Duplicate suppression and deterministic conflict policy across queue, cache, and query store | Cross-equipment global ordering |
| Retention | Configurable raw retention and optional downsampling task definitions | Full production data lifecycle governance |

## 3. Design Points

### 3.1 Persistence Architecture

Phase 3 splits storage into three internal components:

| Component | Responsibility |
|---|---|
| `DurableWriteQueue` | SQLite-backed append and replay queue; ingestion acknowledgement boundary |
| `HotCache` | Recent-window read optimization after durable acceptance |
| `QueryStore` | Durable query backend, initially InfluxDB-compatible |

`SdkPersistencePort` remains the only dependency of the Consumer and facade query code. The durable implementation composes the three components internally.

### 3.2 Ingestion Acknowledgement Boundary

For durable profiles, Consumer ingestion follows the runtime contract:

1. Parse protobuf message.
2. Normalize into `DataRecord`, `EventRecord`, `ExceptionRecord`, or `NotificationRecord`.
3. Compute identity key and quality markers.
4. Append to `DurableWriteQueue`.
5. Only after queue acceptance, expose the record to `HotCache`.
6. Asynchronously flush accepted records to `QueryStore`.

If the queue append fails, the record is rejected and must not appear in hot cache or query results.

### 3.2.1 Consumer Stream Wire-Level Behavior

The SDK Consumer must map durable acceptance to concrete stream behavior. Because the generated E134 Consumer stream shape may not expose an application-level per-record acknowledgement message, Phase 3 uses these rules:

| Condition | SDK Consumer Behavior | Simulator Observation |
|---|---|---|
| Parse, normalize, and queue append succeed | Continue reading the stream and allow the next inbound message | Record is considered accepted by the SDK |
| Parse or transform fails for a malformed payload | Return a stream error or close the stream with a typed SDK/protocol error according to generated gRPC capabilities | Simulator marks delivery failed and follows retry/drop policy |
| Durable queue append fails due to transient storage error | Stop accepting new messages for the affected stream; return stream error or close stream with retryable status | Simulator keeps or retries buffered delivery according to Phase 3 delivery policy |
| Durable queue is full | Apply SDK overflow policy, then return stream error/close if ingestion cannot safely continue | Simulator observes backpressure/failure and applies its delivery buffer overflow policy |
| QueryStore flush fails after queue acceptance | Keep stream open; record remains accepted in durable queue and is retried asynchronously | Simulator does not retry the already accepted record unless the stream later fails before subsequent records |

For bidirectional streams where the generated protobuf includes an explicit response, ack, or status message, the SDK sends the positive response only after durable queue acceptance. For streams without explicit per-record ack, successful continuation of stream consumption is the acknowledgement boundary; closing or failing the stream means the current or subsequent records must be treated as not durably accepted unless their identity appears in the SDK durable queue.

The SDK must expose accepted sequence checkpoints through `ConsumerStatus` so simulator-side replay tests can distinguish records accepted before stream failure from records that need replay.

### 3.3 SQLite Queue and Checkpoints

The SQLite queue stores:

- record class and serialized domain payload;
- identity key and identity confidence;
- equipment, stream, plan, and sequence fields where available;
- queue state: `pending`, `flushing`, `flushed`, `failed`, or `dead_letter`;
- insertion, last attempt, persisted, and replay timestamps;
- retry count and last error summary.

The checkpoint store persists non-secret operational state only:

- last accepted sequence per stream key;
- last flushed queue position per query-store bucket;
- hot-cache warm window markers;
- DCP projection snapshot references where allowed by the runtime contract.

It must not store ACL passwords, challenge hashes, private keys, or raw credential material.

### 3.4 Query Store Mapping

The reference query store follows the root data contract:

- equipment time is the default time-series timestamp;
- `received_at`, `persisted_at`, and `replayed_at` remain visible fields;
- allowed tags are limited to low-cardinality identifiers;
- manufacturing context and free-form descriptions default to fields;
- typed value fields are used for scalar parameter values;
- replay and duplicate quality markers are preserved.

The implementation should keep the InfluxDB adapter replaceable so C# and C++ SDKs can use equivalent stores while matching public query semantics.

### 3.5 Hot Cache and Query Merge

Hot cache is a read optimization, not a durability boundary:

- records enter hot cache only after durable queue acceptance;
- cache eviction never deletes queued or query-store records;
- startup warming reads the latest configured window from query store;
- warmed records are marked `local_only` until live reconciliation completes;
- query merge suppresses duplicates by `record_id`.

Queries spanning both hot cache and query store must return one deterministic result set with explicit query metadata.

### 3.6 Replay and Conflict Policy

Replay drains queue records in durable order within the same stream key. Duplicate handling is deterministic:

| Case | Behavior |
|---|---|
| Same preferred identity and same payload | Suppress duplicate and increment duplicate diagnostics |
| Same preferred identity and changed payload | Apply configured conflict policy: reject, update, or dead-letter |
| Fallback identity match | Suppress only when payload hash also matches |
| Query-store outage | Keep retrying until queue capacity or overflow policy is reached |

Replayed records keep original equipment time and receive `replayed_at`.

## 4. Interface and State Impact

### 4.1 Public API Stability

Phase 3 must preserve these Phase 1/2 public query methods:

- `query_collected_data`
- `query_events`
- `query_exceptions`
- `query_notifications`
- `get_consumer_status`

Callers do not choose SQLite or InfluxDB directly through the API. Storage behavior is configured through SDK configuration.

### 4.2 Configuration Additions

Phase 3 adds configuration for:

- durable queue path, capacity, replay batch size, and overflow policy;
- query-store URL, credentials, bucket names, retention, and write batching;
- hot-cache window and startup warming behavior;
- conflict policy and duplicate diagnostics;
- durable checkpoint encryption key reference when checkpoint encryption is enabled.

### 4.3 Runtime State Impact

`ConsumerStatus` gains durable persistence fields:

- queue depth by record class;
- oldest queued record age;
- flush lag;
- replay state;
- query-store health;
- hot-cache warm status;
- duplicate and dead-letter counts.
- last durable accepted sequence per stream key;
- last stream failure status and retryability.

Records gain `persisted_at` and `replayed_at` where applicable.

## 5. Test and Acceptance Criteria

- Consumer ingestion acknowledges records only after SQLite durable queue acceptance.
- Wire-level Consumer behavior is deterministic: explicit ack/status messages, when available, are sent only after queue acceptance; otherwise stream continuation is treated as acceptance and stream close/error is treated as non-acceptance beyond the last durable checkpoint.
- SDK restart reloads queue/checkpoint state and can replay pending records without duplicate query results.
- Query APIs return the same domain model shape whether records come from hot cache, query store, or merged results.
- InfluxDB outage does not lose accepted records until configured queue capacity is reached.
- Queue overflow follows the configured policy and exposes status plus audit/metric diagnostics.
- Duplicate and replayed records preserve quality markers and deterministic identity behavior.
- Hot-cache warming loads the configured recent window and marks warmed records as `local_only` until live reconciliation completes.
- Durable persistence tests do not require callers to change Phase 1/2 public APIs.
