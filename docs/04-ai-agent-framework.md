# Part 4 — AI Agent Framework (Conceptual)

> **Document set navigation:**
> - [00-overview.md](00-overview.md) — Background, Standards, Cross-Cutting Concerns, Project Structure, Milestones
> - [01-eda-server-simulator.md](01-eda-server-simulator.md) — Part 1: EDA Server Simulator
> - [02-eda-sdk.md](02-eda-sdk.md) — Part 2: EDA SDK
> - [03-mcp-adapter.md](03-mcp-adapter.md) — Part 3: MCP Adapter
> - **04-ai-agent-framework.md** — Part 4: AI Agent Framework (Conceptual) *(this file)*

## 6.1 Objective

Explore building autonomous AI agents that can directly interact with EDA-compatible equipment using LangChain or other agent frameworks. Unlike the MCP approach (Part 3) where the AI client drives tool invocations, this part envisions agents that can autonomously plan multi-step EDA interactions, maintain conversational context about equipment state, and execute complex analysis workflows.

## 6.2 Motivation

While the MCP adapter (Part 3) enables any MCP-compatible AI client to call EDA tools and query received data from the Consumer store, it still relies on the AI client to orchestrate multi-step workflows and initiate each query. An agent framework addresses this:

- **Proactive monitoring**: The agent can autonomously and periodically query the Consumer data store and react to anomalies without waiting for a user prompt.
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

The agent framework imports the `eda-sdk` package directly as a Python library — no protocol overhead (MCP, REST) in the loop. Each LangChain tool wraps a corresponding `EdaService` async method:

```python
# agent/tools/eda_tools.py (conceptual)
from eda_sdk import EdaService
from langchain.tools import tool

eda_service = EdaService(config)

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

This approach has two key advantages over routing through the MCP server:

- **Zero protocol overhead**: Direct Python method calls avoid serialization/deserialization through MCP or HTTP.
- **Full async control**: Agents can await SDK methods with fine-grained timeout and cancellation support, which is difficult to achieve through protocol adapters.

Alternatively, if the agent is built on a framework that natively supports MCP (e.g., Claude Desktop), it can connect to the MCP adapter as a tool provider — the same `EdaService` backs both paths.

## 6.7 Status

Part 4 is currently in the conceptual design phase. Implementation will begin after Parts 1, 2, and 3 reach a functional baseline. Key decisions (framework selection, specific agent patterns, LLM provider) will be made based on learnings from the first three parts.
