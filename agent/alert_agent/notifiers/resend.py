"""Email through the Resend HTTP API (https://resend.com/docs/api-reference/emails/send-email)."""

from __future__ import annotations

import logging

import httpx

from alert_agent.notifiers.base import AlertMessage, DeliveryResult

logger = logging.getLogger(__name__)


class ResendEmailNotifier:
    channel = "email"

    def __init__(
        self,
        api_key: str,
        sender: str,
        *,
        base_url: str = "https://api.resend.com",
        client: httpx.AsyncClient | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self._sender = sender
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def send(self, message: AlertMessage, *, dry_run: bool) -> DeliveryResult:
        if not message.recipients:
            return DeliveryResult(self.channel, "skipped", "no recipients")
        if dry_run:
            logger.info("DRY-RUN email to %s: %s", ", ".join(message.recipients), message.subject)
            return DeliveryResult(self.channel, "dry_run", f"would email {len(message.recipients)} recipient(s)")
        if not self._api_key or not self._sender:
            return DeliveryResult(self.channel, "failed:not_configured", "RESEND_API_KEY / ALERT_AGENT_EMAIL_FROM missing")
        payload = {
            "from": self._sender,
            "to": list(message.recipients),
            "subject": message.subject,
            "text": message.text,
            "html": message.html,
            "tags": [{"name": k, "value": str(v)[:256]} for k, v in message.meta.items() if v],
        }
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        last_error = ""
        for attempt in range(2):
            try:
                response = await self._client.post(f"{self._base_url}/emails", json=payload, headers=headers)
            except httpx.HTTPError as exc:
                last_error = f"network:{type(exc).__name__}"
                continue
            if response.status_code < 300:
                email_id = ""
                try:
                    email_id = str(response.json().get("id", ""))
                except ValueError:
                    pass
                return DeliveryResult(self.channel, "sent", f"resend id {email_id}")
            last_error = f"http_{response.status_code}"
            if response.status_code < 500 and response.status_code != 429:
                # Client errors do not get better on retry (bad sender domain, bad key).
                detail = response.text[:300]
                logger.error("Resend rejected the email (%s): %s", response.status_code, detail)
                return DeliveryResult(self.channel, f"failed:{last_error}", detail)
        return DeliveryResult(self.channel, f"failed:{last_error}", "gave up after 2 attempts")
