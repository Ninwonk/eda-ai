"""Alert agent: turns alert-policy triggers from the shared EDA MCP service into decisions and notifications.

Run with ``uv run python -m alert_agent`` (PYTHONPATH must include ``agent/``),
or ``uv run python alert_agent_demo.py`` from the repository root.
"""

from alert_agent.config import AlertAgentConfig

__all__ = ["AlertAgentConfig"]
