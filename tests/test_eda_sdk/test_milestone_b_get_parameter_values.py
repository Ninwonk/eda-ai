"""Milestone B — GetParameterValues(param_names=None) auto-population.

When param_names is None the SDK must auto-fetch parameter names from E125
metadata and populate the GetParameterValues request, instead of sending
an empty ParameterRequestType which returns no useful data.
"""
from __future__ import annotations

import pytest

from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME
from eda_sdk.service import EdaService
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer


@pytest.mark.asyncio
async def test_read_parameters_without_names_auto_fetches_from_metadata() -> None:
    """read_parameters(param_names=None) auto-fetches names from E125 and returns values."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()

        # No param_names — should auto-populate from E125
        results = await sdk.read_parameters(DEFAULT_EQUIPMENT_NAME, param_names=None)

        assert results, (
            "read_parameters(param_names=None) should return parameter values after "
            "auto-fetching names from E125 metadata"
        )
        returned_names = {r.parameter_name for r in results}
        # The simulator exposes at least BondForce and HeadTemperature
        assert "BondForce" in returned_names, f"Expected BondForce in results, got: {returned_names}"
        assert "HeadTemperature" in returned_names, (
            f"Expected HeadTemperature in results, got: {returned_names}"
        )
        for record in results:
            assert record.equipment_name == DEFAULT_EQUIPMENT_NAME
            assert record.parameter_name, "parameter_name must not be empty"
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_read_parameters_with_explicit_names_still_works() -> None:
    """read_parameters with explicit param_names continues to work as before."""
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        results = await sdk.read_parameters(DEFAULT_EQUIPMENT_NAME, param_names=["BondForce"])
        assert results
        assert results[0].parameter_name == "BondForce"
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()
