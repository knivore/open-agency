import asyncio
import json
import unittest
from unittest.mock import patch

import httpx
from starlette.background import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import ModelProfileDefinition, UserDefinition
from app.llm.base import ModelMessage
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig, ModelProviderRegistry
from app.services.conversations.core import ConversationService
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService


CUDA = {"error": "an error was encountered while running the model: CUDA error\n"
                 "CUDA error: an illegal instruction was encountered"}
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
        client = OllamaModelClient(local_profile(model="preload-fixture", supports_vision=True), LLMEnvironmentConfig())
        attempts = []

        def respond(request):
            attempts.append(json.loads(request.content))
            if len(attempts) == 2:
                return httpx.Response(200, json={"message": {"content": "ready"}})
            return httpx.Response(500, json=CUDA)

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
