"""MCP stdio transport: one server process per client.

For a shared service that many clients attach to over HTTP, see
``mcp_server.service`` / ``mcp_service.py``.
"""

from __future__ import annotations

import asyncio
import json
import sys

from mcp_server.bootstrap import (  # noqa: F401  (re-exported for callers/tests)
    McpRuntime,
    bootstrap_runtime,
    build_config,
    logger_warn,
)
from mcp_server.jsonrpc import (  # noqa: F401  (re-exported for callers/tests)
    DEMO_PLAN_NAME,
    TOOL_DESCRIPTIONS,
    TOOL_SCHEMAS,
    JsonRpcTool,
    McpJsonRpcHandler,
)

# Historical name; the handler has never been stdio-specific.
MinimalMcpStdioServer = McpJsonRpcHandler


async def run_stdio() -> None:
    """Serve MCP over stdin/stdout for a single client process."""
    runtime = await bootstrap_runtime()
    server = McpJsonRpcHandler(runtime.adapter)
    try:
        while line := await asyncio.to_thread(sys.stdin.readline):
            request = json.loads(line)
            response = await server.handle(request)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        await runtime.shutdown()


def main() -> None:
    asyncio.run(run_stdio())


if __name__ == "__main__":
    main()
