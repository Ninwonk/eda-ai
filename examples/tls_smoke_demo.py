"""
examples/tls_smoke_demo.py
--------------------------
Demonstrates TLS-protected gRPC communication between the simulator and SDK.

Prerequisites:
    Demo TLS certificates must exist in certs/generated/.
    Generate them with:

        uv run python tools/generate_demo_certs.py

    openssl must be available on PATH.

Run from the project root:

    uv run python examples/tls_smoke_demo.py

Expected output:
    ✓ TLS certs found: certs/generated/{ca.crt, server.crt, server.key}
    ✓ Simulator started with TLS (local_dev profile + server TLS)
    ✓ SDK connected over TLS
    ✓ Collected N records over encrypted channel
    ✓ TLS smoke demo complete.
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "sdks" / "python"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

CERTS_DIR = ROOT / "certs" / "generated"
CA_CERT    = CERTS_DIR / "ca.crt"
SERVER_CRT = CERTS_DIR / "server.crt"
SERVER_KEY = CERTS_DIR / "server.key"


def _check_certs() -> None:
    missing = [p for p in (CA_CERT, SERVER_CRT, SERVER_KEY) if not p.exists()]
    if missing:
        print(
            "✗ Missing TLS certificate files:\n"
            + "\n".join(f"    {p.relative_to(ROOT)}" for p in missing)
            + "\n\nGenerate them with:\n"
            "    uv run python tools/generate_demo_certs.py",
            file=sys.stderr,
        )
        raise SystemExit(1)
    print(f"✓ TLS certs found: {CERTS_DIR.relative_to(ROOT)}/{{ca.crt, server.crt, server.key}}")


async def main() -> None:
    _check_certs()

    from eda_sdk.config.defaults import (
        DEFAULT_EQUIPMENT_NAME,
        DEFAULT_PASSWORD,
        DEFAULT_PRINCIPAL_ID,
    )
    from eda_sdk.models.connection import EquipmentConnection
    from eda_sdk.models.records import DataQuery
    from eda_sdk.security.credentials import PlaintextCredentialProvider
    from eda_sdk.service import EdaService
    from simulator import Phase1Simulator
    from simulator.config.profiles import SecurityProfileConfig
    from simulator.services.grpc_runtime import Phase1GrpcServer

    # ── Start simulator with server-side TLS ─────────────────────────────
    # local_dev profile + explicit server TLS; bind to 127.0.0.1.
    profile = SecurityProfileConfig(
        profile="local_dev",
        insecure_grpc=False,
        tls_enabled=True,
        mtls_enabled=False,
        server_certificate_path=str(SERVER_CRT),
        server_private_key_path=str(SERVER_KEY),
        client_ca_path=str(CA_CERT),
    )
    simulator = Phase1Simulator(security_profile=profile)
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    print(f"✓ Simulator started with TLS  (endpoint: {grpc_server.endpoint})")

    # ── Connect SDK with TLS ──────────────────────────────────────────────
    credential_provider = PlaintextCredentialProvider()
    connection = EquipmentConnection(
        name=DEFAULT_EQUIPMENT_NAME,
        host="127.0.0.1",
        port=grpc_server.port,
        client_id=DEFAULT_PRINCIPAL_ID,
        equipment_id=DEFAULT_EQUIPMENT_NAME,
        compatibility_profile="local_dev",
        tls_enabled=True,
        tls_mtls=False,
        tls_ca_cert=str(CA_CERT),
        credential_ref=DEFAULT_PASSWORD,
        credential_provider=credential_provider,
        consumer_tls_server_cert=str(SERVER_CRT),
        consumer_tls_server_key=str(SERVER_KEY),
    )
    sdk = EdaService(
        connections=[connection],
        credential_provider=credential_provider,
    )

    try:
        await sdk.connect()
        print("✓ SDK connected over TLS")

        plan = await sdk.start_default_collection(sampling_interval_seconds=0.1)
        print(f"  Active plan: {plan.plan_name}")

        await sdk.wait_for_records(min_records=5, timeout_seconds=10.0)

        records = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, limit=10)
        )
        print(f"✓ Collected {len(records)} records over encrypted channel")

        # Show a sample
        for r in records[:3]:
            val_str = f"{r.value:.4g}" if isinstance(r.value, float) else str(r.value)
            print(f"  {r.parameter_name:<24} = {val_str}  {r.unit or ''}")

        print("\n✓ TLS smoke demo complete.")

    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


if __name__ == "__main__":
    asyncio.run(main())
