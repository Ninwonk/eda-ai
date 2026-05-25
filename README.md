# EDA & AI Integration Project

This repository bridges SEMI Equipment Data Acquisition (EDA) standards with AI-facing tooling. It currently contains a simulator-backed alpha candidate for the core loop:

```text
Simulator -> Python SDK -> Governed SDK facade -> MCP adapter / demo clients
```

## Current State

**Status:** Alpha candidate for internal, local, simulator-driven validation.
Alpha version: 0.1.0

The repository is no longer an empty scaffold: it can run a useful end-to-end EDA simulator, Python SDK, and MCP/Web query path. It should not yet be described as production-grade, production-ready, formally SEMI-conformant, or ready for real equipment deployment.

| Area | Alpha status |
|---|---|
| Simulator | Implements the local E132/E125/E134 path needed for challenge auth, ACL checks, sessions, DCP lifecycle, generated records, scenarios, diagnostics, and optional SQLite-backed state. |
| Python SDK | Provides the reference facade for connect, default collection startup, Consumer receive, history query, runtime status, and governed access experiments. |
| MCP adapter | Exposes read-oriented stdio/HTTP query paths over SDK history and governance boundaries for local AI-client validation. |
| Web demos | Provides simulator diagnostics, SDK data explorer, and MCP HTTP playground demos. |
| Shared SDK contract | Provides JSON fixtures and contract direction for future SDK implementations, but C# and C++ SDKs are not alpha deliverables. |
| Tests | Covers the main simulator -> SDK -> MCP demo loop, representative security/governance paths, and the closed P0 hardening items (session close metadata, password rotation routing, parameter value parsing, secure discovery flag, alpha smoke report). A short list of remaining release-hygiene blockers is tracked in [ALPHA.md](ALPHA.md). |

See [ALPHA.md](ALPHA.md) for the alpha scope, non-scope, acceptance checks, known limitations, and next hardening priorities.

## Architecture

```text
AI Client / Agent / REST Client
        |
        v
MCP Adapter (stdio + HTTP demo transports, identity, rate limiting)
        |
        v
GovernedEdaService (operation classification, policy bounds, approval gating, audit)
        |
        v
Python SDK / EdaService (connection, session, DCP, Consumer receiver, history store)
        |
        v
SEMI EDA gRPC Services (E125 / E132 / E134 generated stubs)
        |
        v
Simulator (Python gRPC server implementing the local alpha EDA target)
```

Key design rule: the Python SDK is the first reference implementation of the SDK contract, not the normative implementation for every language. Future C# and C++ SDKs should implement the same contract using native runtime patterns.

## Standards Baseline

The selected SEMI EDA freeze/version set is documented in [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md).

| Standard | Role |
|---|---|
| E179 | Common data types |
| E120 / E120.2 | Common Equipment Model and protobuf mapping |
| E125 / E125.2 | Equipment self-description and metadata services |
| E132 / E132.2 | Authentication, authorization, sessions, Consumer confirmation, interface discovery |
| E134 / E134.2 | Data collection plans, operational data streams, Consumer data collection |
| E164 | EDA common metadata conventions |
| E178 | EDA freeze/version set guide |

The alpha uses the generated SEMI gRPC interfaces as its protocol foundation. Current compatibility evidence is internal validation evidence, not SEMI certification.

## Repository Structure

```text
eda-ai-project/
├── ALPHA.md                # Current alpha scope, limits, acceptance checks, and roadmap
├── protos/                 # SEMI EDA proto definitions + generated Python stubs
├── pdfs/                   # SEMI standard reference PDFs
├── docs/                   # Current architecture, contracts, and roadmap docs
│   └── history/            # Historical phase validation plans retained for traceability
├── simulator/              # Python EDA server simulator
│   ├── services/           # E125/E132/E134 gRPC servicers + gRPC runtime
│   ├── security/           # Auth/ACL logic
│   ├── model/              # Equipment definition
│   ├── persistence/        # PersistencePort interface + SQLite implementation
│   ├── scenario/           # Scenario engine + state machines + patterns
│   ├── scenarios/          # YAML scenario definitions
│   ├── web/                # Diagnostic web UI
│   └── config/             # Defaults + security profile definitions
├── sdks/
│   ├── contract/           # Shared language-neutral SDK contract fixtures
│   └── python/             # Python SDK reference implementation
├── mcp-server/             # MCP adapter
├── agent/                  # AI agent exploration path
└── tests/                  # Unit, integration, and cross-component tests
```

Module-local `docs/` folders still contain phase-specific design notes. Treat those files as implementation history and target design context unless a current alpha document links them as active scope.

## Development Quick Start

```powershell
uv sync --dev
uv run python tools/generate_proto.py
uv run pytest
```

The proto generation command writes Python outputs to `protos/generated/`. These generated files are used by the E125, E132, and E134 gRPC implementation.

### Run the MCP stdio Server

For local MCP-client validation:

```powershell
$env:PYTHONPATH=".;sdks/python;mcp-server"
uv run python -m mcp_server.stdio_server
```

The stdio server bootstraps an in-process simulator and SDK, then serves MCP query tools for local validation.

### Run Demo Web Applications

Three interactive demo servers are available:

```powershell
uv run python simulator_demo.py --config config/local_dev.yaml   # Diagnostics UI        -> http://localhost:51080
uv run python sdk_demo.py --config config/local_dev.yaml         # SDK explorer UI       -> http://localhost:52080
uv run python mcp_demo.py --config config/local_dev.yaml         # MCP HTTP playground  -> http://localhost:53080
uv run python sdk_demo.py --config config/local_dev.yaml --smoke # smoke-only CLI path
uv run python mcp_demo.py --config config/local_dev.yaml --smoke # smoke-only CLI path
uv run python simulator_demo.py --config config/simulator_extended.yaml # Alternate port profile
```

### Demo configuration

All three demos load configuration from `config/*.yaml`:

- `config/local_dev.yaml` (default)
- `config/simulator_extended.yaml`
- `config/simulator_tls_demo.yaml` (experimental TLS profile; requires certificate files; one-way TLS enabled by default, mTLS remains configurable)

Each demo bootstraps an in-process simulator and exposes a web frontend for live exploration.

## Alpha Hardening Priorities

The original protocol-correctness P0 items are closed on the `ningwang/alpha-hardening-refactor`
branch (see [ALPHA.md](ALPHA.md) "Closed P0 Hardening Items" for evidence). The remaining work
before the `v0.1.0-alpha.1` tag is release hygiene and a small set of correctness gaps surfaced
by post-hardening review.

### Closed (no longer release blockers)

`CloseSession` metadata, `ChangeACLPassword` RPC routing, `GetParameterValues` E179 parsing,
secure interface discovery flag, alpha smoke harness, and the alpha-gate CI workflow.

### Remaining `v0.1.0-alpha.1` blockers

| Priority | Work | Success standard |
|---|---|---|
| P0 | Stop `tools/validate_alpha_gate.py` from self-flagging `ALPHA.md` | Validator allows non-scope wording such as "mTLS production deployment" via a richer negation-marker list. |
| P0 | Stop committing the TLS demo private key | `certs/server.key` removed, `certs/*.key|*.pem` and `certs/generated/` ignored, `tools/generate_demo_certs.py` produces ephemeral demo certs in CI and local smoke. |
| P0 | Make `tools/alpha_smoke.py` `pass/fail` honest | `status` is set after the governance probe; missing `allowed` / `approval_required` triggers `status="fail"` and a non-zero exit. |
| P0 | Fix Consumer multi-parameter DCP record amplification | A `BondForce` `CachedDataReport` produces one `BondForce` record, not one record per plan parameter; covered by a multi-parameter DCP test. |
| P0 | Fix `simulator_demo.py` `auto_start_scenario` event-loop bug | `simulator_demo.py --config config/local_dev.yaml` boots without `RuntimeError: no running event loop`; covered by a demo bootstrap smoke. |
| P0 | Persist `CloseSession` "closed" status | `close_session()` writes `SessionSnapshot(status="closed")`; tests assert against the persistence snapshot, not just `_sessions`. |
| P0 | Tighten governance evidence gate | CI and `test_alpha_smoke_report_passes` require `allowed >= 1` and `approval_required >= 1` with a real approval trigger. |

### Milestone roadmap (post-alpha)

Detail in [ALPHA.md → Post-Alpha Roadmap](ALPHA.md#post-alpha-roadmap):

| Milestone | Target | Theme |
|---|---|---|
| A | `v0.1.0-alpha.1` | Close the remaining blockers above, then tag. |
| B | `v0.1.1-alpha` | Patch silent-failure surface: `GetParameterValues(None)`, DCP `deactivate`/`delete` error mapping, downgrade `get_conformance_status()` to `alpha_internal_evidence`, add `start_default_collection` alias, promote `PyYAML` to an explicit dependency. |
| C | `v0.2.0-alpha` | External tester usability: `tools/bootstrap_alpha_demo.py`, `examples/`, `docs/troubleshooting.md`, demo UI "Alpha readiness" panel. |
| D | `v0.3.0-beta-candidate` | Real-equipment compatibility profile, SDK packaging, governance operational boundary, data durability contract. |
| E | Agent layer | Read-only RCA, alarm summarisation, parameter trend explanation, approval-gated DCP adjustment — not before Milestone D. |

## Documentation Map

| Document | Purpose |
|---|---|
| [ALPHA.md](ALPHA.md) | Current alpha scope, non-scope, quickstart, acceptance checks, known limitations, and hardening roadmap |
| [docs/00-overview.md](docs/00-overview.md) | Current positioning, standards overview, project structure, and roadmap |
| [docs/01-eda-server-simulator.md](docs/01-eda-server-simulator.md) | Simulator target design |
| [docs/02-eda-sdk.md](docs/02-eda-sdk.md) | Python SDK reference design |
| [docs/03-mcp-adapter.md](docs/03-mcp-adapter.md) | MCP adapter design |
| [docs/04-ai-agent-framework.md](docs/04-ai-agent-framework.md) | AI agent concept |
| [docs/05-runtime-contracts.md](docs/05-runtime-contracts.md) | Session, DCP projection, reconnect, ack, replay |
| [docs/06-data-contract.md](docs/06-data-contract.md) | Domain records, identity keys, timestamps, quality, query semantics |
| [docs/07-governance-contract.md](docs/07-governance-contract.md) | Shared policy, approval, rate limit, audit |
| [docs/08-compatibility-profile.md](docs/08-compatibility-profile.md) | Strict, simulator, vendor, and local-dev profiles |
| [docs/09-semi-conformance-matrix.md](docs/09-semi-conformance-matrix.md) | SEMI conformance checklist and evidence targets |
| [docs/10-sdk-contract.md](docs/10-sdk-contract.md) | Language-neutral SDK contract direction |
| [docs/11-web-demo-apps.md](docs/11-web-demo-apps.md) | Simulator, SDK, and MCP demo application design |
| [docs/history/](docs/history/) | Historical phase validation plans retained for traceability |

## License

TBD
