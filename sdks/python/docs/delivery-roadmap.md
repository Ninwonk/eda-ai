# Python SDK Delivery Roadmap

## Phase 1 - Smallest MVP

Deliver the in-memory SDK loop described in [phase1-smallest-mvp.md](phase1-smallest-mvp.md):

- E132 connect/disconnect/health/discovery;
- E134 DCP management;
- E134 Consumer receive path;
- in-memory historical data/event/exception/notification store;
- query APIs for MCP Adapter;
- `SdkPersistencePort` with in-memory implementation.

## Phase 2 - Metadata and Query Completeness

Detailed design: [phase2-metadata-query-completeness.md](phase2-metadata-query-completeness.md)

- Add full E125 metadata query coverage.
- Add richer protobuf-to-domain transforms.
- Add query filters for locator, node ID, severity, event type, parameter names, and time basis.
- Add deterministic duplicate suppression diagnostics.
- Add contract tests for domain model serialization.

## Phase 3 - SDK Durable Persistence

Detailed design: [phase3-durable-persistence.md](phase3-durable-persistence.md)

- Add durable queue and query store implementations behind `SdkPersistencePort`.
- Add SQLite for local durable queue/checkpoint.
- Add InfluxDB or equivalent time-series backend for query storage.
- Add startup warming and recovery rules.
- Preserve Phase 1 public query APIs.

## Phase 4 - Runtime Reliability

Detailed design: [phase4-runtime-reliability.md](phase4-runtime-reliability.md)

- Add DCP projection reconciliation after reconnect and mutation timeout.
- Add Consumer stream failure handling, replay markers, and status reporting.
- Add clock drift visibility and quality markers.
- Add multi-equipment connection management.

## Phase 5 - Governance and Multi-Language Readiness

Detailed design: [phase5-governance-multilanguage.md](phase5-governance-multilanguage.md)

- Add full `GovernedEdaService` policy, approval, rate-limit, and audit behavior.
- Publish shared SDK contract fixtures under `sdks/contract`.
- Align Python behavior with future C# and C++ SDK contract tests.
- Add packaging and versioning rules.
