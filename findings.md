# Findings

## Existing Documentation Conflicts

- `docs/02-eda-sdk.md`, `docs/05-runtime-contracts.md`, and `docs/06-data-contract.md` currently describe SDK durable queue, hot cache, and InfluxDB as near-term responsibilities.
- The new plan requires SDK Phase 1 to keep historical data, historical events, and historical exceptions in memory only, while reserving a persistence port/interface for later phases.
- `docs/03-mcp-adapter.md` already treats MCP as a thin adapter, but its Phase 1 scope should be narrowed to historical query tools for the first MVP.
- Simulator docs already include ACL/auth/session/DCP responsibilities, but need a local MVP plan that makes Phase 1 explicitly in-memory for sessions and DCPs, with persistence interfaces reserved.

## Agreed Phase 1 Boundary

- Simulator: SEMI-facing equipment simulator, auth/ACL, in-memory sessions, in-memory DCP state, generated DCR/event/exception push, persistence port reserved.
- SDK: connect, health/discovery basics, DCP management, Consumer receive path, in-memory history store, SDK persistence port reserved but no durable implementation.
- MCP Adapter: query historical data, events, exceptions, notifications/status from SDK memory; no DCP write tools in the smallest MVP unless explicitly enabled later.
- Agent: not a required Phase 1 implementation dependency; can be documented as a manual/experimental consumer path.
