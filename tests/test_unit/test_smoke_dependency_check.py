from __future__ import annotations

from importlib import util

import pytest

from tools import smoke_dependency_check as check


def test_require_smoke_dependencies_no_missing(monkeypatch) -> None:
    def _found(_: str):
        return object()

    monkeypatch.setattr(check.util, "find_spec", _found)
    check.require_smoke_dependencies(context="unit")


def test_require_smoke_dependencies_reports_when_missing(monkeypatch) -> None:
    def _missing(module_name: str):
        return None if module_name == "grpc" else object()

    monkeypatch.setattr(check.util, "find_spec", _missing)

    with pytest.raises(check.MissingSmokeDependenciesError) as exc_info:
        check.require_smoke_dependencies(context="unit")

    msg = str(exc_info.value)
    assert "unit" in msg
    assert "grpcio" in msg
    assert "uv sync --dev" in msg

