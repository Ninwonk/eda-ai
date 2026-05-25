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
| mTLS full deployment | SDK/simulator support is present, but alpha evidence gates default to one-way TLS profile only; mTLS requires additional certificate orchestration and validation work before claiming production readiness. |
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

## Closed P0 Hardening Items

The following protocol-correctness items have landed and are covered by tests on the
`ningwang/alpha-hardening-refactor` branch. They are no longer blockers for the alpha cut.

| Item | Evidence |
|---|---|
| `CloseSession` metadata | `test_sdk_close_closes_e132_session` — SDK sends `session-id` metadata and the simulator drops the session from its active registry. |
| `ChangeACLPassword` routing | `test_e132_grpc_password_rotation_uses_session_management_rpc` — rotation goes through `E132SessionManagement.ChangeACLPassword` with the stored inner hash. |
| `GetParameterValues` parsing | `test_e134_get_parameter_values_returns_requested_names_and_values` — SDK parses E179 `ParameterValueType` `oneof` fields (`double_item`, `string_item`, `boolean_item`, …) and returns ordered name/value pairs. |
| Secure interface discovery | `test_interface_discovery_reports_secure_connection_flag_from_runtime_profile` — `use_secure_connection` derives from the active runtime profile. |
| Alpha smoke harness | `test_alpha_smoke_report_passes` + `.github/workflows/alpha-gate.yml` — `tools/alpha_smoke.py` runs the simulator → SDK → MCP loop and the gate enforces it for both `local_dev` and `simulator_tls_demo`. |

## Remaining Alpha Release Blockers

These items must close before the `v0.1.0-alpha.1` tag. They are release-hygiene and
correctness gaps surfaced by post-hardening review, not core protocol issues.

| Priority | Item | Required outcome |
|---|---|---|
| P0 | `tools/validate_alpha_gate.py` self-flagging | Validator must allow `ALPHA.md` phrases such as "not a production deployment baseline" and "mTLS production deployment" inside the non-scope table without firing the banned-phrase rule. Approach: extend `negation_markers` to include `not a`, `not an`, `not for`, `is not`, `do not`, `must not`, `cannot`, and reword non-scope rows to avoid the bare `production` token. |
| P0 | Committed TLS demo private key | Remove `certs/server.key` from the repository, add `certs/*.key`, `certs/*.pem`, `certs/generated/` to `.gitignore`, and add `tools/generate_demo_certs.py` so CI and local smoke generate ephemeral demo certs on demand. `config/simulator_tls_demo.yaml` should point at `certs/generated/server.key`. |
| P0 | `alpha_smoke.py` status sequencing | The script currently sets `report["status"] = "pass"` before the governance probe runs, so a failed probe never flips the exit code. Compute `status` after the governance probe and require `governance.enabled`, `allowed_query_ok`, and `approval_required_triggered` to all be `True`. |
| P0 | Consumer multi-parameter DCP record amplification | `EdaConsumer._generated_records_from_new_data()` iterates `plan_parameters` and emits one record per parameter for every incoming `CachedDataReport`, causing a single `BondForce` report to be duplicated as `BondForce`, `HeadTemperature`, `AlignmentOffset`, … with mismatched values. Use the simulator convention (parameter name in the second array of the cached report) or a DCP `request-id → parameter` mapping; only fall back to plan parameters when neither is available. Add a multi-parameter DCP test that asserts each parameter's records carry the expected nominal value. |
| P0 | `simulator_demo.py` `auto_start_scenario` event-loop bug | `Phase1Simulator.start_scenario()` calls `asyncio.create_task(...)` from the synchronous CLI entry where no event loop is running, raising `RuntimeError: no running event loop`. Either route scenario start through the gRPC runtime's loop (`grpc_server.run_coroutine(...)`) or accept a `loop` argument and use `loop.create_task(...)`. Add a `simulator_demo` bootstrap smoke test. |
| P0 | `CloseSession` does not persist `closed` status | `close_session()` currently does the privilege check, plan cleanup, `self._sessions.pop(...)`, and audit, but never calls `persistence.save_session_snapshot(status="closed")`. The grace-period close path already does this — make the manual path do the same. Update tests to assert against the persistence snapshot, not just the in-memory `_sessions` map. |
| P0 | Governance evidence gate strength | The CI "Validate alpha smoke evidence" step verifies that `allowed` and `approval_required` keys exist but does not require non-zero counts or a real approval trigger. Tighten the gate (and `tools/alpha_smoke.py` itself) so that the report fails when `allowed < 1` or `approval_required < 1`, and extend `tests/test_integration/test_alpha_smoke.py` to assert `approval_required_triggered is True`. |

## Known Limitations After Alpha

These do not block the alpha cut but should not be misread as production behavior.

- `eda_sdk.contract.get_conformance_status()` returns `"reference_ready"` with mostly `True` evidence flags. This will be downgraded to `"alpha_internal_evidence"` (scope: simulator-backed local validation) with traceable per-item evidence in Milestone B; treat the current return value as internal evidence only.
- `Phase1` naming still leaks into public surfaces (e.g. `E132InterfaceDiscoveryServicer` defaults of `"phase1-default"`, `standard_version="Phase1"`, SDK `start_phase1_default_collection`). Compatibility aliases will be added in Milestone B and the public docs will stop recommending the `phase1` form.
- `PyYAML` is consumed directly by `tools/demo_config.py` and `tools/smoke_dependency_check.py` but is currently only an indirect dependency via `uvicorn[standard]`. It will be promoted to an explicit dependency in Milestone B.
- mTLS, formal SEMI conformance, real-equipment interop, and enterprise credential vault integrations remain non-goals for the 0.1.x alpha series.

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

`v0.1.0-alpha.1` will not be tagged until these checks pass locally and in
`.github/workflows/alpha-gate.yml`:

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
uv run python tools/alpha_smoke.py --config config/local_dev.yaml
uv run python tools/alpha_smoke.py --config config/simulator_tls_demo.yaml
uv run python tools/validate_alpha_gate.py
```

Additional gate checks:

- Generated proto outputs match source proto files (CI `generated diff` step).
- README, `ALPHA.md`, and `pyproject.toml` agree on version and maturity status.
- Write/admin MCP tools are disabled by default or approval-gated in demo profiles.
- Closed P0 hardening tests pass: session close, password rotation, parameter values, secure discovery, alpha smoke report.
- SQLite-backed SDK history remains queryable after SDK restart.
- Smoke report `status` is `pass` only when `governance.allowed >= 1` and `governance.approval_required >= 1` (see Remaining Blockers P0 governance evidence row).
- `tools/validate_alpha_gate.py` passes without flagging the negation phrases in this document.
- `certs/server.key` (and any other private key) is not tracked in git.

## Post-Alpha Roadmap

Following the Milestone A → E sequence from the alpha-0.1.0 review plan. Each milestone
gates the next; do not pull later work forward until the previous milestone ships.

### Milestone A — `v0.1.0-alpha.1` (Alpha tag pre-flight)

Goal: make the alpha gate trustworthy, documentation honest, and one-command smoke
reliable.

1. Fix `tools/validate_alpha_gate.py` negation markers and reword `ALPHA.md` non-scope phrasing so the validator does not self-flag.
2. Remove the committed TLS private key, ignore `certs/*.key|*.pem` and `certs/generated/`, and ship `tools/generate_demo_certs.py` for CI/local cert generation.
3. Fix `tools/alpha_smoke.py` so `status` is set after the governance probe and any `report["errors"]` entry forces a non-zero exit; add a unit test that mocks a failing governance probe.
4. Fix Consumer multi-parameter DCP record amplification and add a multi-parameter DCP integration test.
5. Fix `simulator_demo.py` `auto_start_scenario` event-loop wiring and add a demo bootstrap smoke test.
6. Persist `SessionSnapshot(status="closed")` on `close_session()` and assert against persistence in tests.
7. Tighten the CI governance-evidence step and `test_alpha_smoke_report_passes` to require `approval_required_triggered is True`.
8. Reorganize README/ALPHA into closed-P0 evidence vs. remaining blockers vs. known limitations (this revision).
9. Tag `v0.1.0-alpha.1` once CI is green.

### Milestone B — `v0.1.1-alpha` (Alpha hardening patch)

Goal: reduce silent-failure surface and edge-case bugs without expanding alpha scope.

| Item | Outcome |
|---|---|
| `GetParameterValues(param_names=None)` | SDK auto-fetches parameter names from metadata and populates the request; no empty `ParameterRequestType` is sent. |
| `E134GrpcClient.deactivate_plan()` / `delete_plan()` | Both call `_raise_if_response_error()`. Negative tests cover unknown plan, inactive plan, and active-delete behaviour. |
| `get_conformance_status()` | Returns `"alpha_internal_evidence"`, scope `"simulator-backed local validation"`, with per-item structured evidence pointers instead of bare `True`. |
| `Phase1` naming | Add `start_default_collection` / `stop_default_collection` aliases. Docs and demos drop the `phase1` form. |
| `PyYAML>=6.0` | Promoted to an explicit `[project] dependencies` entry in `pyproject.toml`. |

### Milestone C — `v0.2.0-alpha` (Alpha usability)

Goal: external testers can drive the demo without spelunking the repo.

- `tools/bootstrap_alpha_demo.py` — one-shot: generate proto, generate demo certs, run local smoke, write JSON report.
- `examples/` — `basic_sdk_query.py`, `mcp_query_demo.py`, `tls_smoke_demo.py`.
- `docs/troubleshooting.md` — port conflict, cert generation failure, gRPC TLS handshake failure, no records received.
- Add an "Alpha readiness panel" to the demo UI showing active profile, records count, session status, DCP active state, and a link to the latest smoke report.

### Milestone D — `v0.3.0-beta-candidate` (Beta readiness)

Goal: move from simulator alpha toward a real-equipment / operational-boundary candidate.

| Line | Content | Success signal |
|---|---|---|
| Real equipment compatibility | vendor / strict profiles, capability detection, partial RPC tolerance | A read-only metadata/session path connects against a non-simulator target. |
| SDK packaging | Standalone package, semver, typed public API, deprecation policy | `pip install` or `uv add` works for external consumers. |
| Governance operational boundary | Approval provider interface, audit sink interface, hardened HTTP auth | Write/admin tools cannot be silently bypassed. |
| Data durability | SQLite formalisation, write queue, replay/dedup contract, InfluxDB adapter direction | Independent restart/replay/dedup acceptance suite. |

### Milestone E — Agent layer (not before Milestone D)

Do not pull this forward into the alpha series. Agent scope opens only after the
governance and audit boundary is strong enough to safely supervise an agent's writes.

1. Read-only RCA assistant.
2. Alarm summarisation.
3. Parameter trend explanation.
4. Approval-gated DCP adjustment workflow.

## Documentation Policy

Current user-facing status belongs in `README.md` and `ALPHA.md`.

The detailed phase documents are retained as design history and target architecture notes. They should not be read as a claim that every Phase 1-5 item is complete or production-ready.
