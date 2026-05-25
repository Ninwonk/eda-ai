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
| Tests | Covers the main simulator -> SDK -> MCP demo loop and representative security/governance paths; alpha-hardening tests are still needed before calling the cut complete. |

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

Before tagging `0.1.0-alpha`, the documentation and tests should converge on the following gate:

| Priority | Work | Success standard |
|---|---|---|
| P0 | Fix and test CloseSession metadata handling | `CloseSession` succeeds by protocol and closes the simulator session, not just the active-session view. |
| P0 | Fix and test `ChangeACLPassword` routing | Password rotation calls `E132SessionManagement.ChangeACLPassword`; old password fails and new password succeeds. |
| P0 | Fix and test `GetParameterValues` parsing | SDK maps E179 `ParameterValueType` fields to stable name/value/unit results. |
| P0 | Fix and test secure interface discovery | `use_secure_connection` reflects the configured runtime/security profile. |
| P0 | Add alpha smoke harness | `uv run python tools/alpha_smoke.py` runs simulator -> SDK -> MCP query and emits a JSON report. |
| P1 | Freeze alpha API surface | SDK/MCP APIs are marked stable, experimental, or internal for alpha users. |
| P1 | Add SQLite restart/replay acceptance | Restart and Consumer disconnect behavior are testable and documented. |
| P2 | TLS + governance gate closure | Run `tools/alpha_smoke.py` for both local and TLS profiles and require governance decision evidence (`allowed` + `approval_required`) in report outputs. |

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
