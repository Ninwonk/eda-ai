from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from eda_sdk.models.wire import GeneratedRecord
from eda_sdk.models.records import ConsumerStatus
from eda_sdk.security.hashing import hash_identifier
from eda_sdk.store.persistence import SdkPersistencePort
from eda_sdk.transforms.generated_record import to_sdk_record

if TYPE_CHECKING:
    from eda_sdk.service import EdaService

logger = logging.getLogger(__name__)

_ZERO_COUNTS: dict[str, int] = {
    "data_records": 0,
    "event_records": 0,
    "exception_records": 0,
    "notification_records": 0,
}

# Called with the SDK-side record (DataRecord / EventRecord / ExceptionRecord /
# NotificationRecord) after it has been stored. Observers are side channels:
# an exception in one is logged and never reaches the gRPC receive path.
RecordObserver = Callable[[Any], Awaitable[None]]


class EdaConsumer:
    def __init__(self, store: SdkPersistencePort) -> None:
        self._store = store
        self._observers: list[RecordObserver] = []
        self.connected = False
        self.receiving = False
        self.equipment_name: str | None = None
        # Optional back-reference to EdaService for Phase 4 telemetry
        self._service: EdaService | None = None
        # Per-equipment record counts: equipment_name -> {field -> count}
        self._per_equipment: dict[str, dict[str, int]] = {}
        self._plan_parameters: dict[tuple[str, str], tuple[str, ...]] = {}
        # Data-contract identity context per equipment (equipment_id,
        # source_profile, session_id_hash) injected by EdaService at connect.
        self._equipment_context: dict[str, dict[str, str]] = {}

    def attach_service(self, service: EdaService) -> None:
        """Attach the owning EdaService so the consumer can feed Phase 4 telemetry."""
        self._service = service

    def add_observer(self, observer: RecordObserver) -> None:
        """Register a coroutine to be awaited with every stored record."""
        if observer not in self._observers:
            self._observers.append(observer)

    def remove_observer(self, observer: RecordObserver) -> None:
        try:
            self._observers.remove(observer)
        except ValueError:
            pass

    async def start(self, equipment_name: str) -> None:
        self.connected = True
        self.receiving = False
        self.equipment_name = equipment_name
        if equipment_name not in self._per_equipment:
            self._per_equipment[equipment_name] = dict(_ZERO_COUNTS)

    def set_equipment_context(
        self,
        equipment_name: str,
        *,
        equipment_id: str = "",
        source_profile: str = "",
        session_id: str | None = None,
    ) -> None:
        """Record the data-contract identity fields stamped onto received records."""
        ctx: dict[str, str] = {}
        if equipment_id:
            ctx["equipment_id"] = equipment_id
        if source_profile:
            ctx["source_profile"] = source_profile
        if session_id:
            ctx["session_id_hash"] = hash_identifier(session_id)
        self._equipment_context[equipment_name] = ctx

    def remember_plan_parameters(
        self, equipment_name: str, plan_id: str | None, parameters: tuple[str, ...]
    ) -> None:
        if plan_id:
            self._plan_parameters[(equipment_name, plan_id)] = parameters

    def plan_parameters(self, equipment_name: str, plan_id: str) -> tuple[str, ...]:
        return self._plan_parameters.get((equipment_name, plan_id), ())

    async def receive(self, record: GeneratedRecord) -> None:
        received_at = datetime.now(UTC)
        sdk_record = to_sdk_record(record)
        ctx = self._equipment_context.get(record.equipment_name)
        if ctx:
            sdk_record = replace(
                sdk_record,
                equipment_id=ctx.get("equipment_id", sdk_record.equipment_id),
                source_profile=ctx.get("source_profile", sdk_record.source_profile),
                session_id_hash=ctx.get("session_id_hash", sdk_record.session_id_hash),
            )
        self.receiving = True
        self.equipment_name = record.equipment_name

        # Ensure per-equipment entry exists
        eq = record.equipment_name
        if eq not in self._per_equipment:
            self._per_equipment[eq] = dict(_ZERO_COUNTS)

        if record.kind == "data":
            await self._store.append_data(sdk_record)  # type: ignore[arg-type]
            self._per_equipment[eq]["data_records"] += 1
        elif record.kind == "event":
            await self._store.append_event(sdk_record)  # type: ignore[arg-type]
            self._per_equipment[eq]["event_records"] += 1
        elif record.kind == "exception":
            await self._store.append_exception(sdk_record)  # type: ignore[arg-type]
            self._per_equipment[eq]["exception_records"] += 1
        elif record.kind == "notification":
            await self._store.append_notification(sdk_record)  # type: ignore[arg-type]
            self._per_equipment[eq]["notification_records"] += 1

        # Observers (alert engine, notify-then-query, ...) --------------------
        for observer in list(self._observers):
            try:
                await observer(sdk_record)
            except Exception:
                logger.exception("record observer %r failed", observer)

        # Phase 4 telemetry -------------------------------------------------
        if self._service is not None:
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

    def status_for_equipment(self, equipment_name: str) -> ConsumerStatus:
        """Return per-equipment ``ConsumerStatus``."""
        counts = self._per_equipment.get(equipment_name, dict(_ZERO_COUNTS))
        mode = "sqlite" if type(self._store).__name__ == "SqliteSdkPersistence" else "in_memory"
        connected = equipment_name in self._per_equipment
        return ConsumerStatus(
            connected=connected,
            receiving=self.receiving and self.equipment_name == equipment_name,
            equipment_name=equipment_name,
            data_records=counts["data_records"],
            event_records=counts["event_records"],
            exception_records=counts["exception_records"],
            notification_records=counts["notification_records"],
            in_memory_only=(mode == "in_memory"),
            persistence_mode=mode,
        )

    def status(self) -> ConsumerStatus:
        """Return aggregate ``ConsumerStatus`` (sums all equipment)."""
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
