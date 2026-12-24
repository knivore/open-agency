from __future__ import annotations

import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from openai import BadRequestError

from app.domain import ModelProfileDefinition
from app.core.outbound_http import validate_model_provider_url
from app.llm.fallback import FallbackModelClient, ModelFallbackExhaustedError
from app.llm.base import ModelMessage, ModelResponse, ModelToolCall
from app.llm.azure import AzureOpenAIModelClient
from app.llm.ollama import OllamaModelClient
from app.llm.openai_codex import OpenAICodexModelClient
from app.llm.openai_compatible import OpenAICompatibleModelClient
from app.llm.openai_helpers import sanitize_openai_message_name
from app.llm.openrouter import DEFAULT_OPENROUTER_BASE_URL, OpenRouterModelClient
from app.llm.registry import LLMEnvironmentConfig, ModelProviderRegistry
from app.services.conversation_turn_control import SCHEDULED_INFERENCE


class FakeModelClient:
    provider_key = "fake"

    def __init__(self, profile: ModelProfileDefinition, env: LLMEnvironmentConfig):
        self.profile = profile
        self.env = env

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(
            content="ok",
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1.0,
        )

    def generate_structured(self, messages, *, schema, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(
            content={"ok": True},
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1.0,
        )

    def stream_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        yield "a"
        yield "b"

    def count_tokens(self, messages, **kwargs):
        return 42

    def health_check(self):
        return {"ok": True}


class SwitchingModelClient(FakeModelClient):
    calls: list[str] = []

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        self.__class__.calls.append(self.profile.model)
        if self.profile.model == "primary-model":
            raise TimeoutError("model request timed out")
        return ModelResponse(
            content=f"ok:{self.profile.model}",
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=1.0,
        )


class AlwaysFailingModelClient(FakeModelClient):
    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        raise TimeoutError(f"{self.profile.model} timed out")


class ModelProviderRegistryTests(unittest.TestCase):
    def test_official_model_provider_rejects_plaintext_http(self):
        with self.assertRaisesRegex(ValueError, "requires HTTPS"):
            validate_model_provider_url(
                "http://api.openai.com/v1",
                provider_key="openai",
                allowed_custom_hosts=set(),
            )

    def test_standard_local_ollama_endpoint_does_not_require_a_custom_host(self):
        for url in ("http://localhost:11434", "http://127.0.0.1:11434/"):
            with self.subTest(url=url):
                self.assertEqual(validate_model_provider_url(
                    url, provider_key="ollama", allowed_custom_hosts=set(),
                ).port, 11434)

    def test_custom_ollama_endpoints_and_other_providers_keep_the_host_allowlist(self):
        for provider, url in (
            ("ollama", "http://localhost:8080"),
            ("ollama", "http://localhost:11434/custom"),
            ("ollama", "http://localhost:11434?target=custom"),
            ("ollama", "http://localhost:11434?"),
            ("ollama", "http://127.0.0.2:11434"),
            ("ollama", "http://localhost.example.test:11434"),
            ("openai_compatible", "http://localhost:11434"),
        ):
            with self.subTest(provider=provider, url=url), self.assertRaisesRegex(ValueError, "not allowlisted"):
                validate_model_provider_url(url, provider_key=provider, allowed_custom_hosts=set())
        with self.assertRaisesRegex(ValueError, "without user information"):
            validate_model_provider_url(
                "http://user:password@localhost:11434", provider_key="ollama", allowed_custom_hosts=set(),
            )
        self.assertEqual(validate_model_provider_url(
            "http://localhost:8080", provider_key="ollama", allowed_custom_hosts={"localhost"},
        ).port, 8080)

    @patch("app.llm.openai_compatible.OpenAI")
    def test_custom_compatible_endpoint_does_not_inherit_local_gateway_key(self, openai_cls):
        profile = ModelProfileDefinition(
            name="Custom Compatible",
            provider="openai_compatible",
            model="custom-model",
            base_url="https://custom-provider.example/v1",
        )
        client = OpenAICompatibleModelClient(
            profile,
            LLMEnvironmentConfig(
                local_openai_base_url="http://localhost:11434/v1",
                local_openai_api_key="local-gateway-secret",
            ),
        )

        self.assertEqual(client.api_key, "not-required")
        openai_cls.assert_called_once_with(
            base_url="https://custom-provider.example/v1",
            api_key="not-required",
        )

    def test_sanitize_openai_message_name_strips_invalid_punctuation(self):
        self.assertEqual(sanitize_openai_message_name("Coder Agent"), "Coder_Agent")
        self.assertEqual(sanitize_openai_message_name(" tool/result "), "tool_result")
        self.assertIsNone(sanitize_openai_message_name("   "))

    def test_openai_compatible_serializes_assistant_tool_calls(self):
        profile = ModelProfileDefinition(
            name="OpenAI Compatible",
            provider="openai_compatible",
            model="local-model",
            base_url="http://localhost:1234/v1",
        )
        client = OpenAICompatibleModelClient(profile, LLMEnvironmentConfig(local_openai_api_key="abc"))

        payload = client._to_openai_messages(
            [
                ModelMessage(role="user", content="List tools"),
                ModelMessage(
                    role="assistant",
                    content=None,
                    tool_calls=[ModelToolCall(id="call-1", name="ListTools", arguments={"limit": 5})],
                ),
                ModelMessage(role="tool", content='{"ok":true}', name="ListTools", tool_call_id="call-1"),
            ]
        )

        self.assertEqual(payload[1]["role"], "assistant")
        self.assertEqual(
            payload[1]["tool_calls"],
            [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "ListTools", "arguments": "{\"limit\": 5}"},
                }
            ],
        )
        self.assertEqual(payload[2]["tool_call_id"], "call-1")

    def test_openai_clients_sanitize_message_names(self):
        profile = ModelProfileDefinition(
            name="OpenAI Compatible",
            provider="openai_compatible",
            model="local-model",
            base_url="http://localhost:1234/v1",
        )
        messages = [ModelMessage(role="assistant", content="ok", name="Coder Agent")]

        compatible = OpenAICompatibleModelClient(profile, LLMEnvironmentConfig(local_openai_api_key="abc"))
        azure = AzureOpenAIModelClient(
            profile,
            LLMEnvironmentConfig(local_openai_api_key="abc", openai_api_key="abc")
        )
        codex = OpenAICodexModelClient(profile, LLMEnvironmentConfig(local_openai_api_key="abc"))

        self.assertEqual(compatible._to_openai_messages(messages)[0]["name"], "Coder_Agent")
        self.assertEqual(azure._to_openai_messages(messages)[0]["name"], "Coder_Agent")
        self.assertEqual(codex._to_openai_messages(messages)[0]["name"], "Coder_Agent")

        tool_payload = compatible._to_openai_messages(
            [
                ModelMessage(
                    role="assistant",
                    content=None,
                    tool_calls=[ModelToolCall(id="call-1", name="tool/result", arguments={})],
                )
            ]
        )
        self.assertEqual(tool_payload[0]["tool_calls"][0]["function"]["name"], "tool_result")

    def test_registry_register_and_resolve_custom_provider(self):
        registry = ModelProviderRegistry(
            env_config=LLMEnvironmentConfig(local_openai_base_url="http://localhost:1234/v1")
        )
        registry.register("fake", lambda profile, env: FakeModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Fake Profile",
            provider="fake",
            model="fake-model",
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, FakeModelClient)
        self.assertEqual(client.profile.model, "fake-model")

    def test_registry_wraps_manual_fallback_models(self):
        registry = ModelProviderRegistry()
        registry.register("switch", lambda profile, env: SwitchingModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Primary",
            provider="switch",
            model="primary-model",
            fallback_strategy="manual",
            fallback_models=[{"model": "backup-model"}],
        )

        client = registry.resolve(profile)
        result = client.generate_text([ModelMessage(role="user", content="hello")])

        self.assertIsInstance(client, FallbackModelClient)
        self.assertEqual(result.content, "ok:backup-model")
        self.assertEqual(result.model, "backup-model")
        self.assertEqual(result.usage["model_fallback"]["primary_model"], "primary-model")
        self.assertEqual(result.usage["model_fallback"]["attempts"][0]["model"], "primary-model")

    def test_registry_raises_exhausted_error_with_attempts_when_all_fallbacks_fail(self):
        registry = ModelProviderRegistry()
        registry.register("fail", lambda profile, env: AlwaysFailingModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Primary",
            provider="fail",
            model="primary-model",
            fallback_strategy="manual",
            fallback_models=[{"model": "backup-model"}],
        )

        client = registry.resolve(profile)

        with self.assertRaises(ModelFallbackExhaustedError) as raised:
            client.generate_text([ModelMessage(role="user", content="hello")])

        self.assertEqual([attempt["model"] for attempt in raised.exception.attempts], ["primary-model", "backup-model"])

    def test_registry_respects_retry_policy_when_primary_error_is_excluded(self):
        registry = ModelProviderRegistry()
        registry.register("fail", lambda profile, env: AlwaysFailingModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Primary",
            provider="fail",
            model="primary-model",
            fallback_strategy="manual",
            fallback_policy={"retry_on": ["rate_limit"]},
            fallback_models=[{"model": "backup-model"}],
        )

        client = registry.resolve(profile)

        with self.assertRaises(TimeoutError):
            client.generate_text([ModelMessage(role="user", content="hello")])

    def test_registry_filters_cross_provider_backups_when_policy_requires_same_provider(self):
        registry = ModelProviderRegistry()
        registry.register("fake", lambda profile, env: FakeModelClient(profile, env))
        registry.register("other", lambda profile, env: FakeModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Primary",
            provider="fake",
            model="primary-model",
            fallback_strategy="manual",
            fallback_policy={"same_provider_only": True},
            fallback_models=[
                {"provider": "other", "model": "other-backup"},
                {"provider": "fake", "model": "same-provider-backup"},
            ],
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, FallbackModelClient)
        self.assertEqual([fallback.model for fallback in client.fallback_profiles], ["same-provider-backup"])

    def test_registry_respects_disabled_fallback_strategy(self):
        registry = ModelProviderRegistry()
        registry.register("switch", lambda profile, env: SwitchingModelClient(profile, env))
        profile = ModelProfileDefinition(
            name="Primary",
            provider="switch",
            model="primary-model",
            fallback_strategy="disabled",
            fallback_models=[{"model": "backup-model"}],
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, SwitchingModelClient)

    def test_unconfigured_provider_does_not_guess_a_backup_from_the_model_name(self):
        registry = ModelProviderRegistry()
        registry.register("openai", FakeModelClient)
        for model in ("gpt-4o", "renamed/vision:custom"):
            profile = ModelProfileDefinition(name="Vision", provider="openai", model=model, supports_vision=True)
            self.assertIsInstance(registry.resolve(profile), FakeModelClient)

    def test_explicit_capabilities_win_for_both_known_and_unfamiliar_names(self):
        registry = ModelProviderRegistry()
        registry.register("openai", FakeModelClient)
        profile = ModelProfileDefinition(
            name="Vision", provider="openai", model="primary", supports_vision=True,
            fallback_models=[
                {"model": name, "supports_vision": vision, "supports_tools": True, "supports_streaming": True}
                for name, vision in [("gpt-4o-mini", False), ("gpt-5-mini", True),
                                     ("new-name", True), ("old-name", False)]
            ],
        )
        client = registry.resolve(profile)
        self.assertEqual([p.model for p in client.fallback_profiles], ["gpt-5-mini", "new-name"])

    def test_chat_options_depend_on_capabilities_and_rejection_not_name(self):
        for adapter in (OpenAICompatibleModelClient, OpenAICodexModelClient):
            for model in ("gpt-5-alias", "publisher/unknown"):
                with self.subTest(adapter=adapter.__name__, model=model):
                    profile = ModelProfileDefinition(name="Chat", provider=adapter.provider_key, model=model,
                                                     temperature=0.3, parameters={"auth_mode": "api"})
                    client = adapter(profile, LLMEnvironmentConfig(openai_api_key="test"))
                    options = client._chat_options(temperature=0, max_tokens=64, stream=True, tools=[{"type": "function"}])
                    self.assertEqual(options["temperature"], 0)
                    client.client = MagicMock()
                    create = client.client.chat.completions.create
                    response = httpx.Response(400, request=httpx.Request("POST", "https://example.test/chat"))
                    rejected = BadRequestError("rejected", response=response,
                                               body={"param": "temperature", "code": "unsupported_value"})
                    create.side_effect = [rejected, "stream"]
                    self.assertEqual(client._create_chat_completion(**options), "stream")
                    self.assertEqual(create.call_count, 2)
                    self.assertEqual(create.call_args_list[0].kwargs, options)
                    self.assertEqual(create.call_args.kwargs, {k: v for k, v in options.items() if k != "temperature"})
                    profile.parameters["supports_temperature"] = False
                    self.assertNotIn("temperature", client._chat_options(temperature=0, max_tokens=None, stream=False))
                    create.reset_mock()
                    create.side_effect = BadRequestError("rejected", response=response,
                                                         body={"param": "tools", "code": "unsupported_parameter"})
                    with self.assertRaises(BadRequestError):
                        client._create_chat_completion(**options)
                    create.assert_called_once()

    def test_registry_uses_openai_compatible_for_local_base_url(self):
        registry = ModelProviderRegistry.create_default(
            env_config=LLMEnvironmentConfig(local_openai_base_url="http://localhost:1234/v1")
        )
        profile = ModelProfileDefinition(
            name="Local Profile",
            provider="openai",
            model="local-model",
            base_url="http://localhost:1234/v1",
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, OpenAICompatibleModelClient)
        self.assertEqual(client.base_url, "http://localhost:1234/v1")

    def test_registry_routes_deepseek_through_openai_compatible_defaults(self):
        registry = ModelProviderRegistry.create_default(
            env_config=LLMEnvironmentConfig(deepseek_api_key="deepseek-env-key")
        )
        profile = ModelProfileDefinition(
            name="DeepSeek",
            provider="deepseek",
            model="deepseek-v4-flash",
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, OpenAICompatibleModelClient)
        self.assertEqual(client.base_url, "https://api.deepseek.com")
        self.assertEqual(client.api_key, "deepseek-env-key")

    def test_registry_routes_qwen_through_openai_compatible_defaults(self):
        registry = ModelProviderRegistry.create_default(
            env_config=LLMEnvironmentConfig(qwen_api_key="qwen-env-key")
        )
        profile = ModelProfileDefinition(
            name="Qwen",
            provider="qwen",
            model="qwen-plus",
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, OpenAICompatibleModelClient)
        self.assertEqual(
            client.base_url,
            "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        )
        self.assertEqual(client.api_key, "qwen-env-key")

    def test_registry_routes_openrouter_through_registered_adapter(self):
        registry = ModelProviderRegistry.create_default(
            env_config=LLMEnvironmentConfig(openrouter_api_key="openrouter-env-key")
        )
        profile = ModelProfileDefinition(
            name="OpenRouter",
            provider="openrouter",
            model="openai/gpt-4o-mini",
        )

        client = registry.resolve(profile)

        self.assertIsInstance(client, OpenRouterModelClient)
        self.assertEqual(client.base_url, DEFAULT_OPENROUTER_BASE_URL)
        self.assertEqual(client.api_key, "openrouter-env-key")

    @patch("app.llm.openrouter.OpenAI")
    def test_openrouter_client_includes_route_and_provider_preferences(self, openai_cls):
        openai_cls.return_value = MagicMock()
        profile = ModelProfileDefinition(
            name="OpenRouter",
            provider="openrouter",
            model="openai/gpt-4o-mini",
            parameters={
                "route_models": ["anthropic/claude-3.5-sonnet"],
                "provider_sort": "latency",
                "allow_fallbacks": False,
                "max_price": {"prompt": "0.50", "completion": "1.50"},
            },
        )
        client = OpenRouterModelClient(
            profile,
            LLMEnvironmentConfig(
                openrouter_api_key="openrouter-env-key",
                openrouter_site_url="https://agency.example",
                openrouter_app_name="Agency",
            ),
        )

        options = client._chat_options(
            temperature=None,
            max_tokens=None,
            stream=False,
        )

        self.assertEqual(
            options["models"],
            ["openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet"],
        )
        self.assertEqual(
            options["provider"],
            {"sort": "latency", "allow_fallbacks": False},
        )
        self.assertEqual(options["max_price"], {"prompt": "0.50", "completion": "1.50"})
        self.assertEqual(
            options["extra_headers"],
            {
                "HTTP-Referer": "https://agency.example",
                "X-OpenRouter-Title": "Agency",
            },
        )

    @patch("app.llm.openai_compatible.OpenAI")
    def test_openai_compatible_generate_text_uses_profile_fields(self, openai_cls):
        message = MagicMock()
        message.content = "hello"
        message.tool_calls = None
        response = MagicMock()
        response.choices = [MagicMock(message=message)]
        response.usage = MagicMock()
        response.usage.model_dump.return_value = {"prompt_tokens": 10, "completion_tokens": 5}

        client_instance = MagicMock()
        client_instance.chat.completions.create.return_value = response
        openai_cls.return_value = client_instance

        profile = ModelProfileDefinition(
            name="OpenAI Compatible",
            provider="openai_compatible",
            model="gpt-test",
            base_url="http://localhost:11434/v1",
            temperature=0.2,
            max_tokens=123,
        )
        client = OpenAICompatibleModelClient(profile, LLMEnvironmentConfig(local_openai_api_key="abc"))

        result = client.generate_text([ModelMessage(role="user", content="hello")])

        self.assertEqual(result.content, "hello")
        self.assertEqual(result.provider, "openai_compatible")
        self.assertEqual(result.model, "gpt-test")
        client_instance.chat.completions.create.assert_called_once()

    @patch("app.llm.openai_compatible.OpenAI")
    def test_openai_compatible_omits_unset_optional_chat_options(self, openai_cls):
        message = MagicMock()
        message.content = "hello"
        response = MagicMock()
        response.choices = [MagicMock(message=message)]
        response.usage = None

        client_instance = MagicMock()
        client_instance.chat.completions.create.return_value = response
        openai_cls.return_value = client_instance

        profile = ModelProfileDefinition(
            name="OpenAI Compatible",
            provider="openai",
            model="gpt-test",
            base_url="https://api.openai.com/v1",
            temperature=None,
            max_tokens=None,
        )
        client = OpenAICompatibleModelClient(profile, LLMEnvironmentConfig(openai_api_key="abc"))

        client.generate_text([ModelMessage(role="user", content="hello")])

        call_kwargs = client_instance.chat.completions.create.call_args.kwargs
        self.assertNotIn("temperature", call_kwargs)
        self.assertNotIn("max_tokens", call_kwargs)

    @patch("app.llm.openai_compatible.OpenAI")
    def test_openai_compatible_stream_assembles_fragmented_tool_calls(self, openai_cls):
        usage = SimpleNamespace(
            model_dump=lambda: {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        )
        stream = [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content="Checking ",
                            tool_calls=[
                                SimpleNamespace(
                                    index=0,
                                    id="call-weather",
                                    function=SimpleNamespace(name="get_", arguments='{"city":'),
                                )
                            ],
                        )
                    )
                ],
                usage=None,
            ),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content="now",
                            tool_calls=[
                                SimpleNamespace(
                                    index=0,
                                    id=None,
                                    function=SimpleNamespace(name="weather", arguments='"Paris"}'),
                                )
                            ],
                        )
                    )
                ],
                usage=None,
            ),
            SimpleNamespace(choices=[], usage=usage),
        ]
        client_instance = MagicMock()
        client_instance.chat.completions.create.return_value = iter(stream)
        openai_cls.return_value = client_instance
        profile = ModelProfileDefinition(
            name="OpenAI",
            provider="openai",
            model="gpt-test",
            base_url="https://api.openai.com/v1",
        )
        client = OpenAICompatibleModelClient(profile, LLMEnvironmentConfig(openai_api_key="abc"))

        events = list(client.stream_generate_text([ModelMessage(role="user", content="Weather?")]))

        self.assertEqual([event.text_delta for event in events[:-1]], ["Checking ", "now"])
        response = events[-1].response
        self.assertIsNotNone(response)
        assert response is not None
        self.assertEqual(response.content, "Checking now")
        self.assertEqual(response.usage["total_tokens"], 19)
        self.assertEqual(len(response.tool_calls), 1)
        self.assertEqual(response.tool_calls[0].id, "call-weather")
        self.assertEqual(response.tool_calls[0].name, "get_weather")
        self.assertEqual(response.tool_calls[0].arguments, {"city": "Paris"})
        call_kwargs = client_instance.chat.completions.create.call_args.kwargs
        self.assertEqual(call_kwargs["stream_options"], {"include_usage": True})

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_fallback_continues_past_a_missing_model_only(self, post):
        url = "http://127.0.0.1:11434/api/chat"
        profile = ModelProfileDefinition(
            name="Ollama", provider="ollama", model="primary", base_url="http://127.0.0.1:11434",
            fallback_strategy="manual", fallback_models=[{"model": "missing"}, {"model": "available"}],
        )
        registry = ModelProviderRegistry.create_default()
        messages = [ModelMessage(role="user", content="What is two plus two?")]
        for missing_error, can_continue in (("model 'missing' not found", True), ("Not Found", False)):
            with self.subTest(error=missing_error):
                post.reset_mock()
                missing_url = url if can_continue else "http://127.0.0.1:11434/network/api/chat"
                post.side_effect = [
                    httpx.Response(500, json={"error": "busy"}, request=httpx.Request("POST", url)),
                    httpx.Response(404, json={"error": missing_error}, request=httpx.Request("POST", missing_url)),
                    httpx.Response(200, json={"message": {"content": "Four."}, "model": "available"},
                                   request=httpx.Request("POST", url)),
                ]
                client = registry.resolve(profile)
                if can_continue:
                    response = client.generate_text(messages)
                    self.assertEqual(response.content, "Four.")
                    self.assertEqual(
                        [call.kwargs["json"]["model"] for call in post.call_args_list],
                        ["primary", "missing", "available"],
                    )
                    self.assertEqual(response.usage["model_fallback"]["attempts"][1]["category"], "service_unavailable")
                else:
                    with self.assertRaises(httpx.HTTPStatusError):
                        client.generate_text(messages)
                    self.assertEqual(post.call_count, 2)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_generate_text_uses_profile_timeout(self, post):
        response = MagicMock()
        response.json.return_value = {"message": {"content": "hello"}}
        post.return_value = response
        profile = ModelProfileDefinition(
            name="Ollama",
            provider="ollama",
            model="llama3",
            parameters={"request_timeout_seconds": 3},
        )
        client = OllamaModelClient(profile, LLMEnvironmentConfig(ollama_base_url="http://localhost:11434"))

        result = client.generate_text([ModelMessage(role="user", content="hello")])

        self.assertEqual(result.content, "hello")
        self.assertEqual(result.usage, {})
        self.assertEqual(result.provider_timing_ms, {})
        self.assertEqual(post.call_args.kwargs["timeout"], 3.0)
        self.assertIs(post.call_args.kwargs["trust_env"], False)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_generate_text_passes_thinking_flag(self, post):
        response = MagicMock()
        response.json.return_value = {
            "message": {"content": "hello"}, "prompt_eval_count": 112,
            "eval_count": 4, "prompt_eval_cached_count": 80,
            "total_duration": 500_000_000, "load_duration": 100_000_000,
            "prompt_eval_duration": 150_000_000, "eval_duration": 200_000_000,
        }
        post.return_value = response
        profile = ModelProfileDefinition(
            name="Ollama",
            provider="ollama",
            model="qwen3.6:35b",
            parameters={"think": False},
        )
        client = OllamaModelClient(profile, LLMEnvironmentConfig(ollama_base_url="http://localhost:11434"))

        result = client.generate_text([ModelMessage(role="user", content="hello")])

        self.assertEqual(result.content, "hello")
        self.assertEqual(result.usage, {"prompt_tokens": 112, "completion_tokens": 4, "cached_tokens": 80})
        self.assertEqual(result.provider_timing_ms, {
            "provider_total_ms": 500.0, "provider_load_ms": 100.0, "provider_prompt_eval_ms": 150.0,
            "provider_eval_ms": 200.0, "provider_unattributed_ms": 50.0,
        })
        self.assertIs(post.call_args.kwargs["json"]["think"], False)
        self.assertIs(post.call_args.kwargs["trust_env"], False)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_returns_only_the_final_answer_after_a_reasoning_delimiter(self, post):
        client = OllamaModelClient(ModelProfileDefinition(
            name="Ollama", provider="ollama", model="fixture",
        ), LLMEnvironmentConfig())
        answer = "Take your umbrella with you today."
        duplicated = f"{answer}\n</think>\n\n{answer}"
        literal = "```xml\n<think>Example text.</think>\n```"
        fenced = "```xml\n<think>\nExample text.\n</think>\n```"
        for raw, expected in (
            (duplicated, answer), (literal, literal), (fenced, fenced),
            ((answer + "\n</think>\n\n") * 20, answer),
            ("Draft.\n</think>\n\n" + duplicated, answer),
            ("Draft.\n</think>\nA\n</think>\nB", "A\n</think>\nB"),
            (answer + "\n" + answer, answer + "\n" + answer),
            ("Draft.\n</think>\n" + fenced, fenced),
            ("Draft.\n</think>\n\n" + answer, answer),
            ("<think>\r\nDraft.\r\n</think>\r\n" + answer, answer),
            ("The closing tag is </think>.", "The closing tag is </think>."),
        ):
            with self.subTest(raw=raw):
                post.return_value.json.return_value = {"message": {"content": raw}}
                response = client.generate_text([ModelMessage(role="user", content="Write a short reply.")])
                self.assertEqual(response.content, expected)
                self.assertEqual(response.raw_response["message"]["content"], raw)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_generate_text_uses_profile_runner_options(self, post):
        post.return_value.json.return_value = {"message": {"content": "Verified"}}
        profile = ModelProfileDefinition(
            name="Local model",
            provider="ollama",
            model="fixture",
            parameters={"num_gpu": 0, "num_ctx": 4096},
        )
        client = OllamaModelClient(profile, LLMEnvironmentConfig())

        client.generate_text([ModelMessage(role="user", content="hello")])

        options = post.call_args.kwargs["json"]["options"]
        self.assertEqual(options["num_gpu"], 0)
        self.assertEqual(options["num_ctx"], 4096)

    @patch("app.llm.ollama.httpx.post")
    def test_local_ollama_retries_cuda_error_on_cpu_with_the_same_tool_transcript(self, post):
        client = OllamaModelClient(ModelProfileDefinition(
            name="Local model", provider="ollama", model="fixture", base_url="http://127.0.0.1:11434",
            parameters={"num_ctx": 4096, "request_timeout_seconds": 10},
        ), LLMEnvironmentConfig())
        url = client.base_url + "/api/chat"
        request = httpx.Request("POST", url)
        post.side_effect = [
            httpx.Response(500, json={"error": "CUDA error: an illegal instruction was encountered"}, request=request),
            httpx.Response(200, json={"message": {"content": "The verified total is 44."}}, request=request),
        ]
        messages = [ModelMessage(role="tool", content='{"exit_code":0,"stdout":"44"}', name="run_command",
                                 tool_call_id="approved-read")]
        tools = [{"type": "function", "function": {"name": "run_command"}}]

        with self.assertLogs("app.llm.ollama", level="WARNING"):
            result = client.generate_text(messages, tools=tools)

        self.assertEqual(result.content, "The verified total is 44.")
        first, second = post.call_args_list
        self.assertEqual(first.args, (url,))
        self.assertEqual(second.args, (url,))
        initial = first.kwargs["json"]
        self.assertNotIn("num_gpu", initial["options"])
        self.assertEqual(second.kwargs["json"], {**initial, "options": {"num_ctx": 4096, "num_gpu": 0}})
        self.assertGreater(second.kwargs["timeout"], 0)
        self.assertLess(second.kwargs["timeout"], first.kwargs["timeout"])

    def test_ollama_reuses_recovered_cpu_runner_across_clients_until_it_changes(self):
        posted = []
        resident_vram = iter([0, 1024])
        profile = ModelProfileDefinition(
            name="Local recovery fixture", provider="ollama", model="resume-test:9b",
            base_url="http://127.0.0.1:17543", parameters={"num_ctx": 8192},
        )

        def response(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [
                    {"name": profile.model, "size_vram": next(resident_vram), "context_length": 8192},
                ]})
            posted.append(json.loads(request.content))
            if len(posted) == 1:
                return httpx.Response(500, json={"error": "CUDA error: fixture failure"})
            return httpx.Response(200, json={"message": {"content": "Verified."}})

        async def request(messages):
            # Each approval continuation resolves its own provider client.
            client = OllamaModelClient(profile, LLMEnvironmentConfig())
            return await client.agenerate_text(messages)

        async def trial():
            await request([ModelMessage(role="user", content="Read the approved source.")])
            receipt = ModelMessage(role="tool", name="run_command", tool_call_id="reviewed-read",
                                   content='{"stdout":"Cedar Room"}')
            await request([receipt])
            await request([ModelMessage(role="user", content="Another request.")])

        async_client = httpx.AsyncClient
        with patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                transport=httpx.MockTransport(response), **kwargs)), self.assertLogs("app.llm.ollama", "WARNING"):
            asyncio.run(trial())
        self.assertEqual([payload["options"].get("num_gpu") for payload in posted], [None, 0, 0, None])
        self.assertEqual(posted[2]["messages"][0]["tool_call_id"], "reviewed-read")

    def test_primary_voice_deadline_keeps_the_configured_fallback_budget(self):
        profile = ModelProfileDefinition(
            name="Voice fixture", provider="ollama", model="primary:27b", base_url="http://localhost:11434",
            parameters={"request_timeout_seconds": 10, "voice_primary_timeout_seconds": 0.02}, fallback_strategy="manual",
            fallback_models=[{"model": "backup:9b", "parameters": {"request_timeout_seconds": 20}}],
        )
        seen = []

        async def response(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            payload = json.loads(request.content)
            seen.append((payload, request.extensions["timeout"]["read"]))
            if payload["model"] == profile.model and payload["messages"][0]["content"] == "Voice request":
                await asyncio.Event().wait()
            return httpx.Response(200, json={"message": {"content": "Verified."}})

        async def trial():
            registry = ModelProviderRegistry.create_default()
            client = registry.resolve(profile)
            spoken = await client.agenerate_text([ModelMessage(role="user", content="Voice request")],
                                                 primary_voice_timeout=client.local_voice_timeout())
            await client.agenerate_text([ModelMessage(role="user", content="Typed request")])
            return spoken

        async_client = httpx.AsyncClient
        with patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                transport=httpx.MockTransport(response), **kwargs)):
            result = asyncio.run(asyncio.wait_for(trial(), 2))
        self.assertEqual(result.usage["model_fallback"]["attempts"][0]["category"], "timeout")
        self.assertGreater(result.provider_timing_ms["voice_failed_attempts_ms"], 0)
        self.assertEqual([(payload["model"], timeout) for payload, timeout in seen],
                         [("primary:27b", 0.02), ("backup:9b", 20), ("primary:27b", 10)])
        self.assertEqual(seen[0][0]["messages"], seen[1][0]["messages"])

    def test_voice_preload_prefers_resident_backup_only_for_the_current_turn(self):
        profile = ModelProfileDefinition(
            name="Voice standby fixture", provider="ollama", model="standby-primary:27b",
            base_url="http://localhost:11434", fallback_strategy="manual",
            parameters={"num_ctx": 12288, "voice_primary_timeout_seconds": 0.2},
            fallback_models=[{"model": "standby-backup:9b"}],
        )
        seen = []

        async def trial():
            warming, release = asyncio.Event(), asyncio.Event()
            vram_bytes = 0

            async def response(request):
                if request.url.path == "/api/ps":
                    runners = [{"name": "standby-backup:9b", "size_vram": vram_bytes, "context_length": 12288}]
                    if release.is_set():
                        runners.append({"name": profile.model, "size_vram": 8000, "context_length": 12288})
                    return httpx.Response(200, json={"models": runners})
                payload = json.loads(request.content)
                message = payload["messages"][0]["content"]
                seen.append((payload["model"], message))
                if message == "Ready?":
                    warming.set()
                    await release.wait()
                if message == "Backup lost" and payload["model"] == "standby-backup:9b":
                    return httpx.Response(503, json={"error": "Service unavailable"})
                return httpx.Response(200, json={"message": {"content": "Verified."}})

            async_client = httpx.AsyncClient
            registry = ModelProviderRegistry.create_default()
            with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                    transport=httpx.MockTransport(response), **kwargs)),
                  patch.object(OllamaModelClient, "require_installed_model")):
                client = registry.resolve(profile)
                client.start_voice_preload(standby=True)
                await warming.wait()
                backup = client._fallback_client(client.fallback_profiles[0])
                self.assertIsNone(await client.primary_client.resident_voice_runner((backup,)))
                vram_bytes = 4000
                options = {"primary_voice_timeout": client.local_voice_timeout()}
                first = await client.agenerate_text([ModelMessage(role="user", content="Review this")], **options)
                fallback = first.usage["model_fallback"]
                self.assertEqual(fallback["selection_reason"], "resident_backup_during_preload")
                self.assertEqual(fallback["attempts"], [])
                release.set()
                while client.voice_preload_pending():
                    await asyncio.sleep(0)

                continued = registry.resolve(profile)
                preferred = {"preferred_voice_fallback": fallback}
                second = await continued.agenerate_text([ModelMessage(role="user", content="Approved")],
                                                        **options, **preferred)
                self.assertEqual(second.usage["model_fallback"]["selection_reason"], "same_voice_turn")
                recovered = await continued.agenerate_text([ModelMessage(role="user", content="Backup lost")],
                                                           **options, **preferred)
                self.assertNotIn("model_fallback", recovered.usage)
                await continued.agenerate_text([ModelMessage(role="user", content="New voice turn")], **options)
                await continued.agenerate_text([ModelMessage(role="user", content="Typed")], **preferred)

        asyncio.run(asyncio.wait_for(trial(), 2))
        self.assertEqual(seen, [
            ("standby-primary:27b", "Ready?"),
            ("standby-backup:9b", "Review this"),
            ("standby-backup:9b", "Approved"),
            ("standby-backup:9b", "Backup lost"),
            ("standby-primary:27b", "Backup lost"),
            ("standby-primary:27b", "New voice turn"),
            ("standby-primary:27b", "Typed"),
        ])

    def test_voice_preload_is_shared_and_stopping_one_turn_preserves_another(self):
        posted = []
        profile = ModelProfileDefinition(
            name="Local voice fixture", provider="ollama", model="preload-fixture:27b",
            base_url="http://127.0.0.1:19543", parameters={"num_ctx": 12288, "keep_alive": 0},
        )

        async def trial():
            warming, release = asyncio.Event(), asyncio.Event()

            async def response(request):
                if request.url.path == "/api/ps":
                    return httpx.Response(200, json={"models": []})
                payload = json.loads(request.content)
                posted.append(payload)
                if not payload["messages"]:
                    warming.set()
                    await release.wait()
                    return httpx.Response(200, json={"done_reason": "load"})
                return httpx.Response(200, json={"message": {"content": "Verified."}})

            async_client = httpx.AsyncClient
            tags = httpx.Response(200, request=httpx.Request("GET", profile.base_url + "/api/tags"),
                                  json={"models": [{"name": profile.model, "size": 3000,
                                                    "details": {"format": "gguf"}}]})
            with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                      transport=httpx.MockTransport(response), **kwargs)),
                  patch("app.llm.ollama.httpx.get", return_value=tags) as installed):
                first = OllamaModelClient(profile, LLMEnvironmentConfig())
                second = OllamaModelClient(profile, LLMEnvironmentConfig())
                first.start_voice_preload()
                second.start_voice_preload()
                await asyncio.wait_for(warming.wait(), 2)
                stopped = asyncio.create_task(first.agenerate_text([ModelMessage(role="user", content="Stop me")]))
                continuing = asyncio.create_task(second.agenerate_text([ModelMessage(role="user", content="Continue")]))
                await asyncio.sleep(0)
                stopped.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await stopped
                with self.assertRaises(TimeoutError):
                    await first.agenerate_text([ModelMessage(role="user", content="Deadline")],
                                               primary_voice_timeout=0.03)
                self.assertEqual(len(posted), 1)
                release.set()
                self.assertEqual((await asyncio.wait_for(continuing, 2)).content, "Verified.")
                installed.assert_called_once()

        asyncio.run(trial())
        self.assertEqual(posted[0], {"model": profile.model, "messages": [], "stream": False,
                                     "options": {"num_ctx": 12288}})
        self.assertEqual([message["content"] for message in posted[1]["messages"]], ["Continue"])
        self.assertEqual(posted[1]["keep_alive"], 0)

    def test_voice_deadline_includes_and_releases_an_unshared_preload(self):
        profile = ModelProfileDefinition(
            name="Cold runner fixture", provider="ollama", model="cold-runner:27b",
            base_url="http://localhost:11434", parameters={"voice_primary_timeout_seconds": 0.05},
            fallback_models=[{"model": "cold-runner-backup:9b"}],
        )
        posted = []

        async def trial():
            warming, abandoned = asyncio.Event(), asyncio.Event()

            async def response(request):
                if request.url.path == "/api/ps":
                    return httpx.Response(200, json={"models": []})
                payload = json.loads(request.content)
                posted.append((payload["model"], payload["messages"]))
                if not payload["messages"]:
                    warming.set()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        abandoned.set()
                return httpx.Response(200, json={"message": {"content": "Backup answered."}})

            async_client = httpx.AsyncClient
            with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                      transport=httpx.MockTransport(response), **kwargs)),
                  patch.object(OllamaModelClient, "require_installed_model")):
                client = ModelProviderRegistry.create_default().resolve(profile)
                client.start_voice_preload()
                await warming.wait()
                result = await client.agenerate_text([ModelMessage(role="user", content="Read the result")],
                                                     primary_voice_timeout=client.local_voice_timeout())
                await abandoned.wait()
                return result

        result = asyncio.run(asyncio.wait_for(trial(), 2))
        self.assertEqual(result.content, "Backup answered.")
        self.assertEqual(result.usage["model_fallback"]["attempts"][0]["category"], "timeout")
        self.assertEqual(posted, [(profile.model, []), ("cold-runner-backup:9b", [
            {"role": "user", "content": "Read the result"},
        ])])

    def test_standby_prepares_first_decode_without_changing_reply_deadline(self):
        profile = ModelProfileDefinition(
            name="Standby runner fixture", provider="ollama", model="standby-runner:27b",
            base_url="http://127.0.0.1:19566",
            parameters={"num_ctx": 12288, "num_gpu": 0, "request_timeout_seconds": 20, "think": False},
        )
        posted = []

        def response(request):
            posted.append((json.loads(request.content), request.extensions["timeout"]["read"]))
            return httpx.Response(200, json={"message": {"content": "Ready"}})

        async def trial():
            client = OllamaModelClient(profile, LLMEnvironmentConfig())
            client.start_voice_preload(standby=True)
            client.start_voice_preload(standby=True)
            await client.agenerate_text([ModelMessage(role="user", content="My voice request")])

        async_client = httpx.AsyncClient
        with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                  transport=httpx.MockTransport(response), **kwargs)),
              patch.object(OllamaModelClient, "require_installed_model") as installed):
            asyncio.run(trial())
        installed.assert_called_once()
        self.assertEqual(len(posted), 2)
        warmup, timeout = posted[0]
        self.assertEqual(warmup["messages"], [{"role": "user", "content": "Ready?"}])
        self.assertEqual(warmup["options"], {"num_ctx": 12288, "num_gpu": 0, "num_predict": 1})
        self.assertNotIn("tools", warmup)
        self.assertEqual(timeout, 180)
        reply, timeout = posted[1]
        self.assertEqual(reply["messages"], [{"role": "user", "content": "My voice request"}])
        self.assertEqual(timeout, 20)

    def test_voice_cuda_error_skips_repeat_attempts_until_the_primary_succeeds(self):
        profile = ModelProfileDefinition(
            name="GPU voice fixture", provider="ollama", model="cuda-fixture:27b",
            base_url="http://localhost:11434",
            parameters={"voice_primary_timeout_seconds": 1, "cpu_fallback_on_cuda_error": False},
            fallback_models=[{"model": "cuda-fixture-backup:9b"}],
        )
        requests = []

        def response(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            payload = json.loads(request.content)
            requests.append(payload["model"])
            if len(requests) == 1:
                return httpx.Response(500, json={"error": "CUDA error: an illegal instruction was encountered"})
            return httpx.Response(200, json={"message": {"content": "Verified."}})

        async def trial():
            client = ModelProviderRegistry.create_default().resolve(profile)
            prompt = [ModelMessage(role="user", content="Read the result")]
            deadline = client.local_voice_timeout()
            first = await client.agenerate_text(prompt, primary_voice_timeout=deadline)
            client.start_voice_preload()
            second = await client.agenerate_text(prompt, primary_voice_timeout=deadline)
            await client.agenerate_text(prompt)
            recovered = await client.agenerate_text(prompt, primary_voice_timeout=deadline)
            return first, second, recovered

        async_client = httpx.AsyncClient
        with patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                transport=httpx.MockTransport(response), **kwargs)):
            first, second, recovered = asyncio.run(trial())
        self.assertEqual(requests, [profile.model, "cuda-fixture-backup:9b", "cuda-fixture-backup:9b",
                                    profile.model, profile.model])
        self.assertEqual(first.usage["model_fallback"]["attempts"][0]["error_type"], "HTTPStatusError")
        self.assertEqual(second.usage["model_fallback"]["attempts"][0]["error_type"], "OllamaVoiceRunnerCoolingDown")
        self.assertNotIn("model_fallback", recovered.usage)

    def test_voice_preview_skips_preload_during_scheduled_inference(self):
        profile = ModelProfileDefinition(
            name="Scheduled runner fixture", provider="ollama", model="schedule-fixture:9b",
            base_url="http://127.0.0.1:19556",
        )
        posts = []

        async def trial():
            running, release = asyncio.Event(), asyncio.Event()

            async def response(request):
                sent = json.loads(request.content)["messages"]
                posts.append(sent)
                running.set()
                await release.wait()
                return httpx.Response(200, json={"message": {"content": "Scheduled result."}})

            async_client = httpx.AsyncClient
            with patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                    transport=httpx.MockTransport(response), **kwargs)):
                client = OllamaModelClient(profile, LLMEnvironmentConfig())
                marker = SCHEDULED_INFERENCE.set(lambda: None)
                try:
                    scheduled = asyncio.create_task(client.agenerate_text([ModelMessage(role="user", content="Schedule")]))
                finally:
                    SCHEDULED_INFERENCE.reset(marker)
                await running.wait()
                client.start_voice_preload()
                await asyncio.sleep(0)
                release.set()
                self.assertEqual((await scheduled).content, "Scheduled result.")

        asyncio.run(asyncio.wait_for(trial(), 2))
        self.assertEqual(posts, [[{"role": "user", "content": "Schedule"}]])

    def test_voice_preload_skips_a_remote_tag_without_breaking_the_normal_request(self):
        profile = ModelProfileDefinition(
            name="Nonlocal tag fixture", provider="ollama", model="remote-backed:27b",
            base_url="http://127.0.0.1:19543",
        )
        posted = []

        def response(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": []})
            posted.append(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": "Verified."}})

        async def trial():
            client = OllamaModelClient(profile, LLMEnvironmentConfig())
            client.start_voice_preload()
            return await client.agenerate_text([ModelMessage(role="user", content="Continue")])

        async_client = httpx.AsyncClient
        tags = httpx.Response(200, request=httpx.Request("GET", profile.base_url + "/api/tags"), json={"models": [{
            "name": profile.model, "size": 3000, "details": {"format": "gguf"}, "remote_host": "ollama.com",
        }]})
        with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                  transport=httpx.MockTransport(response), **kwargs)),
              patch("app.llm.ollama.httpx.get", return_value=tags)):
            self.assertEqual(asyncio.run(trial()).content, "Verified.")
        self.assertEqual([[item["content"] for item in payload["messages"]] for payload in posted], [["Continue"]])

    def test_voice_preload_keeps_automatic_placement_after_an_unrelated_cpu_load(self):
        profile = ModelProfileDefinition(
            name="Automatic voice fixture", provider="ollama", model="preload-placement:27b",
            base_url="http://127.0.0.1:19543", parameters={"num_ctx": 12288},
        )
        posted = []

        def response(request):
            if request.url.path == "/api/ps":
                return httpx.Response(200, json={"models": [{"name": profile.model, "size_vram": 0,
                                                            "context_length": 12288}]})
            posted.append(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": "Verified."}})

        async def trial():
            client = OllamaModelClient(profile, LLMEnvironmentConfig())
            client.start_voice_preload()
            await client.agenerate_text([ModelMessage(role="user", content="Continue")])

        async_client = httpx.AsyncClient
        with (patch("app.llm.ollama.httpx.AsyncClient", side_effect=lambda **kwargs: async_client(
                  transport=httpx.MockTransport(response), **kwargs)),
              patch.object(OllamaModelClient, "require_installed_model")):
            asyncio.run(trial())
        self.assertEqual(len(posted), 2)
        self.assertEqual(posted[0]["messages"], [])
        self.assertTrue(all(row["options"] == {"num_ctx": 12288} for row in posted))


    @patch("app.llm.ollama.httpx.post")
    def test_ollama_preserves_other_failures_and_explicit_runner_settings(self, post):
        local = "http://127.0.0.1:11434"
        cuda_error = "CUDA error: an illegal instruction was encountered"
        scenarios = [
            (local, {}, 500, "model failed for another reason", 1),
            (local, {}, 429, cuda_error, 1),
            (local, {"num_gpu": 0}, 500, cuda_error, 1),
            (local, {"cpu_fallback_on_cuda_error": False}, 500, cuda_error, 1),
            ("http://ollama.example.test:11434", {}, 500, cuda_error, 1),
            (local, {}, 500, cuda_error, 2),
        ]
        for base_url, parameters, status, error, attempts in scenarios:
            with self.subTest(base_url=base_url, parameters=parameters, status=status, error=error):
                post.reset_mock()
                post.return_value = httpx.Response(status, json={"error": error},
                                                  request=httpx.Request("POST", base_url + "/api/chat"))
                client = OllamaModelClient(ModelProfileDefinition(name="Fixture", provider="ollama", model="fixture",
                                                                 base_url=base_url, parameters=parameters),
                                           LLMEnvironmentConfig())
                with self.assertRaises(httpx.HTTPStatusError):
                    client.generate_text([ModelMessage(role="user", content="hello")])
                self.assertEqual(post.call_count, attempts)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_passes_model_native_thinking_and_runner_retention(self, post):
        post.return_value.json.return_value = {"message": {"content": "Verified"}}
        profiles = (
            ({"think": "low", "enable_thinking": True, "keep_alive": "20m"}, "low", "20m"),
            ({"enable_thinking": False, "keep_alive": -1}, False, -1),
            ({"think": False, "enable_thinking": True, "keep_alive": 0}, False, 0),
        )
        for parameters, think, keep_alive in profiles:
            with self.subTest(parameters=parameters):
                profile = ModelProfileDefinition(name="Model settings", provider="ollama", model="fixture",
                                                 parameters=parameters)
                OllamaModelClient(profile, LLMEnvironmentConfig()).generate_text(
                    [ModelMessage(role="user", content="Check the result")])
                payload = post.call_args.kwargs["json"]
                self.assertEqual(payload["think"], think)
                self.assertEqual(payload["keep_alive"], keep_alive)

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_uses_native_tool_name_for_tool_results(self, post):
        post.return_value.json.return_value = {"message": {"content": "Verified"}}
        profile = ModelProfileDefinition(name="Local model", provider="ollama", model="fixture")
        client = OllamaModelClient(profile, LLMEnvironmentConfig())
        client.generate_text([ModelMessage(role="tool", tool_call_id="call-1", name="agency_capability",
                                           content='{"status":"ok"}')])
        self.assertEqual(post.call_args.kwargs["json"]["messages"], [
            {"role": "tool", "tool_call_id": "call-1", "tool_name": "agency_capability", "content": '{"status":"ok"}'}
        ])

    @patch("app.llm.ollama.httpx.post")
    def test_ollama_keeps_malformed_arguments_repairable_and_anonymous_calls_distinct(self, post):
        post.return_value.json.return_value = {"message": {"tool_calls": [
            {"function": {"name": "run_command", "arguments": '["Get-Content notes.txt"]'}},
            {"id": "provider-id", "function": {"name": "run_command", "arguments": '{"command":"Get-Location"}'}},
        ]}}
        profile = ModelProfileDefinition(name="Local model", provider="ollama", model="fixture")
        client = OllamaModelClient(profile, LLMEnvironmentConfig())
        first, later = (client.generate_text([]).tool_calls for _ in range(2))
        self.assertNotEqual(first[0].id, later[0].id)
        self.assertEqual(first[0].arguments, {"raw": '["Get-Content notes.txt"]'})
        self.assertEqual(first[1].id, "provider-id")
        self.assertEqual(first[1].arguments, {"command": "Get-Location"})


if __name__ == "__main__":
    unittest.main()
