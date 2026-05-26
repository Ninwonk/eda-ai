# Agent Delivery Roadmap

## Phase 1 - Read-Only Demo Path

- Provide example prompts and optional thin wrappers for historical queries.
- Use MCP query tools or direct SDK query calls.
- Keep all actions read-only.
- Do not implement a custom Agent Client yet.

## Phase 2 - Analysis Workflows

- Add reusable workflows for alarm review, recent event summary, and sensor trend summary.
- Add structured answer templates that separate observations, inferences, and recommendations.
- Add deterministic post-processing for min/max/latest/count over queried records.

## Phase 3 - Governed Operator Actions

- Add approval-gated DCP setup or adjustment workflows.
- Route all write/admin actions through `GovernedEdaService` or MCP tools with equivalent policy.
- Add audit fields for user, agent, workflow, tool, equipment, and result.

## Phase 4 - Agent Client / Runtime

- Add a custom Agent Client only when proactive monitoring is required.
- The Agent Client subscribes to an event stream outside MCP and uses MCP/SDK tools for detail queries.
- Support offset/ack/backpressure semantics in the event stream, not inside MCP.

## Phase 5 - Production Agent Operations

- Add workflow budgets, failure handling, run history, and evaluation tests.
- Add role-based deployment profiles for read-only analyst, operator assistant, and admin assistant.
- Add regression scenarios against simulator alarm and drift cases.

