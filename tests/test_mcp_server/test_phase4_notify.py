"""Phase 4 Notify-Then-Query tests.

Covers:
- Subscription creation and cancellation
- Notification payload contains only hints (not full records)
- Notification coalescing: high-frequency data does not generate unbounded notifications
- Dropped marker: quality_hints includes "coalesced:N" when coalesced
- Query-after-notification: notification followed by a real data query
- Degraded read-only mode: write tools blocked when SDK is in recovery
- Subscription governance: audit events are recorded
- HTTP endpoints: /mcp/subscribe, /mcp/notifications/{client_id}, DELETE /mcp/subscribe/{subscription_id}
"""
from __future__ import annotations

import asyncio
import pytest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

from mcp_server.notification_manager import (
    NotificationCoalescer,
    NotificationManager,
    NotificationPayload,
    NotificationSubscription,
)
from mcp_server.adapter import EdaMcpAdapter, McpAdapterError
from mcp_server.config import McpServerConfig, TransportConfig, RateLimitConfig
from mcp_server.identity import anonymous_identity, CallIdentity

from eda_sdk.models.records import (
    ConsumerStatus,
    DataRecord,
    PlanDefinition,
)
from eda_sdk.models.metadata import EquipmentNode, MetadataRevisionStatus, ParameterDef, UnitDef


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _mock_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.connect = AsyncMock()
    sdk.disconnect = AsyncMock()
    sdk.health_check = AsyncMock(return_value={"alive": True, "connected": True})
    sdk.discover_interfaces = AsyncMock(return_value=["E125", "E132", "E134"])
    sdk.list_connections = AsyncMock(return_value=[{"equipment_name": "HB", "connected": True}])
    sdk.get_equipment_structure = AsyncMock(
        return_value=EquipmentNode("HB", "HB", "desc", "equipment", None, None)
    )
    sdk.get_node_descriptions = AsyncMock(return_value=[])
    sdk.get_parameters_metadata = AsyncMock(
        return_value=[ParameterDef("BondForce", "F8", "Force", "N", None)]
    )
    sdk.get_events_metadata = AsyncMock(return_value=[])
    sdk.get_exceptions_metadata = AsyncMock(return_value=[])
    sdk.get_type_definitions = AsyncMock(return_value=[])
    sdk.get_units = AsyncMock(return_value=[UnitDef("N", "Newton")])
    sdk.get_latest_metadata_revision = AsyncMock(
        return_value=MetadataRevisionStatus("HB", "rev-1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_metadata_status = AsyncMock(
        return_value=MetadataRevisionStatus("HB", "rev-1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_full_metadata = AsyncMock()
    sdk.list_defined_plans = AsyncMock(return_value=[])
    sdk.list_active_plans = AsyncMock(return_value=[])
    sdk.get_plan_definition = AsyncMock(
        return_value=PlanDefinition("plan-1", "P1", "HB", ("BondForce",), 1.0)
    )
    sdk.get_consumer_status = AsyncMock(return_value=ConsumerStatus(True, True, "HB", 10, 2, 1, 3))
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.query_events = AsyncMock(return_value=[])
    sdk.query_exceptions = AsyncMock(return_value=[])
    sdk.query_notifications = AsyncMock(return_value=[])
    sdk.define_plan = AsyncMock(
        return_value=PlanDefinition("plan-new", "NewPlan", "HB", ("BondForce",), 1.0)
    )
    sdk.activate_plan = AsyncMock(
        return_value=PlanDefinition("plan-1", "P1", "HB", ("BondForce",), 1.0)
    )
    sdk.deactivate_plan = AsyncMock(return_value=None)
    sdk.delete_plan = AsyncMock(return_value=None)
    sdk.start_phase1_default_collection = AsyncMock()
    sdk.stop_phase1_default_collection = AsyncMock()
    sdk.close = MagicMock()
    return sdk


def _make_payload(
    equipment_name: str = "sim-a",
    record_class: str = "data",
    count_hint: int = 5,
    start_time: str | None = None,
    end_time: str | None = None,
) -> NotificationPayload:
    now = _now()
    return NotificationPayload(
        equipment_name=equipment_name,
        record_class=record_class,
        resource_uri=f"eda://{equipment_name}/{record_class}s/current",
        time_basis="equipment_time",
        start_time=start_time or now,
        end_time=end_time or now,
        count_hint=count_hint,
        quality_hints=["simulated"],
    )


# ---------------------------------------------------------------------------
# NotificationPayload tests
# ---------------------------------------------------------------------------


def test_payload_to_dict_contains_only_hints() -> None:
    payload = _make_payload()
    d = payload.to_dict()
    # Must have these hint keys
    assert "equipment_name" in d
    assert "record_class" in d
    assert "resource_uri" in d
    assert "time_basis" in d
    assert "start_time" in d
    assert "end_time" in d
    assert "count_hint" in d
    assert "quality_hints" in d
    assert "correlation_id" in d
    # Must NOT contain full record data
    assert "records" not in d
    assert "value" not in d
    assert "parameter_name" not in d


def test_payload_has_unique_correlation_id() -> None:
    p1 = _make_payload()
    p2 = _make_payload()
    assert p1.correlation_id != p2.correlation_id


# ---------------------------------------------------------------------------
# NotificationCoalescer tests
# ---------------------------------------------------------------------------


def test_coalescer_allows_first_notification() -> None:
    coalescer = NotificationCoalescer(min_interval_seconds=1.0)
    payload = _make_payload()
    result = coalescer.coalesce(payload)
    assert result is not None
    assert result.count_hint == payload.count_hint


def test_coalescer_suppresses_second_within_interval() -> None:
    coalescer = NotificationCoalescer(min_interval_seconds=100.0)  # very long interval
    payload1 = _make_payload(count_hint=3)
    payload2 = _make_payload(count_hint=2)
    result1 = coalescer.coalesce(payload1)
    result2 = coalescer.coalesce(payload2)
    assert result1 is not None  # First is sent
    assert result2 is None      # Second is coalesced (suppressed)


def test_coalescer_merges_count_hint() -> None:
    coalescer = NotificationCoalescer(min_interval_seconds=100.0)
    coalescer.coalesce(_make_payload(count_hint=3))  # sent immediately
    coalescer.coalesce(_make_payload(count_hint=2))  # coalesced into pending
    coalescer.coalesce(_make_payload(count_hint=1))  # also coalesced
    # Flush pending
    flushed = coalescer.flush_pending()
    assert len(flushed) == 1
    # Merged count = 2 + 1 = 3
    assert flushed[0].count_hint == 3


def test_coalescer_adds_coalesced_quality_hint() -> None:
    """When notifications are coalesced, quality_hints must include 'coalesced:N'."""
    coalescer = NotificationCoalescer(min_interval_seconds=100.0)
    coalescer.coalesce(_make_payload(count_hint=1))  # sent, initializes last_sent
    coalescer.coalesce(_make_payload(count_hint=1))  # coalesced (dropped_count=1)
    coalescer.coalesce(_make_payload(count_hint=1))  # coalesced (dropped_count=2)
    flushed = coalescer.flush_pending()
    assert len(flushed) == 1
    hints = flushed[0].quality_hints
    coalesced_hints = [h for h in hints if h.startswith("coalesced:")]
    assert len(coalesced_hints) == 1
    assert coalesced_hints[0] == "coalesced:2"


def test_coalescer_different_equipment_independent() -> None:
    coalescer = NotificationCoalescer(min_interval_seconds=100.0)
    p_a = _make_payload(equipment_name="eq-A")
    p_b = _make_payload(equipment_name="eq-B")
    r_a = coalescer.coalesce(p_a)
    r_b = coalescer.coalesce(p_b)
    assert r_a is not None
    assert r_b is not None  # Different key — not coalesced


def test_coalescer_different_record_class_independent() -> None:
    coalescer = NotificationCoalescer(min_interval_seconds=100.0)
    p_data = _make_payload(record_class="data")
    p_event = _make_payload(record_class="event")
    r_data = coalescer.coalesce(p_data)
    r_event = coalescer.coalesce(p_event)
    assert r_data is not None
    assert r_event is not None


# ---------------------------------------------------------------------------
# NotificationManager tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_subscribe_returns_subscription_id() -> None:
    mgr = NotificationManager()
    sub_id = mgr.subscribe("client-1")
    assert isinstance(sub_id, str)
    assert len(sub_id) > 0


@pytest.mark.asyncio
async def test_subscribe_creates_client_queue() -> None:
    mgr = NotificationManager()
    mgr.subscribe("client-1")
    # Queue is created; we should get empty notifications
    notifications = await mgr.get_pending_notifications("client-1")
    assert notifications == []


@pytest.mark.asyncio
async def test_unsubscribe_removes_subscription() -> None:
    mgr = NotificationManager()
    sub_id = mgr.subscribe("client-1")
    mgr.unsubscribe(sub_id)
    assert mgr.get_subscription(sub_id) is None


@pytest.mark.asyncio
async def test_publish_delivers_to_matching_subscriber() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A")
    payload = _make_payload()
    await mgr.publish(payload)
    notifications = await mgr.get_pending_notifications("client-A")
    assert len(notifications) == 1
    assert notifications[0]["equipment_name"] == payload.equipment_name
    assert notifications[0]["record_class"] == payload.record_class


@pytest.mark.asyncio
async def test_publish_does_not_deliver_to_unsubscribed_client() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A")
    await mgr.publish(_make_payload())
    # client-B has no subscription and no queue
    notifications = await mgr.get_pending_notifications("client-B")
    assert notifications == []


@pytest.mark.asyncio
async def test_publish_filters_by_equipment_name() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A", equipment_name="eq-X")
    await mgr.publish(_make_payload(equipment_name="eq-Y"))
    notifications = await mgr.get_pending_notifications("client-A")
    assert notifications == []


@pytest.mark.asyncio
async def test_publish_filters_by_record_class() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A", record_classes=["event"])
    await mgr.publish(_make_payload(record_class="data"))
    notifications = await mgr.get_pending_notifications("client-A")
    assert notifications == []


@pytest.mark.asyncio
async def test_publish_notification_contains_only_hints_not_records() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A")
    await mgr.publish(_make_payload())
    notifications = await mgr.get_pending_notifications("client-A")
    assert len(notifications) == 1
    n = notifications[0]
    # No raw record fields
    assert "records" not in n
    assert "value" not in n
    assert "parameter_name" not in n
    # Hint fields present
    assert "count_hint" in n
    assert "resource_uri" in n
    assert "quality_hints" in n


@pytest.mark.asyncio
async def test_get_pending_respects_max_count() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A")
    # Publish 5 notifications (use unique equipment names to avoid coalescing)
    for i in range(5):
        await mgr.publish(_make_payload(equipment_name=f"eq-{i}"))
    notifications = await mgr.get_pending_notifications("client-A", max_count=3)
    assert len(notifications) == 3


@pytest.mark.asyncio
async def test_multiple_subscribers_all_receive() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A")
    mgr.subscribe("client-B")
    await mgr.publish(_make_payload())
    notifs_a = await mgr.get_pending_notifications("client-A")
    notifs_b = await mgr.get_pending_notifications("client-B")
    assert len(notifs_a) == 1
    assert len(notifs_b) == 1


@pytest.mark.asyncio
async def test_get_subscription_stats() -> None:
    mgr = NotificationManager(min_coalesce_interval=0.0)
    mgr.subscribe("client-A", equipment_name="eq-1", record_classes=["data"])
    mgr.subscribe("client-A")
    stats = mgr.get_subscription_stats()
    assert stats["subscription_count"] == 2
    assert stats["client_count"] == 1
    assert "subscriptions" in stats


# ---------------------------------------------------------------------------
# EdaMcpAdapter notification tool tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_adapter_subscribe_notifications() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    result = await adapter.eda_subscribe_notifications(client_id="test-client")
    assert "subscription_id" in result
    assert result["client_id"] == "test-client"
    assert "correlation_id" in result


@pytest.mark.asyncio
async def test_adapter_get_notifications_empty() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    await adapter.eda_subscribe_notifications(client_id="test-client")
    result = await adapter.eda_get_notifications(client_id="test-client")
    assert result["client_id"] == "test-client"
    assert result["notifications"] == []
    assert result["count"] == 0


@pytest.mark.asyncio
async def test_adapter_get_notifications_after_publish() -> None:
    sdk = _mock_sdk()
    mgr = NotificationManager(min_coalesce_interval=0.0)
    adapter = EdaMcpAdapter(sdk, notification_manager=mgr)
    await adapter.eda_subscribe_notifications(client_id="test-client")
    await mgr.publish(_make_payload(equipment_name="HB", record_class="data"))
    result = await adapter.eda_get_notifications(client_id="test-client")
    assert result["count"] == 1
    notif = result["notifications"][0]
    # Hint only — no raw records
    assert "records" not in notif
    assert notif["equipment_name"] == "HB"
    assert notif["record_class"] == "data"


@pytest.mark.asyncio
async def test_adapter_unsubscribe_notifications() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    sub_result = await adapter.eda_subscribe_notifications(client_id="test-client")
    sub_id = sub_result["subscription_id"]
    unsub_result = await adapter.eda_unsubscribe_notifications(subscription_id=sub_id)
    assert unsub_result["success"] is True
    assert unsub_result["subscription_id"] == sub_id


@pytest.mark.asyncio
async def test_adapter_subscribe_records_audit_event() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    await adapter.call_tool_with_audit(
        "eda_subscribe_notifications",
        identity=anonymous_identity("eda_subscribe_notifications"),
        client_id="test-client",
    )
    events = adapter.get_audit_events()
    tool_names = [e.tool_name for e in events]
    assert "eda_subscribe_notifications" in tool_names


@pytest.mark.asyncio
async def test_maybe_publish_notification_does_not_raise_on_empty() -> None:
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    # Empty records — should silently do nothing
    await adapter._maybe_publish_notification("HB", "data", [])


@pytest.mark.asyncio
async def test_maybe_publish_notification_publishes_hint() -> None:
    sdk = _mock_sdk()
    mgr = NotificationManager(min_coalesce_interval=0.0)
    adapter = EdaMcpAdapter(sdk, notification_manager=mgr)
    mgr.subscribe("client-A")
    fake_records = [object(), object()]  # 2 opaque record objects
    await adapter._maybe_publish_notification("HB", "data", fake_records)
    notifications = await mgr.get_pending_notifications("client-A")
    assert len(notifications) == 1
    assert notifications[0]["count_hint"] == 2
    assert notifications[0]["equipment_name"] == "HB"
    assert notifications[0]["record_class"] == "data"


# ---------------------------------------------------------------------------
# Query-after-notification integration test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_query_after_notification_returns_real_data() -> None:
    """Notification tells client data is available; client then queries SDK."""
    from eda_sdk.models.records import DataRecord
    from datetime import timedelta

    sdk = _mock_sdk()
    now = datetime.now(UTC)
    fake_record = DataRecord(
        equipment_name="HB",
        plan_id="DefaultPlan",
        parameter_name="BondForce",
        value=1.23,
        equipment_time=now,
        sequence=1,
        attributes={},
        quality="good",
    )
    sdk.query_collected_data = AsyncMock(return_value=[fake_record])

    mgr = NotificationManager(min_coalesce_interval=0.0)
    adapter = EdaMcpAdapter(sdk, notification_manager=mgr)
    await adapter.eda_subscribe_notifications(client_id="ai-agent")

    # Publish notification hint
    await mgr.publish(_make_payload(equipment_name="HB", record_class="data", count_hint=1))
    notifications = await mgr.get_pending_notifications("ai-agent")
    assert len(notifications) == 1

    # Agent queries real data based on notification
    result = await adapter.eda_query_collected_data(
        equipment_name="HB",
        start_time=(now - timedelta(minutes=1)).isoformat(),
        end_time=now.isoformat(),
    )
    assert len(result["records"]) == 1
    assert result["records"][0]["parameter_name"] == "BondForce"


# ---------------------------------------------------------------------------
# Degraded read-only mode test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_tool_blocked_when_sdk_in_recovery() -> None:
    """When _sdk_in_recovery is True, write operations should return an error."""
    sdk = _mock_sdk()
    # Simulate SDK recovery by making write calls raise RuntimeError
    sdk.define_plan = AsyncMock(side_effect=RuntimeError("SDK recovery in progress"))
    adapter = EdaMcpAdapter(sdk)
    adapter._sdk_in_recovery = True

    with pytest.raises(McpAdapterError) as exc_info:
        await adapter.eda_define_collection_plan(
            plan_name="TestPlan",
            parameters=["BondForce"],
            sampling_interval_seconds=1.0,
        )
    assert exc_info.value.kind == "sdk_unavailable"


@pytest.mark.asyncio
async def test_read_tool_works_when_sdk_in_recovery() -> None:
    """Read tools should still work during SDK recovery (local store reads)."""
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    adapter._sdk_in_recovery = True
    # Read-only query should succeed
    result = await adapter.eda_query_collected_data(equipment_name="HB")
    assert "records" in result


# ---------------------------------------------------------------------------
# HTTP endpoint tests
# ---------------------------------------------------------------------------


def test_http_subscribe_endpoint() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=10),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)

    resp = client.post(
        "/mcp/subscribe",
        json={"client_id": "http-client-1", "record_classes": ["data", "event"]},
        headers={"x-client-id": "http-client-1"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "subscription_id" in data["result"]
    assert data["result"]["client_id"] == "http-client-1"


def test_http_get_notifications_endpoint() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=10),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)

    # Subscribe first
    client.post(
        "/mcp/subscribe",
        json={"client_id": "http-client-2"},
        headers={"x-client-id": "http-client-2"},
    )

    # Get notifications (should be empty)
    resp = client.get(
        "/mcp/notifications/http-client-2",
        headers={"x-client-id": "http-client-2"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["result"]["notifications"] == []
    assert data["result"]["client_id"] == "http-client-2"


def test_http_unsubscribe_endpoint() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=10),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)

    # Subscribe
    resp = client.post(
        "/mcp/subscribe",
        json={"client_id": "http-client-3"},
        headers={"x-client-id": "http-client-3"},
    )
    sub_id = resp.json()["result"]["subscription_id"]

    # Unsubscribe
    resp = client.delete(
        f"/mcp/subscribe/{sub_id}",
        headers={"x-client-id": "http-client-3"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["result"]["success"] is True
    assert data["result"]["subscription_id"] == sub_id


def test_http_subscribe_rate_limited() -> None:
    from mcp_server.http_server import _build_http_app
    from fastapi.testclient import TestClient

    config = McpServerConfig(
        transport=TransportConfig(trusted_proxy=True),
        rate_limit=RateLimitConfig(requests_per_minute=60, burst_size=1),
    )
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    app = _build_http_app(adapter, config)
    client = TestClient(app)
    headers = {"x-client-id": "rate-test"}

    # First call allowed
    r1 = client.post("/mcp/subscribe", json={"client_id": "x"}, headers=headers)
    assert r1.status_code == 200
    # Second call rate limited (same client, burst=1 exhausted)
    r2 = client.post("/mcp/subscribe", json={"client_id": "x"}, headers=headers)
    assert r2.status_code == 429
    assert r2.json()["error"] == "rate_limited"


# ---------------------------------------------------------------------------
# Subscription governance: unauthorized scenario
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_subscription_audit_event_captured() -> None:
    """Subscription operations are audited as governance-tracked read operations."""
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    identity = CallIdentity(user_id="user-42", client_id="client-99", correlation_id="corr-xyz")
    await adapter.call_tool_with_audit(
        "eda_subscribe_notifications",
        identity=identity,
        client_id="client-99",
    )
    events = adapter.get_audit_events()
    assert any(e.tool_name == "eda_subscribe_notifications" for e in events)
    audit = next(e for e in events if e.tool_name == "eda_subscribe_notifications")
    assert audit.outcome == "allowed"
    assert audit.client_id == "client-99"


@pytest.mark.asyncio
async def test_notification_tools_in_tool_registry() -> None:
    """Notification tools should appear in the tool registry."""
    sdk = _mock_sdk()
    adapter = EdaMcpAdapter(sdk)
    registry = adapter.tool_registry()
    assert "eda_subscribe_notifications" in registry
    assert "eda_get_notifications" in registry
    assert "eda_unsubscribe_notifications" in registry
