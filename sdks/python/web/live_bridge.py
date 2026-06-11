"""LiveUpdateBridge - WebSocket push for real-time SDK status updates."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from web.controllers import json_safe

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
        runtime_statuses: list[dict[str, Any]] = []
        stream_statuses: list[dict[str, Any]] = []
        clock_drifts: list[dict[str, Any]] = []
        if sdk is not None:
            try:
                connections = json_safe(await sdk.list_connections())
            except Exception:
                pass
            try:
                from eda_sdk.models.records import record_to_dict

                consumer_status = record_to_dict(await sdk.get_consumer_status())
            except Exception:
                pass
            # Phase 4: runtime status per equipment
            try:
                from eda_sdk.models.connection import ConnectionState

                result = await sdk.get_runtime_status()
                items = result if isinstance(result, list) else [result]
                for rs in items:
                    runtime_statuses.append({
                        "equipment_name": rs.equipment_name,
                        "state": rs.state.value if isinstance(rs.state, ConnectionState) else str(rs.state),
                        "session_id": rs.session_id,
                        "connected_at": rs.connected_at,
                        "degraded_at": rs.degraded_at,
                        "last_error": rs.last_error,
                        "local_only": rs.local_only,
                    })
            except Exception:
                pass
            # Phase 4: stream status per equipment
            try:
                import dataclasses

                stream_result = await sdk.get_stream_status()
                stream_items = stream_result if isinstance(stream_result, list) else [stream_result]
                for ss in stream_items:
                    stream_statuses.append(dataclasses.asdict(ss))
            except Exception:
                pass
            # Phase 4: clock drift summary per equipment
            try:
                import dataclasses as _dc

                drift_result = await sdk.get_clock_drift()
                drift_items = drift_result if isinstance(drift_result, list) else [drift_result]
                for cd in drift_items:
                    clock_drifts.append(_dc.asdict(cd))
            except Exception:
                pass
        return {
            "connections": connections,
            "consumer_status": consumer_status,
            "runtime_statuses": runtime_statuses,
            "stream_statuses": stream_statuses,
            "clock_drifts": clock_drifts,
        }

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
