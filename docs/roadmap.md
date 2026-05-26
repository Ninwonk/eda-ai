# Post-Alpha Roadmap

This document tracks the release-freeze flow for `v0.1.0-alpha.1` and the work staged
after it. It supersedes the Post-Alpha Roadmap section that previously lived in
[ALPHA.md](../ALPHA.md); ALPHA.md keeps the alpha scope, non-scope, acceptance gate,
and known limitations.

Each milestone gates the next. Do not pull later work forward until the previous
milestone ships.

## Milestone A — `v0.1.0-alpha.1` (release freeze, in progress)

**Goal:** stop iterating, freeze the release branch, tag, and collect real internal
feedback before the next round of changes.

### Closed (no longer release blockers)

- Protocol-correctness P0 hardening (CloseSession metadata, ChangeACLPassword routing,
  GetParameterValues parsing, secure discovery flag, alpha smoke harness).
- Showcase polish (TLS example bootstrap fix, demo default config, E134 unauthorized
  response type, MCP demo reframing).
- Milestone B silent-failure patches (`GetParameterValues(None)` auto-fetch,
  `deactivate_plan`/`delete_plan` error mapping, downgraded `get_conformance_status()`,
  `start_default_collection` alias, explicit `PyYAML>=6.0` dependency).
- Milestone C usability (`tools/bootstrap_alpha_demo.py`, `examples/`,
  `docs/troubleshooting.md`, demo UI "Alpha readiness" panel).
- CI alpha-gate (proto generation + diff, full pytest, local alpha smoke, demo cert
  generation, TLS example smoke, TLS-profile alpha smoke, governance evidence
  validation, alpha metadata validation).

### Remaining steps

1. Run `alpha-gate.yml` to green on `dev-ning`. Capture the run URL.
2. Save smoke evidence:
   - `alpha-gate` workflow link/screenshot;
   - `/tmp/alpha-smoke-local.json` summary;
   - `/tmp/alpha-smoke-tls.json` summary.
3. Tag `v0.1.0-alpha.1` on the release commit on `dev-ning`. Suggested release-note
   title: `EDA with AI v0.1.0-alpha.1 — simulator-backed SDK + MCP alpha`.
4. After tagging, do **not** start large changes. Give the alpha a stable observation
   window.
5. Walk two or three internal users through the quickstart cold and collect failures.
   The minimum paths to drive:
   - SDK basic query (`examples/basic_sdk_query.py`);
   - MCP query demo (`examples/mcp_query_demo.py`);
   - TLS alpha smoke (`tools/alpha_smoke.py --config config/simulator_tls_demo.yaml`).

### Acceptance command

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
uv run python tools/alpha_smoke.py --config config/local_dev.yaml
uv run python tools/generate_demo_certs.py
uv run python tools/alpha_smoke.py --config config/simulator_tls_demo.yaml
uv run python tools/validate_alpha_gate.py
```

## Internal alpha-user guide (between A and the next patch)

**Goal:** the alpha should be runnable by someone other than the author from a cold
clone, without spelunking the repo.

Deliverable: `docs/alpha-user-guide.md`, kept short:

- Install (uv + Python 3.11).
- One-command bootstrap (`tools/bootstrap_alpha_demo.py`).
- The three demos and how to open them.
- How to connect an MCP stdio client.
- Common failure modes and how to recover.
- What the alpha does not support.

The supporting pieces (troubleshooting doc, examples, bootstrap script, readiness panel)
already exist; this milestone is about presenting them as a single user-facing path.

## `v0.1.1-alpha` — Stability patch

**Goal:** patch stability issues surfaced by internal-user feedback. Do **not** expand
alpha scope. Do **not** open real-equipment work. Do **not** open agent write
operations.

| Item | Outcome |
|---|---|
| Live-simulator E134 unauthorized integration test | Add a negative-ACL integration test that exercises the full gRPC + ACL denial path (the existing unit-style servicer test stays). |
| Examples covered in CI smoke | Add CI steps so `basic_sdk_query.py`, `mcp_query_demo.py`, and `tls_smoke_demo.py` cannot silently break. (The TLS example step landed in Milestone A; this completes the set.) |
| Phase1 naming cleanup in public surfaces | SDK alias already exists. Update all docs, demos, and demo-facing identifiers to use `start_default_collection` / `stop_default_collection`. Keep the legacy names as backward-compat aliases only. |
| Release artifact consistency | README, ALPHA, pyproject `version`, contract version, and git tag agree. Add a CI check that flags drift. |
| Smoke report schema freeze | Lock the `tools/alpha_smoke.py` JSON shape (version, profile, records, mcp_queries, governance, warnings, errors, status) so external tooling and a future dashboard can rely on it. |

## Milestone D — `v0.3.0-beta-candidate`

**Goal:** move from simulator alpha toward a real-equipment / operational-boundary
candidate. Each line below must produce its own acceptance evidence before the beta
candidate tag.

| Line | Content | Success signal |
|---|---|---|
| Real equipment compatibility | vendor / strict profiles, capability detection, partial RPC tolerance | A read-only metadata/session path connects against a non-simulator target. |
| SDK packaging | Standalone package, semver, typed public API, deprecation policy | `pip install` or `uv add` works for external consumers. |
| Governance operational boundary | Approval provider interface, audit sink interface, hardened HTTP auth | Write/admin tools cannot be silently bypassed. |
| Data durability | SQLite formalisation, write queue, replay/dedup contract, InfluxDB adapter direction | Independent restart/replay/dedup acceptance suite. |

## Milestone E — Agent layer (not before Milestone D)

**Goal:** open AI-agent scope only after the governance, audit, and rollback boundary
is strong enough to safely supervise a writing agent.

1. Read-only RCA assistant.
2. Alarm summarisation.
3. Parameter trend explanation.
4. Approval-gated DCP adjustment workflow.

Steps 1–3 are read-only and can be staged as soon as Milestone D ships. Step 4
requires the full approval + audit + rollback boundary to be operational; it must not
be staged early.

## Out-of-scope reminders

The following remain out of scope for the entire 0.1.x and 0.2.x series:

- Real-equipment production connection beyond a read-only compatibility probe.
- Formal SEMI conformance certification.
- Enterprise credential vault integration.
- mTLS production rollout (one-way TLS demo profile only).
- Multi-language SDK delivery (C# / C++).
- InfluxDB production history backend.
- Autonomous (write-capable) agent operations.
