from __future__ import annotations

import asyncio
import sys
import threading
from concurrent import futures
from datetime import timezone
from pathlib import Path

import hashlib

import grpc

from simulator.persistence.ports import GeneratedRecord

from eda_sdk.consumer.receiver import EdaConsumer


GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402


class E134ConsumerServicer(e134_grpc.E134DataCollectionConsumerServicer):
    def __init__(self, consumer: EdaConsumer, run_coro, equipment_name: str) -> None:
        self._consumer = consumer
        self._run_coro = run_coro
        self._equipment_name = equipment_name

    def ConsumerDataCollectionUsageStream(self, request_iterator, context):
        for request in request_iterator:
            if request.HasField("new_data"):
                for record in _generated_records_from_new_data(request.new_data, self._equipment_name):
                    self._run_coro(self._consumer.receive(record))
        return iter(())


class E134ConsumerGrpcServer:
    def __init__(self, consumer: EdaConsumer, host: str = "127.0.0.1", port: int = 0, equipment_name: str = "") -> None:
        self.host = host
        self.port = port
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._run_loop, name="phase1-e134-consumer", daemon=True)
        self._loop_thread.start()
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
        bound_port = self._server.add_insecure_port(f"{host}:{port}")
        if bound_port == 0:
            raise RuntimeError("failed to bind E134 Consumer gRPC server")
        self.port = bound_port
        e134_grpc.add_E134DataCollectionConsumerServicer_to_server(
            E134ConsumerServicer(consumer, self.run_coroutine, equipment_name),
            self._server,
        )

    @property
    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"

    def start(self) -> None:
        self._server.start()

    def stop(self) -> None:
        self._server.stop(1).wait()
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._loop_thread.join(timeout=2)

    def run_coroutine(self, awaitable):
        return asyncio.run_coroutine_threadsafe(awaitable, self._loop).result(timeout=10)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()


def _grpc_record_id(equipment_name: str, plan_id: str, name: str, sequence: int, equipment_time: str) -> str:
    """Generate a deterministic record_id from content fields (gRPC path doesn't carry attributes)."""
    key = f"{equipment_name}:{plan_id}:{name}:{sequence}:{equipment_time}"
    return hashlib.md5(key.encode(), usedforsecurity=False).hexdigest()


def _generated_records_from_new_data(new_data, equipment_name: str):
    for report in new_data.reports:
        if report.HasField("cached_data_report"):
            cached = report.cached_data_report
            value = None
            parameter_name = f"cached_data_request_{cached.cached_data_request_id}"
            if cached.parameter_array_values:
                value_array = cached.parameter_array_values[0]
                if value_array.array_double_item.array_elements:
                    value = value_array.array_double_item.array_elements[0]
                elif value_array.array_string_item.array_elements:
                    value = value_array.array_string_item.array_elements[0]
                elif value_array.array_bool_item.array_elements:
                    value = value_array.array_bool_item.array_elements[0]
            if len(cached.parameter_array_values) > 1:
                name_array = cached.parameter_array_values[1]
                if name_array.array_string_item.array_elements:
                    parameter_name = name_array.array_string_item.array_elements[0]
            eq_time = new_data.report_time.ToDatetime(tzinfo=timezone.utc).isoformat()
            yield GeneratedRecord(
                kind="data",
                equipment_name=equipment_name,
                plan_id=new_data.plan_id,
                name=parameter_name,
                value=value,
                equipment_time=eq_time,
                sequence=cached.cached_data_request_id,
                attributes={
                    "transport": "e134-grpc",
                    "record_id": _grpc_record_id(equipment_name, new_data.plan_id, parameter_name, cached.cached_data_request_id, eq_time),
                },
            )
        elif report.HasField("event_report"):
            event = report.event_report
            eq_time = event.event_time.ToDatetime(tzinfo=timezone.utc).isoformat()
            yield GeneratedRecord(
                kind="event",
                equipment_name=event.source_id,
                plan_id=new_data.plan_id,
                name=event.event_name,
                value=event.event_name,
                equipment_time=eq_time,
                sequence=event.event_request_id,
                attributes={
                    "description": event.event_name,
                    "transport": "e134-grpc",
                    "record_id": _grpc_record_id(event.source_id, new_data.plan_id, event.event_name, event.event_request_id, eq_time),
                },
            )
        elif report.HasField("exception_report"):
            exception = report.exception_report
            eq_time = exception.exception_time.ToDatetime(tzinfo=timezone.utc).isoformat()
            yield GeneratedRecord(
                kind="exception",
                equipment_name=exception.source_id,
                plan_id=new_data.plan_id,
                name=exception.exception_name,
                value=True,
                equipment_time=eq_time,
                sequence=exception.exception_request_id,
                attributes={
                    "severity": "warning",
                    "state": "set",
                    "transport": "e134-grpc",
                    "record_id": _grpc_record_id(exception.source_id, new_data.plan_id, exception.exception_name, exception.exception_request_id, eq_time),
                },
            )
