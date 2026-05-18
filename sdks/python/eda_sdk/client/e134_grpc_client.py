from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import grpc

from eda_sdk.models.records import PlanDefinition


GENERATED_DIR = Path(__file__).resolve().parents[4] / "protos" / "generated"
if str(GENERATED_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATED_DIR))

import semi_e134_02_1225_pb2 as e134_pb2  # noqa: E402
import semi_e134_02_1225_pb2_grpc as e134_grpc  # noqa: E402


@dataclass
class E134GrpcClient:
    endpoint: str
    session_id: str

    def __post_init__(self) -> None:
        self._channel = grpc.insecure_channel(self.endpoint)
        self._stub = e134_grpc.E134DataCollectionManagementStub(self._channel)

    def define_plan(
        self,
        equipment_name: str,
        plan_name: str,
        parameters: tuple[str, ...],
        sampling_interval_seconds: float,
    ) -> PlanDefinition:
        response = self._stub.DefinePlan(
            e134_pb2.DefinePlanRequestType(
                new_plan=e134_pb2.DataCollectionPlanType(
                    plan_name=plan_name,
                    buffer_time_in_seconds=max(int(sampling_interval_seconds), 1),
                    requests=[
                        e134_pb2.RequestType(
                            cached_data_request=e134_pb2.CachedDataRequestType(
                                cached_data_request_id=1,
                                collection_interval=float(sampling_interval_seconds),
                                collection_count=1,
                                reporting_interval=1,
                                is_cyclical=True,
                                parameter_requests=[
                                    e134_pb2.ParameterRequestType(
                                        source_id=equipment_name,
                                        parameter_name=parameter,
                                    )
                                    for parameter in parameters
                                ],
                            )
                        )
                    ],
                )
            ),
            metadata=self._metadata(),
        )
        return PlanDefinition(
            plan_id=response.plan_defined.plan_id,
            plan_name=response.plan_defined.plan_name,
            equipment_name=equipment_name,
            parameters=parameters,
            sampling_interval_seconds=sampling_interval_seconds,
        )

    def activate_plan(self, plan_id: str, equipment_name: str, plan_name: str, parameters: tuple[str, ...]) -> PlanDefinition:
        response = self._stub.ActivatePlan(
            e134_pb2.ActivatePlanRequestType(plan_id=plan_id),
            metadata=self._metadata(),
        )
        return PlanDefinition(
            plan_id=response.activated_plan.plan_id,
            plan_name=response.activated_plan.plan_name or plan_name,
            equipment_name=equipment_name,
            parameters=parameters,
            sampling_interval_seconds=1.0,
        )

    def deactivate_plan(self, plan_id: str) -> None:
        self._stub.DeactivatePlan(e134_pb2.DeactivatePlanRequestType(plan_id=plan_id), metadata=self._metadata())

    def delete_plan(self, plan_id: str) -> None:
        self._stub.DeletePlan(e134_pb2.DeletePlanRequestType(plan_id=plan_id), metadata=self._metadata())

    def list_defined_plans(self) -> list[str]:
        response = self._stub.GetDefinedPlanIds(e134_pb2.GetDefinedPlanIdsRequestType(), metadata=self._metadata())
        return [plan.plan_id for plan in response.defined_plans]

    def list_active_plans(self) -> list[str]:
        response = self._stub.GetActivePlanIds(e134_pb2.GetActivePlanIdsRequestType(), metadata=self._metadata())
        return [plan.plan_id for plan in response.activated_plans]

    def get_plan_definition(self, plan_id: str, equipment_name: str) -> PlanDefinition:
        response = self._stub.GetPlanDefinition(
            e134_pb2.GetPlanDefinitionRequestType(plan_id=plan_id),
            metadata=self._metadata(),
        )
        plan = response.plan_definition
        parameters: list[str] = []
        for request in plan.requests:
            if request.HasField("cached_data_request"):
                parameters.extend(parameter.parameter_name for parameter in request.cached_data_request.parameter_requests)
        return PlanDefinition(
            plan_id=plan.plan_id,
            plan_name=plan.plan_name,
            equipment_name=equipment_name,
            parameters=tuple(parameters),
            sampling_interval_seconds=float(plan.buffer_time_in_seconds or 1),
        )

    def close(self) -> None:
        self._channel.close()

    def _metadata(self) -> tuple[tuple[str, str], ...]:
        return (("session-id", self.session_id),)
