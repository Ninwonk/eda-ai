from __future__ import annotations

import asyncio
import logging

from eda_sdk.client.e125_grpc_client import E125GrpcClient
from eda_sdk.client.e132_grpc_client import E132GrpcClient
from eda_sdk.client.e134_grpc_client import E134GrpcClient
from eda_sdk.config.defaults import (
    DEFAULT_EQUIPMENT_NAME,
    DEFAULT_PARAMETERS,
    DEFAULT_PASSWORD,
    DEFAULT_PLAN_NAME,
    DEFAULT_PRINCIPAL_ID,
)
from eda_sdk.consumer.e134_grpc_receiver import E134ConsumerGrpcServer
from eda_sdk.consumer.receiver import EdaConsumer
from eda_sdk.models.records import (
    ConsumerStatus,
    DataQuery,
    DataRecord,
    EventQuery,
    EventRecord,
    ExceptionQuery,
    ExceptionRecord,
    NotificationQuery,
    NotificationRecord,
    PlanDefinition,
)
from eda_sdk.models.metadata import (
    EquipmentMetadata,
    EquipmentNode,
    EventDef,
    ExceptionDef,
    MetadataRevisionStatus,
    NodeDescription,
    ParameterDef,
    SemiObjectTypeDef,
    StateMachineDef,
    TypeDef,
    UnitDef,
)
from eda_sdk.store.persistence import InMemorySdkPersistence, SdkPersistencePort

logger = logging.getLogger(__name__)


class EdaService:
    def __init__(
        self,
        e132_endpoint: str,
        e134_endpoint: str | None = None,
        store: SdkPersistencePort | None = None,
    ) -> None:
        self._e132_endpoint = e132_endpoint
        self._e134_endpoint = e134_endpoint or e132_endpoint
        self._store = store or InMemorySdkPersistence()
        self._consumer = EdaConsumer(self._store)
        self._e125_client = E125GrpcClient(e132_endpoint)
        self._e132_client = E132GrpcClient(e132_endpoint)
        self._e134_client: E134GrpcClient | None = None
        self._e134_consumer_server: E134ConsumerGrpcServer | None = None
        self._connections: dict[str, dict[str, object]] = {}
        self._active_plan: PlanDefinition | None = None
        self._session_id: str | None = None

    async def connect(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        principal_id: str = DEFAULT_PRINCIPAL_ID,
        password: str = DEFAULT_PASSWORD,
    ) -> None:
        await self._store.initialize()
        await self._consumer.start(equipment_name)
        self._e134_consumer_server = E134ConsumerGrpcServer(self._consumer, equipment_name=equipment_name)
        self._e134_consumer_server.start()
        try:
            session = self._e132_client.establish_session(
                equipment_name,
                principal_id,
                password,
                self.e134_consumer_endpoint,
            )
            self._session_id = session.session_id
            self._e134_client = E134GrpcClient(self._e134_endpoint, session.session_id)
            logger.info("Connected to equipment %s, session_id=%s", equipment_name, self._session_id)
        except Exception as exc:
            logger.error("Failed to connect to equipment %s: %s", equipment_name, exc)
            if self._e134_consumer_server is not None:
                self._e134_consumer_server.stop()
                self._e134_consumer_server = None
            raise
        self._connections[equipment_name] = {
            "equipment_name": equipment_name,
            "session_id": session.session_id,
            "principal_id": principal_id,
            "connected": True,
            "transport": "grpc",
        }

    async def disconnect(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        logger.info("Disconnected from equipment %s", equipment_name)
        if self._session_id is not None:
            self._e132_client.close_session(self._session_id)
            self._session_id = None
        if equipment_name in self._connections:
            self._connections[equipment_name]["connected"] = False
        if self._e134_consumer_server is not None:
            self._e134_consumer_server.stop()
            self._e134_consumer_server = None
        if self._e134_client is not None:
            self._e134_client.close()
            self._e134_client = None

    def close(self) -> None:
        self._e125_client.close()
        self._e132_client.close()
        if self._e134_client is not None:
            self._e134_client.close()

    @property
    def e134_consumer_endpoint(self) -> str | None:
        return self._e134_consumer_server.endpoint if self._e134_consumer_server else None

    async def health_check(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        return {"equipment_name": equipment_name, "alive": True, "connected": equipment_name in self._connections}

    async def discover_interfaces(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> list[str]:
        return self._e132_client.discover_interfaces()

    async def get_e132_security_snapshot(self) -> dict[str, object]:
        return {
            "defined_privileges": self._e132_client.list_defined_privileges(),
            "acl": self._e132_client.list_acl(),
            "active_sessions": self._e132_client.list_active_sessions(),
            "transport": "grpc-e132",
        }

    async def get_equipment_metadata(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> dict[str, object]:
        return self._e125_client.get_metadata(equipment_name, session_id=self._session_id)

    async def list_connections(self) -> list[dict[str, object]]:
        return list(self._connections.values())

    async def start_phase1_default_collection(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        sampling_interval_seconds: float = 1.0,
    ) -> PlanDefinition:
        if equipment_name not in self._connections:
            await self.connect(equipment_name)
        client = self._require_e134_client()
        plan = client.define_plan(
            equipment_name=equipment_name,
            plan_name=DEFAULT_PLAN_NAME,
            parameters=DEFAULT_PARAMETERS,
            sampling_interval_seconds=sampling_interval_seconds,
        )
        self._active_plan = client.activate_plan(
            plan.plan_id or "",
            equipment_name=equipment_name,
            plan_name=plan.plan_name,
            parameters=plan.parameters,
        )
        return self._active_plan

    async def stop_phase1_default_collection(self, equipment_name: str = DEFAULT_EQUIPMENT_NAME) -> None:
        if self._active_plan and self._active_plan.plan_id:
            self._require_e134_client().deactivate_plan(self._active_plan.plan_id)
            self._active_plan = None

    async def define_plan(
        self,
        plan_name: str,
        parameters: tuple[str, ...],
        sampling_interval_seconds: float,
    ) -> PlanDefinition:
        return self._require_e134_client().define_plan(
            DEFAULT_EQUIPMENT_NAME,
            plan_name,
            parameters,
            sampling_interval_seconds,
        )

    async def activate_plan(self, plan_id: str) -> PlanDefinition:
        logger.info("Activating plan %s", plan_id)
        plan = self._require_e134_client().get_plan_definition(plan_id, DEFAULT_EQUIPMENT_NAME)
        return self._require_e134_client().activate_plan(
            plan_id,
            DEFAULT_EQUIPMENT_NAME,
            plan.plan_name,
            plan.parameters,
        )

    async def deactivate_plan(self, plan_id: str) -> None:
        self._require_e134_client().deactivate_plan(plan_id)

    async def delete_plan(self, plan_id: str) -> None:
        self._require_e134_client().delete_plan(plan_id)

    async def list_defined_plans(self) -> list[str]:
        return self._require_e134_client().list_defined_plans()

    async def list_active_plans(self) -> list[str]:
        return self._require_e134_client().list_active_plans()

    async def get_plan_definition(self, plan_id: str) -> PlanDefinition:
        return self._require_e134_client().get_plan_definition(plan_id, DEFAULT_EQUIPMENT_NAME)

    async def wait_for_records(
        self,
        equipment_name: str = DEFAULT_EQUIPMENT_NAME,
        min_records: int = 1,
        timeout_seconds: float = 10.0,
    ) -> ConsumerStatus:
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            status = self.get_consumer_status(equipment_name)
            if status.data_records >= min_records:
                return status
            await asyncio.sleep(0.05)
        raise TimeoutError(f"timed out waiting for {min_records} data records")

    def get_consumer_status(self, equipment_name: str | None = None) -> ConsumerStatus:
        return self._consumer.status()

    async def query_collected_data(self, query: DataQuery) -> list[DataRecord]:
        return await self._store.query_data(query)

    async def query_events(self, query: EventQuery) -> list[EventRecord]:
        return await self._store.query_events(query)

    async def query_exceptions(self, query: ExceptionQuery) -> list[ExceptionRecord]:
        return await self._store.query_exceptions(query)

    async def query_notifications(self, query: NotificationQuery) -> list[NotificationRecord]:
        return await self._store.query_notifications(query)

    # ------------------------------------------------------------------
    # Phase 2: E125 metadata methods (typed domain objects)
    # ------------------------------------------------------------------

    async def get_equipment_structure(
        self, equipment_name: str | None = None
    ) -> EquipmentNode:
        return self._e125_client.get_equipment_structure(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_node_descriptions(
        self,
        equipment_name: str | None = None,
        node_ids: list[str] | None = None,
    ) -> list[NodeDescription]:
        return self._e125_client.get_node_descriptions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
            node_ids=node_ids,
        )

    async def get_parameters_metadata(
        self, equipment_name: str | None = None
    ) -> list[ParameterDef]:
        return self._e125_client.get_parameters(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_events_metadata(
        self, equipment_name: str | None = None
    ) -> list[EventDef]:
        return self._e125_client.get_events(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_exceptions_metadata(
        self, equipment_name: str | None = None
    ) -> list[ExceptionDef]:
        return self._e125_client.get_exceptions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_type_definitions(
        self, equipment_name: str | None = None
    ) -> list[TypeDef]:
        return self._e125_client.get_type_definitions(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_units(
        self, equipment_name: str | None = None
    ) -> list[UnitDef]:
        return self._e125_client.get_units(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_semi_object_types(
        self, equipment_name: str | None = None
    ) -> list[SemiObjectTypeDef]:
        return self._e125_client.get_semi_object_types(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_latest_metadata_revision(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        return self._e125_client.get_latest_metadata_revision(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    async def get_metadata_status(
        self, equipment_name: str | None = None
    ) -> MetadataRevisionStatus:
        return await self.get_latest_metadata_revision(equipment_name)

    async def get_full_metadata(
        self, equipment_name: str | None = None
    ) -> EquipmentMetadata:
        return self._e125_client.get_full_metadata(
            equipment_name or DEFAULT_EQUIPMENT_NAME,
            session_id=self._session_id,
        )

    def _require_e134_client(self) -> E134GrpcClient:
        if self._e134_client is None:
            raise RuntimeError("SDK is not connected to E134")
        return self._e134_client
