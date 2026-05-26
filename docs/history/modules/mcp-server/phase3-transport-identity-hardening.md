# MCP Adapter Phase 3 - Transport and Identity Hardening Design

## 1. Goal

Phase 3 makes the MCP Adapter suitable for secured multi-client deployment. It adds HTTP-based MCP transports, authenticated caller identity mapping, transport-level rate limits, consistent audit coverage, and storage-degraded status propagation.

The adapter still does not manage equipment sessions or reconnects itself. Runtime recovery, DCP projection, storage, and EDA protocol behavior remain SDK responsibilities.

## 2. Scope

| Area | Included in Phase 3 | Deferred |
|---|---|---|
| Transport | Streamable HTTP and SSE where supported by the MCP SDK | Custom non-MCP REST API |
| Authentication | Client/user identity extraction from trusted headers or tokens | Owning enterprise IAM lifecycle |
| Authorization | Identity passed into shared governance requests | Adapter-private policy engine |
| Transport security | HTTPS termination expectations, trusted proxy rules, local-dev exceptions | Equipment-facing mTLS handling |
| Rate limiting | Per-client and per-user adapter guardrails plus governance rate-limit propagation | Cross-region distributed quotas |
| Storage degradation behavior | Surface SDK durable/query-store degradation from Phase 3 persistence status | Full SDK runtime recovery and degraded read-only mode, adapter-owned DCP reconciliation |
| Observability | Structured request logs, health/readiness endpoints, audit correlation | Full production SIEM integration |

## 3. Design Points

### 3.1 Transport Modes

Supported transport modes:

| Mode | Use |
|---|---|
| `stdio` | Local development and single-client integration tests |
| `streamable-http` | Preferred network transport when available |
| `sse` | Compatibility mode for MCP clients that still rely on SSE |

Transport selection is configuration-driven. Production HTTP transports require TLS at the serving layer or at a trusted ingress/proxy. Insecure HTTP is limited to explicit `local_dev` deployments.

### 3.2 Identity Mapping

The adapter maps MCP transport identity into the governance request fields defined by the governance contract:

| Source | Governance Field |
|---|---|
| authenticated client ID | `caller_type=mcp_client`, `agent_id` or adapter client field |
| authenticated user principal | `user_id` |
| request ID or generated UUID | `correlation_id` |
| MCP tool name | `operation_name` |
| normalized tool arguments | `argument_summary` and `risk_attributes` |

Identity sources must be trusted. Header-based identity is accepted only behind an explicitly configured trusted proxy. Direct public deployments should use token or mTLS-backed identity at the MCP ingress.

When user identity is unavailable, the adapter must still provide a stable client identity. Policies can then restrict operations to read-only or deny the call.

### 3.3 Storage-Degraded Status Propagation

The SDK owns persistence and query-store state. In Phase 3, the adapter reacts to SDK durable persistence status without trying to infer session recovery or DCP projection state:

| SDK/Governance State | Adapter Behavior |
|---|---|
| healthy | execute allowed read/write operations |
| query store degraded but durable queue accepting records | allow bounded queries that SDK can serve and surface degraded persistence markers |
| durable queue full or unavailable | return SDK persistence error and avoid presenting records as accepted |
| unavailable | return retryable MCP error |

Full runtime degraded read-only behavior, including blocking writes while SDK DCP projection is unresolved, is Phase 4. The adapter must not infer that a timed-out write succeeded or failed in Phase 3; it surfaces SDK errors and requires later reconciliation support.

### 3.4 Rate Limits and Bounds

Phase 3 adds transport-facing guards that complement governance limits:

- maximum concurrent HTTP requests per client;
- maximum request body size;
- per-client requests per minute before governance evaluation;
- timeout per MCP tool call;
- maximum serialized response size with truncation markers where the SDK supports bounded queries.

Governance remains the source for operation-specific limits such as query windows, DCP sample rates, and workflow budgets.

### 3.5 Error Mapping

Network deployments need stable, safe errors:

| Condition | MCP Response |
|---|---|
| missing or untrusted identity | authentication or policy error |
| governance denial | policy error with safe reason |
| approval required | approval-required error with approval scope |
| governance rate limited | rate-limit error with retry guidance |
| SDK transport error | retryable equipment/SDK error |
| SDK protocol/auth error | typed safe SDK error |
| oversized response | bounded response or validation error |

Errors include `correlation_id` so audit logs and MCP client observations can be joined without exposing sensitive detail.

## 4. Governance and Security Impact

- Identity mapping becomes part of the trusted computing base for MCP deployments.
- Production HTTP transports require authentication, TLS or trusted ingress termination, request-size limits, and explicit trusted-proxy configuration.
- Header spoofing is prevented by accepting identity headers only from configured ingress paths.
- All tool calls include stable caller identity or are constrained by policy when only client identity is known.
- Storage-degraded status propagation prevents MCP from presenting unflushed or unaccepted records as durable query results.
- Adapter logs and audit summaries must redact secrets and avoid full high-volume payloads.
- `local_dev` may relax transport security only when explicitly selected by compatibility profile and local host binding.

## 5. Tests and Acceptance Criteria

Phase 3 is accepted when:

- stdio, Streamable HTTP, and SSE modes can be selected by configuration without changing tool code.
- HTTP transports reject unauthenticated or untrusted identity sources in non-local profiles.
- MCP tool calls pass `user_id`, client identity, operation name, risk attributes, and correlation ID to governance.
- Header identity is accepted only when the configured trusted proxy path is active.
- Per-client request limits, body-size limits, and tool timeouts are enforced before unsafe work is started.
- During query-store degradation, bounded read/query tools surface SDK degraded persistence markers and do not report unaccepted records as durable results.
- Audit records exist for allowed, denied, approval-required, rate-limited, and failed calls.
- Tests cover token/header identity, untrusted header rejection, local-dev exception behavior, rate-limit errors, storage-degraded status propagation, and transport-specific startup.
