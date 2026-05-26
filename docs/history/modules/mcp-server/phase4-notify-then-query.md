# MCP Adapter Phase 4 - Notify-Then-Query Design

## 1. Goal

Phase 4 adds lightweight MCP notifications for clients that support reactive workflows. Notifications announce that new data, events, exceptions, metadata revisions, or Consumer state changes are available. Clients then use existing query tools and resources to fetch details.

MCP remains a tool/resource interface, not the primary high-throughput EDA data stream. Operational data continues to enter the system through the SDK Consumer path and SDK persistence contract.

## 2. Scope

| Area | Included in Phase 4 | Deferred |
|---|---|---|
| Notifications | Lightweight "resource updated" or "new records available" signals | Full DCR/event payload streaming over MCP |
| Sources | SDK notification/query store signals, Consumer status changes, metadata revision changes | Adapter polling raw equipment streams |
| Client behavior | Notify-then-query workflow using existing MCP tools | Autonomous long-running agent runtime ownership |
| Payloads | Equipment name, record class, time window hint, count hint, resource URI, correlation ID | Raw high-volume data records |
| Backpressure | Coalescing, minimum interval, dropped-notification markers | Exactly-once notification delivery |
| Governance | Read policy for subscription and follow-up query tools | Notification-triggered writes |

Proactive stream processing that requires continuous stateful reasoning belongs in a dedicated Agent Client/Runtime. MCP notifications are only hints that make AI clients aware that a follow-up query may be useful.

## 3. Design Points

### 3.1 Notification Types

| Notification | Trigger | Follow-Up |
|---|---|---|
| `eda.records.available` | SDK accepted new `DataRecord`, `EventRecord`, `ExceptionRecord`, or `NotificationRecord` into its store | `eda_query_collected_data`, `eda_query_events`, `eda_query_exceptions`, or `eda_query_notifications` |
| `eda.consumer.status.changed` | SDK Consumer receive state, lag, retention, or error state changes | `eda_get_consumer_status` |
| `eda.metadata.revision.changed` | SDK observes an E125 metadata revision change | metadata tools or resources |
| `eda.plan.state.changed` | SDK DCP projection changes after reconcile or notification | DCP read tools |

Notification names are adapter-level MCP events. They must not redefine SEMI notification message shapes.

### 3.2 Payload Contract

Notification payloads are intentionally small:

```json
{
  "equipment_name": "simulator-a",
  "record_class": "exception",
  "resource_uri": "eda://simulator-a/exceptions/current",
  "time_basis": "equipment_time",
  "start_time": "2026-05-19T00:10:00Z",
  "end_time": "2026-05-19T00:11:00Z",
  "count_hint": 3,
  "quality_hints": ["simulated"],
  "correlation_id": "..."
}
```

Rules:

- payloads include hints only, not full record payloads;
- `count_hint` can be approximate;
- time windows are best-effort hints for follow-up queries;
- quality hints use data-contract markers such as `simulated`, `late`, `replayed`, or `partial`;
- missing notification delivery must not affect SDK ingestion or query correctness.

### 3.3 Subscription and Delivery

The adapter may expose notification subscriptions through MCP features supported by the selected client and transport. Subscription requests are governed read operations.

Delivery rules:

- coalesce repeated notifications for the same equipment, record class, and short time window;
- enforce per-client notification rate limits;
- include a dropped/coalesced marker when notifications are suppressed;
- never block SDK ingestion on MCP client delivery;
- never acknowledge SDK ingestion on behalf of MCP notification delivery;
- on client reconnect, require the client to query by time window rather than replaying adapter-local notification history.

### 3.4 Query Flow

Expected client flow:

1. Receive `eda.records.available`.
2. Select the follow-up query tool from `record_class`.
3. Query using the provided equipment name and time window hint.
4. Summarize results using returned typed records and quality markers.

If the query returns fewer records than `count_hint`, the client should treat the hint as advisory and rely on SDK query results as authoritative.

### 3.5 Relationship to Agent Runtime

Phase 4 does not make MCP the Agent Runtime. If a use case needs continuous stream processing, long-lived memory, workflow budgets, or autonomous escalation, the system should use a dedicated Agent Client/Runtime that consumes a separate event stream and shares governance decisions with MCP.

MCP continues to provide:

- governed query tools;
- metadata and status resources;
- lightweight availability notifications;
- approval-gated operational tools when configured.

## 4. Governance and Security Impact

- Notification subscription is a governed read operation.
- Payloads must not leak raw high-volume operational data, credentials, certificate material, or unrestricted metadata.
- Per-client notification rate limits prevent notification storms from becoming prompt or transport floods.
- Follow-up query tools enforce the normal query bounds, identity checks, and audit requirements.
- Notifications do not authorize writes. Any follow-up DCP or admin action still goes through the normal approval path.
- Audit records should include subscription creation, subscription denial, and dropped/coalesced notification summaries.

## 5. Tests and Acceptance Criteria

Phase 4 is accepted when:

- A supported MCP client can receive lightweight availability notifications and then query details through existing tools.
- Notification payloads contain only equipment name, class, resource URI, time-window hints, count/quality hints, and correlation ID.
- Adapter notification delivery does not block SDK ingestion or alter SDK acknowledgement behavior.
- Coalescing and rate limits prevent repeated high-frequency DCRs from producing unbounded MCP notifications.
- Follow-up query results remain authoritative when notification hints are approximate.
- Reconnect behavior requires query-by-window and does not rely on adapter-local replay state.
- Tests cover records available, Consumer status change, metadata revision change, coalescing, dropped notification markers, subscription denial, and query-after-notification.
