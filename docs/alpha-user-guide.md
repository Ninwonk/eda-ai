# Alpha User Guide

This is the canonical local path for the simulator-backed EDA with AI alpha.
Historical phase documents are design context; use this guide for the current
demo workflow.

## Version

- Alpha version: 0.1.1
- Release tag: `v0.1.1-alpha.1`
- Release channel: alpha

## Install

```powershell
uv sync --dev
uv run python tools/generate_proto.py
```

## Start The Three Demo Apps

Run each command from the repository root in a separate terminal:

```powershell
uv run python simulator_demo.py --config config/local_dev.yaml
uv run python sdk_demo.py --config config/local_dev.yaml
uv run python mcp_demo.py --config config/local_dev.yaml
```

Open:

- Simulator diagnostics: `http://localhost:51080`
- SDK explorer: `http://localhost:52080`
- MCP playground: `http://localhost:53080`

The default profile is local-only and simulator-backed. Demo credentials and
approval tokens are for local validation only.

## Smoke Checks

```powershell
uv run python tools/alpha_smoke.py --config config/local_dev.yaml --report-json .eda-ai/alpha-smoke-local.json
uv run python tools/generate_demo_certs.py
uv run python tools/alpha_smoke.py --config config/simulator_tls_demo.yaml --report-json .eda-ai/alpha-smoke-tls.json
uv run python tools/web_demo_smoke.py --config config/local_dev.yaml --report-json .eda-ai/web-demo-smoke.json
uv run python tools/validate_alpha_gate.py
```

## Governance Boundary

DCP write operations are approval-gated in operator demo profiles. SDK Web and
MCP demo writes must go through `GovernedEdaService`; raw SDK mutation paths are
SDK-internal implementation details.

## Current Limits

- Current evidence is simulator-backed local validation, not SEMI certification.
- Real equipment connections, production identity, and enterprise vault
  integration are outside this alpha.
- TLS demo certificates are generated local artifacts under `certs/generated/`.
- `Phase1` may still appear in internal compatibility aliases and simulator
  class names; public docs and demo commands use alpha/product wording.
- Public/experimental/internal SDK surfaces are tracked in
  [sdk-api-surface.md](sdk-api-surface.md).
