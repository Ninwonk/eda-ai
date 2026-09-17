"""Run the alert agent against the shared MCP service.

    uv sync --group agent
    uv run python mcp_service.py                 # in another terminal
    uv run python alert_agent_demo.py            # dry-run: decisions are recorded, emails are logged

Send real email through Resend:

    $env:RESEND_API_KEY = "re_..."
    $env:ALERT_AGENT_EMAIL_FROM = "EDA Alerts <alerts@your-verified-domain>"
    uv run python alert_agent_demo.py --send

Model selection (Pydantic AI model string, any supported provider):

    $env:DEEPSEEK_API_KEY = "sk-..."                        # default model is deepseek:deepseek-chat
    $env:ALERT_AGENT_MODEL = "anthropic:claude-opus-5"      # needs ANTHROPIC_API_KEY
    $env:ALERT_AGENT_MODEL = "openai:gpt-5.2"               # needs OPENAI_API_KEY
    $env:ALERT_AGENT_FALLBACK_MODEL = "openai:gpt-5.2"      # optional fallback

See agent/docs/alert-agent-design.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _p in (_ROOT / "agent",):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from alert_agent.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
