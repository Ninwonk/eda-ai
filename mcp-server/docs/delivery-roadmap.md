# MCP Adapter Delivery Roadmap

## Phase 1 - Smallest MVP

Deliver the read-only query adapter described in [phase1-smallest-mvp.md](phase1-smallest-mvp.md):

- stdio MCP server;
- read-only historical query tools;
- connection and Consumer status resources;
- SDK exception-to-MCP error mapping;
- no adapter-local persistence.

## Phase 2 - Operational Tooling

- Add controlled connection and DCP setup tools for operator/demo contexts.
- Add policy classes for read, data-collection write, and admin tools.
- Add argument validation and query-window bounds.
- Add tool response summaries for trend/range queries.

## Phase 3 - Transport and Identity Hardening

- Add Streamable HTTP/SSE transport.
- Add authenticated user/client identity mapping.
- Add rate-limit and read-only degraded behavior.
- Add audit records for every tool call.

## Phase 4 - Notify-Then-Query Support

- Add lightweight MCP notifications for "new alarm available" or "resource updated" where the chosen MCP client supports them.
- Keep notification payloads small and require follow-up query tools for details.
- Do not use MCP as the primary high-throughput data stream.

## Phase 5 - Agent Runtime Integration

- Integrate with a dedicated Agent Client/Runtime when proactive stream processing is required.
- Use MCP for tools/resources and a separate event stream for long-running subscriptions.
- Keep governance decisions consistent with direct agent and future REST/CLI paths.

