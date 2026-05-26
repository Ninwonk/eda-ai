"""
tools/bootstrap_alpha_demo.py
-----------------------------
One-shot bootstrap for the alpha demo environment.

Steps (in order):
  1. Generate Python gRPC code from proto files
  2. Generate demo TLS certificates  (best-effort — skipped if openssl absent)
  3. Run the alpha smoke check
  4. Write the JSON report to <report-json> (default: bootstrap_report.json)

Exit code: 0 on smoke pass, non-zero on any hard failure.

Usage:
    uv run python tools/bootstrap_alpha_demo.py [options]

Options:
    --report-json PATH    Where to write the JSON report  (default: bootstrap_report.json)
    --skip-certs          Skip cert generation even if openssl is available
    --config PATH         Demo config file passed through to alpha_smoke.py
    --min-data-records N  Minimum data records to assert  (default: 10)
    --timeout-seconds F   Smoke timeout in seconds        (default: 20.0)
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "sdks" / "python", ROOT / "mcp-server"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_GREEN  = "\033[92m"
_RED    = "\033[91m"
_YELLOW = "\033[93m"
_CYAN   = "\033[96m"
_RESET  = "\033[0m"


def _ok(msg: str) -> None:
    print(f"  {_GREEN}✓{_RESET}  {msg}")


def _fail(msg: str) -> None:
    print(f"  {_RED}✗{_RESET}  {msg}", file=sys.stderr)


def _warn(msg: str) -> None:
    print(f"  {_YELLOW}⚠{_RESET}  {msg}")


def _step(n: int, label: str) -> None:
    print(f"\n{_CYAN}[{n}]{_RESET} {label}")


# ---------------------------------------------------------------------------
# Step 1 — Proto generation
# ---------------------------------------------------------------------------

def _run_generate_proto() -> tuple[bool, str]:
    try:
        from tools.generate_proto import main as _proto_main  # type: ignore[import]
        rc = _proto_main()
        if rc == 0:
            return True, "proto stubs generated"
        return False, f"generate_proto.py exited with code {rc}"
    except Exception as exc:
        return False, f"proto generation raised: {exc}"


# ---------------------------------------------------------------------------
# Step 2 — Demo cert generation (best-effort)
# ---------------------------------------------------------------------------

def _run_generate_certs(out_dir: Path) -> tuple[bool, str, bool]:
    """Return (success, message, was_skipped)."""
    if shutil.which("openssl") is None:
        return True, "openssl not found on PATH — cert generation skipped", True
    try:
        from tools.generate_demo_certs import generate_demo_certs  # type: ignore[import]
        generate_demo_certs(out_dir)
        return True, f"demo TLS certs written to {out_dir.relative_to(ROOT)}", False
    except SystemExit as exc:
        return False, f"cert generation failed: {exc}", False
    except Exception as exc:
        return False, f"cert generation raised: {exc}", False


# ---------------------------------------------------------------------------
# Step 3 — Alpha smoke
# ---------------------------------------------------------------------------

def _run_smoke(
    config_path: str,
    min_data_records: int,
    timeout_seconds: float,
) -> tuple[bool, dict[str, Any]]:
    import asyncio
    try:
        from tools.alpha_smoke import run_smoke  # type: ignore[import]
        report = asyncio.run(
            run_smoke(
                config_path=config_path,
                min_data_records=min_data_records,
                min_event_records=1,
                min_exception_records=1,
                timeout_seconds=timeout_seconds,
                sampling_interval_seconds=0.05,
            )
        )
        return report.get("status") == "pass", report
    except Exception as exc:
        return False, {"status": "fail", "errors": [str(exc)]}


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report-json", default="bootstrap_report.json",
                        help="Path for JSON report output (default: bootstrap_report.json)")
    parser.add_argument("--skip-certs", action="store_true",
                        help="Skip TLS certificate generation")
    parser.add_argument("--config", default=str(ROOT / "config" / "local_dev.yaml"),
                        help="Demo config file path (default: config/local_dev.yaml)")
    parser.add_argument("--min-data-records", type=int, default=10)
    parser.add_argument("--timeout-seconds", type=float, default=20.0)
    args = parser.parse_args()

    started_at = datetime.datetime.now(datetime.timezone.utc)
    t0 = time.perf_counter()

    print(f"\n{'='*60}")
    print(f"  EDA Alpha Demo Bootstrap")
    print(f"  {started_at.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"{'='*60}")

    summary: dict[str, Any] = {
        "started_at": started_at.isoformat(),
        "steps": {},
        "smoke_report": None,
        "overall_status": "fail",
    }

    # ── Step 1: Proto generation ──────────────────────────────────────────
    _step(1, "Generating gRPC proto stubs …")
    t1 = time.perf_counter()
    ok1, msg1 = _run_generate_proto()
    dur1 = round((time.perf_counter() - t1) * 1000)
    summary["steps"]["generate_proto"] = {"ok": ok1, "message": msg1, "duration_ms": dur1}
    if ok1:
        _ok(f"{msg1}  ({dur1} ms)")
    else:
        _fail(msg1)
        print(f"\nBootstrap aborted: proto generation failed.\n"
              f"Run `uv run python tools/generate_proto.py` to diagnose.", file=sys.stderr)
        summary["overall_status"] = "fail"
        _write_report(args.report_json, summary)
        return 1

    # ── Step 2: Cert generation ───────────────────────────────────────────
    _step(2, "Generating demo TLS certificates …")
    if args.skip_certs:
        _warn("--skip-certs flag set — skipping cert generation")
        summary["steps"]["generate_certs"] = {"ok": True, "message": "skipped (--skip-certs)", "duration_ms": 0}
    else:
        t2 = time.perf_counter()
        ok2, msg2, skipped2 = _run_generate_certs(ROOT / "certs" / "generated")
        dur2 = round((time.perf_counter() - t2) * 1000)
        summary["steps"]["generate_certs"] = {"ok": ok2, "message": msg2, "duration_ms": dur2}
        if skipped2:
            _warn(f"{msg2}")
        elif ok2:
            _ok(f"{msg2}  ({dur2} ms)")
        else:
            _fail(msg2)
            _warn("Continuing without TLS certs — TLS smoke will be skipped.")

    # ── Step 3: Alpha smoke ───────────────────────────────────────────────
    _step(3, f"Running alpha smoke check (timeout {args.timeout_seconds}s) …")
    t3 = time.perf_counter()
    smoke_ok, smoke_report = _run_smoke(
        config_path=args.config,
        min_data_records=args.min_data_records,
        timeout_seconds=args.timeout_seconds,
    )
    dur3 = round((time.perf_counter() - t3) * 1000)
    summary["steps"]["alpha_smoke"] = {
        "ok": smoke_ok,
        "duration_ms": dur3,
        "status": smoke_report.get("status"),
        "errors": smoke_report.get("errors", []),
    }
    summary["smoke_report"] = smoke_report

    if smoke_ok:
        records = smoke_report.get("records", {})
        _ok(
            f"smoke passed  ({dur3} ms) — "
            f"data={records.get('data', 0)}  events={records.get('events', 0)}  "
            f"exceptions={records.get('exceptions', 0)}"
        )
    else:
        errors = smoke_report.get("errors", [])
        _fail(f"smoke FAILED  ({dur3} ms)")
        for err in errors:
            print(f"       {_RED}•{_RESET} {err}", file=sys.stderr)

    # ── Summary ───────────────────────────────────────────────────────────
    total_ms = round((time.perf_counter() - t0) * 1000)
    summary["duration_ms"] = total_ms
    summary["overall_status"] = "pass" if smoke_ok else "fail"

    print(f"\n{'='*60}")
    status_str = f"{_GREEN}PASS{_RESET}" if smoke_ok else f"{_RED}FAIL{_RESET}"
    print(f"  Overall status : {status_str}  ({total_ms} ms)")
    report_path = _write_report(args.report_json, summary)
    print(f"  Report written : {report_path}")
    print(f"{'='*60}\n")

    return 0 if smoke_ok else 1


def _write_report(path_str: str, data: dict[str, Any]) -> Path:
    p = Path(path_str)
    if not p.is_absolute():
        p = ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    return p


if __name__ == "__main__":
    raise SystemExit(main())
