"""Self-check for the MCP stdio server as Claude Desktop would launch it.

Reads ``.mcp.json`` from the repository root, starts the configured server with
the configured environment, and drives a real JSON-RPC handshake over stdio.
Prints what an MCP client would see, so a broken setup is diagnosed here rather
than as a bare "failed" badge in Claude.

Usage::

    uv run python tools/mcp_stdio_check.py
    uv run python tools/mcp_stdio_check.py --server eda --call eda_health_check
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG_PATH = REPO_ROOT / ".mcp.json"


def _load_server_config(server_name: str) -> dict:
    if not MCP_CONFIG_PATH.exists():
        raise SystemExit(f"{MCP_CONFIG_PATH} not found; nothing to check.")
    servers = json.loads(MCP_CONFIG_PATH.read_text(encoding="utf-8")).get("mcpServers", {})
    if server_name not in servers:
        raise SystemExit(
            f"server {server_name!r} not in {MCP_CONFIG_PATH}; available: {sorted(servers)}"
        )
    config = servers[server_name]
    if "command" not in config:
        # The entry points at a shared HTTP service, which this stdio probe
        # cannot drive. Check that one over HTTP instead.
        url = config.get("url", "<url>")
        raise SystemExit(
            f"server {server_name!r} in {MCP_CONFIG_PATH} is an HTTP MCP server "
            f"({url}), not a stdio one. This check only drives stdio servers.\n"
            f"For the HTTP service, check it over HTTP instead: "
            f"curl {url.replace('/mcp', '/health')}\n"
            f"To probe a stdio server, point --server at a stdio entry "
            f"(e.g. restore .mcp.json.stdio.bak)."
        )
    return config


class _StdioClient:
    def __init__(self, config: dict) -> None:
        env = dict(os.environ)
        env.update(config.get("env", {}))
        self._proc = subprocess.Popen(
            [config["command"], *config.get("args", [])],
            cwd=config.get("cwd", str(REPO_ROOT)),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self._next_id = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        request: dict = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            request["params"] = params
        assert self._proc.stdin and self._proc.stdout
        self._proc.stdin.write((json.dumps(request) + "\n").encode())
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise SystemExit(f"server exited before answering {method}:\n{self._stderr()}")
        return json.loads(line.decode("utf-8", "replace"))

    def notify(self, method: str) -> None:
        assert self._proc.stdin
        self._proc.stdin.write((json.dumps({"jsonrpc": "2.0", "method": method}) + "\n").encode())
        self._proc.stdin.flush()

    def _stderr(self) -> str:
        assert self._proc.stderr
        return self._proc.stderr.read().decode("utf-8", "replace").strip()

    def close(self) -> str:
        assert self._proc.stdin
        self._proc.stdin.close()
        try:
            self._proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        return self._stderr()


def _unwrap(response: dict, label: str) -> dict:
    if "error" in response:
        raise SystemExit(f"{label} failed: {response['error']}")
    return response["result"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="eda", help="server name inside .mcp.json")
    parser.add_argument("--call", help="additionally invoke this tool with no arguments")
    args = parser.parse_args()

    client = _StdioClient(_load_server_config(args.server))

    init = _unwrap(
        client.call(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "mcp_stdio_check", "version": "1.0"},
            },
        ),
        "initialize",
    )
    client.notify("notifications/initialized")
    info = init.get("serverInfo", {})
    print(f"server      : {info.get('name')} {info.get('version')}")
    print(f"protocol    : {init.get('protocolVersion')}")

    tools = _unwrap(client.call("tools/list"), "tools/list")["tools"]
    resources = _unwrap(client.call("resources/list"), "resources/list")["resources"]
    print(f"tools       : {len(tools)}")
    print(f"resources   : {len(resources)}")

    probe = args.call or "eda_list_connections"
    result = _unwrap(
        client.call("tools/call", {"name": probe, "arguments": {}}), f"tools/call {probe}"
    )
    payload = json.loads(result["content"][0]["text"])
    print(f"{probe:<12}: {json.dumps(payload, ensure_ascii=False)[:400]}")

    stderr = client.close()
    if stderr:
        print("\n--- server stderr ---")
        print(stderr)
    print("\nOK - the MCP server answers over stdio.", file=sys.stderr)


if __name__ == "__main__":
    main()
