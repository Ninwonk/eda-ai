# MCP Adapter Phase 2 - Operational Tooling Design

## 1. Goal

Phase 2 expands the MCP Adapter from read-only historical query validation into controlled operational tooling for operator and demo contexts.

The adapter remains a thin MCP protocol layer over the SDK. It does not own EDA session state, DCP projection, protobuf parsing, storage, or SEMI-specific behavior. All equipment operations continue to flow through the SDK Phase 2 `GovernedEdaService` skeleton so operation classification, bounds, approval-required decisions, and audit stubs match the shared governance contract. Full production approval providers, rate limiting, durable audit, and multi-language governance evidence remain Phase 5 SDK work.

## 2. Scope

| Area | Included in Phase 2 | Deferred |
|---|---|---|
| Connection tools | Governed connect, disconnect, health check, equipment info, interface discovery | Adapter-owned reconnect logic |
| Metadata tools | Read-only structure, parameter, event, exception, type, unit, and state-machine queries | Adapter-side metadata cache |
| DCP tools | Governed define, activate, deactivate, delete, list, and inspect collection plans | Autonomous DCP optimization |
| Query controls | Required time bounds, row limits, sort basis, summary output | Durable query-store implementation |
| Governance | SDK Phase 2 governance skeleton: read and data-collection-write classes, argument bounds, approval-required response shape, audit summaries | Production approval provider, full rate limiting, durable audit, admin/security tooling by default |
| Transport | stdio remains sufficient for this phase | Production HTTP/SSE hardening |

Admin tools remain disabled unless a later production profile explicitly enables them with mandatory approval. Phase 2 should support demos where a human operator intentionally connects equipment and activates a bounded DCP, not unrestricted agent control of equipment.

## 3. Design Points

### 3.1 Tool Groups

Phase 2 enables the target tool groups already defined in the top-level MCP adapter contract:

| Group | Example Tools | Operation Class |
|---|---|---|
| Connection and session | `eda_connect`, `eda_disconnect`, `eda_health_check`, `eda_get_equipment_info`, `eda_discover_interfaces` | `diagnostic` or `read` |
| Metadata | `eda_get_equipment_structure`, `eda_get_parameters`, `eda_get_events`, `eda_get_exceptions` | `read` |
| DCP read | `eda_list_defined_plans`, `eda_list_active_plans`, `eda_get_plan_definition`, `eda_get_current_performance_status` | `read` |
| DCP write | `eda_define_collection_plan`, `eda_activate_plan`, `eda_deactivate_plan`, `eda_delete_plan` | `data_collection_write` |
| Historical query | `eda_query_collected_data`, `eda_query_events`, `eda_query_exceptions`, `eda_query_notifications` | `read` |

The MCP tool implementation should be mechanical:

1. Extract MCP client and user identity.
2. Validate argument shape and configured bounds.
3. Build a governance request with operation class, equipment name, argument summary, risk attributes, optional approval token, and correlation ID.
4. Call the matching `GovernedEdaService` method.
5. Serialize SDK domain objects into compact MCP JSON.
6. Return governance denials, approval requirements, local rate-limit results when configured, and SDK errors as MCP-safe errors.

### 3.2 Argument Bounds

The adapter enforces protocol-facing input bounds before invoking the SDK:

| Argument Type | Bound |
|---|---|
| Query time range | Required `start_time` and `end_time`, capped by policy |
| Query row count | Required or defaulted `limit`, capped by policy |
| Query time basis | Explicit `equipment_time` or `received_at`; default `equipment_time` |
| Parameter list | Maximum parameter count per call |
| DCP sample interval | Minimum interval configured by policy |
| DCP activation | Maximum active plans and aggregate sample rate delegated to governance |
| Equipment name | Must match a configured SDK equipment key |

Invalid argument shape is an MCP validation error. Arguments that are valid but unsafe are governance denials or approval requirements.

### 3.3 Response Shape

Tool responses use SDK domain JSON names from the data contract. They may include small summaries that help AI clients avoid extra calls:

```json
{
  "equipment_name": "simulator-a",
  "time_basis": "equipment_time",
  "records": [],
  "summary": {
    "count": 0,
    "start_time": "2026-05-19T00:00:00Z",
    "end_time": "2026-05-19T01:00:00Z"
  },
  "retention_limited": false,
  "correlation_id": "..."
}
```

Summaries must not replace typed records for query tools. Heavy trend analysis, root-cause inference, and autonomous planning remain responsibilities of the AI client or Agent layer.

### 3.4 Configuration

Phase 2 adds adapter-local switches only for MCP tool exposure and identity mapping:

```yaml
mcp_server:
  enabled_tool_groups:
    - read_queries
    - connection
    - metadata
    - dcp_read
    - dcp_write
  operator_profile_required_for_writes: true
  query_defaults:
    max_time_range: "24h"
    default_limit: 500
    max_limit: 5000
```

EDA endpoints, credentials, compatibility profiles, and governance policy remain SDK configuration. In Phase 2, governance policy may be a local skeleton policy file with bounded DCP/write rules; Phase 5 replaces or extends it with production approval, rate-limit, and audit providers.

## 4. Governance and Security Impact

- All production-like calls use `GovernedEdaService`; direct `EdaService` use is limited to trusted tests.
- DCP write tools are `data_collection_write` operations and require skeleton policy allow or an `approval_required` response.
- Approval tokens may be passed through from MCP arguments, but full token validation is Phase 5 unless a test approval provider is configured.
- Argument summaries are redacted before audit and must not include credentials, certificate data, raw payloads, or unbounded record lists.
- E132 authorization still applies after governance allows an operation.
- Write tools are disabled by default outside explicitly configured operator/demo profiles.
- Query bounds reduce accidental exfiltration of large history windows and prevent unbounded tool loops.

## 5. Tests and Acceptance Criteria

Phase 2 is accepted when:

- MCP can connect, disconnect, health check, and discover interfaces through the SDK in an operator/demo profile.
- Metadata and DCP read tools return SDK domain objects without adapter-local SEMI parsing.
- DCP define/activate/deactivate/delete tools call `GovernedEdaService` and are blocked when skeleton policy requires denial or approval.
- Approval-required responses do not execute the underlying SDK operation. If a test approval provider is configured, approved execution must use the same normalized argument hash.
- Query tools reject missing time bounds, enforce row limits, and preserve `equipment_time` versus `received_at` semantics.
- Every tool call emits an audit event with correlation ID, caller identity when available, operation class, decision, and result or error summary.
- Tests cover read allow, write approval required, optional local rate-limit response, argument-bound rejection, and SDK exception-to-MCP error mapping.
