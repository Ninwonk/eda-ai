"""Alert agent configuration, resolved from environment variables.

The agent runs next to the shared MCP service (loopback by default) and holds
the only secrets in this pipeline: the LLM provider key and the Resend key.
Neither ever reaches the MCP service.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# What Resend accepts for `from`: `email@example.com` or `Name <email@example.com>`.
_ADDRESS = r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+"
_FROM_RE = re.compile(rf"^(?:{_ADDRESS}|[^<>]+<{_ADDRESS}>)$")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_flag(name: str, default: bool) -> bool:
    raw = _env(name).lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass
class AlertAgentConfig:
    mcp_url: str = "http://127.0.0.1:53100/mcp"
    bearer_token: str = ""
    client_id: str = "alert-agent"
    equipment_name: str | None = None          # None = every equipment the service knows

    model: str = "deepseek:deepseek-chat"
    fallback_model: str = ""
    llm_timeout_seconds: float = 30.0
    max_llm_per_minute: int = 10
    llm_concurrency: int = 3

    poll_interval_seconds: float = 2.0
    poll_max_interval_seconds: float = 10.0
    poll_batch_size: int = 100

    dry_run: bool = True
    resend_api_key: str = ""
    email_from: str = ""
    resend_base_url: str = "https://api.resend.com"

    state_path: Path = field(default_factory=lambda: Path("data") / "alert_agent_state.json")
    log_level: str = "INFO"

    # Read-only tools the decision model may call through the MCP service.
    llm_tool_allowlist: tuple[str, ...] = (
        "eda_query_collected_data",
        "eda_query_events",
        "eda_query_exceptions",
        "eda_get_current_exceptions",
        "eda_query_alert_decisions",
        "eda_get_alert_policy",
    )

    @classmethod
    def from_env(cls) -> AlertAgentConfig:
        cfg = cls(
            mcp_url=_env("ALERT_AGENT_MCP_URL", "http://127.0.0.1:53100/mcp"),
            bearer_token=_env("EDA_MCP_BEARER_TOKEN"),
            client_id=_env("ALERT_AGENT_CLIENT_ID", "alert-agent"),
            equipment_name=_env("ALERT_AGENT_EQUIPMENT_NAME") or None,
            model=_env("ALERT_AGENT_MODEL", "deepseek:deepseek-chat"),
            fallback_model=_env("ALERT_AGENT_FALLBACK_MODEL"),
            llm_timeout_seconds=_env_float("ALERT_AGENT_LLM_TIMEOUT", 30.0),
            max_llm_per_minute=_env_int("ALERT_AGENT_MAX_LLM_PER_MINUTE", 10),
            llm_concurrency=_env_int("ALERT_AGENT_LLM_CONCURRENCY", 3),
            poll_interval_seconds=_env_float("ALERT_AGENT_POLL_INTERVAL", 2.0),
            poll_max_interval_seconds=_env_float("ALERT_AGENT_POLL_MAX_INTERVAL", 10.0),
            poll_batch_size=_env_int("ALERT_AGENT_POLL_BATCH", 100),
            dry_run=_env_flag("ALERT_AGENT_DRY_RUN", True),
            resend_api_key=_env("RESEND_API_KEY"),
            email_from=_env("ALERT_AGENT_EMAIL_FROM"),
            resend_base_url=_env("RESEND_BASE_URL", "https://api.resend.com"),
            log_level=_env("ALERT_AGENT_LOG_LEVEL", "INFO"),
        )
        state = _env("ALERT_AGENT_STATE_PATH")
        if state:
            cfg.state_path = Path(state)
        return cfg

    def validate(self) -> list[str]:
        """Return startup problems. Email without credentials is fatal unless dry-run."""
        problems: list[str] = []
        if not self.mcp_url.startswith(("http://", "https://")):
            problems.append("ALERT_AGENT_MCP_URL must be an http(s) URL")
        if self.poll_interval_seconds <= 0:
            problems.append("ALERT_AGENT_POLL_INTERVAL must be > 0")
        if not self.dry_run:
            if not self.resend_api_key:
                problems.append("RESEND_API_KEY is required when ALERT_AGENT_DRY_RUN=false")
            if not self.email_from:
                problems.append("ALERT_AGENT_EMAIL_FROM is required when ALERT_AGENT_DRY_RUN=false")
            elif not _FROM_RE.match(self.email_from):
                problems.append(
                    f"ALERT_AGENT_EMAIL_FROM={self.email_from!r} is not a valid sender; use "
                    "'alerts@yourdomain.com' or 'EDA Alerts <alerts@yourdomain.com>' (quote the whole value in PowerShell)"
                )
        return problems

    def auth_headers(self) -> dict[str, str]:
        headers = {"x-client-id": self.client_id}
        if self.bearer_token:
            headers["Authorization"] = f"Bearer {self.bearer_token}"
        return headers
