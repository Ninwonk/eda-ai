from __future__ import annotations

import json

from fastapi.responses import JSONResponse

from eda_sdk.models.connection import ConnectionState, ConnectionStatus
from web.controllers import make_ok
from web.live_bridge import LiveUpdateBridge


def test_make_ok_serializes_connection_status() -> None:
    result = make_ok(
        {
            "connections": [
                ConnectionStatus(
                    equipment_name="HB-C2W-9000-A",
                    connected=True,
                    state=ConnectionState.ESTABLISHED,
                    session_id="session-1",
                )
            ]
        },
        "request-1",
    )

    body = json.loads(JSONResponse(result).body)

    assert body["status"] == "ok"
    assert body["data"]["connections"][0]["state"] == "ESTABLISHED"


async def test_live_bridge_payload_serializes_connections() -> None:
    class FakeSdk:
        async def list_connections(self) -> list[ConnectionStatus]:
            return [
                ConnectionStatus(
                    equipment_name="HB-C2W-9000-A",
                    connected=True,
                    state=ConnectionState.ESTABLISHED,
                )
            ]

    bridge = LiveUpdateBridge(lambda: FakeSdk())

    payload = await bridge._build_payload()

    assert payload["connections"][0]["state"] == "ESTABLISHED"
    json.dumps(payload)
