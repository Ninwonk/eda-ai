from __future__ import annotations

import mcp_demo


def test_notification_query_buttons_auto_call_with_expanded_event_windows() -> None:
    html = mcp_demo._FRONTEND_HTML

    assert "function notificationQueryWindow(n)" in html
    assert "n.record_class === 'event' || n.record_class === 'exception'" in html
    assert "callTool();" in html
    assert "arg-limit" in html


def test_demo_notifications_are_marked_available_not_simulated() -> None:
    source = mcp_demo._notification_simulator.__code__.co_consts
    constants = {value for value in source if isinstance(value, str)}

    assert "available" in constants
    assert "simulated" not in constants
