# EDA with AI Alpha

## Status

**Alpha candidate.** This repository contains a local, simulator-backed SEMI EDA + SDK + MCP implementation that can validate the core EDA -> SDK -> AI-query loop.
Alpha version: 0.1.1

Alpha is intended for internal engineering validation, demo workflows, and contract hardening. It is not a production deployment baseline and should not be used to claim real equipment interoperability, SEMI certification, or enterprise security readiness.

## Alpha Definition

EDA with AI Alpha is a repeatable local validation package for:

- simulator-generated EDA data;
- Python SDK session, DCP, Consumer receive, and history query behavior;
- MCP read-oriented query tools over governed SDK access;
- web demos for simulator diagnostics, SDK data exploration, and MCP playground validation;
- explicit documentation of current scope, non-scope, and known limitations.

The current release metadata is sourced from `release-manifest.json`
(`release_tag=v0.1.1-alpha.1`, `smoke_schema_version=alpha-smoke-v1`,
`sdk_contract_version=alpha-api-v1`).

## Scope

| Area | Alpha deliverable |
|---|---|
| Simulator | E132 challenge auth, basic ACL, E125 metadata, E134 DCP lifecycle, generated data/event/exception records, scenario seed support, diagnostics, and optional SQLite persistence. |
| SDK | Stable local APIs for `connect`, `disconnect`, default collection startup, Consumer receive, in-memory/SQLite history, runtime status, and history query. |
| MCP | Read-oriented query tools are stable for alpha. Write/admin tools stay disabled by default or require explicit approval-gated demo configuration. |
| Web demos | `simulator_demo.py`, `sdk_demo.py`, and `mcp_demo.py` can be started locally and use the same simulator-backed flow. |
| Tests | Proto generation check, unit/integration/e2e smoke, DCP lifecycle, ACL denial, MCP query path, restart/history checks where supported. |
| Docs | `docs/alpha-user-guide.md` is the canonical user path. README and this alpha document state maturity without production-ready claims. Design documents remain available as target architecture and historical implementation context. |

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
| Stable for alpha | SDK connect/disconnect, `start_default_collection`, history query for data/events/exceptions/notifications, Consumer status, runtime status, MCP read-only query tools, demo startup commands. |
| Experimental | Scenario control, runtime recovery, SQLite restart/replay validation, secure profile demos, governed write operations, HTTP MCP deployment hardening. |
| Internal | Direct generated proto access, simulator internal registries, SecurityAdmin mutation helpers, low-level persistence implementation details. |

This surface is also exposed programmatically:

- SDK: `eda_sdk.get_alpha_api_surface()`
- MCP: `EdaMcpAdapter.tool_schema_snapshot()["tools"][tool_name]["alpha_status"]`

## Closed P0 Hardening Items

The following protocol-correctness items have landed and are covered by tests on the
release branch (`dev-ning`). They are no longer blockers for the alpha cut.

| Item | Evidence |
|---|---|
| `CloseSession` metadata | `test_sdk_close_closes_e132_session` — SDK sends `session-id` metadata and the simulator drops the session from its active registry. |
| `ChangeACLPassword` routing | `test_e132_grpc_password_rotation_uses_session_management_rpc` — rotation goes through `E132SessionManagement.ChangeACLPassword` with the stored inner hash. |
| `GetParameterValues` parsing | `test_e134_get_parameter_values_returns_requested_names_and_values` — SDK parses E179 `ParameterValueType` `oneof` fields (`double_item`, `string_item`, `boolean_item`, …) and returns ordered name/value pairs. |
| Secure interface discovery | `test_interface_discovery_reports_secure_connection_flag_from_runtime_profile` — `use_secure_connection` derives from the active runtime profile. |
| Alpha smoke harness | `test_alpha_smoke_report_passes` + `.github/workflows/alpha-gate.yml` — `tools/alpha_smoke.py` runs the simulator → SDK → MCP loop and the gate enforces it for both `local_dev` and `simulator_tls_demo`. |

## Closed post-hardening P0s

These post-hardening P0s landed during the `alpha-0.1.0` work and are no longer blockers.

| Item | Closure evidence |
|---|---|
| `tools/validate_alpha_gate.py` self-flagging | `negation_markers` extended; non-scope wording reworded; validator step in `alpha-gate.yml` exercises the rule. |
| Committed TLS demo private key | `certs/server.key` removed; `.gitignore` covers `certs/*.key|*.pem|*.crt` and `certs/generated/`; `tools/generate_demo_certs.py` produces ephemeral demo certs; `config/simulator_tls_demo.yaml` points at `certs/generated/server.key`. |
| `alpha_smoke.py` status sequencing | `status` computed after the governance probe; missing `allowed`/`approval_required` triggers `status="fail"` with a non-zero exit; regression test covers a failed governance probe. |
| Consumer multi-parameter DCP record amplification | `EdaConsumer` emits exactly one `DataRecord` per `CachedDataReport`, deriving the parameter from the report's second array; covered by `test_multi_parameter_dcp_no_record_amplification`. |
| `simulator_demo.py` `auto_start_scenario` event-loop bug | `Phase1Simulator.start_scenario()` defers tick-task creation when no loop is running; `simulator_demo.py` schedules the tick task on the gRPC runtime loop; covered by `test_simulator_demo_bootstrap.py`. |
| `CloseSession` does not persist `closed` status | `close_session()` writes `SessionSnapshot(status="closed")` before removing the session; tests assert against the persistence snapshot. |
| Governance evidence gate strength | CI "Validate alpha smoke evidence" + `tools/alpha_smoke.py` require `allowed >= 1`, `approval_required >= 1`, and `approval_required_triggered is True`. |

## Closed in showcase polish round

Pre-showcase polish that lifts the demo cleanly out of the "Phase 5" framing.

| Item | Closure evidence |
|---|---|
| `examples/tls_smoke_demo.py` did not run | Fixed `Phase1GrpcServer` construction, demo principal/credential, and Consumer TLS keys; `tests/test_integration/test_tls_smoke_demo.py` runs the example end-to-end against generated certs. |
| `tools/bootstrap_alpha_demo.py` default `--config` | Now defaults to `config/local_dev.yaml`; `docs/troubleshooting.md` updated to match. |
| E134 `DeactivatePlan` / `DeletePlan` unauthorized response type | Both responses now build `e132_pb2.UnauthorizedOperationType` (matching `DefinePlan` / `ActivatePlan`); `tests/test_integration/test_e134_unauthorized_response.py` enforces this. |
| Demo UI labelled with the legacy "Phase 5" framing | `mcp_demo.py` reframed as "Alpha MCP Demo — governed query workflow". |

## Current `v0.1.1-alpha.1` stability items

These are not protocol-correctness blockers; they gate the actual release tag.

| Priority | Item | Required outcome |
|---|---|---|
| P1 | Release metadata consistency | `release-manifest.json`, README, ALPHA, `pyproject.toml`, SDK contract constants, smoke report schema, and tag builds agree. |
| P1 | Demo write governance | MCP demo and SDK Web DCP writes go through `GovernedEdaService` and require scoped approval tokens. |
| P1 | User-path smoke | Examples smoke and web demo HTTP smoke run in `alpha-gate`. |

## Known Limitations After Alpha

These do not block the alpha cut but should not be misread as production behavior.

- `Phase1` naming still appears in internal compatibility identifiers (e.g. simulator class names and the backward-compatible `start_phase1_default_collection` entry point). Public docs and demos use `start_default_collection` / `stop_default_collection`; the legacy names remain for backward compatibility.
- mTLS, formal SEMI conformance, real-equipment interop, and enterprise credential vault integrations remain non-goals for the 0.1.x alpha series.
- Examples and the bootstrap script are covered by CI smoke (`test_tls_smoke_demo.py`, `test_simulator_demo_bootstrap.py`, alpha-gate workflow), but external-user reproduction has not yet been collected in writing.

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
  "version": "0.1.1",
  "schema_version": "alpha-smoke-v1",
  "release_tag": "v0.1.1-alpha.1",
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

`v0.1.1-alpha.1` will not be tagged until these checks pass locally and in
`.github/workflows/alpha-gate.yml`:

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
uv run python tools/alpha_smoke.py --config config/local_dev.yaml
uv run python tools/alpha_smoke.py --config config/simulator_tls_demo.yaml
uv run python tools/web_demo_smoke.py --config config/local_dev.yaml
uv run python tools/validate_alpha_gate.py
```

Additional gate checks:

- Generated proto outputs match source proto files (CI `generated diff` step).
- `release-manifest.json`, README, `ALPHA.md`, `pyproject.toml`, SDK contract constants, smoke schema metadata, and tag builds agree.
- Write/admin MCP tools are disabled by default or approval-gated in demo profiles.
- Closed P0 hardening tests pass: session close, password rotation, parameter values, secure discovery, alpha smoke report.
- SQLite-backed SDK history remains queryable after SDK restart.
- Smoke report `status` is `pass` only when `governance.allowed >= 1`, `governance.approval_required >= 1`, and `approval_required_triggered is True` (enforced by `tools/alpha_smoke.py` and the validate-alpha-gate CI step).
- `tools/validate_alpha_gate.py` passes without flagging the negation phrases in this document.
- `certs/server.key` (and any other private key) is not tracked in git.

## Post-Alpha Roadmap

The full post-alpha roadmap (release freeze flow, `v0.1.1-alpha` patch scope, beta
candidate, and agent layer) is maintained in [docs/roadmap.md](docs/roadmap.md). The
short version is below.

### Milestone A — `v0.1.0-alpha.1` (release freeze, in progress)

All protocol-correctness P0s and showcase polish items are closed (see the two tables
above). The only remaining steps are:

1. Run `alpha-gate.yml` to green on `dev-ning` and capture the run as release evidence.
2. Tag `v0.1.0-alpha.1` on the release commit.
3. Run two or three internal users through the documented quickstart and collect failures.

### Milestone B — `v0.1.1-alpha` (closed)

Silent-failure surface patches: `GetParameterValues(None)` auto-fetch,
`E134GrpcClient.deactivate_plan()` / `delete_plan()` error-mapping, downgraded
`get_conformance_status()` evidence, `start_default_collection` / `stop_default_collection`
aliases, and explicit `PyYAML>=6.0` dependency. All landed on the release branch.

### Milestone C — `v0.2.0-alpha` (closed)

External-tester usability: `tools/bootstrap_alpha_demo.py`, `examples/`,
`docs/troubleshooting.md`, demo UI "Alpha readiness" panel. All landed on the release
branch.

### Current `v0.1.1-alpha.1` / `v0.1.2-alpha` stabilization

Release metadata consistency, canonical alpha user guide, examples/web smoke,
approval-gated demo writes, demo-only credential warning, configurable SDK demo DB,
and Phase1/Phase5 public wording cleanup.

### `v0.2.0-alpha` architecture cleanup

SDK manager boundaries, public/experimental/internal API documentation, raw mutation
containment to SDK internals, and observable fallback signals.

### Milestone D — `v0.3.0-beta-candidate`

Real-equipment compatibility profile, SDK packaging, governance operational boundary,
data durability contract. See [docs/roadmap.md → Milestone D](docs/roadmap.md#milestone-d--v030-beta-candidate).

### Milestone E — Agent layer (not before Milestone D)

Read-only RCA, alarm summarisation, parameter trend explanation, and only then
approval-gated DCP adjustment. Not pulled forward into the alpha series. See
[docs/roadmap.md → Milestone E](docs/roadmap.md#milestone-e--agent-layer).

## Documentation Policy

Current user-facing status belongs in `README.md` and `ALPHA.md`.

The detailed phase documents are retained as design history and target architecture notes. They should not be read as a claim that every Phase 1-5 item is complete or production-ready.
