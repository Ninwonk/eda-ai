from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from eda_sdk.models.metadata import (
    EquipmentMetadata,
    EquipmentNode,
    EventDef,
    ExceptionDef,
    MetadataRevisionStatus,
    ParameterDef,
    TypeDef,
    UnitDef,
    metadata_to_dict,
)
from eda_sdk.governance.governed_service import (
    ApprovalRequired,
    AuditEvent,
    GovernancePolicy,
    GovernedEdaService,
    OperationClass,
)
from eda_sdk.models.records import DataQuery, TimeRange


# ---------------------------------------------------------------------------
# Domain model tests
# ---------------------------------------------------------------------------


def test_equipment_node_serialization() -> None:
    node = EquipmentNode(
        node_id="HB-C2W-9000-A",
        name="HB-C2W-9000-A",
        description="Hybrid Bonding equipment",
        node_type="equipment",
        parent_id=None,
        uid="HB-C2W-9000-A",
    )
    d = metadata_to_dict(node)
    assert d["node_id"] == "HB-C2W-9000-A"
    assert d["node_type"] == "equipment"
    assert d["parent_id"] is None
    # No protobuf objects in the result
    for v in d.values():
        assert not hasattr(v, "DESCRIPTOR"), "Protobuf object leaked into dict"


def test_metadata_revision_status_datetime_serialization() -> None:
    now = datetime.now(UTC)
    status = MetadataRevisionStatus(
        equipment_name="EQ",
        revision="rev-1",
        observed_at=now,
        source="get_latest_revision",
        confidence="authoritative",
    )
    d = metadata_to_dict(status)
    assert isinstance(d["observed_at"], str)
    assert "T" in d["observed_at"]


def test_equipment_metadata_full_serialization() -> None:
    meta = EquipmentMetadata(
        equipment_name="EQ",
        structure=EquipmentNode("EQ", "EQ", "desc", "equipment", None, None),
        parameters=[ParameterDef("BondForce", "F8", "Force", "N", None)],
        events=[EventDef("CycleCompleted", "Cycle done", None)],
        exceptions=[ExceptionDef("HeadTempHigh", "Temp alarm", 3, None)],
        state_machines=[],
        type_definitions=[TypeDef("F8", "float64", "64-bit float")],
        units=[UnitDef("N", "Newton")],
        semi_object_types=[],
        revision=MetadataRevisionStatus("EQ", "rev-1", datetime.now(UTC), "get_latest_revision", "authoritative"),
    )
    d = metadata_to_dict(meta)
    assert d["equipment_name"] == "EQ"
    assert len(d["parameters"]) == 1
    assert d["parameters"][0]["parameter_id"] == "BondForce"
    assert len(d["units"]) == 1
    assert d["units"][0]["unit_id"] == "N"


# ---------------------------------------------------------------------------
# GovernedEdaService tests
# ---------------------------------------------------------------------------


def _make_mock_sdk() -> MagicMock:
    sdk = MagicMock()
    sdk.connect = AsyncMock()
    sdk.disconnect = AsyncMock()
    sdk.health_check = AsyncMock(return_value={"alive": True})
    sdk.discover_interfaces = AsyncMock(return_value=[])
    sdk.list_connections = AsyncMock(return_value=[])
    sdk.get_equipment_metadata = AsyncMock(return_value={})
    sdk.get_equipment_structure = AsyncMock(return_value=EquipmentNode("EQ", "EQ", "", "equipment", None, None))
    sdk.get_node_descriptions = AsyncMock(return_value=[])
    sdk.get_parameters_metadata = AsyncMock(return_value=[])
    sdk.get_events_metadata = AsyncMock(return_value=[])
    sdk.get_exceptions_metadata = AsyncMock(return_value=[])
    sdk.get_type_definitions = AsyncMock(return_value=[])
    sdk.get_units = AsyncMock(return_value=[])
    sdk.get_semi_object_types = AsyncMock(return_value=[])
    sdk.get_latest_metadata_revision = AsyncMock(
        return_value=MetadataRevisionStatus("EQ", "r1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_metadata_status = AsyncMock(
        return_value=MetadataRevisionStatus("EQ", "r1", datetime.now(UTC), "get_latest_revision", "authoritative")
    )
    sdk.get_full_metadata = AsyncMock()
    sdk.list_defined_plans = AsyncMock(return_value=[])
    sdk.list_active_plans = AsyncMock(return_value=[])
    sdk.get_plan_definition = AsyncMock()
    sdk.get_consumer_status = MagicMock()
    sdk.wait_for_records = AsyncMock()
    sdk.query_collected_data = AsyncMock(return_value=[])
    sdk.query_events = AsyncMock(return_value=[])
    sdk.query_exceptions = AsyncMock(return_value=[])
    sdk.query_notifications = AsyncMock(return_value=[])
    sdk.define_plan = AsyncMock()
    sdk.activate_plan = AsyncMock()
    sdk.deactivate_plan = AsyncMock()
    sdk.delete_plan = AsyncMock()
    sdk.start_phase1_default_collection = AsyncMock()
    sdk.stop_phase1_default_collection = AsyncMock()
    sdk.close = MagicMock()
    return sdk


def test_operation_classification_read() -> None:
    cls = GovernedEdaService.OPERATION_CLASSIFICATION.get("query_collected_data")
    assert cls == OperationClass.READ


def test_operation_classification_dcp_write() -> None:
    cls = GovernedEdaService.OPERATION_CLASSIFICATION.get("define_plan")
    assert cls == OperationClass.DATA_COLLECTION_WRITE


@pytest.mark.asyncio
async def test_read_operation_allowed_without_approval() -> None:
    sdk = _make_mock_sdk()
    policy = GovernancePolicy(require_approval_for_dcp_write=True)
    governed = GovernedEdaService(sdk, policy=policy)

    result = await governed.list_connections()
    assert isinstance(result, list)
    events = governed.get_audit_events()
    assert any(e.decision == "allow" and e.operation == "list_connections" for e in events)


@pytest.mark.asyncio
async def test_dcp_write_returns_approval_required_when_policy_set() -> None:
    sdk = _make_mock_sdk()
    policy = GovernancePolicy(require_approval_for_dcp_write=True)
    governed = GovernedEdaService(sdk, policy=policy)

    result = await governed.define_plan("TestPlan", ("BondForce",), 1.0)
    assert isinstance(result, ApprovalRequired)
    assert result.operation == "define_plan"
    assert "plan_name" in result.risk_summary
    # SDK was NOT called
    sdk.define_plan.assert_not_called()


@pytest.mark.asyncio
async def test_dcp_write_allowed_when_approval_not_required() -> None:
    from eda_sdk.models.records import PlanDefinition
    sdk = _make_mock_sdk()
    sdk.define_plan = AsyncMock(return_value=PlanDefinition("plan-1", "TestPlan", "EQ", ("BondForce",), 1.0))
    policy = GovernancePolicy(require_approval_for_dcp_write=False)
    governed = GovernedEdaService(sdk, policy=policy)

    result = await governed.define_plan("TestPlan", ("BondForce",), 1.0)
    assert not isinstance(result, ApprovalRequired)
    sdk.define_plan.assert_called_once()


@pytest.mark.asyncio
async def test_audit_events_accumulate() -> None:
    sdk = _make_mock_sdk()
    governed = GovernedEdaService(sdk)

    await governed.health_check("EQ")
    await governed.list_connections()
    events = governed.get_audit_events()
    assert len(events) == 2
    ops = {e.operation for e in events}
    assert "health_check" in ops
    assert "list_connections" in ops


@pytest.mark.asyncio
async def test_approval_required_audit_event() -> None:
    sdk = _make_mock_sdk()
    policy = GovernancePolicy(require_approval_for_dcp_write=True)
    governed = GovernedEdaService(sdk, policy=policy)

    await governed.define_plan("TestPlan", ("BondForce",), 1.0)
    events = governed.get_audit_events()
    approval_events = [e for e in events if e.decision == "approval_required"]
    assert len(approval_events) == 1
    assert approval_events[0].operation == "define_plan"


@pytest.mark.asyncio
async def test_query_time_bound_violation_raises() -> None:
    from datetime import timedelta
    sdk = _make_mock_sdk()
    policy = GovernancePolicy(max_time_range_hours=24.0)
    governed = GovernedEdaService(sdk, policy=policy)

    start = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)
    end = start + timedelta(hours=48)
    query = DataQuery(equipment_name="EQ", time_range=TimeRange(start=start, end=end))

    with pytest.raises(ValueError, match="Query bound exceeded"):
        await governed.query_collected_data(query)


@pytest.mark.asyncio
async def test_unknown_operation_fails_closed() -> None:
    sdk = _make_mock_sdk()
    governed = GovernedEdaService(sdk)

    # Directly trigger unknown classification via an internal call
    result = governed._classify("totally_unknown_operation")
    assert result == OperationClass.UNSAFE
