"""Workflow webhook validation and durable terminal-event dispatch."""

from __future__ import annotations

import hmac
import ipaddress
import json
from datetime import timedelta
from hashlib import sha256
from urllib.parse import urlparse

from app.core.time import utc_now
from app.domain import WorkflowWebhookDelivery, WorkflowWebhookEndpoint


def validate_delivery_url(value: str) -> str:
    """Reject unsafe callback targets before they are persisted.

    Host names are permitted because public webhook providers commonly use them;
    deployments that need DNS-level SSRF controls should route egress through their
    approved proxy. Literal local and private targets are never accepted.
    """
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook URL must be an absolute HTTPS URL")
    if parsed.port not in (None, 443):
        raise ValueError("Webhook URL must use the standard HTTPS port")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return value.strip()
    if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
        raise ValueError("Webhook URL cannot target a private or loopback address")
    return value.strip()


class WorkflowWebhookService:
    def __init__(self, repository, context=None):
        self.repository = repository
        self.context = context

    async def create_endpoint(self, endpoint: WorkflowWebhookEndpoint) -> WorkflowWebhookEndpoint:
        endpoint.url = validate_delivery_url(endpoint.url)
        return await self.repository.create_endpoint(endpoint)

    async def queue_terminal_delivery(self, *, execution, event, event_type: str) -> list[WorkflowWebhookDelivery]:
        """Persist callback work after the execution event has become durable."""
        deliveries: list[WorkflowWebhookDelivery] = []
        for endpoint in await self.repository.list_endpoints(execution.workflow_id, execution.created_by or ""):
            if not endpoint.enabled or event_type not in endpoint.events:
                continue
            payload = {
                "event_id": event.id,
                "type": event_type,
                "occurred_at": event.timestamp.isoformat(),
                "execution": {
                    "id": execution.id,
                    "workflow_id": execution.workflow_id,
                    "workflow_version_id": execution.workflow_version_id,
                    "status": execution.status.value,
                    **({"output": execution.output_payload} if endpoint.include_output else {}),
                    "error": execution.error,
                },
                "metadata": {"correlation_id": execution.trigger_payload.get("correlation_id")},
            }
            delivery = WorkflowWebhookDelivery(
                endpoint_id=endpoint.id, execution_id=execution.id, event_id=event.id,
                event_type=event_type, payload=payload, next_attempt_at=utc_now(),
            )
            try:
                deliveries.append(await self.repository.create_delivery(delivery))
            except ValueError:
                # The unique endpoint/event record makes replays safe.
                continue
        return deliveries

    async def deliver_once(self, *, endpoint: WorkflowWebhookEndpoint, delivery: WorkflowWebhookDelivery,
                           transport) -> WorkflowWebhookDelivery:
        """Send one durable item; caller schedules retries and never rolls back execution state."""
        body = json.dumps(delivery.payload, separators=(",", ":"), sort_keys=True, default=str).encode()
        headers = {"Content-Type": "application/json", "Agency-Event-ID": delivery.event_id,
                   "Agency-Delivery-ID": delivery.id}
        if endpoint.signing_secret_ref:
            from app.integrations.secrets import resolve_secret_ref
            resolved = resolve_secret_ref(endpoint.signing_secret_ref)
            if not resolved.value:
                return await self.repository.update_delivery(delivery.id, {"status": "dead_letter",
                                                                           "error_message": "Webhook signing secret is unavailable"})
            timestamp = str(int(utc_now().timestamp()))
            headers["Agency-Timestamp"] = timestamp
            headers["Agency-Signature"] = "v1=" + hmac.new(resolved.value.encode(), timestamp.encode() + b"." + body,
                                                           sha256).hexdigest()
        try:
            response = await transport.post(endpoint.url, content=body, headers=headers, timeout=10)
            if 200 <= response.status_code < 300:
                await self.repository.update_endpoint(endpoint.id, {"consecutive_failures": 0})
                return await self.repository.update_delivery(delivery.id, {"status": "delivered",
                                                                           "attempt_count": delivery.attempt_count + 1,
                                                                           "response_status": response.status_code,
                                                                           "error_message": None,
                                                                           "delivered_at": utc_now(),
                                                                           "next_attempt_at": None})
            error = f"HTTP {response.status_code}"
        except Exception as exc:
            error = str(exc)[:500]
        attempts = delivery.attempt_count + 1
        failures = endpoint.consecutive_failures + 1
        dead_letter = attempts >= 5
        endpoint_patch = {"consecutive_failures": failures}
        # Disable a consistently failing endpoint to prevent an unbounded outbox.
        if failures >= 10:
            endpoint_patch.update({"enabled": False, "disabled_at": utc_now()})
        await self.repository.update_endpoint(endpoint.id, endpoint_patch)
        if self.context is not None and dead_letter:
            from app.domain import ExecutionEvent, ExecutionEventType
            from app.services.workflow_reviews import WorkflowReviewService, stable_id
            execution = await self.context.execution_store.get_execution(delivery.execution_id)
            workflow = await self.context.workflow_repo.get(execution.workflow_id) if execution else None
            if workflow:
                event = await self.context.execution_store.save_event(ExecutionEvent(
                    id=stable_id("delivery_failed", delivery.id), execution_id=execution.id,
                    workflow_id=workflow.id, event_type=ExecutionEventType.OUTBOUND_WEBHOOK_FAILED,
                    payload_json={"delivery_id": delivery.id, "endpoint_id": endpoint.id,
                                  "error": error, "attempts": attempts}))
                await WorkflowReviewService(self.context).enqueue_event(execution, workflow, event)
        retry_at = None if dead_letter else utc_now() + timedelta(seconds=min(300, 2 ** attempts))
        return await self.repository.update_delivery(delivery.id, {
            "status": "dead_letter" if dead_letter else "queued", "attempt_count": attempts,
            "response_status": getattr(locals().get("response", None), "status_code", None),
            "error_message": error, "next_attempt_at": retry_at,
        })

    async def process_due_deliveries(self, transport) -> int:
        processed = 0
        for delivery in await self.repository.list_due_deliveries():
            endpoint = await self.repository.get_endpoint(delivery.endpoint_id)
            if endpoint is None or not endpoint.enabled:
                await self.repository.update_delivery(delivery.id, {"status": "dead_letter",
                                                                    "error_message": "Webhook endpoint is unavailable"})
                processed += 1
                continue
            await self.deliver_once(endpoint=endpoint, delivery=delivery, transport=transport)
            processed += 1
        return processed
