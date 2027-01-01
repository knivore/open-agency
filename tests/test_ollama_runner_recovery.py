import asyncio
import json
import ssl
import unittest
from unittest.mock import patch

import httpx
from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelMessage, ModelResponse
from app.llm.fallback import ModelFallbackExhaustedError
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig, ModelProviderRegistry
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


CUDA = {"error": "an error was encountered while running the model: CUDA error\n"
                 "CUDA error: an illegal instruction was encountered"}
RUNNER_EXIT = {"error": "an error was encountered while running the model: unexpected EOF"}
RUNNER_STOPPED = {"error": "model runner has unexpectedly stopped, this may be due to resource limitations "
                           "or an internal error, check ollama server logs for details"}
PROMPT = [ModelMessage(role="user", content="Read the total.")]


def local_profile(**changes):
    return ModelProfileDefinition(
        id="recovery", name="Recovery", provider="ollama", model="local-recovery:27b",
        base_url="http://localhost:11434", supports_streaming=False, fallback_strategy="disabled",
        parameters={"cuda_recovery": "retry", "num_ctx": 12288, "think": True, "request_timeout_seconds": 30},
    ).model_copy(update=changes)


def serve(handler):
    client = httpx.AsyncClient
    return patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: client(
        transport=httpx.MockTransport(handler), **kwargs))


class OllamaRunnerRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_scope_verdict_reserves_output_for_json_and_respects_explicit_thinking(self):
        from app.services.conversations.turn_progress import CatalogScope

        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": '{"perform":false}'}})

        with serve(respond):
            for params, name in (({}, "catalog_scope"), ({"think": True}, "catalog_scope"),
                                 ({}, "tool_summary"), ({}, "other")):
                client = OllamaModelClient(local_profile(parameters=params), LLMEnvironmentConfig())
                reply = await client.agenerate_structured(
                    PROMPT, schema=CatalogScope([]).schema, schema_name=name, max_tokens=80,
                )
                self.assertEqual(reply.content, {"perform": False})
        self.assertEqual([request.get("think") for request in requests], [False, True, False, None])
        self.assertEqual(requests[0]["options"]["num_predict"], 80)

    async def test_cold_loading_does_not_spend_the_active_tool_budget(self):
        from app.services.conversations.turn_progress import TurnProgress

        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.model_profile_repo.save(local_profile())
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Nova", agent_instructions="Look up a tool, then use it.", model_profile_id="recovery",
        ))
        service = ConversationService(context)
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        requests = []

        async def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            payload = json.loads(request.content)
            if not payload["messages"]:
                await asyncio.sleep(1.1)
                return httpx.Response(200, json={"done_reason": "load", "done": True})
            requests.append(payload)
            if len(requests) == 1:
                return httpx.Response(200, json={"message": {"tool_calls": [
                    {"function": {"name": "agency_capability", "arguments": {"action": "search", "query": "browser"}}}
                ]}})
            return httpx.Response(200, json={"message": {"content": "Found it."}})

        with serve(respond), patch.object(TurnProgress, "MAX_SECONDS", 1):
            await service.post_message(chat.id, {"role": "user", "message_type": "user_text",
                                                 "plain_text": "Find a tool to check the weather."})
        self.assertEqual(len(requests), 2)
        self.assertTrue(requests[1].get("tools"), "The slow load must leave room for a tool after discovery.")

    async def test_chat_loads_cold_model_without_prompt_before_timed_inference(self):
        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.model_profile_repo.save(local_profile())
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Nova", agent_instructions="Answer directly.", model_profile_id="recovery",
        ))
        service = ConversationService(context)
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        posts = []
        resident = False

        def respond(request):
            nonlocal resident
            if request.url.path == "/api/ps":
                row = {"name": "local-recovery:27b", "context_length": 12288}
                return httpx.Response(200, json={"models": [row] if resident else []})
            payload = json.loads(request.content)
            posts.append((payload, request.extensions["timeout"]["read"]))
            if not payload["messages"]:
                resident = True
                return httpx.Response(200, json={"done_reason": "load", "done": True})
            return httpx.Response(200, json={"message": {"content": "Hello!"}})

        queue = await context.conversation_event_broker.subscribe(chat.id)
        with serve(respond):
            for text in ("Hello there", "Hello again"):
                await service.post_message(chat.id, {"role": "user", "message_type": "user_text", "plain_text": text})
        await context.conversation_event_broker.unsubscribe(chat.id, queue)
        events = [queue.get_nowait() for _ in range(queue.qsize())]
        self.assertEqual([bool(body["messages"]) for body, _ in posts], [False, True, True])
        self.assertEqual(posts[0][0]["options"], {"num_ctx": 12288})
        self.assertNotIn("tools", posts[0][0])
        self.assertGreater(posts[0][1], 180)
        self.assertEqual(posts[1][1], 30)
        self.assertEqual(sum((e.get("metadata") or {}).get("phase") == "model_loading" for e in events), 1)

    async def test_overlap_never_restarts_a_lost_worker_or_changes_main_agent_recovery(self):
        from app.services.conversations.voice_interruption import classify_overlap

        for index, failure in enumerate((RUNNER_EXIT, RUNNER_STOPPED, CUDA)):
            with self.subTest(failure=failure):
                profile = local_profile(model=f"renamed-voice-{index}:latest")
                original = profile.model_dump()
                client = OllamaModelClient(profile, LLMEnvironmentConfig())
                state = client._voice_state()
                self.addCleanup(setattr, state, "preview_retry_after", 0)
                requests = []

                def handler(request):
                    requests.append(request.url.path)
                    if request.url.path == "/api/ps":
                        return httpx.Response(200, json={"models": [
                            {"name": profile.model, "size_vram": 1, "context_length": 12288},
                        ]})
                    self.assertNotIn("tools", json.loads(request.content))
                    return httpx.Response(500, json=failure)

                with serve(handler):
                    with self.assertRaises(httpx.HTTPStatusError):
                        await classify_overlap(client, text="Could you be quiet, Sam?", name="Jarvis",
                                               reply="", wake_detected=True)
                    self.assertEqual(await classify_overlap(
                        client, text="Stop.", name="Jarvis", reply="", wake_detected=True,
                    ), "stop")
                    self.assertEqual(requests, ["/api/ps", "/api/chat"])
                    # A stale listing cannot send the next preview to the failed worker.
                    fresh = OllamaModelClient(profile, LLMEnvironmentConfig())
                    self.assertEqual(await classify_overlap(
                        fresh, text="Hey Jarvis, when is the train?", name="Jarvis", reply="",
                    ), "request")
                    self.assertIs(await fresh.resident_voice_runner(()), fresh)
                    with patch("app.llm.ollama.time") as clock:
                        clock.monotonic.return_value = state.preview_retry_after + 1
                        self.assertIs(await fresh.resident_voice_runner((), allow_cpu=True), fresh)
                self.assertEqual(requests.count("/api/chat"), 1)
                self.assertEqual(client.profile.model_dump(), original)

    async def test_only_interruption_checks_can_borrow_a_warm_cpu_runner(self):
        from app.services.conversations.voice_interruption import classify_overlap

        profile = local_profile(model="local-interruption:9b", parameters={"num_ctx": 12288, "think": True})
        client = OllamaModelClient(profile, LLMEnvironmentConfig())
        resident = {"name": profile.model, "size_vram": 0, "context_length": 12288}
        requests = []

        def handler(request):
            requests.append(request.url.path)
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [resident]})
            payload = json.loads(request.content)
            self.assertEqual(payload["options"]["num_gpu"], 0)
            self.assertEqual(payload["options"]["num_ctx"], 12288)
            self.assertFalse(payload["think"])
            self.assertNotIn("tools", payload)
            self.assertEqual(payload["format"]["required"], ["addressee", "intent"])
            self.assertEqual(payload["format"]["properties"]["intent"]["enum"], ["ignore", "quiet", "request"])
            return httpx.Response(200, json={"message": {"content": '{"addressee":"","intent":"request"}'}})

        with serve(handler):
            self.assertIsNone(await client.resident_voice_runner(()))
            self.assertEqual(await classify_overlap(
                client, text="Stop. When is the train?", name="Jarvis", reply="", wake_detected=True,
            ), "stop")
        self.assertEqual(requests, ["/api/ps", "/api/ps", "/api/chat"])
        self.assertEqual(client.profile.parameters, {"num_ctx": 12288, "think": True})

    async def test_interruption_selection_prefers_gpu_and_respects_cpu_placement_and_policy(self):
        env = LLMEnvironmentConfig()
        small = local_profile(model="voice-small:9b", parameters={"num_ctx": 12288})
        primary = OllamaModelClient(small, env)
        backup = OllamaModelClient(local_profile(model="voice-backup:27b"), env)
        cpu = {"name": small.model, "size_vram": 0, "context_length": 12288}
        gpu = {"name": backup.profile.model, "size_vram": 8000, "context_length": 12288}
        rows = [cpu, gpu]

        def listing(request):
            self.assertEqual(request.url.path, "/api/ps")
            return httpx.Response(200, json={"models": rows})

        with serve(listing):
            self.assertIs(await primary.resident_voice_runner((backup,), allow_cpu=True), backup)
            rows[:] = [dict(gpu, size=12000)]
            partial = await primary.resident_voice_runner((backup,), allow_cpu=True)
            self.assertTrue(partial.voice_runner_uses_cpu)
            self.assertIs(partial.profile, backup.profile)
            self.assertFalse(backup.voice_runner_uses_cpu)
            self.assertIs(await primary.resident_voice_runner((backup,)), backup)
            rows[:] = [cpu]
            for settings in ({"cpu_fallback_on_cuda_error": False}, {"cuda_recovery": "retry"}):
                restricted = OllamaModelClient(small.model_copy(update={"parameters": settings}), env)
                self.assertIsNone(await restricted.resident_voice_runner((), allow_cpu=True))
            for invalid in ([], [dict(cpu, size_vram=False)], [dict(cpu, context_length=4096)],
                            [dict(cpu, name="unconfigured:9b")]):
                rows[:] = invalid
                self.assertIsNone(await primary.resident_voice_runner((), allow_cpu=True))

    def test_auto_candidates_are_installed_local_compatible_and_distinct(self):
        def tag(name, *, family="daily", size=30, **changes):
            return {"name": name, "digest": name, "size": size,
                    "details": {"format": "gguf", "family": family}, **changes}

        primary = tag("local-recovery:27b", size=100, details={"format": "gguf"})
        installed = [primary, tag("bad", digest=[]), tag(" "), tag("alias", digest=primary["digest"]),
                     tag("remote", remote_host="elsewhere"),
                     tag("elsewhere:cloud"), tag("cloud-alias", remote_model="other"), tag("other/vendor"),
                     tag("unrelated", family="other"), tag("oversize", size=101), tag("router", size=99),
                     tag("short", size=98), tag("no-tools", size=97), tag("new-publisher/near", family="different", size=95, digest="near"),
                     tag("same", size=90, digest="near"), tag("smaller", size=80, details={"format": "gguf"})]
        probes = []

        def inventory(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": installed})
            self.assertEqual(request.url.path, "/api/show")
            model = json.loads(request.content)["model"]
            self.assertEqual(json.loads(request.content), {"model": model})
            probes.append(model)
            caps = ["completion", "tools", "vision", "thinking"]
            if model == "router":
                caps = ["decision"]
            if model == "no-tools":
                caps.remove("tools")
            return httpx.Response(200, json={"capabilities": caps, "model_info": {
                "daily.context_length": 2048 if model == "short" else 32768}})

        client = OllamaModelClient(local_profile(fallback_strategy="auto", supports_vision=True), LLMEnvironmentConfig())
        http = httpx.Client
        with patch("app.llm.ollama.httpx.Client", side_effect=lambda **kw: http(
                transport=httpx.MockTransport(inventory), **kw)):
            self.assertEqual(client.installed_chat_backups(), ["new-publisher/near", "smaller"])
        self.assertEqual(probes, ["router", "short", "no-tools", "new-publisher/near", "smaller"])

    def test_removed_tag_prefers_small_compatible_backups_and_rejects_remote_primary(self):
        rows = [{"name": name, "digest": name, "size": size, "details": {"format": "gguf"}}
                for name, size in (("large", 50), ("alternate", 30), ("embedding", 5), ("small", 10))]
        probes = []

        def inventory(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": rows})
            model = json.loads(request.content)["model"]
            probes.append(model)
            caps = ["embedding"] if model == "embedding" else ["completion", "tools"]
            return httpx.Response(200, json={"capabilities": caps})

        profile = local_profile(model="retired", fallback_strategy="auto", parameters={})
        client = OllamaModelClient(profile, LLMEnvironmentConfig())
        http = httpx.Client
        with patch("app.llm.ollama.httpx.Client", side_effect=lambda **kw: http(
                transport=httpx.MockTransport(inventory), **kw)):
            self.assertEqual(client.installed_chat_backups(), ["small", "alternate"])
            rows.append(dict(rows[0], name="retired:latest", remote_model="external"))
            self.assertEqual(client.installed_chat_backups(), [])
        self.assertEqual(probes, ["embedding", "small", "alternate"])

    def test_auto_health_and_preload_do_not_claim_unverified_runners(self):
        profile = local_profile(fallback_strategy="auto", parameters={"voice_primary_timeout_seconds": 2})
        client = ModelProviderRegistry.create_default().resolve(profile)
        with (patch.object(client.primary_client, "installed_chat_backups", return_value=["local-small"]) as lookup,
              patch.object(client.primary_client, "start_voice_preload") as preload,
              patch.object(OllamaModelClient, "health_check", return_value={"ok": True})):
            client.start_voice_preload()
            preload.assert_called_once_with(standby=False, backups=())
            self.assertIsNone(client.local_voice_timeout())
            lookup.assert_not_called()
            self.assertEqual([entry["model"] for entry in client.health_check()["fallbacks"]], ["local-small"])
            lookup.assert_called_once_with()

    async def test_auto_discovery_only_after_failure_rechecks_inventory_and_audits_the_actual_model(self):
        registry = ModelProviderRegistry.create_default()
        client = registry.resolve(local_profile(fallback_strategy="auto", supports_vision=True))
        primary = client.primary_client
        seen = []

        def reply(request):
            payload = json.loads(request.content)
            seen.append(payload.pop("model"))
            self.assertEqual(payload["messages"], [{"role": "user", "content": "Read the total."}])
            if len(seen) in (2, 4):
                raise httpx.ReadTimeout("runner unavailable")
            return httpx.Response(200, json={"message": {"content": "417"}})

        with (serve(reply), patch.object(primary, "installed_chat_backups", side_effect=[["small"], ["new"]]) as lookup):
            self.assertEqual((await client.agenerate_text(PROMPT)).content, "417")
            lookup.assert_not_called()
            for name in ("small", "new"):
                result = await client.agenerate_text(PROMPT)
                self.assertEqual(result.model, name)
                audit = result.usage["model_fallback"]
                self.assertEqual(audit["fallback_model"], name)
                self.assertEqual(audit["attempts"][0]["category"], "timeout")
        self.assertEqual(seen, [primary.profile.model, primary.profile.model, "small", primary.profile.model, "new"])

    def test_auto_does_not_switch_after_output_or_when_discovery_is_unavailable(self):
        client = ModelProviderRegistry.create_default().resolve(local_profile(fallback_strategy="auto"))

        def partial(*args, **kwargs):
            yield "already spoken"
            raise httpx.ReadTimeout("interrupted")

        with (patch.object(client.primary_client, "installed_chat_backups", return_value=[]) as lookup,
              patch.object(client.primary_client, "stream_text", partial),
              patch.object(client.primary_client, "generate_text", side_effect=httpx.ReadTimeout("unavailable"))):
            stream = client.stream_text(PROMPT)
            self.assertEqual(next(stream), "already spoken")
            with self.assertRaises(httpx.ReadTimeout):
                next(stream)
            lookup.assert_not_called()
            with self.assertRaises(ModelFallbackExhaustedError) as error:
                client.generate_text(PROMPT)
            self.assertEqual(len(error.exception.attempts), 1)
            lookup.assert_called_once()

    def test_manual_disabled_and_disallowed_retries_never_discover_extra_models(self):
        registry = ModelProviderRegistry.create_default()
        with (patch.object(OllamaModelClient, "installed_chat_backups") as discover,
              patch.object(OllamaModelClient, "generate_text", side_effect=[
                  TimeoutError(), ModelResponse(content="manual"), TimeoutError(), TimeoutError()])):
            profile = local_profile()
            manual = ModelProfileDefinition(**{**profile.model_dump(), "fallback_strategy": "manual",
                                               "fallback_models": [{"model": "chosen"}]})
            self.assertEqual(registry.resolve(manual).generate_text(PROMPT).content, "manual")
            with self.assertRaises(TimeoutError):
                registry.resolve(profile).generate_text(PROMPT)
            auto = local_profile(fallback_strategy="auto")
            auto.fallback_policy.retry_on = ["rate_limit"]
            with self.assertRaises(TimeoutError):
                registry.resolve(auto).generate_text(PROMPT)
            discover.assert_not_called()

    def test_camera_gpu_budget_is_temporary_and_scoped_to_the_local_runner(self):
        from app.llm.ollama import share_live_gpu

        profile = local_profile()
        client = OllamaModelClient(profile, LLMEnvironmentConfig())

        def layers(current):
            other = OllamaModelClient(current, LLMEnvironmentConfig())
            return other._payload(PROMPT, temperature=None, max_tokens=None, stream=False)["options"].get("num_gpu")

        with share_live_gpu(client.base_url, profile.model, 12):
            self.assertEqual(layers(profile), 12)
            self.assertEqual(layers(local_profile(parameters={"num_gpu": 0})), 0)
            self.assertIsNone(layers(local_profile(model="unrelated")))
            self.assertIsNone(layers(local_profile(base_url="http://localhost:11435")))
            with share_live_gpu(client.base_url, profile.model, 8):
                self.assertEqual(layers(profile), 8)
            self.assertEqual(layers(profile), 12)
        self.assertIsNone(layers(profile))
        self.assertNotIn("num_gpu", profile.parameters)

    async def test_voice_backup_retries_placement_before_cpu_only_for_matching_errors(self):
        for name, voice, settings, failures, devices in (
            ("replaced", True, {}, 1, [None, None]),
            ("twice", True, {}, 2, [None, None, 0]),
            ("typed", False, {}, 1, [None, 0]),
            ("cpu", True, {"cuda_recovery": "cpu"}, 1, [None, 0]),
            ("explicit", True, {"cuda_recovery": "retry"}, 1, [None, None]),
        ):
            profile = ModelProfileDefinition(
                name="Local voice", provider="ollama", model="main-" + name, base_url="http://localhost:11434",
                parameters={"voice_primary_timeout_seconds": 2, "cpu_fallback_on_cuda_error": False},
                fallback_strategy="manual", fallback_models=[{
                    "model": "backup-" + name, "parameters": {"cpu_fallback_on_cuda_error": True, **settings},
                }],
            )
            calls = []

            def respond(request):
                if request.url.path == "/api/ps":
                    return httpx.Response(200, json={"models": []})
                payload = json.loads(request.content)
                if payload["model"] == profile.model:
                    return httpx.Response(503)
                calls.append((payload, request.extensions["timeout"]["read"]))
                if len(calls) <= failures:
                    return httpx.Response(500, json=CUDA)
                return httpx.Response(200, json={"message": {"content": "OK"}})

            with self.subTest(name=name), serve(respond):
                client = ModelProviderRegistry.create_default().resolve(profile)
                options = {"primary_voice_timeout": client.local_voice_timeout()} if voice else {}
                reply = await client.agenerate_text(PROMPT, **options)
                self.assertEqual(reply.content, "OK")
                self.assertGreater(reply.provider_timing_ms["cuda_failed_attempt_ms"], 0)
                self.assertEqual([p["options"].get("num_gpu") for p, _ in calls], devices)
                for (before, budget), (after, left) in zip(calls, calls[1:]):
                    self.assertLess(left, budget)
                    self.assertEqual(before["messages"], after["messages"])
                    if "num_gpu" not in after["options"]:
                        self.assertEqual(before, after)

    async def test_voice_backup_stops_after_cpu_or_non_cuda_response(self):
        for label, second, expected in (
            ("exhausted", CUDA, 3),
            ("other", {"error": "a different error"}, 2),
            ("partial", {**CUDA, "message": {"content": "partial"}}, 2),
        ):
            client = OllamaModelClient(local_profile(model=label, parameters={}), LLMEnvironmentConfig())
            calls = []

            def respond(request):
                calls.append(json.loads(request.content))
                return httpx.Response(500, json=CUDA if len(calls) == 1 else second)

            with self.subTest(label=label), serve(respond), self.assertRaises(httpx.HTTPStatusError):
                await client.agenerate_text(PROMPT, voice_backup=True)
            self.assertEqual(len(calls), expected)
            self.assertEqual(calls[0], calls[1])
            if expected == 3:
                self.assertEqual(calls[-1]["options"]["num_gpu"], 0)

    async def test_stopping_or_timing_out_during_a_voice_retry_never_starts_cpu(self):
        for stop in (True, False):
            client = OllamaModelClient(local_profile(
                model="cancel-backup", parameters={"request_timeout_seconds": 5 if stop else 0.15},
            ), LLMEnvironmentConfig())
            retrying = asyncio.Event()
            calls = []

            async def respond(request):
                calls.append(request.content)
                if len(calls) == 1:
                    return httpx.Response(500, json=CUDA)
                retrying.set()
                await asyncio.Event().wait()

            with self.subTest(stop=stop), serve(respond):
                task = asyncio.create_task(client.agenerate_text(PROMPT, voice_backup=True))
                await asyncio.wait_for(retrying.wait(), 2)
                if stop:
                    task.cancel()
                with self.assertRaises(asyncio.CancelledError if stop else TimeoutError):
                    await task
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0], calls[1])

    async def test_capture_preserves_a_warm_backup_and_rechecks_before_sending_voice(self):
        profile = ModelProfileDefinition(
            name="Voice placement", model="switch-primary:27b", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 1, "num_ctx": 12288},
            fallback_strategy="manual", fallback_models=[{"model": "switch-backup:9b"}],
        )
        registry = ModelProviderRegistry.create_default()
        backup = {"name": "switch-backup:9b", "context_length": 12288, "size_vram": 1000}
        runners = [backup]
        posted = []

        def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": runners})
            payload = json.loads(request.content)
            posted.append(payload["model"])
            return httpx.Response(200, json={"message": {"content": "Checked."}})

        with serve(respond), patch.object(OllamaModelClient, "require_installed_model"):
            capture = registry.resolve(profile)
            capture.start_voice_preload()
            while capture.voice_preload_pending():
                await asyncio.sleep(0)
            self.assertEqual(capture.voice_preload_status(), "resident_backup_before_preload")
            self.assertFalse(posted)
            # Recognition and execution resolve clients separately.
            client = registry.resolve(profile)
            voice = {"primary_voice_timeout": client.local_voice_timeout()}
            answer = await client.agenerate_text(PROMPT, **voice)
            self.assertEqual(answer.usage["model_fallback"]["selection_reason"], "resident_backup_before_preload")
            self.assertIn("voice_selection_ms", answer.provider_timing_ms)
            self.assertNotIn("voice_failed_attempts_ms", answer.provider_timing_ms)
            self.assertEqual(posted, [backup["name"]])
            for rows in ([], [{**backup, "size_vram": 0}], [{**backup, "context_length": 8192}],
                         [backup, {**backup, "name": profile.model}]):
                runners[:] = rows
                reply = await client.agenerate_text(PROMPT, **voice)
                self.assertNotIn("model_fallback", reply.usage)
                self.assertEqual(posted[-1], profile.model)
            runners[:] = [backup]
            typed = await client.agenerate_text(PROMPT)
            self.assertNotIn("voice_selection_ms", typed.provider_timing_ms)
            self.assertEqual(posted[-1], profile.model)
            posted.clear()
            client.start_voice_preload(standby=True)
            while client.voice_preload_pending():
                await asyncio.sleep(0)
            self.assertEqual(client.voice_preload_status(), "resident_backup_after_preload")
            self.assertEqual(posted, [profile.model])

    async def test_primary_replaced_during_recognition_rechecks_all_backups_in_one_snapshot(self):
        profile = ModelProfileDefinition(
            name="Capture race", model="capture-race:27b", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 2, "num_ctx": 12288},
            fallback_strategy="manual", fallback_models=[
                {"model": "first:9b"}, {"model": "second:9b"}, {"model": "third:9b"},
            ],
        )
        registry = ModelProviderRegistry.create_default()
        primary = {"name": profile.model, "context_length": 12288, "size_vram": 1000}
        first, second, third = [{**primary, "name": t.model} for t in profile.fallback_models]
        runners = [primary]
        calls = []

        def respond(request):
            if request.url.path == "/api/ps":
                calls.append("placement")
                return httpx.Response(200, json={"models": runners})
            payload = json.loads(request.content)
            calls.append(payload["model"])
            self.assertEqual(payload["messages"][0]["content"], PROMPT[0].content)
            return httpx.Response(200, json={"message": {"content": "Checked."}})

        with serve(respond):
            capture = registry.resolve(profile)
            capture.start_voice_preload()
            while capture.voice_preload_pending():
                await asyncio.sleep(0)
            self.assertEqual(calls, ["placement"])
            # The preload cooldown is still active when the turn begins on a new client.
            runners[:] = [third, {**first, "size_vram": 0}, second]
            client = registry.resolve(profile)
            client.start_voice_preload()
            options = {"primary_voice_timeout": client.local_voice_timeout()}
            answer = await client.agenerate_text(PROMPT, **options)
            self.assertEqual(calls, ["placement", "placement", second["name"]])
            fallback = answer.usage["model_fallback"]
            self.assertEqual(fallback["selection_reason"], "resident_backup_after_preload")
            self.assertEqual(fallback["fallback_index"], 2)
            self.assertEqual(fallback["attempts"], [])
            # A resumed review follows its prior decision. A fresh turn prefers the primary.
            calls.clear()
            runners.append(primary)
            await client.agenerate_text(PROMPT, preferred_voice_fallback=fallback, **options)
            await client.agenerate_text(PROMPT, **options)
            runners[:] = [second]
            await client.agenerate_text(PROMPT)
            self.assertEqual(calls, [second["name"], "placement", profile.model, profile.model])

            calls.clear()
            for rows in ([{**second, "context_length": 4096}], [{"name": "unconfigured:1b"}], []):
                runners[:] = rows
                await client.agenerate_text(PROMPT, **options)
            self.assertEqual(calls, ["placement", profile.model] * 3)

    async def test_slow_transcription_and_voice_handoff_use_live_placement_after_cooldown(self):
        profile = ModelProfileDefinition(
            name="Slow capture", model="slow-capture:27b", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 2, "num_ctx": 12288},
            fallback_strategy="manual", fallback_models=[{"model": "slow-backup:9b"}],
        )
        calls = []
        active = profile.model

        def respond(request):
            if request.url.path == "/api/ps":
                calls.append("placement")
                return httpx.Response(200, json={"models": [{"name": active, "context_length": 12288, "size_vram": 1}]})
            calls.append(json.loads(request.content)["model"])
            return httpx.Response(200, json={"message": {"content": "OK"}})

        registry = ModelProviderRegistry.create_default()
        with serve(respond), patch("app.llm.ollama._VOICE_PRELOAD_RETRY_SECONDS", 0):
            client = registry.resolve(profile)
            client.start_voice_preload()
            while client.voice_preload_pending():
                await asyncio.sleep(0)
            active = "slow-backup:9b"
            answer = await client.agenerate_text(PROMPT, primary_voice_timeout=2)
            self.assertEqual(answer.usage["model_fallback"]["selection_reason"], "resident_backup_at_dispatch")
            self.assertEqual(calls, ["placement", "placement", active])
            calls.clear()
            disabled = profile.model_copy(update={"parameters": {**profile.parameters, "voice_preload": False}})
            await registry.resolve(disabled).agenerate_text(PROMPT, primary_voice_timeout=2)
            self.assertEqual(calls, [profile.model])

    async def test_busy_resident_primary_can_finish_without_loading_a_cold_backup(self):
        profile = ModelProfileDefinition(
            name="Queue", model="queue:primary", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 0.05, "request_timeout_seconds": 1, "num_ctx": 4096},
            fallback_strategy="manual", fallback_models=[
                {"model": "queue:backup", "parameters": {"request_timeout_seconds": 0.6}},
            ],
        )
        primary = {"name": profile.model, "context_length": 4096, "size_vram": 8000}
        backup = {**primary, "name": "queue:backup"}
        runners = [primary]
        requests = []

        async def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": runners})
            model = json.loads(request.content)["model"]
            requests.append((model, request.extensions["timeout"]["read"]))
            if model == profile.model:
                await asyncio.sleep(0.12)
            return httpx.Response(200, json={"message": {"content": model}})

        client = ModelProviderRegistry.create_default().resolve(profile)
        with serve(respond):
            voice = {"primary_voice_timeout": client.local_voice_timeout()}
            answer = await client.agenerate_text(PROMPT, **voice)
            self.assertEqual(answer.content, profile.model)
            self.assertEqual(requests, [(profile.model, 0.35)])
            self.assertGreater(answer.provider_timing_ms["voice_primary_grace_ms"], 0)
            # If a backup is ready, switching does not require a cold load.
            runners.append(backup)
            requests.clear()
            answer = await client.agenerate_text(PROMPT, **voice)
            self.assertEqual(answer.content, backup["name"])
            self.assertEqual(requests, [(profile.model, 0.05), (backup["name"], 0.6)])
            requests.clear()
            await client.agenerate_text(PROMPT)
            self.assertEqual(requests, [(profile.model, 1)])

    async def test_stalled_resident_runner_shares_deadline_with_first_backup(self):
        profile = ModelProfileDefinition(
            name="Stall", model="stall:primary", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 0.05, "request_timeout_seconds": 0.25},
            fallback_strategy="manual", fallback_models=[{"model": "stall:backup"}],
        )
        attempts = []

        async def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [{"name": profile.model, "size_vram": 8000}]})
            budget = request.extensions["timeout"]["read"]
            attempts.append((json.loads(request.content)["model"], budget))
            # Exercise real asyncio cancellation, but charge the exact requested
            # interval. Event loop timers can wake a clock tick early on Windows.
            clock.perf_counter.return_value += budget
            await asyncio.Event().wait()

        client = ModelProviderRegistry.create_default().resolve(profile)
        with serve(respond), patch("app.llm.fallback.time") as clock, self.assertRaises(ModelFallbackExhaustedError) as caught:
            clock.perf_counter.return_value = 0.0
            await asyncio.wait_for(client.agenerate_text(PROMPT, primary_voice_timeout=0.05), 1)
        self.assertEqual([model for model, _ in attempts], [profile.model, "stall:backup"])
        self.assertAlmostEqual(attempts[0][1], 0.175)
        self.assertAlmostEqual(attempts[1][1], 0.125)
        self.assertEqual([a["category"] for a in caught.exception.attempts], ["timeout", "timeout"])

    async def test_plain_local_voice_does_not_load_a_ca_bundle_inside_the_placement_deadline(self):
        def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            return httpx.Response(200, json={"message": {"content": "OK"}})

        for url in ("http://localhost:11434", "https://localhost:11434", "http://ollama.example.org"):
            profile = local_profile(base_url=url, parameters={"system_one_router": True})
            client = OllamaModelClient(profile, LLMEnvironmentConfig())
            tags = httpx.Response(200, request=httpx.Request("GET", url + "/api/tags"),
                                  json={"models": [{"name": profile.model, "size": 1, "details": {"format": "gguf"}}]})
            with serve(respond) as factory, patch("app.llm.ollama.httpx.get", return_value=tags) as get:
                if client.local_inference_configured:
                    client.require_installed_model()
                    await client.local_model_capabilities()
                    await client.ascore_system_one(state={}, questions={})
                    await client.resident_voice_gpus(())
                await client.agenerate_text(PROMPT)
                for call in [*get.call_args_list, *factory.call_args_list]:
                    verification = call.kwargs.get("verify", True)
                    if url == "http://localhost:11434":
                        self.assertIsInstance(verification, ssl.SSLContext)
                        self.assertEqual(verification.verify_mode, ssl.CERT_REQUIRED)
                        self.assertTrue(verification.check_hostname)
                        self.assertEqual(verification.cert_store_stats()["x509_ca"], 0)
                    else:
                        self.assertIs(verification, True)

    async def test_voice_placement_probe_is_bounded_and_stop_prevents_inference(self):
        profile = ModelProfileDefinition(
            name="Slow listing", model="slow-list:27b", provider="ollama", base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 1}, fallback_strategy="manual",
            fallback_models=[{"model": "first:9b"}, {"model": "second:9b"}],
        )
        client = ModelProviderRegistry.create_default().resolve(profile)
        started = asyncio.Event()
        calls = []

        async def respond(request):
            if request.url.path == "/api/ps":
                calls.append("placement")
                started.set()
                await asyncio.Event().wait()
            calls.append(json.loads(request.content)["model"])
            return httpx.Response(200, json={"message": {"content": "OK"}})

        with serve(respond):
            task = asyncio.create_task(client.agenerate_text(PROMPT, primary_voice_timeout=1))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(calls, ["placement"])
            calls.clear()
            answer = await asyncio.wait_for(client.agenerate_text(PROMPT, primary_voice_timeout=1), 2)
            self.assertEqual(answer.content, "OK")
            self.assertEqual(calls, ["placement", profile.model])

    async def test_preload_wait_is_separate_from_provider_load_and_inference(self):
        client = OllamaModelClient(local_profile(model="timed-preload:27b"), LLMEnvironmentConfig())
        preparing = asyncio.Event()
        release = asyncio.Event()

        async def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            if not json.loads(request.content)["messages"]:
                preparing.set()
                await release.wait()
            return httpx.Response(200, json={"message": {"content": "OK"}, "load_duration": 2000000,
                                            "prompt_eval_duration": 3000000, "eval_duration": 4000000})

        with serve(respond), patch.object(client, "require_installed_model"):
            client.start_voice_preload()
            await asyncio.wait_for(preparing.wait(), 2)
            request = asyncio.create_task(client.agenerate_text(PROMPT))
            await asyncio.sleep(0.02)
            release.set()
            timing = (await request).provider_timing_ms
        self.assertGreater(timing["voice_preload_wait_ms"], 0)
        self.assertEqual(timing["provider_load_ms"], 2)
        self.assertEqual(timing["provider_prompt_eval_ms"], 3)
        self.assertEqual(timing["provider_eval_ms"], 4)

    async def test_capped_reasoning_only_changes_the_empty_retry_and_preserves_review(self):
        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.model_profile_repo.save(local_profile(max_tokens=64))
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main Agent", agent_instructions="Use the requested tool.", model_profile_id="recovery",
        ))
        service = ConversationService(context)
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        calls = []

        def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [{"name": "local-recovery:27b", "context_length": 12288}]})
            calls.append(json.loads(request.content))
            if len(calls) in (1, 3):
                return httpx.Response(200, json={"done_reason": "length", "eval_count": 64,
                                                 "message": {"content": "", "thinking": "private fixture"}})
            if len(calls) == 2:
                return httpx.Response(200, json={"message": {"tool_calls": [
                    {"function": {"name": "run_command", "arguments": {"command": "echo 417"}}},
                ]}})
            if len(calls) == 5:
                return httpx.Response(200, json={"done_reason": "stop", "message": {"content": ""}})
            return httpx.Response(200, json={"message": {"content": "417"}})

        with serve(respond):
            turn = await service.post_message(chat.id, {"role": "user", "message_type": "user_text",
                                                        "plain_text": "Run echo 417 and return only the number.",
                                                        "metadata": {"input_modality": "voice"}})
            self.assertEqual([call["think"] for call in calls], [True, False])
            self.assertEqual(calls[0]["tools"], calls[1]["tools"])
            tasks = BackgroundTasks()
            await service.approve_request(turn["approval_request"]["id"], actor_user_id="owner",
                                          reason="Reviewed fixture", background_tasks=tasks)
            await tasks()
            self.assertEqual([call["think"] for call in calls], [True, False, True, False])
            rows = (await service.list_messages(chat.id))["items"]
            self.assertEqual(rows[-1]["plain_text"], "417")
            self.assertEqual(sum(r["message_type"] == "tool_result" for r in rows), 1)
            await service.post_message(chat.id, {"role": "user", "message_type": "user_text",
                                                 "plain_text": "Repeat the number."})
        self.assertEqual([call["think"] for call in calls[4:]], [True, True])
        self.assertTrue(all(call["options"]["num_predict"] == 64 for call in calls))
        self.assertNotIn("private fixture", json.dumps(calls))

    async def test_approved_command_and_receipt_run_once_when_the_summary_runner_exits(self):
        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", OllamaModelClient)
        await context.model_profile_repo.save(local_profile())
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main Agent", agent_instructions="Report the saved total.", model_profile_id="recovery",
        ))
        service = ConversationService(context)
        await context.user_repo.save(UserDefinition(id="owner", email="owner@example.test"))
        chat = await service.create_conversation({"created_by_user_id": "owner"})
        attempts = []

        def respond(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [{"name": "local-recovery:27b", "context_length": 12288}]})
            self.assertEqual(request.url.path, "/api/chat")
            attempts.append(request.content)
            if len(attempts) == 1:
                return httpx.Response(200, json={"message": {"tool_calls": [
                    {"function": {"name": "run_command", "arguments": {"command": "echo 417"}}},
                ]}})
            if len(attempts) == 2:
                return httpx.Response(500, json=CUDA)
            return httpx.Response(200, json={"message": {"content": "417"}})

        with serve(respond):
            turn = await service.post_message(chat.id, {"role": "user", "message_type": "user_text",
                                                        "plain_text": "Run echo 417 and return only the number."})
            tasks = BackgroundTasks()
            await service.approve_request(turn["approval_request"]["id"], actor_user_id="owner",
                                          reason="Reviewed fixture", background_tasks=tasks)
            await tasks()
        self.assertEqual(len(attempts), 3)
        self.assertEqual(attempts[1], attempts[2])
        retry = json.loads(attempts[2])
        self.assertNotIn("num_gpu", retry["options"])
        self.assertTrue(retry["think"])
        [tool] = [m for m in retry["messages"] if m["role"] == "tool"]
        self.assertEqual(json.loads(tool["content"])["stdout"].strip(), "417")
        self.assertEqual(len((await service.list_approval_requests(chat.id))["items"]), 1)
        rows = (await service.list_messages(chat.id))["items"]
        self.assertEqual([r["message_type"] for r in rows if r["message_type"] in {"tool_call", "tool_result"}],
                         ["tool_call", "tool_result"])
        self.assertEqual(rows[-1]["plain_text"], "417")

    async def test_local_runner_exit_replays_only_inference_with_the_saved_receipt(self):
        client = OllamaModelClient(local_profile(parameters={"request_timeout_seconds": 30}), LLMEnvironmentConfig())
        transcript = PROMPT + [ModelMessage(role="tool", name="run_command", tool_call_id="approved",
                                            content='{"stdout":"417","exit_code":0}')]
        attempts = []

        def reply(request):
            attempts.append(request)
            if len(attempts) == 1:
                return httpx.Response(500, json=RUNNER_EXIT)
            return httpx.Response(200, json={"message": {"content": "417"}})

        with serve(reply):
            result = await client.agenerate_text(transcript)
        self.assertEqual(result.content, "417")
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0].content, attempts[1].content)
        self.assertIn(b"417", attempts[1].content)
        self.assertLess(attempts[1].extensions["timeout"]["read"], 30)
        self.assertGreater(result.provider_timing_ms["runner_failed_attempt_ms"], 0)
        self.assertNotIn("cuda_failed_attempt_ms", result.provider_timing_ms)

    async def test_runner_exit_never_chains_retries_or_consumes_voice_backup_budget(self):
        client = OllamaModelClient(local_profile(parameters={}), LLMEnvironmentConfig())
        for second in (RUNNER_EXIT, RUNNER_STOPPED, CUDA):
            attempts = []

            def fail(request):
                attempts.append(request)
                return httpx.Response(500, json=RUNNER_EXIT if len(attempts) == 1 else second)

            with serve(fail):
                with self.assertRaises(httpx.HTTPStatusError):
                    await client.agenerate_text(PROMPT)
                self.assertEqual(len(attempts), 2)
                attempts.clear()
                with self.assertRaises(httpx.HTTPStatusError):
                    await client.agenerate_text(PROMPT, primary_voice_timeout=1)
                self.assertEqual(len(attempts), 1)

    def test_sync_runner_exit_retries_in_place_on_cpu(self):
        client = OllamaModelClient(local_profile(parameters={"num_gpu": 0}), LLMEnvironmentConfig())
        request = httpx.Request("POST", client.base_url + "/api/chat")
        responses = [
            httpx.Response(500, json=RUNNER_STOPPED, request=request),
            httpx.Response(200, json={"message": {"content": "417"}}, request=request),
        ]
        with patch("app.llm.ollama.httpx.post", side_effect=responses) as post:
            result = client.generate_text(PROMPT)
        first, second = post.call_args_list
        self.assertEqual(first.kwargs["json"], second.kwargs["json"])
        self.assertEqual(second.kwargs["json"]["options"]["num_gpu"], 0)
        self.assertGreater(result.provider_timing_ms["runner_failed_attempt_ms"], 0)

    async def test_retry_is_bounded_and_respects_the_voice_backup_deadline(self):
        client = OllamaModelClient(local_profile(), LLMEnvironmentConfig())
        attempts = []

        def fail(request):
            attempts.append(request)
            return httpx.Response(500, json=CUDA)

        with serve(fail):
            with self.assertRaises(httpx.HTTPStatusError):
                await client.agenerate_text(PROMPT)
            self.assertEqual(len(attempts), 2)
            self.assertEqual(attempts[0].content, attempts[1].content)
            self.assertLess(attempts[1].extensions["timeout"]["read"], 30)
            with self.assertRaises(httpx.HTTPStatusError):
                await client.agenerate_text(PROMPT, primary_voice_timeout=1)
            self.assertEqual(len(attempts), 3)

    async def test_stop_cancels_the_second_request(self):
        client = OllamaModelClient(local_profile(), LLMEnvironmentConfig())
        retrying = asyncio.Event()
        attempts = []

        async def fail(request):
            attempts.append(request)
            if len(attempts) == 1:
                return httpx.Response(500, json=CUDA)
            retrying.set()
            await asyncio.Event().wait()

        with serve(fail):
            task = asyncio.create_task(client.agenerate_text(PROMPT))
            await asyncio.wait_for(retrying.wait(), timeout=3)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(len(attempts), 2)

    async def test_preload_and_photos_do_not_spend_the_retry(self):
        for index, failure in enumerate((CUDA, RUNNER_EXIT, RUNNER_STOPPED)):
            with self.subTest(failure=failure):
                await self._check_preload_and_photos(index, failure)

    async def _check_preload_and_photos(self, index, failure):
        client = OllamaModelClient(local_profile(model=f"preload-fixture-{index}", supports_vision=True),
                                   LLMEnvironmentConfig())
        attempts = []

        def respond(request):
            attempts.append(json.loads(request.content))
            if len(attempts) == 2:
                return httpx.Response(200, json={"message": {"content": "ready"}})
            return httpx.Response(500, json=failure)

        with serve(respond), patch.object(client, "require_installed_model"), patch.object(
            client, "require_installed_vision_model",
        ):
            client.start_voice_preload(standby=True)
            self.assertEqual((await client.agenerate_text(PROMPT)).content, "ready")
            with self.assertRaises(httpx.HTTPStatusError):
                await client.agenerate_text([ModelMessage(role="user", content=[
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,YQ=="}},
                ])])
        self.assertEqual(len(attempts), 3)
        self.assertEqual(attempts[0]["messages"][0]["content"], "Ready?")
        self.assertEqual(attempts[1]["messages"][0]["content"], "Read the total.")
        self.assertEqual(attempts[2]["messages"][0]["images"], ["YQ=="])

    def test_sync_retry_keeps_device_and_reports_time_spent_before_retry(self):
        client = OllamaModelClient(local_profile(), LLMEnvironmentConfig())
        req = httpx.Request("POST", client.base_url + "/api/chat")
        with patch("app.llm.ollama.httpx.post", side_effect=[
            httpx.Response(500, json=CUDA, request=req),
            httpx.Response(200, json={"message": {"content": "ready"}}, request=req),
        ]) as post:
            result = client.generate_text(PROMPT)
        first, second = post.call_args_list
        self.assertEqual(first.kwargs["json"], second.kwargs["json"])
        self.assertEqual(result.content, "ready")
        self.assertGreater(result.provider_timing_ms["cuda_failed_attempt_ms"], 0)
        self.assertLess(second.kwargs["timeout"], first.kwargs["timeout"])

    def test_no_retries_outside_local_text_or_after_output_or_budget(self):
        profile = local_profile()
        for variant, body, status in (
            (local_profile(base_url="https://ollama.example.test"), RUNNER_EXIT, 500),
            (local_profile(model="example:cloud"), RUNNER_EXIT, 500),
            (local_profile(fallback_policy=profile.fallback_policy.model_copy(update={"retry_on": []})), RUNNER_EXIT, 500),
            (profile, {**RUNNER_EXIT, "message": {"content": "partial"}}, 500),
            (profile, {"error": "unexpected EOF"}, 500),
            (profile, {"error": "template error: model runner has unexpectedly stopped"}, 500),
            (profile, RUNNER_EXIT, 503),
            (local_profile(base_url="https://ollama.example.test"), CUDA, 500),
            (local_profile(model="example:cloud"), CUDA, 500),
            (local_profile(parameters={"cuda_recovery": "retry", "num_gpu": 0}), CUDA, 500),
            (local_profile(fallback_policy=profile.fallback_policy.model_copy(update={"retry_on": []})), CUDA, 500),
            (profile, {**CUDA, "message": {"content": "partial"}}, 500),
            (profile, {"error": "unrelated failure"}, 500),
            (profile, CUDA, 429),
        ):
            client = OllamaModelClient(variant, LLMEnvironmentConfig())
            req = httpx.Request("POST", client.base_url + "/api/chat")
            with self.subTest(body=body, status=status), patch(
                "app.llm.ollama.httpx.post", return_value=httpx.Response(status, json=body, request=req),
            ) as post, self.assertRaises(httpx.HTTPStatusError):
                client.generate_text(PROMPT)
            post.assert_called_once()
        with patch("app.llm.ollama.time.perf_counter", side_effect=[0, 31]), patch(
            "app.llm.ollama.httpx.post", return_value=httpx.Response(500, json=CUDA, request=req),
        ) as post, self.assertRaises(httpx.HTTPStatusError):
            client.generate_text(PROMPT)
        post.assert_called_once()
