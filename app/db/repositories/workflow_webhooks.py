"""Persistence adapters for workflow webhook endpoints and delivery outbox items."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.webhooks import WorkflowWebhookDeliveryORM, WorkflowWebhookEndpointORM
from app.domain import WorkflowWebhookDelivery, WorkflowWebhookEndpoint
from app.core.time import utc_now


def _endpoint_from_orm(item: WorkflowWebhookEndpointORM) -> WorkflowWebhookEndpoint:
    return WorkflowWebhookEndpoint.model_validate({
        "id": item.id, "workflow_id": item.workflow_id, "owner_user_id": item.owner_user_id,
        "name": item.name, "url": item.url, "events": item.events_json, "enabled": item.enabled,
        "include_output": item.include_output, "signing_secret_ref": item.signing_secret_ref,
        "consecutive_failures": item.consecutive_failures, "disabled_at": item.disabled_at,
        "created_at": item.created_at, "updated_at": item.updated_at,
    })


def _delivery_from_orm(item: WorkflowWebhookDeliveryORM) -> WorkflowWebhookDelivery:
    return WorkflowWebhookDelivery.model_validate({
        "id": item.id, "endpoint_id": item.endpoint_id, "execution_id": item.execution_id,
        "event_id": item.event_id, "event_type": item.event_type, "status": item.status,
        "attempt_count": item.attempt_count, "response_status": item.response_status,
        "error_message": item.error_message, "next_attempt_at": item.next_attempt_at,
        "delivered_at": item.delivered_at, "payload": item.payload_json,
        "created_at": item.created_at, "updated_at": item.updated_at,
    })


class SQLWorkflowWebhookRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self.session_factory = session_factory

    async def create_endpoint(self, endpoint: WorkflowWebhookEndpoint) -> WorkflowWebhookEndpoint:
        async with self.session_factory() as session:
            item = WorkflowWebhookEndpointORM(
                id=endpoint.id, workflow_id=endpoint.workflow_id, owner_user_id=endpoint.owner_user_id,
                name=endpoint.name, url=endpoint.url, events_json=endpoint.events, enabled=endpoint.enabled,
                include_output=endpoint.include_output, signing_secret_ref=endpoint.signing_secret_ref,
                consecutive_failures=endpoint.consecutive_failures, disabled_at=endpoint.disabled_at,
            )
            session.add(item); await session.commit(); await session.refresh(item)
            return _endpoint_from_orm(item)

    async def list_endpoints(self, workflow_id: str, owner_user_id: str) -> list[WorkflowWebhookEndpoint]:
        async with self.session_factory() as session:
            result = await session.execute(select(WorkflowWebhookEndpointORM).where(
                WorkflowWebhookEndpointORM.workflow_id == workflow_id,
                WorkflowWebhookEndpointORM.owner_user_id == owner_user_id,
            ).order_by(WorkflowWebhookEndpointORM.created_at.asc()))
            return [_endpoint_from_orm(item) for item in result.scalars()]

    async def get_endpoint(self, endpoint_id: str) -> WorkflowWebhookEndpoint | None:
        async with self.session_factory() as session:
            item = await session.get(WorkflowWebhookEndpointORM, endpoint_id)
            return None if item is None else _endpoint_from_orm(item)

    async def update_endpoint(self, endpoint_id: str, patch: dict) -> WorkflowWebhookEndpoint | None:
        async with self.session_factory() as session:
            item = await session.get(WorkflowWebhookEndpointORM, endpoint_id)
            if item is None: return None
            for key, value in patch.items(): setattr(item, "events_json" if key == "events" else key, value)
            await session.commit(); await session.refresh(item)
            return _endpoint_from_orm(item)

    async def delete_endpoint(self, endpoint_id: str) -> bool:
        async with self.session_factory() as session:
            item = await session.get(WorkflowWebhookEndpointORM, endpoint_id)
            if item is None: return False
            await session.delete(item); await session.commit(); return True

    async def create_delivery(self, delivery: WorkflowWebhookDelivery) -> WorkflowWebhookDelivery:
        async with self.session_factory() as session:
            item = WorkflowWebhookDeliveryORM(
                id=delivery.id, endpoint_id=delivery.endpoint_id, execution_id=delivery.execution_id,
                event_id=delivery.event_id, event_type=delivery.event_type, status=delivery.status,
                attempt_count=delivery.attempt_count, response_status=delivery.response_status,
                error_message=delivery.error_message, next_attempt_at=delivery.next_attempt_at,
                delivered_at=delivery.delivered_at, payload_json=delivery.payload,
            )
            session.add(item); await session.commit(); await session.refresh(item)
            return _delivery_from_orm(item)

    async def list_deliveries(self, endpoint_id: str) -> list[WorkflowWebhookDelivery]:
        async with self.session_factory() as session:
            result = await session.execute(select(WorkflowWebhookDeliveryORM).where(
                WorkflowWebhookDeliveryORM.endpoint_id == endpoint_id
            ).order_by(WorkflowWebhookDeliveryORM.created_at.desc()))
            return [_delivery_from_orm(item) for item in result.scalars()]

    async def list_due_deliveries(self) -> list[WorkflowWebhookDelivery]:
        async with self.session_factory() as session:
            result = await session.execute(select(WorkflowWebhookDeliveryORM).where(
                WorkflowWebhookDeliveryORM.status == "queued",
                or_(
                    WorkflowWebhookDeliveryORM.next_attempt_at.is_(None),
                    WorkflowWebhookDeliveryORM.next_attempt_at <= utc_now(),
                ),
            ).order_by(WorkflowWebhookDeliveryORM.created_at.asc()))
            return [_delivery_from_orm(item) for item in result.scalars()]

    async def update_delivery(self, delivery_id: str, patch: dict) -> WorkflowWebhookDelivery | None:
        async with self.session_factory() as session:
            item = await session.get(WorkflowWebhookDeliveryORM, delivery_id)
            if item is None:
                return None
            for key, value in patch.items():
                setattr(item, "payload_json" if key == "payload" else key, value)
            await session.commit(); await session.refresh(item)
            return _delivery_from_orm(item)


class InMemoryWorkflowWebhookRepository:
    def __init__(self):
        self.endpoints: dict[str, WorkflowWebhookEndpoint] = {}
        self.deliveries: dict[str, WorkflowWebhookDelivery] = {}

    async def create_endpoint(self, endpoint: WorkflowWebhookEndpoint) -> WorkflowWebhookEndpoint:
        self.endpoints[endpoint.id] = endpoint; return endpoint

    async def list_endpoints(self, workflow_id: str, owner_user_id: str) -> list[WorkflowWebhookEndpoint]:
        return [item for item in self.endpoints.values() if item.workflow_id == workflow_id and item.owner_user_id == owner_user_id]

    async def get_endpoint(self, endpoint_id: str) -> WorkflowWebhookEndpoint | None:
        return self.endpoints.get(endpoint_id)

    async def update_endpoint(self, endpoint_id: str, patch: dict) -> WorkflowWebhookEndpoint | None:
        item = self.endpoints.get(endpoint_id)
        if item is None: return None
        self.endpoints[endpoint_id] = item.model_copy(update=patch); return self.endpoints[endpoint_id]

    async def delete_endpoint(self, endpoint_id: str) -> bool:
        return self.endpoints.pop(endpoint_id, None) is not None

    async def create_delivery(self, delivery: WorkflowWebhookDelivery) -> WorkflowWebhookDelivery:
        if any(item.endpoint_id == delivery.endpoint_id and item.event_id == delivery.event_id for item in self.deliveries.values()):
            raise ValueError("Webhook delivery already exists for this endpoint and event")
        self.deliveries[delivery.id] = delivery; return delivery

    async def list_deliveries(self, endpoint_id: str) -> list[WorkflowWebhookDelivery]:
        return [item for item in self.deliveries.values() if item.endpoint_id == endpoint_id]

    async def list_due_deliveries(self) -> list[WorkflowWebhookDelivery]:
        now = utc_now()
        return [item for item in self.deliveries.values() if item.status == "queued" and (item.next_attempt_at is None or item.next_attempt_at <= now)]

    async def update_delivery(self, delivery_id: str, patch: dict) -> WorkflowWebhookDelivery | None:
        item = self.deliveries.get(delivery_id)
        if item is None:
            return None
        self.deliveries[delivery_id] = item.model_copy(update=patch)
        return self.deliveries[delivery_id]
