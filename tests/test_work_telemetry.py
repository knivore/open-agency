"""Work-only regression tests for the catalog and off-loop telemetry boundaries."""
import asyncio
from datetime import datetime, timezone
from contextvars import ContextVar
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from app.domain import ExecutionEventType
from app.observability import metrics
from app.runtime.native import engine
from app.tools import definitions, registry_config
from app.tools.builtins import builtin_catalog_tool_definitions


class CatalogTests(unittest.TestCase):
    def test_static_definitions_built_once_but_nested_state_is_private(self):
        definitions._builtin_templates.cache_clear()
        self.addCleanup(definitions._builtin_templates.cache_clear)
        canonical = [spec.tool_definition for spec in definitions.build_tool_catalog_specs().values()]
        with patch.object(definitions, "get_tool_catalog_specs", wraps=definitions.get_tool_catalog_specs) as build:
            first = builtin_catalog_tool_definitions()
            self.assertEqual(first, canonical)
            for tool in first:
                tool.security.module_allowlist.append("TEST_ONLY_MODULE")
                tool.input_schema.setdefault("properties", {})["external"] = {}
                tool.tags.clear()
            second = builtin_catalog_tool_definitions()
            self.assertEqual(second, canonical)
            build.assert_called_once()
        self.assertNotIn("TEST_ONLY_MODULE", repr(second))

    def test_cached_definitions_do_not_cache_module_or_computer_use_grants(self):
        from app.services.agent_tools import AgentToolResolver
        resolver = AgentToolResolver(SimpleNamespace())
        browser = "agency.browser.click"

        def visible(enabled):
            return {tool.id for tool in resolver.main_agent_catalog_tools({"enable_computer_use": enabled})}

        with patch("app.tools.module_visibility.hidden_tool_names_for_disabled_modules") as hidden:
            hidden.return_value = set()
            self.assertIn(browser, visible(True))
            self.assertNotIn(browser, visible(False))
            hidden.return_value = {browser}
            self.assertNotIn(browser, visible(True))
            hidden.return_value = set()
            self.assertIn(browser, visible(True))

    def test_section_loaders_return_independent_registry_data(self):
        for loader in (registry_config.load_system_tool_family_config, registry_config.load_system_tool_spec_config,
                       registry_config.load_system_runtime_tool_spec_config):
            reference = loader()
            copy = loader()
            if isinstance(copy, dict):
                next(iter(copy.values())).clear()
            else:
                copy[0].clear()
            self.assertNotEqual(copy, reference)
            self.assertEqual(loader(), reference)


class ConversationOrderTests(unittest.IsolatedAsyncioTestCase):
    async def test_clock_ties_preserve_call_before_receipt_even_after_updates(self):
        from app.db.repositories.conversations import InMemoryConversationMessageRepository
        from app.domain import ConversationMessage

        repo = InMemoryConversationMessageRepository()
        stamp = datetime(2026, 12, 25, tzinfo=timezone.utc)
        call = ConversationMessage(id="z", conversation_id="chat", role="assistant",
                                   message_type="tool_call", created_at=stamp)
        result = ConversationMessage(id="a", conversation_id="chat", role="tool",
                                     message_type="tool_result", created_at=stamp)
        await repo.create(call)
        await repo.create(result)
        await repo.save(call)
        await repo.create(call.model_copy(update={"id": "earlier", "created_at": stamp.replace(day=24)}))
        self.assertEqual([row.id for row in await repo.list_by_conversation("chat")], ["earlier", "z", "a"])
        self.assertEqual([row.id for row in await repo.list_recent_by_conversation("chat", limit=1)], ["a"])


class TelemetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_busy_worker_does_not_block_loop_or_share_context_or_completed_results(self):
        entered = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        caller = threading.get_ident()
        context = ContextVar("synthetic_request", default=None)
        token = context.set("private")
        seen = []

        def read():
            seen.append((threading.get_ident(), context.get()))
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(4):
                raise TimeoutError()
            return {"utilization_pct": len(seen)}

        with patch.object(metrics, "_read_gpu", read):
            try:
                one = asyncio.create_task(metrics.collect_system_metrics_async())
                await asyncio.wait_for(entered.wait(), 2)
                two = asyncio.create_task(metrics.collect_system_metrics_async())
                three = asyncio.create_task(metrics.collect_system_metrics_async())
                await asyncio.sleep(0)
                self.assertFalse(two.done())
                one.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await one
            finally:
                release.set()
                context.reset(token)
            a, b = await asyncio.gather(two, three)
            self.assertEqual(len(seen), 1)
            self.assertNotEqual(seen[0][0], caller)
            self.assertIsNone(seen[0][1])
            a["gpu"].clear()
            self.assertEqual(b["gpu"], {"utilization_pct": 1})
            self.assertEqual((await metrics.collect_system_metrics_async())["gpu"], {"utilization_pct": 2})
            self.assertIsNone(metrics._gpu_pending)

    async def test_gpu_errors_do_not_fail_work_or_reuse_old_results(self):
        with patch.object(metrics, "_read_gpu", side_effect=[{"memory_used_mb": 5}, OSError(), None]):
            good = await metrics.collect_system_metrics_async()
            self.assertEqual(good["gpu"], {"memory_used_mb": 5})
            for _ in range(2):
                result = await metrics.collect_system_metrics_async()
                self.assertIsNone(result["gpu"])
                self.assertGreater(result["memory_usage_bytes"], 0)

    async def test_stalled_query_cannot_delay_or_mutate_terminal_events(self):
        started = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()

        def read():
            loop.call_soon_threadsafe(started.set)
            if not release.wait(4):
                raise TimeoutError()
            return {"utilization_pct": 7}

        with patch.object(metrics, "_read_gpu", read), patch.object(metrics, "_gpu_snapshot", None):
            # Start a real worker and hold its query open through all event types.
            monitor = asyncio.create_task(metrics.collect_system_metrics_async())
            emitted = []
            try:
                await asyncio.wait_for(started.wait(), 2)
                for event in (ExecutionEventType.EXECUTION_COMPLETED, ExecutionEventType.EXECUTION_FAILED,
                              ExecutionEventType.EXECUTION_CYCLE_FAILED):
                    emitter = SimpleNamespace(emit=AsyncMock())
                    runner = SimpleNamespace(emitter=emitter)
                    await asyncio.wait_for(engine.ExecutionEngine._emit_with_system_metrics(
                        runner, "state", event, payload={"value": 1}, metrics={"execution_duration_ms": 7}), 1)
                    emitter.emit.assert_awaited_once()
                    args, kwargs = emitter.emit.await_args
                    self.assertEqual(args, ("state", event))
                    self.assertEqual(kwargs["payload"], {"value": 1})
                    self.assertEqual(kwargs["metrics"]["execution_duration_ms"], 7)
                    emitted.append(kwargs["metrics"])
                self.assertFalse(monitor.done())
            finally:
                release.set()
                await monitor
            self.assertEqual(monitor.result()["gpu"], {"utilization_pct": 7})
            self.assertTrue(all(item["gpu"] is None for item in emitted))

    async def test_event_sample_is_bounded_private_and_cleared_on_failure(self):
        sample = {"memory_used_mb": 4}
        with (patch.object(metrics, "_gpu_snapshot", (10.0, sample)),
              patch.object(metrics, "_request_gpu"), patch.object(metrics, "time") as clock):
            clock.monotonic.return_value = 10.5
            result = metrics.event_system_metrics()
            self.assertEqual(result["gpu"], sample)
            result["gpu"].clear()
            self.assertEqual(metrics.event_system_metrics()["gpu"], {"memory_used_mb": 4})
            clock.monotonic.return_value = 11.01
            self.assertIsNone(metrics.event_system_metrics()["gpu"])
        with patch.object(metrics, "_read_gpu", return_value=None):
            await metrics.collect_system_metrics_async()
            self.assertIsNone(metrics._gpu_snapshot)
        with patch.object(metrics._gpu_pool, "submit", side_effect=RuntimeError("closed")):
            self.assertIsNone(metrics.event_system_metrics()["gpu"])

    async def test_terminal_event_cancellation_propagates_without_retry(self):
        emit = AsyncMock(side_effect=asyncio.CancelledError)
        runner = SimpleNamespace(emitter=SimpleNamespace(emit=emit))
        with patch.object(metrics, "_request_gpu"), self.assertRaises(asyncio.CancelledError):
            await engine.ExecutionEngine._emit_with_system_metrics(
                runner, "state", ExecutionEventType.EXECUTION_COMPLETED, payload={})
        emit.assert_awaited_once()
