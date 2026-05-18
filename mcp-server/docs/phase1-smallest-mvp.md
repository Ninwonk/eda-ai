# MCP Adapter Phase 1 - Smallest MVP Design

## 1. Goal

Phase 1 exposes the first useful AI-facing query surface over the Python SDK. It allows an MCP-compatible AI client to ask historical questions such as:

- What alarms occurred today on equipment A?
- What events happened recently on equipment A?
- What was the recent trend/range of sensor X?

The MCP Adapter remains a thin protocol adapter. It does not own EDA state, parse protobuf messages, store DCRs, or implement SEMI logic.

The SDK initializes Phase 1 connections and DCPs before MCP validation begins. MCP does not own bootstrap in Phase 1.

## 2. Phase 1 Scope

| Area | Included in Phase 1 | Deferred |
|---|---|---|
| Transport | stdio MCP server | Streamable HTTP/SSE deployment hardening |
| Tools | Historical data/event/exception/notification query tools | Connection and DCP bootstrap tools |
| Resources | Read-only connection and Consumer status resources | Rich metadata resource tree |
| Governance | Basic read-only identity context | Approval workflow and rate-limit engine |
| Storage | None; all queries go through SDK | Adapter-local cache or persistence |
| Streaming | None for full data streams | Notify-then-query events or dedicated Agent Client stream |

## 3. Phase 1 Tool Set

| MCP Tool | SDK Method | Purpose |
|---|---|---|
| `eda_query_collected_data` | `query_collected_data` | Retrieve historical DCR values |
| `eda_query_events` | `query_events` | Retrieve historical equipment events |
| `eda_query_exceptions` | `query_exceptions` | Retrieve historical exceptions/alarms |
| `eda_query_notifications` | `query_notifications` | Retrieve DCP/session notifications |
| `eda_get_consumer_status` | `get_consumer_status` | Inspect Consumer receive health and in-memory retention status |
| `eda_list_connections` | `list_connections` | Show connected equipment |

Connection and DCP lifecycle tools are not part of Phase 1 MCP validation. The SDK bootstrap path creates the connection and default DCP before MCP tools are invoked.

## 4. Query Semantics

The adapter maps natural-language intent into explicit tool arguments supplied by the AI client:

| User Intent | Tool Strategy |
|---|---|
| "What alarms happened today?" | Call `eda_query_exceptions` with a day time range and severity filter |
| "What events happened recently?" | Call `eda_query_events` with a recent time range |
| "What range was sensor X in?" | Call `eda_query_collected_data`, then summarize min/max/latest/count |
| "Is the Consumer receiving data?" | Call `eda_get_consumer_status` |

The adapter should return compact JSON with typed records plus optional summary fields. It should not perform heavy analysis that belongs in the Agent or AI client.

## 5. Error Handling

- SDK authentication or authorization failures become MCP tool errors with safe messages.
- Empty result sets are successful responses with `records: []`.
- Query windows outside SDK in-memory retention return a successful response with a `retention_limited: true` marker.
- SDK unavailable returns a retryable MCP error.

## 6. Acceptance Criteria

- MCP client can list connections or read Consumer status.
- MCP client can query DCR history from SDK memory.
- MCP client can query historical events and exceptions.
- MCP Adapter contains no adapter-local data store.
- MCP Adapter does not expose connection or DCP write tools in Phase 1.
