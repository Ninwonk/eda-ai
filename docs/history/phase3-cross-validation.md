# Phase 3 Cross-Module Validation Plan

> Historical document: retained for traceability. Current alpha scope and acceptance criteria live in [../../ALPHA.md](../../ALPHA.md).

## 1. Objective

Phase 3 validates durable ingestion, replay, transport identity, and delivery reliability across Simulator, Python SDK, and MCP Adapter.

The goal is to prove that operational data is not acknowledged or exposed as durable data until it crosses the SDK durability boundary, and that reconnect/replay behavior remains deterministic for the storage and delivery failures that Phase 3 owns. Full SDK runtime recovery and degraded read-only semantics are validated in Phase 4.

Agent behavior is out of scope for this validation plan.

## 2. Validation Boundary

| Component | Phase 3 Validation Responsibility |
|---|---|
| Simulator | Sequence records per plan/stream, buffer bounded delivery, apply overflow policy, reconnect to SDK Consumer, and emit replay/late/drop markers |
| Python SDK | Write Consumer records to durable queue before acknowledgement, replay to query store, merge hot cache and query store without duplicates, expose Consumer status |
| MCP Adapter | Use hardened transport, map authenticated MCP identity into governance, enforce request bounds, and audit every tool call |

## 3. Startup and Fixture Requirements

1. Start simulator with delivery buffer and sequence markers enabled.
2. Start SDK with durable queue, hot cache, and query store profile enabled.
3. Start MCP over Streamable HTTP or SSE with authenticated identity headers.
4. Use a deterministic high-frequency DCP that can produce enough records to test buffer depth and replay.
5. Configure a bounded query window and result-row limit in governance policy.

## 4. Required Cross-Checks

| Check | Modules | Pass Criteria |
|---|---|---|
| Durable acknowledgement boundary | Simulator + SDK | SDK sends explicit stream ack/status only after durable queue acceptance when the protobuf stream supports it; otherwise continued stream consumption is treated as acceptance and stream failure is reconciled against SDK durable accepted sequence checkpoints |
| Hot cache/query store merge | SDK + MCP | MCP query results match SDK query results and contain no duplicate `record_id` values |
| Consumer reconnect replay | Simulator + SDK | After SDK Consumer interruption, simulator reconnects and replayed records carry replay/late quality markers |
| Queue outage behavior | SDK + MCP | InfluxDB/query-store outage does not stop ingestion until durable queue capacity is reached; MCP status reports degraded persistence |
| Transport identity | MCP + SDK | MCP authenticated user/client identity appears in governance request and audit events |
| Sequence and ordering | Simulator + SDK | Query results expose ordering basis and preserve per-plan sequence monotonicity where the simulator provides sequence numbers |

## 5. Failure Injection Tests

| Failure | Expected Result |
|---|---|
| SDK Consumer process restarts | Simulator retries Consumer connection; SDK establishes new session or reconciles according to profile |
| Query store is unavailable | Durable queue grows; MCP status reports degraded storage; no records appear as durable query-store records before write succeeds |
| Durable queue fills | SDK stops accepting affected stream records, exposes metric/status, and returns stream error or close when ingestion cannot safely continue; simulator receives failure/backpressure and follows delivery overflow policy |
| Duplicate replay occurs | SDK suppresses or merges duplicates by identity key; MCP result set remains deterministic |
| MCP user exceeds rate limit | Governance returns rate-limited response and writes audit event |

## 6. Evidence

Phase 3 validation produces:

- Consumer reconnect timeline with simulator and SDK timestamps;
- durable queue acceptance and replay logs;
- Consumer stream ack/close/error transcript or generated-stream equivalent;
- query result samples showing `quality`, `sequence_number`, `received_at`, and `replayed_at`;
- MCP transport identity and audit examples;
- duplicate suppression diagnostics.

## 7. Pass/Fail Criteria

Phase 3 passes when:

- data delivery survives transient Consumer and query-store failures without violating the durability boundary;
- replayed and late records are visible through the SDK data contract;
- MCP never becomes a data store or high-throughput stream;
- authenticated identity, request bounds, audit, and optional local rate limits behave consistently.

Phase 3 fails when:

- SDK sends explicit ack/status before durable queue acceptance, or continues consuming stream records after durable queue failure without marking the failure boundary;
- replay creates duplicate public query records;
- transport identity is missing from governance audit.
