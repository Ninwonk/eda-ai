from __future__ import annotations

from datetime import UTC, datetime

import pytest

from eda_sdk.consumer.e134_grpc_receiver import (
    _generated_records_from_new_data,
    _metadata_revision_record,
)
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.config.defaults import DEFAULT_EQUIPMENT_NAME, DEFAULT_PLAN_NAME
from eda_sdk.models.records import DataQuery, NotificationQuery
from eda_sdk.service import EdaService
from eda_sdk.store.persistence import InMemorySdkPersistence
from simulator import Phase1Simulator
from simulator.services.grpc_runtime import Phase1GrpcServer
from protos.generated import semi_e125_02_1225_pb2 as e125_pb2
from protos.generated import semi_e134_02_1225_pb2 as e134_pb2
from protos.generated import semi_e179_1225_pb2 as e179_pb2


@pytest.mark.asyncio
async def test_e134_grpc_dcp_and_consumer_push_loop() -> None:
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()
        assert sdk.e134_consumer_endpoint is not None

        plan = await sdk.start_phase1_default_collection(sampling_interval_seconds=0.05)
        status = await sdk.wait_for_records(min_records=4, timeout_seconds=2)
        parameter_name = plan.parameters[0]
        data = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME, parameter_names=(parameter_name,))
        )

        assert plan.plan_name == DEFAULT_PLAN_NAME
        assert status.data_records >= 4
        assert data
        assert {record.attributes.get("transport") for record in data} == {"e134-grpc"}
        assert plan.plan_id in await sdk.list_defined_plans()
        assert plan.plan_id in await sdk.list_active_plans()
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


@pytest.mark.asyncio
async def test_multi_parameter_dcp_no_record_amplification() -> None:
    """Each parameter in an explicit multi-parameter DCP must produce its own records.

    Regression test for the Consumer record amplification bug: a single
    CachedDataReport for BondForce was incorrectly duplicated N times (once
    per plan parameter) with wrong parameter names and mismatched values.

    After the fix each CachedDataReport yields exactly one DataRecord whose
    name matches the parameter carried by that report.
    """
    simulator = Phase1Simulator()
    grpc_server = Phase1GrpcServer(simulator)
    grpc_server.start()
    sdk = EdaService(e132_endpoint=grpc_server.endpoint, e134_endpoint=grpc_server.endpoint)
    try:
        await sdk.connect()

        # Use an explicit multi-parameter plan; the default plan intentionally
        # subscribes to one server-reported parameter.
        plan_id = await sdk.define_plan(
            "MultiParameterPlan",
            ("BondForce", "HeadTemperature"),
            0.05,
        )
        await sdk.activate_plan(DEFAULT_EQUIPMENT_NAME, plan_id)
        plan = await sdk.get_plan_definition(DEFAULT_EQUIPMENT_NAME, plan_id)
        plan_parameters = set(plan.parameters)

        # Wait until all plan parameters have at least one record each.
        status = await sdk.wait_for_records(min_records=len(plan_parameters), timeout_seconds=4.0)
        assert status.data_records >= len(plan_parameters), (
            f"Expected at least {len(plan_parameters)} data records, got {status.data_records}"
        )

        # Query all records for the plan.
        all_data = await sdk.query_collected_data(
            DataQuery(equipment_name=DEFAULT_EQUIPMENT_NAME)
        )
        received_names = {r.parameter_name for r in all_data}

        # Every record must carry a name that is in the plan's parameter set.
        unexpected_names = received_names - plan_parameters
        assert not unexpected_names, (
            f"Records with unexpected parameter names (amplification bug): {unexpected_names}"
        )

        # Every plan parameter must appear at least once.
        missing_names = plan_parameters - received_names
        assert not missing_names, (
            f"Plan parameters with no records received: {missing_names}"
        )

        # Cross-check: BondForce records should not carry HeadTemperature values.
        # The simulator encodes nominal values per parameter; just verify that each
        # BondForce record has a numeric value (not a name string from another param).
        bond_force_records = [r for r in all_data if r.parameter_name == "BondForce"]
        assert bond_force_records, "Expected at least one BondForce record"
        for record in bond_force_records:
            assert isinstance(record.value, (int, float)), (
                f"BondForce record value should be numeric, got {type(record.value)}: {record.value!r}"
            )
    finally:
        sdk.close()
        grpc_server.run_coroutine(simulator.shutdown())
        grpc_server.stop()


def test_consumer_converts_standard_event_report_new_data() -> None:
    event_time = datetime(2026, 6, 17, 1, 2, 3, tzinfo=UTC)
    new_data = e134_pb2.NewDataType(plan_id="plan-events")
    new_data.report_time.FromDatetime(event_time)
    new_data.buffer_start_time.FromDatetime(event_time)
    new_data.buffer_end_time.FromDatetime(event_time)
    event_report = e134_pb2.EventReportType(
        event_request_id=7,
        source_id="BondHead",
        event_name="CycleCompleted",
        numeric_id=123,
    )
    event_report.event_time.FromDatetime(event_time)
    new_data.reports.append(e134_pb2.ReportType(event_report=event_report))

    records = list(_generated_records_from_new_data(new_data, DEFAULT_EQUIPMENT_NAME))

    record = records[0]
    assert len(records) == 1
    assert record.kind == "event"
    assert record.equipment_name == "BondHead"
    assert record.plan_id == "plan-events"
    assert record.name == "CycleCompleted"
    assert record.attributes["event_request_id"] == 7
    assert record.attributes["transport"] == "e134-grpc"


def test_consumer_converts_standard_exception_report_new_data() -> None:
    exception_time = datetime(2026, 6, 17, 1, 2, 3, tzinfo=UTC)
    new_data = e134_pb2.NewDataType(plan_id="plan-exceptions")
    new_data.report_time.FromDatetime(exception_time)
    new_data.buffer_start_time.FromDatetime(exception_time)
    new_data.buffer_end_time.FromDatetime(exception_time)
    exception_report = e134_pb2.ExceptionReportType(
        exception_request_id=3,
        source_id="BondHead",
        exception_name="HeadTemperatureHigh",
        description="Head temperature exceeded the warning threshold.",
        severity=e125_pb2.WARNING,
        state=e134_pb2.SET_STATE,
    )
    exception_report.exception_time.FromDatetime(exception_time)
    new_data.reports.append(e134_pb2.ReportType(exception_report=exception_report))

    records = list(_generated_records_from_new_data(new_data, DEFAULT_EQUIPMENT_NAME))

    record = records[0]
    assert len(records) == 1
    assert record.kind == "exception"
    assert record.equipment_name == "BondHead"
    assert record.plan_id == "plan-exceptions"
    assert record.name == "HeadTemperatureHigh"
    assert record.attributes["exception_request_id"] == 3
    assert record.attributes["transport"] == "e134-grpc"


def test_consumer_converts_standard_trace_report_new_data() -> None:
    collection_time = datetime(2026, 6, 17, 1, 2, 3, tzinfo=UTC)
    new_data = e134_pb2.NewDataType(plan_id="plan-trace")
    new_data.report_time.FromDatetime(collection_time)
    new_data.buffer_start_time.FromDatetime(collection_time)
    new_data.buffer_end_time.FromDatetime(collection_time)
    collected_data = e134_pb2.CollectedDataType(index=1)
    collected_data.collection_time.FromDatetime(collection_time)
    collected_data.parameter_values.append(
        e179_pb2.ParameterValueType(
            item_type=e179_pb2.F8,
            double_item=21.5,
        )
    )
    trace_report = e134_pb2.TraceReportType(trace_request_id=4)
    trace_report.report_time.FromDatetime(collection_time)
    trace_report.collected_data.append(collected_data)
    new_data.reports.append(e134_pb2.ReportType(trace_report=trace_report))

    records = list(
        _generated_records_from_new_data(
            new_data,
            DEFAULT_EQUIPMENT_NAME,
            plan_parameters=("Temperature",),
        )
    )

    record = records[0]
    assert len(records) == 1
    assert record.kind == "data"
    assert record.equipment_name == DEFAULT_EQUIPMENT_NAME
    assert record.plan_id == "plan-trace"
    assert record.name == "Temperature"
    assert record.value == 21.5
    assert record.attributes["trace_request_id"] == 4
    assert record.attributes["collected_data_index"] == 1


@pytest.mark.asyncio
async def test_consumer_persists_e125_metadata_revision_notification() -> None:
    store = InMemorySdkPersistence()
    consumer = EdaConsumer(store)
    revision_time = datetime(2026, 6, 17, 1, 2, 3, tzinfo=UTC)
    notification = e125_pb2.MetadataRevisedNotificationType(
        metadata_fingerprint="fingerprint-1"
    )
    notification.revision_date_time.FromDatetime(revision_time)
    record = _metadata_revision_record(notification, DEFAULT_EQUIPMENT_NAME)

    await consumer.receive(record)
    notifications = await store.query_notifications(
        NotificationQuery(
            equipment_name=DEFAULT_EQUIPMENT_NAME,
            notification_type="metadata_revised",
        )
    )

    assert len(notifications) == 1
    assert notifications[0].message == "fingerprint-1"
    assert notifications[0].attributes["metadata_fingerprint"] == "fingerprint-1"
    assert notifications[0].attributes["transport"] == "e125-grpc"
