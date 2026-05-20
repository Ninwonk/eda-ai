from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from simulator.persistence.ports import GeneratedRecord

from eda_sdk.models.records import ConsumerStatus
from eda_sdk.store.persistence import SdkPersistencePort
from eda_sdk.transforms.generated_record import to_sdk_record

if TYPE_CHECKING:
    from eda_sdk.service import EdaService


class EdaConsumer:
    def __init__(self, store: SdkPersistencePort) -> None:
        self._store = store
        self.connected = False
        self.receiving = False
        self.equipment_name: str | None = None
        # Optional back-reference to EdaService for Phase 4 telemetry
        self._service: EdaService | None = None

    def attach_service(self, service: EdaService) -> None:
        """Attach the owning EdaService so the consumer can feed Phase 4 telemetry."""
        self._service = service

    async def start(self, equipment_name: str) -> None:
        self.connected = True
        self.receiving = False
        self.equipment_name = equipment_name

    async def receive(self, record: GeneratedRecord) -> None:
        received_at = datetime.now(UTC)
        sdk_record = to_sdk_record(record)
        self.receiving = True
        self.equipment_name = record.equipment_name
        if record.kind == "data":
            await self._store.append_data(sdk_record)  # type: ignore[arg-type]
        elif record.kind == "event":
            await self._store.append_event(sdk_record)  # type: ignore[arg-type]
        elif record.kind == "exception":
            await self._store.append_exception(sdk_record)  # type: ignore[arg-type]
        elif record.kind == "notification":
            await self._store.append_notification(sdk_record)  # type: ignore[arg-type]

        # Phase 4 telemetry -------------------------------------------------
        if self._service is not None:
            eq = record.equipment_name

            # Clock drift: equipment_time vs. wall-clock received_at
            try:
                equipment_time = datetime.fromisoformat(record.equipment_time)
                if equipment_time.tzinfo is None:
                    equipment_time = equipment_time.replace(tzinfo=UTC)
                drift = (equipment_time - received_at).total_seconds()
                self._service.record_clock_drift_sample(eq, drift)
            except (ValueError, AttributeError):
                pass

            # Stream status
            try:
                self._service.update_stream_on_receive(eq, record.sequence)
            except Exception:
                pass

    def status(self) -> ConsumerStatus:
        counts = self._store.counts() if hasattr(self._store, "counts") else {}
        mode = "sqlite" if type(self._store).__name__ == "SqliteSdkPersistence" else "in_memory"
        return ConsumerStatus(
            connected=self.connected,
            receiving=self.receiving,
            equipment_name=self.equipment_name,
            data_records=counts.get("data_records", 0),
            event_records=counts.get("event_records", 0),
            exception_records=counts.get("exception_records", 0),
            notification_records=counts.get("notification_records", 0),
            in_memory_only=(mode == "in_memory"),
            persistence_mode=mode,
        )
