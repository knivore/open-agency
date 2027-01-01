from __future__ import annotations

import asyncio
import inspect
import httpx
import os
from dataclasses import dataclass
from typing import Any

from app.api.context import ApiContext
from app.core.config import get_settings
from app.core.outbound_http import validate_model_provider_url
from app.domain import MainAgentProfile, ModelProfileDefinition, ModelProviderDefinition, ModelProviderType
from app.llm.ollama import resolve_ollama_base_url
from app.llm.model_availability import check_model, codex_catalog

CURATED_MODEL_OPTIONS: dict[str, list[dict[str, str]]] = {
    "openai": [
        {"id": "gpt-5.6-sol", "name": "GPT-5.6 Sol"},
        {"id": "gpt-5.6-terra", "name": "GPT-5.6 Terra"},
        {"id": "gpt-5.6-luna", "name": "GPT-5.6 Luna"},
        {"id": "gpt-5.5", "name": "GPT-5.5"},
        {"id": "gpt-5.5-pro", "name": "GPT-5.5 Pro"},
        {"id": "gpt-5.4", "name": "GPT-5.4"},
        {"id": "gpt-5.4-pro", "name": "GPT-5.4 Pro"},
        {"id": "gpt-5.4-mini", "name": "GPT-5.4 mini"},
        {"id": "gpt-5.4-nano", "name": "GPT-5.4 nano"},
        {"id": "gpt-5-mini", "name": "GPT-5 mini"},
        {"id": "gpt-5-nano", "name": "GPT-5 nano"},
        {"id": "gpt-5", "name": "GPT-5"},
        {"id": "gpt-4.1", "name": "GPT-4.1"},
        {"id": "gpt-4.1-mini", "name": "GPT-4.1 mini"},
        {"id": "gpt-4o", "name": "GPT-4o"},
        {"id": "gpt-4o-mini", "name": "GPT-4o mini"},
    ],
    "openai_codex": [
        {"id": "gpt-5.6-sol", "name": "GPT-5.6 Sol"},
        {"id": "gpt-5.6-terra", "name": "GPT-5.6 Terra"},
        {"id": "gpt-5.6-luna", "name": "GPT-5.6 Luna"},
        {"id": "gpt-5.4", "name": "GPT-5.4"},
        {"id": "gpt-5.4-mini", "name": "GPT-5.4 mini"},
        {"id": "gpt-5.3-codex", "name": "GPT-5.3 Codex"},
        {"id": "gpt-5.3-codex-spark", "name": "GPT-5.3 Codex Spark"},
        {"id": "gpt-5.2", "name": "GPT-5.2"},
    ],
    "anthropic": [
        {"id": "claude-opus-4-7", "name": "Claude Opus 4.7"},
        {"id": "claude-sonnet-4-6", "name": "Claude Sonnet 4.6"},
        {"id": "claude-haiku-4-5-20251001", "name": "Claude Haiku 4.5"},
        {"id": "claude-sonnet-4-5", "name": "Claude Sonnet 4.5"},
        {"id": "claude-opus-4-1", "name": "Claude Opus 4.1"},
        {"id": "claude-3-5-haiku-latest", "name": "Claude 3.5 Haiku"},
    ],
    "google": [
        {"id": "gemini-3.1-pro-preview", "name": "Gemini 3.1 Pro Preview"},
        {"id": "gemini-3.1-pro-preview-customtools", "name": "Gemini 3.1 Pro Preview Custom Tools"},
        {"id": "gemini-3-flash-preview", "name": "Gemini 3 Flash Preview"},
        {"id": "gemini-3.1-flash-lite", "name": "Gemini 3.1 Flash-Lite"},
        {"id": "gemini-2.5-pro", "name": "Gemini 2.5 Pro"},
        {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash"},
        {"id": "gemini-2.5-flash-lite", "name": "Gemini 2.5 Flash-Lite"},
    ],
    "azure_openai": [
        {"id": "gpt-5.5", "name": "GPT-5.5 deployment"},
        {"id": "gpt-5.4", "name": "GPT-5.4 deployment"},
        {"id": "gpt-5.4-mini", "name": "GPT-5.4 mini deployment"},
        {"id": "gpt-4o", "name": "GPT-4o deployment"},
        {"id": "gpt-4.1", "name": "GPT-4.1 deployment"},
    ],
    "openai_compatible": [
        {"id": "model-id", "name": "Custom model ID"},
    ],
    "huggingface": [
        {"id": "meta-llama/Llama-3.1-8B-Instruct", "name": "Llama 3.1 8B Instruct"},
        {"id": "mistralai/Mistral-7B-Instruct-v0.3", "name": "Mistral 7B Instruct"},
    ],
    "xai": [
        {"id": "grok-4.3", "name": "Grok 4.3"},
        {"id": "grok-4.20", "name": "Grok 4.20"},
        {"id": "grok-4-1-fast-reasoning", "name": "Grok 4.1 Fast Reasoning"},
        {"id": "grok-4-1-fast-non-reasoning", "name": "Grok 4.1 Fast Non-Reasoning"},
        {"id": "grok-4-fast-reasoning", "name": "Grok 4 Fast Reasoning"},
        {"id": "grok-4-fast-non-reasoning", "name": "Grok 4 Fast Non-Reasoning"},
        {"id": "grok-4", "name": "Grok 4"},
    ],
    "deepseek": [
        {"id": "deepseek-v4-flash", "name": "DeepSeek V4 Flash"},
        {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro"},
        {"id": "deepseek-chat", "name": "DeepSeek Chat (legacy)"},
        {"id": "deepseek-reasoner", "name": "DeepSeek Reasoner (legacy)"},
    ],
    "qwen": [
        {"id": "qwen-plus", "name": "Qwen Plus"},
        {"id": "qwen-max", "name": "Qwen Max"},
        {"id": "qwen-flash", "name": "Qwen Flash"},
        {"id": "qwen3.5-plus", "name": "Qwen3.5 Plus"},
        {"id": "qwen3.5-flash", "name": "Qwen3.5 Flash"},
        {"id": "qwen3-coder-plus", "name": "Qwen3 Coder Plus"},
    ],
}


@dataclass(slots=True)
class ModelCatalogService:
    context: ApiContext

    async def discover_agent_models(
            self, arguments: dict[str, Any], *, main_agent: MainAgentProfile | None = None, owner_id: str | None = None,
    ) -> dict[str, Any]:
        """Expose selectable models to chat without including credentials or provider configuration."""
        query = str(arguments.get("query") or "").strip().casefold()
        provider_id = arguments.get("provider_id")
        limit = arguments.get("limit") or 20
        offset = arguments.get("offset") or 0

        def matches(*values: str) -> bool:
            searchable = " ".join(values).casefold()
            return all(term in searchable for term in query.split())

        profiles = sorted(await self.context.model_profile_repo.list(), key=lambda item: (item.name.casefold(), item.id))
        profiles = [self.agent_model_summary(item) for item in profiles
                    if (not provider_id or item.provider == provider_id)
                    and matches(item.id, item.name, item.provider, item.model)]
        result: dict[str, Any] = {
            "status": "ok",
            "profiles": profiles[offset:offset + limit],
            "next_offset": offset + limit if len(profiles) > offset + limit else None,
            "settings_path": "/models",
        }
        if main_agent:
            # Reuse the same bounded runtime facts as the graph, without endpoints or keys.
            result["environment"] = await self.context.model_inventory.summary(self.context, main_agent)
            if owner_id:
                from app.services.agency_models import advice
                review = await advice(self.context, main_agent, owner_id, query)
                if review:
                    result["environment"]["agency_review"] = review
            result["main_agent"] = {
                "agent_id": main_agent.agent_id, "name": main_agent.name,
                "default_model_profile_id": main_agent.default_model_profile_id,
            }
        if not provider_id:
            providers = await self.context.model_provider_repo.list()
            result["providers"] = [
                {"id": provider.id, "name": provider.name, "type": self._provider_type(provider)}
                for provider in providers
            ]
            ollama_providers = [provider for provider in providers if provider.provider_type == ModelProviderType.OLLAMA]
            if len(ollama_providers) == 1:
                provider_id = ollama_providers[0].id
            elif main_agent and main_agent.default_model_profile_id:
                default = await self.context.model_profile_repo.get(main_agent.default_model_profile_id)
                if default and any(provider.id == default.provider for provider in ollama_providers):
                    provider_id = default.provider
            if not provider_id:
                return result

        discovery = await self.list_model_provider_models(provider_id)
        if discovery is None:
            return {"status": "error", "error": "Select a configured provider ID."}
        models = [model for model in discovery["models"] if matches(model["id"], model.get("name") or "", provider_id)]
        result["provider_models"] = {
            "provider_id": provider_id,
            "source": discovery["source"],
            "models": models[offset:offset + limit],
            "next_offset": offset + limit if len(models) > offset + limit else None,
            "lookup_failed": bool(discovery.get("error")),
        }
        return result

    @staticmethod
    def agent_model_summary(profile: ModelProfileDefinition) -> dict[str, Any]:
        return profile.model_dump(include={
            "id", "name", "provider", "model", "context_window", "max_tokens",
            "supports_tools", "supports_vision", "supports_structured_output",
        }, mode="json")

    def _provider_type(self, provider: ModelProviderDefinition) -> str:
        return provider.provider_type.value if hasattr(provider.provider_type, "value") else str(
            provider.provider_type
        )

    def _provider_family(self, provider: ModelProviderDefinition) -> str:
        family = (provider.config or {}).get("provider_family")
        return str(family or self._provider_type(provider)).strip().lower()

    def _provider_base_url(self, provider: ModelProviderDefinition) -> str | None:
        configured = provider.endpoint.base_url if provider.endpoint else (provider.config or {}).get("base_url")
        provider_type = self._provider_type(provider)
        if not configured:
            configured = {
                ModelProviderType.OPENAI.value: "https://api.openai.com/v1",
                ModelProviderType.OPENAI_CODEX.value: "https://api.openai.com/v1",
                ModelProviderType.DEEPSEEK.value: "https://api.deepseek.com",
                ModelProviderType.QWEN.value: "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
            }.get(provider_type)
        if not configured:
            return None
        provider_key = self._provider_family(provider) if provider_type == ModelProviderType.OTHER.value else provider_type
        validate_model_provider_url(
            str(configured),
            provider_key=provider_key,
            allowed_custom_hosts=get_settings().parsed_model_provider_allowed_hosts,
        )
        return str(configured)

    def _provider_auth_profile(self, provider: ModelProviderDefinition) -> dict[str, Any]:
        config = dict(provider.config or {})
        profile_id = config.get("default_oauth_profile_id") or "default"
        auth_profiles = config.get("auth_profiles")
        if isinstance(auth_profiles, dict):
            record = auth_profiles.get(profile_id)
            if isinstance(record, dict):
                return {**config, **record}
        return config

    def _provider_api_key(self, provider: ModelProviderDefinition) -> str | None:
        config = self._provider_auth_profile(provider)
        provider_type = self._provider_type(provider)
        explicit = config.get("api_key") or config.get("apiKey") or config.get("access_token")
        if explicit:
            return str(explicit)
        if provider_type == ModelProviderType.OPENAI.value:
            return os.getenv("OPENAI_API_KEY")
        if provider_type == ModelProviderType.ANTHROPIC.value:
            return os.getenv("ANTHROPIC_API_KEY")
        if provider_type == ModelProviderType.GOOGLE.value:
            return os.getenv("GOOGLE_API_KEY")
        if provider_type == ModelProviderType.DEEPSEEK.value:
            return os.getenv("DEEPSEEK_API_KEY")
        if provider_type == ModelProviderType.QWEN.value:
            return os.getenv("QWEN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
        return None

    def _curated_models(self, provider: ModelProviderDefinition) -> list[dict[str, str]]:
        provider_type = self._provider_type(provider)
        if provider_type == ModelProviderType.OLLAMA.value:
            # Unavailable inventory is never proof that a local model is installed.
            return []
        family = self._provider_family(provider)
        return (
                CURATED_MODEL_OPTIONS.get(family)
                or CURATED_MODEL_OPTIONS.get(provider_type)
                or CURATED_MODEL_OPTIONS["openai_compatible"]
        )

    def _model_response(
            self,
            provider: ModelProviderDefinition,
            *,
            source: str,
            models: list[dict[str, Any]],
            error: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "target_type": "model_provider",
            "target_id": provider.id,
            "provider_type": self._provider_type(provider),
            "provider_family": self._provider_family(provider),
            "source": source,
            "models": models,
        }
        if error:
            payload["error"] = error
        return payload

    def _fallback_model_response(self, provider: ModelProviderDefinition, error: str | None = None) -> dict[str, Any]:
        return self._model_response(
            provider,
            source="curated",
            models=self._curated_models(provider),
            error=error,
        )

    def _openai_models_url(self, base_url: str) -> str:
        normalized = base_url.rstrip("/")
        return f"{normalized}/models"

    def _anthropic_models_url(self, base_url: str) -> str:
        normalized = base_url.rstrip("/")
        return f"{normalized}/models" if normalized.endswith("/v1") else f"{normalized}/v1/models"

    async def _list_ollama_models(self, provider: ModelProviderDefinition) -> dict[str, Any]:
        base_url = resolve_ollama_base_url(self._provider_base_url(provider) or os.getenv("OLLAMA_BASE_URL"))
        async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
            response = await client.get(f"{base_url.rstrip('/')}/api/tags")
            response.raise_for_status()
        data = response.json()
        if not isinstance(data.get("models"), list) or any(
                not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]
                for item in data["models"]):
            raise ValueError("Invalid Ollama catalog.")
        models = [
            {"id": item["name"], "name": item["name"],
             "digest": item.get("digest") if isinstance(item.get("digest"), str) else None,
             "size": item.get("size") if type(item.get("size")) is int else None,
             "quantization": (item.get("details") or {}).get("quantization_level")}
            for item in data.get("models", [])
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]
        return self._model_response(provider, source="live", models=models)

    async def _list_openai_compatible_models(self, provider: ModelProviderDefinition) -> dict[str, Any]:
        base_url = self._provider_base_url(provider)
        if not base_url:
            return self._fallback_model_response(provider, "Provider base URL is not configured.")
        headers: dict[str, str] = {}
        api_key = self._provider_api_key(provider)
        if (
                self._provider_type(provider)
                in {
            ModelProviderType.OPENAI.value,
            ModelProviderType.OPENAI_CODEX.value,
            ModelProviderType.DEEPSEEK.value,
            ModelProviderType.QWEN.value,
        }
                and not api_key
        ):
            return self._fallback_model_response(
                provider,
                f"{self._provider_type(provider)} API key or OAuth token is not configured.",
            )
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(self._openai_models_url(base_url), headers=headers)
            response.raise_for_status()
        data = response.json()
        models = self._parse_page(data, "data")
        if data.get("has_more"):
            raise ValueError("Incomplete compatible catalog.")
        return self._model_response(provider, source="live", models=models)

    @staticmethod
    def _parse_page(data, field):
        # A malformed or incomplete inventory must never look like retirement.
        if not isinstance(data, dict) or not isinstance(data.get(field), list):
            raise ValueError("Invalid model list.")
        models = []
        for item in data[field]:
            if not isinstance(item, dict):
                raise ValueError("Invalid model entry.")
            google = field == "models"
            model_id = item.get("name" if google else "id")
            if not isinstance(model_id, str) or not model_id.strip():
                raise ValueError("Missing model identifier.")
            if google:
                methods = item.get("supportedGenerationMethods")
                if isinstance(methods, list) and "generateContent" not in methods:
                    continue
                model_id = model_id.removeprefix("models/")
            label = item.get("display_name") or item.get("displayName")
            model = {"id": model_id, "name": label if isinstance(label, str) else model_id}
            if isinstance(item.get("version"), str):
                model["version"] = item["version"][:100]
            models.append(model)
        return models

    async def _paged_models(self, provider, *, google):
        api_key = self._provider_api_key(provider)
        if not api_key:
            return self._fallback_model_response(provider, "Provider API key is not configured.")
        base = self._provider_base_url(provider)
        if google:
            base = (base or "https://generativelanguage.googleapis.com").rstrip("/")
            url = base + ("/models" if base.endswith("/v1beta") else "/v1beta/models")
            headers = {"x-goog-api-key": api_key}
        else:
            url = self._anthropic_models_url(base or "https://api.anthropic.com")
            headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
        models, seen, params = {}, set(), {}
        async with httpx.AsyncClient(timeout=10.0, trust_env=False, follow_redirects=False) as client:
            for _ in range(50):
                response = await client.get(url, headers=headers, params=params)
                response.raise_for_status()
                data = response.json()
                for item in self._parse_page(data, "models" if google else "data"):
                    models[item["id"]] = item
                if not (data.get("nextPageToken") if google else data.get("has_more")):
                    return self._model_response(provider, source="live", models=list(models.values()))
                cursor = data.get("nextPageToken" if google else "last_id")
                if not isinstance(cursor, str) or not cursor or cursor in seen:
                    break
                seen.add(cursor)
                params = {"pageToken" if google else "after_id": cursor}
        raise ValueError("Incomplete catalog pagination.")

    def _profile_for_provider_health(self, provider: ModelProviderDefinition) -> ModelProfileDefinition:
        config = dict(provider.config or {})
        auth_profile_id = config.get("default_oauth_profile_id") or "default"
        auth_profiles = config.get("auth_profiles")
        auth_config = {}
        if isinstance(auth_profiles, dict):
            record = auth_profiles.get(auth_profile_id)
            if isinstance(record, dict):
                auth_config = dict(record)
        model = (
                config.get("health_check_model")
                or config.get("default_model")
                or config.get("model")
                or "health-check"
        )
        base_url = provider.endpoint.base_url if provider.endpoint else config.get("base_url")
        return ModelProfileDefinition(
            id=f"{provider.id}-health",
            name=f"{provider.name} Health Check",
            provider=provider.provider_type.value,
            model=str(model),
            base_url=base_url,
            parameters={
                "provider_id": provider.id,
                "skip_provider_hydration": True,
                "auth_mode": auth_config.get("auth_mode") or config.get("auth_mode"),
                "access_token": auth_config.get("access_token") or config.get("access_token"),
                "refresh_token": auth_config.get("refresh_token") or config.get("refresh_token"),
                "expires_at": auth_config.get("expires_at") or config.get("expires_at"),
                "client_id": auth_config.get("client_id") or config.get("client_id"),
                "redirect_uri": auth_config.get("redirect_uri") or config.get("redirect_uri"),
                "oauth_profile_id": auth_profile_id,
                "account_id": auth_config.get("account_id") or config.get("account_id"),
            },
        )

    async def _health_payload(self, profile: ModelProfileDefinition) -> dict[str, Any]:
        try:
            client = self.context.llm_provider_registry.resolve(profile)
            # Codex loads its provider through the async database pool. Running
            # that lookup on a worker loop can falsely report expired credentials.
            check = getattr(client, "ahealth_check", None)
            health = await check() if inspect.iscoroutinefunction(check) else await asyncio.to_thread(client.health_check)
            payload = {
                "ok": bool(health.get("ok")),
                "provider": profile.provider,
                "model": profile.model,
                "health": health,
            }
            for key in (
                    "auth_status",
                    "auth_required",
                    "reauthorization_required",
                    "auth_mode",
                    "auth_action",
                    "auth_endpoint",
                    "auth_profile_id",
                    "provider_id",
                    "error_code",
            ):
                if key in health:
                    payload[key] = health[key]
            if "error" in health:
                payload["error"] = health["error"]
            return payload
        except Exception as exc:
            return {
                "ok": False,
                "provider": profile.provider,
                "model": profile.model,
                "error": str(exc),
            }

    async def test_model_provider(self, provider_id: str) -> dict[str, Any] | None:
        provider = await self.context.model_provider_repo.get(provider_id)
        if provider is None:
            return None
        profile = self._profile_for_provider_health(provider)
        return {
            "target_type": "model_provider",
            "target_id": provider.id,
            "provider_type": provider.provider_type.value,
            **await self._health_payload(profile),
        }

    async def test_model_profile(self, profile_id: str) -> dict[str, Any] | None:
        profile = await self.context.model_profile_repo.get(profile_id)
        if profile is None:
            return None
        return {
            "target_type": "model_profile",
            "target_id": profile.id,
            **await self._profile_health(profile),
        }

    async def _profile_health(self, profile: ModelProfileDefinition) -> dict[str, Any]:
        # A healthy CLI installation doesn't imply access to the selected model.
        health = await self._health_payload(profile)
        if health["ok"]:
            primary = profile.model_copy(update={"fallback_strategy": "disabled"})
            result = await check_model(self.context.llm_provider_registry.resolve(primary))
            health["model_availability"] = result.status
            if result.reason:
                health.update(ok=False, error=result.reason)
                health["health"].update(ok=False, error=result.reason)
        return health

    async def list_codex_cli_models(self) -> dict[str, Any]:
        # A new connection has no provider ID yet. Both pickers should offer
        # exactly the same account-visible IDs as the desk probe.
        if self.context.llm_provider_registry.local_only:
            return {"source": "unverified", "models": [], "error": "Local only disables Codex discovery."}
        catalog = await codex_catalog()
        return {
            "source": "live" if catalog.models is not None else "unverified",
            "models": [{"id": slug, "name": slug} for slug in catalog.models or ()],
            "error": catalog.error or ("Could not verify the Codex catalog." if catalog.models is None else None),
        }

    async def list_model_provider_models(self, provider_id: str) -> dict[str, Any] | None:
        provider = await self.context.model_provider_repo.get(provider_id)
        if provider is None:
            return None
        return await self.fetch_catalog(provider)

    async def fetch_catalog(self, provider: ModelProviderDefinition) -> dict[str, Any]:
        # Use the exact provider snapshot whose destination was checked for consent.
        provider_type = self._provider_type(provider)
        family = self._provider_family(provider)
        registry = self.context.llm_provider_registry
        if registry.local_only and not registry.permits(self._profile_for_provider_health(provider)):
            return self._fallback_model_response(provider, "Local only disables remote discovery.")
        try:
            if provider_type == ModelProviderType.OPENAI_CODEX.value:
                # The CLI's account and the public API can have different model lists.
                config = self._provider_auth_profile(provider)
                if config.get("auth_mode") != "api" and not (
                    config.get("api_key") or config.get("apiKey") or os.getenv("OPENAI_API_KEY")
                ):
                    return self._model_response(provider, **await self.list_codex_cli_models())
            if provider_type == ModelProviderType.OLLAMA.value:
                return await self._list_ollama_models(provider)
            if provider_type in (ModelProviderType.GOOGLE.value, ModelProviderType.ANTHROPIC.value):
                return await self._paged_models(provider, google=provider_type == ModelProviderType.GOOGLE.value)
            if provider_type in {
                ModelProviderType.LM_STUDIO.value, ModelProviderType.VLLM.value, ModelProviderType.OPENROUTER.value,
                ModelProviderType.OPENAI.value,
                ModelProviderType.OPENAI_COMPATIBLE.value,
                ModelProviderType.OPENAI_CODEX.value,
                ModelProviderType.DEEPSEEK.value,
                ModelProviderType.QWEN.value,
            }:
                return await self._list_openai_compatible_models(provider)
            if family in {"xai", "deepseek", "qwen"}:
                return await self._list_openai_compatible_models(provider)
        except (OSError, httpx.TransportError):
            return self._fallback_model_response(provider, "Provider is offline or unreachable.")
        except Exception as exc:
            # Avoid echoing upstream URLs, auth headers, or raw provider messages.
            message = ("Custom base_url is not allowed for this provider."
                       if isinstance(exc, ValueError) and str(exc).startswith("Custom base_url is not allowed")
                       else "Could not verify the provider catalog.")
            return self._fallback_model_response(provider, message)
        return self._fallback_model_response(provider)

    async def sync_mcp_catalog(self, server_id: str | None = None) -> dict[str, Any]:
        return await self.context.sync_mcp_catalog(server_id=server_id)

    async def ensure_builtin_mcp_servers_seeded(self) -> dict[str, Any]:
        seeded = await self.context.ensure_builtin_mcp_servers_seed_data()
        return {server_id: item.model_dump(mode="json") for server_id, item in seeded.items()}

    async def ensure_runtime_adapters_seeded(self) -> None:
        await self.context.ensure_runtime_adapter_seed_data()
