"""``python -m alert_agent`` entry point."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

from alert_agent.config import AlertAgentConfig
from alert_agent.mcp_client import McpToolError
from alert_agent.runner import AlertAgentRunner


async def _main(config: AlertAgentConfig, *, once: bool, skip_backlog: bool) -> int:
    runner = AlertAgentRunner(config)
    if not await runner.mcp.health():
        print(f"[alert-agent] MCP service at {config.mcp_url} is not reachable; start mcp_service.py first",
              file=sys.stderr, flush=True)
        await runner.aclose()
        return 2
    try:
        await runner.mcp.probe_auth()
    except McpToolError as exc:
        print(f"[alert-agent] {exc.message}", file=sys.stderr, flush=True)
        await runner.aclose()
        return 2
    if skip_backlog and runner.state.cursor == 0:
        runner.state.cursor = await runner.mcp.latest_sequence()
        print(f"[alert-agent] skipping backlog, starting after trigger sequence {runner.state.cursor}",
              file=sys.stderr, flush=True)
    print(
        f"[alert-agent] mcp={config.mcp_url} model={config.model} dry_run={config.dry_run} "
        f"cursor={runner.state.cursor} state={config.state_path}",
        file=sys.stderr,
        flush=True,
    )
    if config.dry_run:
        print("[alert-agent] DRY RUN: emails are logged, not sent. Set ALERT_AGENT_DRY_RUN=false to send.",
              file=sys.stderr, flush=True)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, runner.request_stop)
        except (NotImplementedError, RuntimeError):
            pass  # Windows: KeyboardInterrupt is handled below
    try:
        if once:
            handled = await runner.run_once()
            print(f"[alert-agent] processed {handled} trigger(s); stats={runner.stats}", file=sys.stderr, flush=True)
        else:
            await runner.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        await runner.aclose()
        print(f"[alert-agent] stopped; stats={runner.stats}", file=sys.stderr, flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EDA alert agent: decide and notify on alert-policy triggers.")
    parser.add_argument("--once", action="store_true", help="Process one poll batch and exit.")
    parser.add_argument(
        "--skip-backlog",
        action="store_true",
        help="On first start (no saved cursor) ignore triggers that already exist instead of notifying about all of them.",
    )
    parser.add_argument("--dry-run", dest="dry_run", action="store_true", default=None, help="Force dry-run.")
    parser.add_argument("--send", dest="dry_run", action="store_false", help="Actually send notifications.")
    args = parser.parse_args(argv)

    config = AlertAgentConfig.from_env()
    if args.dry_run is not None:
        config.dry_run = args.dry_run
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    problems = config.validate()
    if problems:
        for problem in problems:
            print(f"[alert-agent] config error: {problem}", file=sys.stderr)
        return 2
    try:
        return asyncio.run(_main(config, once=args.once, skip_backlog=args.skip_backlog))
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
