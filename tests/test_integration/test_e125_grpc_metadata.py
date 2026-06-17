from __future__ import annotations

import pytest

from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


@pytest.mark.asyncio
async def test_sdk_reads_phase1_metadata_through_e125_grpc() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        metadata = await sdk.get_equipment_metadata()
        await sdk.notify_on_metadata_revisions(True)

        assert metadata["transport"] == "grpc-e125"
        assert metadata["equipment_name"] == "HB-C2W-9000-A"
        assert metadata["revision"]  # revision string is non-empty
        assert {parameter["name"] for parameter in metadata["parameters"]} >= {
            "BondForce",
            "HeadTemperature",
            "AlignmentAccuracy",
            "ParticleCountSurface",
        }
        assert set(metadata["simple_events"]) >= {"CycleCompleted"}
        assert set(metadata["exceptions"]) >= {"HeadTemperatureHigh"}
    finally:
        sdk.close()
        await simulator.shutdown()
        grpc_server.stop()
