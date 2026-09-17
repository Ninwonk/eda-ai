"""Log notifier: always available, and what every channel degrades to in dry-run."""

from __future__ import annotations

import logging

from alert_agent.notifiers.base import AlertMessage, DeliveryResult

logger = logging.getLogger("alert_agent.notify")


class LogNotifier:
    channel = "log"

    async def send(self, message: AlertMessage, *, dry_run: bool) -> DeliveryResult:
        logger.info(
            "ALERT %s | to=%s | %s\n%s",
            message.severity.upper(),
            ",".join(message.recipients) or "-",
            message.subject,
            message.text,
        )
        return DeliveryResult(self.channel, "sent", "logged")
