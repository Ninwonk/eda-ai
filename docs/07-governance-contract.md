# Part 7 - Governance Contract

> **Document set navigation:**
> - [00-overview.md](00-overview.md) - Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) - Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) - Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) - Part 3: MCP Adapter
> - [04-ai-agent-framework.md](04-ai-agent-framework.md) - Part 4: AI Agent Framework
> - [05-runtime-contracts.md](05-runtime-contracts.md) - Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) - Data Contract
> - **07-governance-contract.md** - Governance Contract *(this file)*
> - [08-compatibility-profile.md](08-compatibility-profile.md) - Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) - SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) - Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) - Demo Web Applications

## 9.1 Objective

This document defines the shared AI-facing governance layer used by MCP, direct agent integration, and future REST/CLI adapters.

Governance is deliberately separate from E132 authorization. E132 remains the equipment-side authority. Governance prevents unsafe tool use before requests reach the SDK or equipment.

## 9.2 Placement

The architecture uses two facades:

| Facade | Responsibility |
|---|---|
| `EdaService` | Language-specific pure SDK facade for EDA domain operations, protocol handling, storage, and transforms |
| `GovernedEdaService` | Language-specific policy-enforcing facade that wraps `EdaService` for AI-facing or automation-facing callers |

MCP, Agent, REST, and CLI adapters call the governed facade in production deployments. Python names this facade `GovernedEdaService`; C# and C++ may use language-native names while preserving the contract in [10-sdk-contract.md](10-sdk-contract.md). Tests and trusted internal tools may call the pure SDK facade directly.

## 9.3 Core Components

| Component | Responsibility |
|---|---|
| `PolicyEngine` | Evaluates requested operation against identity, tool class, equipment, arguments, and context |
| `ApprovalProvider` | Requests and validates approval tokens for gated operations |
| `RateLimiter` | Enforces per-user, per-agent, per-tool, and per-equipment limits |
| `AuditSink` | Writes append-only governance audit events |
| `ArgumentSummarizer` | Produces safe summaries without leaking secrets or large payloads |
| `DecisionCache` | Optionally caches short-lived allow decisions for low-risk read operations |

These components are shared by all adapters. Adapter-specific code only maps protocol identity and arguments into the governance request format.

## 9.4 Operation Classes

| Class | Examples | Default Decision |
|---|---|---|
| `read` | metadata, current values, stored queries, status | allow with read policy |
| `diagnostic` | health checks, consumer status, projection diagnostics | allow with read policy |
| `data_collection_write` | define, activate, deactivate, delete DCP | approval required unless explicitly allowed |
| `admin` | ACL, session limits, security settings | approval required |
| `unsafe` | raw proto calls, arbitrary code execution, unbounded query, unapproved endpoint change | deny |

Adapters must not invent new operation classes without updating this contract.

Alert-policy operations (`create/update/delete_alert_policy`, `set_alert_policy_enabled`,
`record_alert_decision`, `ack_alert_triggers`) are classified `diagnostic` by decision
of 2026-09-17: they configure the SDK's own alerting and never touch the equipment, so
they are not approval-gated and remain available in degraded read-only mode. The read
side (`get/list/test_alert_policy`, `poll_alert_triggers`, `query_alert_decisions`) is
`read` and subject to the query bounds. Operators can re-class any of them through
`GovernancePolicy.operation_overrides`.

## 9.5 Governance Request

Every governed call is evaluated using:

| Field | Required | Description |
|---|---|---|
| `operation_name` | Yes | Stable SDK operation or adapter tool name |
| `operation_class` | Yes | One of the classes above |
| `caller_type` | Yes | `mcp_client`, `agent`, `rest_client`, `cli`, or `internal` |
| `user_id` | Yes when available | Human user identity |
| `agent_id` | Yes for agents | Agent identity or workflow identity |
| `equipment_name` | Yes when operation targets equipment | SDK equipment key |
| `argument_summary` | Yes | Redacted summary used for policy and audit |
| `risk_attributes` | Yes | Sampling rate, parameter count, E132 session routing type, query range, mutation type |
| `approval_token` | No | Token returned by approval provider |
| `correlation_id` | Yes | End-to-end request trace ID |

Secrets, passwords, certificate material, and raw high-volume payloads are never included in governance requests.

## 9.6 Decision Model

The policy decision is one of:

| Decision | Behavior |
|---|---|
| `allow` | Execute the SDK call |
| `deny` | Do not execute; return policy error |
| `approval_required` | Do not execute until valid approval is supplied |
| `rate_limited` | Do not execute; return retry guidance |
| `degraded_read_only` | Allow only local or read-only operations during recovery |

The decision is evaluated before the SDK call. E132 authorization can still reject the operation after governance allows it.

## 9.7 Approval Contract

Approval is mandatory for:

- admin/security operations;
- endpoint changes;
- DCP activation above configured sampling thresholds;
- DCP plans targeting external Consumer endpoints not on an allowlist;
- deletion of active plans;
- operations submitted by autonomous agents without a human-in-the-loop policy.

Approval tokens are scoped to:

- operation name;
- equipment name;
- user or agent;
- normalized argument hash;
- expiry time;
- maximum execution count.

An approval for one DCP definition cannot be reused for a materially different DCP.

## 9.8 Rate Limits and Query Bounds

Default governed bounds:

| Category | Required Bound |
|---|---|
| Read tools | per-user and per-client requests per minute |
| Historical queries | maximum time range and maximum result rows |
| DCP definitions | maximum parameters per plan and minimum sample interval |
| DCP activation | maximum active plans and aggregate sample rate |
| Agent workflows | maximum tool calls, runtime, and write operations per workflow |

Long-running analytical workflows should use explicit workflow budgets instead of ad hoc unbounded tool loops.

## 9.9 Audit Contract

Every governed call writes an audit event containing:

- `timestamp`
- `correlation_id`
- `caller_type`
- `user_id`
- `agent_id`
- `operation_name`
- `operation_class`
- `equipment_name`
- `argument_summary`
- `decision`
- `approval_id` when applicable
- `sdk_result_summary` or `error_summary`
- `duration_ms`

Audit records never contain secrets, raw credentials, certificate private keys, or full high-volume data payloads.

## 9.10 Agent-Specific Constraints

Production agents:

- default to read-only operation;
- require approval for every write/admin operation unless a workflow-specific policy grants a narrow exception;
- do not own equipment session lifecycle directly;
- must label output as observation, inference, recommendation, or action;
- must include data windows and parameter lists for analytical conclusions;
- must stop when governance returns `approval_required`, `deny`, or `rate_limited`.

## 9.11 Test Obligations

Governance tests must cover:

- read allow and write approval behavior across MCP and agent paths;
- approval token scoping and expiry;
- rate limits by user, agent, tool, and equipment;
- redaction of secrets in audit records;
- degraded read-only mode during reconnect;
- policy consistency between MCP and direct agent integration.
