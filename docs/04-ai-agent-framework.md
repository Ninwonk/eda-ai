# Part 4 — AI Agent Framework (Conceptual)

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: Python SDK Reference Implementation
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - **04-ai-agent-framework.md** — Part 4: AI Agent Framework (Conceptual) *(this file)*
> - [05-runtime-contracts.md](05-runtime-contracts.md) — Runtime Contracts
> - [06-data-contract.md](06-data-contract.md) — Data Contract
> - [07-governance-contract.md](07-governance-contract.md) — Governance Contract
> - [08-compatibility-profile.md](08-compatibility-profile.md) — Compatibility Profile
> - [09-semi-conformance-matrix.md](09-semi-conformance-matrix.md) — SEMI Conformance Matrix
> - [10-sdk-contract.md](10-sdk-contract.md) — Language-Neutral SDK Contract
> - [11-web-demo-apps.md](11-web-demo-apps.md) — Demo Web Applications

## 6.1 Objective

Explore AI agents that interact with EDA-compatible equipment through LangChain or other agent frameworks. Unlike the MCP path in Part 3, where the AI client drives each tool invocation, this path allows an agent to plan multi-step EDA interactions, keep context about equipment state, and run longer analysis workflows.

Phase 1 keeps the Agent module as a read-only demo/exploration path. It answers historical questions through MCP query tools or direct SDK query calls. A custom Agent Client/Runtime is deferred until the product needs proactive monitoring or long-running event subscriptions. Historical per-phase design notes are archived under [./history/modules/agent/](./history/modules/agent/).

Production agents are read-first by default. Write/admin operations are approval-gated through the shared governance contract.

## 6.2 Motivation

The MCP adapter lets any MCP-compatible AI client call EDA tools and query data received by the SDK history store. It still leaves workflow orchestration to the client. An agent framework is useful when the system needs:

- **Proactive monitoring**: The agent can autonomously and periodically query the SDK history store and react to anomalies without waiting for a user prompt.
- **Autonomous planning**: The agent decides which EDA calls to make and in what order based on a high-level goal (e.g., "investigate why wafer defects increased on chamber 3").
- **Stateful reasoning**: The agent maintains context across multiple EDA interactions within a single investigation.
- **Chain-of-thought analysis**: Combine EDA data retrieval with analytical reasoning in a single pipeline.
- **Reusable workflows**: Define common equipment interaction patterns as agent tools or chains.

## 6.3 Candidate Frameworks

| Framework | Strengths | Considerations |
|---|---|---|
| LangChain / LangGraph | Mature ecosystem, tool abstraction, graph-based workflows | Complexity; Python-native |
| CrewAI | Multi-agent collaboration, role-based design | Higher-level abstraction; less control |
| AutoGen | Multi-agent conversation, code execution | Microsoft ecosystem |
| Custom (LLM + Tool loop) | Full control, minimal dependencies | More development effort |

## 6.4 Conceptual Architecture

```
┌────────────────────────────────────────────────────────┐
│                    EDA AI Agent                         │
│                                                        │
│  ┌──────────────┐  ┌────────────────┐  ┌────────────┐  │
│  │  LLM Engine  │  │  Agent State   │  │  Memory /  │  │
│  │  (Claude,    │  │  (Equipment    │  │  History   │  │
│  │   GPT, etc.) │  │   context,     │  │            │  │
│  │              │  │   session)     │  │            │  │
│  └──────┬───────┘  └───────┬────────┘  └─────┬──────┘  │
│         │                  │                 │          │
│  ┌──────┴──────────────────┴─────────────────┴───────┐  │
│  │              Tool / Action Layer                   │  │
│  │                                                    │  │
│  │  ┌─────────────┐ ┌──────────────┐ ┌─────────────┐ │  │
│  │  │ EDA Tools   │ │ Analysis     │ │ Reporting   │ │  │
│  │  │ (reuse from │ │ Tools        │ │ Tools       │ │  │
│  │  │  Part 2)    │ │ (pandas,     │ │ (charts,    │ │  │
│  │  │             │ │  numpy, SPC) │ │  summaries) │ │  │
│  │  └──────┬──────┘ └──────────────┘ └─────────────┘ │  │
│  └─────────┼─────────────────────────────────────────┘  │
└────────────┼────────────────────────────────────────────┘
             │ gRPC (via EDA client from Part 2)
   ┌─────────┴──────────┐
   │  EDA Equipment     │
   │  (or Simulator)    │
   └────────────────────┘
```

## 6.5 Example Agent Workflows

**Equipment Health Check Agent:**
1. Connect to equipment and discover interfaces
2. Retrieve equipment structure and active exceptions
3. Read key performance parameters
4. Analyze parameter trends against normal baselines
5. Generate a health summary report

**Root Cause Analysis Agent:**
1. Receive a problem statement (e.g., "particle count is elevated")
2. Identify relevant parameters and equipment nodes
3. Create and activate a focused data collection plan
4. Collect data over a monitoring window
5. Correlate parameters to identify contributing factors
6. Generate a root-cause hypothesis with supporting data

**SPC Monitoring Agent:**
1. Define data collection plans for critical parameters
2. Continuously collect parameter values
3. Apply Statistical Process Control rules (Western Electric, Nelson)
4. Alert on out-of-control conditions with context

## 6.6 Integration with EDA SDK

The Python agent framework imports the Python `eda-sdk` reference implementation directly, keeping MCP or REST out of the execution path. In production, each LangChain tool wraps a corresponding `GovernedEdaService` async method:

```python
# agent/tools/eda_tools.py (conceptual)
from eda_sdk import EdaService, GovernedEdaService
from langchain.tools import tool

eda_service = GovernedEdaService(EdaService(config), config.governance)

@tool
async def get_equipment_structure(equipment_name: str) -> dict:
    """Retrieve the equipment hierarchy."""
    result = await eda_service.get_equipment_structure(equipment_name)
    return result.to_dict()

@tool
async def query_collected_data(equipment_name: str, time_range: str, param_names: list[str]) -> list[dict]:
    """Query historical parameter data from the equipment."""
    result = await eda_service.query_collected_data(equipment_name, time_range=time_range, param_names=param_names)
    return [r.to_dict() for r in result]
```

Compared with routing through the MCP server, direct SDK integration provides:

- **Zero protocol overhead**: Direct Python method calls avoid MCP or HTTP serialization/deserialization.
- **Full async control**: Agents can await SDK methods with fine-grained timeout and cancellation support, which is difficult to achieve through protocol adapters.

If the chosen agent runtime natively supports MCP, it can still connect to the MCP adapter as a tool provider. Both paths use the same `GovernedEdaService` policy boundary in production.

**Production Governance Requirement:**

Direct SDK integration does not bypass equipment governance. Agent tool wrappers use the shared governance classes described in [07-governance-contract.md](07-governance-contract.md):

- read-only tools execute under read policy;
- DCP write tools require write policy, rate limits, and approval hooks;
- admin/security operations require admin policy and mandatory approval;
- every tool invocation writes audit records with user identity, agent identity, equipment name, tool argument summary, decision, and result.
- agent conclusions label observations, inferences, recommendations, and actions separately;
- analytical conclusions include data windows, queried parameters, and query filters.

For production deployments, direct agent access to `EdaService` is wrapped by `GovernedEdaService` or an equivalent policy-enforcing facade.

## 6.7 Status

The first Part 4 capability is implemented: an unattended **alert agent** (`agent/alert_agent/`)
that consumes alert-policy triggers from the shared MCP service, suppresses noise in code,
optionally asks an LLM to decide, notifies by email (Resend) and records every decision so it
can be queried back through MCP. Design, decisions and rollout: `agent/docs/alert-agent-design.md`.

Decisions taken for it (2026-09-17):

- **Framework:** Pydantic AI, chosen for multi-provider support, structured output and a native
  MCP client. The model is a config string (`ALERT_AGENT_MODEL`), default `anthropic:claude-opus-5`.
- **Integration path:** MCP, not direct SDK import. The agent is one more client of
  `mcp_service.py`, so it sees the same session, plan and history as the interactive clients, and
  its decisions are readable from Claude Desktop through `eda_query_alert_decisions`.
- **Interactive use stays in existing MCP clients.** No chat UI is built; queries and DCP changes
  continue through Claude Desktop / Claude Code / Codex.
- **Policies are data, authored in natural language.** A person tells an MCP client what to watch
  for; the client model calls `eda_create_alert_policy`. Matching is deterministic and runs inside
  the SDK as records arrive (`eda_sdk/alerting/`).

Everything else in this document (root-cause analysis agents, SPC monitoring, LangGraph-style
multi-step workflows) remains conceptual.
