import unittest
import json
import hmac
import os
from hashlib import sha256
from unittest.mock import patch

from app.db.repositories.workflow_webhooks import InMemoryWorkflowWebhookRepository
from app.domain import WorkflowWebhookDelivery, WorkflowWebhookEndpoint
from app.services.workflow_webhooks import WorkflowWebhookService, validate_delivery_url
from app.services.workflow_inbound_webhooks import new_trigger_config, public_trigger_view, token_hash


class WorkflowWebhookTests(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_delivery_is_idempotent_per_endpoint_event(self):
        repo = InMemoryWorkflowWebhookRepository()
        service = WorkflowWebhookService(repo)
        endpoint = await service.create_endpoint(WorkflowWebhookEndpoint(
            workflow_id="workflow-1", owner_user_id="user-1", name="Receiver", url="https://hooks.example.test/result"
        ))
        delivery = WorkflowWebhookDelivery(
            endpoint_id=endpoint.id, execution_id="execution-1", event_id="event-1", event_type="execution.completed"
        )
        await repo.create_delivery(delivery)
        with self.assertRaises(ValueError):
            await repo.create_delivery(delivery.model_copy(update={"id": "whd_duplicate"}))

    def test_rejects_private_callback_targets(self):
        with self.assertRaises(ValueError):
            validate_delivery_url("https://127.0.0.1/callback")
        self.assertEqual(validate_delivery_url("https://hooks.example.test/callback"), "https://hooks.example.test/callback")

    async def test_failed_delivery_is_delayed_and_eventually_dead_letters(self):
        class FailingTransport:
            async def post(self, *args, **kwargs):
                class Response:
                    status_code = 503
                return Response()

        repo = InMemoryWorkflowWebhookRepository()
        service = WorkflowWebhookService(repo)
        endpoint = await service.create_endpoint(WorkflowWebhookEndpoint(
            workflow_id="workflow-1", owner_user_id="user-1", name="Receiver", url="https://hooks.example.test/result"
        ))
        delivery = await repo.create_delivery(WorkflowWebhookDelivery(
            endpoint_id=endpoint.id, execution_id="execution-1", event_id="event-1", event_type="execution.completed"
        ))
        failed = await service.deliver_once(endpoint=endpoint, delivery=delivery, transport=FailingTransport())
        self.assertEqual(failed.status, "queued")
        self.assertEqual(failed.attempt_count, 1)
        self.assertIsNotNone(failed.next_attempt_at)
        self.assertEqual(await repo.list_due_deliveries(), [])
        current = failed
        for _ in range(4):
            current = await service.deliver_once(endpoint=endpoint, delivery=current, transport=FailingTransport())
        self.assertEqual(current.status, "dead_letter")
        self.assertEqual(current.attempt_count, 5)

    async def test_delivery_uses_canonical_json_body(self):
        class CapturingTransport:
            def __init__(self): self.headers = None; self.content = None
            async def post(self, _url, *, content, headers, timeout):
                self.headers, self.content = headers, content
                class Response: status_code = 204
                return Response()

        repo = InMemoryWorkflowWebhookRepository()
        service = WorkflowWebhookService(repo)
        endpoint = WorkflowWebhookEndpoint(
            workflow_id="workflow-1", owner_user_id="user-1", name="Receiver", url="https://hooks.example.test/result",
        )
        delivery = await repo.create_delivery(WorkflowWebhookDelivery(
            endpoint_id=endpoint.id, execution_id="execution-1", event_id="event-1", event_type="execution.completed", payload={"z": 1, "a": 2}
        ))
        transport = CapturingTransport()
        delivered = await service.deliver_once(endpoint=endpoint, delivery=delivery, transport=transport)
        self.assertEqual(delivered.status, "delivered")
        self.assertEqual(transport.content, json.dumps({"z": 1, "a": 2}, separators=(",", ":"), sort_keys=True).encode())

    async def test_delivery_signs_timestamp_and_raw_body(self):
        class CapturingTransport:
            async def post(self, _url, *, content, headers, timeout):
                self.content, self.headers = content, headers
                class Response: status_code = 200
                return Response()

        repo = InMemoryWorkflowWebhookRepository()
        endpoint = WorkflowWebhookEndpoint(
            workflow_id="workflow-1", owner_user_id="user-1", name="Receiver", url="https://hooks.example.test/result",
            signing_secret_ref="env://WORKFLOW_WEBHOOK_TEST_SECRET",
        )
        delivery = await repo.create_delivery(WorkflowWebhookDelivery(
            endpoint_id=endpoint.id, execution_id="execution-1", event_id="event-1", event_type="execution.completed", payload={"a": 1}
        ))
        transport = CapturingTransport()
        with patch.dict(os.environ, {"WORKFLOW_WEBHOOK_TEST_SECRET": "test-secret"}):
            await WorkflowWebhookService(repo).deliver_once(endpoint=endpoint, delivery=delivery, transport=transport)
        timestamp = transport.headers["Agency-Timestamp"]
        expected = "v1=" + hmac.new(b"test-secret", timestamp.encode() + b"." + transport.content, sha256).hexdigest()
        self.assertEqual(transport.headers["Agency-Signature"], expected)

    def test_inbound_trigger_only_returns_plaintext_token_once(self):
        config, token = new_trigger_config(owner_user_id="user-1", signing_secret_ref="env://SECRET")
        self.assertEqual(config["token_hash"], token_hash(token))
        visible = public_trigger_view(config)
        self.assertNotIn("token_hash", visible)
        self.assertNotIn("signing_secret_ref", visible)
