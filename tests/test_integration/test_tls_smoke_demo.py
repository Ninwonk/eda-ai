"""Smoke test for examples/tls_smoke_demo.py.

Verifies that the TLS example's main coroutine runs end-to-end against
the in-process simulator (skipped if demo certs are not generated).
"""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "tls_smoke_demo.py"
CERTS_DIR = ROOT / "certs" / "generated"


def _load_example_module():
    spec = importlib.util.spec_from_file_location("tls_smoke_demo", EXAMPLE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["tls_smoke_demo"] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.skipif(
    not (CERTS_DIR / "server.key").exists(),
    reason="demo TLS certs not generated (run tools/generate_demo_certs.py)",
)
def test_tls_smoke_demo_runs_end_to_end() -> None:
    module = _load_example_module()
    asyncio.run(module.main())
