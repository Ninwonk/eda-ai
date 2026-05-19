"""LiveUpdateBridge - WebSocket push for real-time SDK status updates."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class LiveUpdateBridge:
    """Manages WebSocket connections and pushes periodic SDK status updates."""

    def __init__(self, get_sdk: Any, interval_seconds: float = 2.0) -> None:
        self._get_sdk = get_sdk
        self._interval = interval_seconds
        self._clients: list[WebSocket] = []
        self._sequence = 0
        self._push_task: asyncio.Task[None] | None = None

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.append(websocket)
        logger.info("WebSocket client connected; total=%d", len(self._clients))
        if self._push_task is None or self._push_task.done():
            self._push_task = asyncio.create_task(self._push_loop())

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self._clients:
            self._clients.remove(websocket)
        logger.info("WebSocket client disconnected; total=%d", len(self._clients))

    async def _build_payload(self) -> dict[str, Any]:
        sdk = self._get_sdk()
        connections: list[Any] = []
        consumer_status: dict[str, Any] = {}
        if sdk is not None:
            try:
                connections = await sdk.list_connections()
            except Exception:
                pass
            try:
                from eda_sdk.models.records import record_to_dict

                consumer_status = record_to_dict(sdk.get_consumer_status())
            except Exception:
                pass
        return {"connections": connections, "consumer_status": consumer_status}

    async def _push_loop(self) -> None:
        while self._clients:
            await asyncio.sleep(self._interval)
            if not self._clients:
                break
            self._sequence += 1
            payload = await self._build_payload()
            message = json.dumps(
                {
                    "type": "status",
                    "sequence": self._sequence,
                    "sent_at": datetime.now(timezone.utc).isoformat(),
                    "payload": payload,
                }
            )
            dead: list[WebSocket] = []
            for ws in list(self._clients):
                try:
                    await ws.send_text(message)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.disconnect(ws)

    async def handle_client(self, websocket: WebSocket) -> None:
        await self.connect(websocket)
        try:
            while True:
                # Keep connection alive; client may send pings
                data = await websocket.receive_text()
                if data == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
        except Exception:
            self.disconnect(websocket)
