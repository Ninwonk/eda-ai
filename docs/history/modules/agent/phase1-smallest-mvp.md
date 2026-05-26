# Agent Phase 1 - Smallest MVP Design

## 1. Goal

The Agent module is not on the critical path for the first MVP. Phase 1 keeps it as an exploration and demo layer that consumes the MCP Adapter or Python SDK to answer historical questions.

The first MVP does not require a custom Agent Client. A custom Agent Client becomes necessary only when the product needs proactive, long-running subscriptions or autonomous workflows driven by streaming events.

## 2. Phase 1 Scope

| Area | Included in Phase 1 | Deferred |
|---|---|---|
| Prompt examples | Example questions for alarms, events, sensor ranges | Production prompt library |
| Tool wrappers | Optional wrappers around MCP query tools or SDK query methods | Autonomous write/admin workflows |
| Memory | None beyond AI client conversation context | Agent-owned long-term memory |
| Streaming | None | Dedicated event stream client |
| Governance | Read-only usage of MCP/SDK governed facade when available | Approval-gated autonomous actions |

## 3. Example Use Cases

| User Question | Required Data Path |
|---|---|
| "What alarms did equipment A have today?" | Agent calls MCP `eda_query_exceptions` |
| "What events happened in the last hour?" | Agent calls MCP `eda_query_events` |
| "What range was BondForce in recently?" | Agent calls MCP `eda_query_collected_data`, then summarizes min/max/latest |
| "Is data still flowing?" | Agent calls MCP `eda_get_consumer_status` |

## 4. Phase 1 Non-Goals

- No direct real-time data stream into the Agent.
- No autonomous DCP creation unless explicitly run in an operator demo.
- No background monitoring loop.
- No Agent-owned storage.

## 5. Acceptance Criteria

- A developer can run manual prompts against MCP query tools.
- Example prompts document the expected tool calls.
- Agent module does not duplicate MCP Adapter or SDK business logic.
- The design clearly identifies when a custom Agent Client is needed.

