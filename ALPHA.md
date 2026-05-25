# EDA with AI Alpha

## Status

**Alpha candidate.** This repository contains a local, simulator-backed SEMI EDA + SDK + MCP implementation that can validate the core EDA -> SDK -> AI-query loop.
Alpha version: 0.1.0

Alpha is intended for internal engineering validation, demo workflows, and contract hardening. It is not a production deployment baseline and should not be used to claim real equipment interoperability, SEMI certification, or enterprise security readiness.

## Alpha Definition

EDA with AI Alpha is a repeatable local validation package for:

- simulator-generated EDA data;
- Python SDK session, DCP, Consumer receive, and history query behavior;
- MCP read-oriented query tools over governed SDK access;
- web demos for simulator diagnostics, SDK data exploration, and MCP playground validation;
- explicit documentation of current scope, non-scope, and known limitations.

## Scope

| Area | Alpha deliverable |
|---|---|
| Simulator | E132 challenge auth, basic ACL, E125 metadata, E134 DCP lifecycle, generated data/event/exception records, scenario seed support, diagnostics, and optional SQLite persistence. |
| SDK | Stable local APIs for `connect`, `disconnect`, default collection startup, Consumer receive, in-memory/SQLite history, runtime status, and history query. |
| MCP | Read-oriented query tools are stable for alpha. Write/admin tools stay disabled by default or require explicit approval-gated demo configuration. |
| Web demos | `simulator_demo.py`, `sdk_demo.py`, and `mcp_demo.py` can be started locally and use the same simulator-backed flow. |
| Tests | Proto generation check, unit/integration/e2e smoke, DCP lifecycle, ACL denial, MCP query path, restart/history checks where supported. |
| Docs | README and this alpha document state actual maturity without production-ready claims. Design documents remain available as target architecture and historical implementation context. |

## Non-Scope

| Not in alpha | Reason |
|---|---|
| Real equipment production connection | The current validation target is the local simulator. |
| Formal SEMI conformance certification | Current evidence is internal compatibility/conformance evidence only. |
| Enterprise credential vault | Credential provider abstractions exist, but a full vault integration is future work. |
| mTLS production deployment | SDK/simulator support is present, but alpha evidence gates default to one-way TLS profile only; mTLS requires additional certificate orchestration and validation work before claiming production readiness. |
| Multi-language SDK delivery | Shared fixtures can guide future C# and C++ SDKs; those SDKs are not alpha deliverables. |
| InfluxDB production history backend | Current alpha validation centers on memory and SQLite-backed local persistence. |
| Autonomous agent operations | Agent work remains exploratory. MCP/governance boundaries should be validated before write-capable agent workflows. |

## Stable Alpha Surface

The alpha user-facing surface should stay narrow:

| Classification | Surface |
|---|---|
| Stable for alpha | SDK connect/disconnect, default collection startup, history query for data/events/exceptions/notifications, Consumer status, runtime status, MCP read-only query tools, demo startup commands. |
| Experimental | Scenario control, runtime recovery, SQLite restart/replay validation, secure profile demos, governed write operations, HTTP MCP deployment hardening. |
| Internal | Direct generated proto access, simulator internal registries, SecurityAdmin mutation helpers, low-level persistence implementation details. |

This surface is also exposed programmatically:

- SDK: `eda_sdk.get_alpha_api_surface()`
- MCP: `EdaMcpAdapter.tool_schema_snapshot()["tools"][tool_name]["alpha_status"]`

## Known Limitations and P0 Hardening

These items must be fixed and covered by tests before the alpha cut is complete:

| Priority | Item | Required outcome |
|---|---|---|
| P0 | `CloseSession` metadata | SDK sends `session-id` metadata to `CloseSession`; tests assert the simulator session is closed in the authoritative registry/persistence state. |
| P0 | `ChangeACLPassword` RPC target | SDK calls `E132SessionManagement.ChangeACLPassword`, not `E132SecurityAdmin`; tests prove old password failure and new password success. |
| P0 | `GetParameterValues` parsing | SDK parses E179 `ParameterValueType` fields such as `double_item`, `string_item`, and `boolean_item`, and maps values to requested parameter names by order or a domain wrapper. |
| P0 | Interface discovery secure flag | `use_secure_connection` reflects the configured runtime/security profile instead of always returning false. |
| P0 | Alpha smoke harness | A single command validates simulator -> SDK -> MCP and emits a JSON report. |

## Alpha Smoke Harness

`tools/alpha_smoke.py` runs this flow:

1. Start an in-process simulator with a deterministic local scenario seed.
2. Create an SDK connection.
3. Define and activate a default DCP.
4. Wait for at least N data, event, and exception records.
5. Query data/events/exceptions through the MCP adapter path.
6. Emit a JSON report with version, profile, record counts, latency, errors, and warnings.

Expected command:

```powershell
uv run python tools/alpha_smoke.py
uv run python tools/alpha_smoke.py --config config/simulator_tls_demo.yaml
uv run python sdk_demo.py --config config/local_dev.yaml --smoke
uv run python mcp_demo.py --config config/local_dev.yaml --smoke
```

Expected report shape:

```json
{
  "status": "pass",
  "version": "0.1.0",
  "profile": "local_dev",
  "records": {
    "data": 10,
    "events": 1,
    "exceptions": 1
  },
  "mcp_queries": {
    "data": "pass",
    "events": "pass",
    "exceptions": "pass"
  },
  "warnings": []
}
```

## Manual Quickstart

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
```

Run the local demos:

```powershell
uv run python simulator_demo.py --config config/local_dev.yaml
uv run python sdk_demo.py --config config/local_dev.yaml
uv run python mcp_demo.py --config config/local_dev.yaml
uv run python simulator_demo.py --config config/simulator_tls_demo.yaml   # experimental TLS profile
```

Supported config files:

- `config/local_dev.yaml`
- `config/simulator_extended.yaml`
- `config/simulator_tls_demo.yaml` (experimental)

Run the local MCP stdio server:

```powershell
$env:PYTHONPATH=".;sdks/python;mcp-server"
uv run python -m mcp_server.stdio_server
```

## Alpha Acceptance Gate

Alpha 0.1.0 should not be tagged until these checks pass:

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
uv run python tools/alpha_smoke.py
```

Additional gate checks:

- Generated proto outputs are consistent with source proto files.
- README, `ALPHA.md`, and `pyproject.toml` agree on version and maturity status.
- Write/admin MCP tools are disabled by default or approval-gated in demo profiles.
- P0 hardening tests pass for session close, password rotation, parameter values, and secure discovery.
- SQLite-backed SDK history remains queryable after SDK restart.

## Roadmap After Alpha

| Priority | Work | Success standard |
|---|---|---|
| P0 | Protocol bug fixes and regression tests | P0 known limitations are closed with failing-first tests. |
| P0 | Alpha smoke harness | One command produces a pass/fail JSON report. |
| P1 | API surface freeze | SDK and MCP APIs are labeled stable, experimental, or internal. |
| P1 | SQLite restart and Consumer replay acceptance | Restart and disconnect behavior is documented and testable. |
| P2 | TLS/mTLS demo profile | TLS demo smoke evidence runs in CI; mTLS remains a follow-on hardening/operationalization task. |
| P2 | Governance demo evidence | Approval, rate limit, and audit outcomes are visible in a JSON report or demo UI. |

## Documentation Policy

Current user-facing status belongs in `README.md` and `ALPHA.md`.

The detailed phase documents are retained as design history and target architecture notes. They should not be read as a claim that every Phase 1-5 item is complete or production-ready.
