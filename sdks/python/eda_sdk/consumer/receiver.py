from __future__ import annotations

from simulator.persistence.ports import GeneratedRecord

from eda_sdk.models.records import ConsumerStatus
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort
from eda_sdk.transforms.generated_record import to_sdk_record


class EdaConsumer:
    def __init__(self, store: SdkPersistencePort) -> None:
        self._store = store
        self.connected = False
        self.receiving = False
        self.equipment_name: str | None = None

    async def start(self, equipment_name: str) -> None:
        self.connected = True
        self.receiving = False
        self.equipment_name = equipment_name

    async def receive(self, record: GeneratedRecord) -> None:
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

    def status(self) -> ConsumerStatus:
        counts = self._store.counts() if isinstance(self._store, InMemorySdkPersistence) else {}
        return ConsumerStatus(
            connected=self.connected,
            receiving=self.receiving,
            equipment_name=self.equipment_name,
            data_records=counts.get("data_records", 0),
            event_records=counts.get("event_records", 0),
            exception_records=counts.get("exception_records", 0),
            notification_records=counts.get("notification_records", 0),
        )
