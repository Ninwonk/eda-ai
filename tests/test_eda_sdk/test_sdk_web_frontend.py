from __future__ import annotations

from pathlib import Path


FRONTEND_HTML = Path(__file__).resolve().parents[2] / "sdks" / "python" / "web" / "frontend" / "index.html"


def test_dcp_action_buttons_use_delegated_handlers_without_native_confirm() -> None:
    html = FRONTEND_HTML.read_text(encoding="utf-8")

    assert "confirm(" not in html
    assert 'data-dcp-action="activate"' in html
    assert 'data-dcp-action="deactivate"' in html
    assert 'data-dcp-action="delete"' in html
    assert "function bindDcpListActions()" in html
    assert "bindDcpListActions();" in html
