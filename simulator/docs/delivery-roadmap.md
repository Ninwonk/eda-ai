# Simulator Delivery Roadmap

## Phase 1 - Smallest MVP

Deliver the in-memory simulator loop described in [phase1-smallest-mvp.md](phase1-smallest-mvp.md):

- proto build and generated Python code;
- static Hybrid Bonding equipment model;
- E132 authentication, ACL, session registry;
- E125 metadata reads;
- E134 DCP lifecycle;
- DCR/event/exception generation and push to SDK Consumer;
- `SimulatorPersistencePort` with in-memory/no-op implementation.

## Phase 2 - Durable Simulator Baseline

Detailed design: [phase2-durable-baseline.md](phase2-durable-baseline.md)

- Add SQLite-backed security, ACL, session, DCP, and generated-record persistence.
- Add startup recovery rules for ACL and metadata revision.
- Keep session/DCP recovery conservative: previously active sessions become disconnected or closed unless explicitly resumed.
- Add persistence-backed query support for simulator diagnostics.
- Add audit records for authentication, authorization, ACL changes, session lifecycle, and DCP mutations.

## Phase 3 - Data Delivery Reliability

Detailed design: [phase3-delivery-reliability.md](phase3-delivery-reliability.md)

- Add per-plan sequence handling, bounded delivery buffer, overflow policy, and replay markers.
- Implement Consumer reconnect handling and deterministic DCP behavior when the Consumer is unreachable.
- Add stream backpressure metrics and delivery-failure diagnostics.
- Expand notification streams for DCP lifecycle and delivery state changes.

## Phase 4 - Scenario and Equipment Richness

Detailed design: [phase4-scenario-richness.md](phase4-scenario-richness.md)

- Add scenario runner for normal operation, alarm storm, alignment drift, particle contamination, and bonding force anomaly.
- Add richer state-machine transitions and E164-aligned event IDs.
- Add manufacturing context fields such as recipe, job, wafer, carrier, slot, and process step as simulated data.
- Add configurable parameter patterns and threshold-driven exceptions.

## Phase 5 - Production-Like Security and Operations

Detailed design: [phase5-production-readiness.md](phase5-production-readiness.md)

- Add mTLS enforcement profiles.
- Add credential rotation and stronger lockout policy.
- Add metrics and readiness endpoints.
- Add compatibility profiles for strict SEMI behavior, simulator extensions, and vendor behavior.
- Add SEMI conformance evidence tests.
