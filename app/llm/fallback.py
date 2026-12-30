from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterator
from typing import Any, Optional

from app.domain import ModelFallbackPolicy, ModelFallbackTarget, ModelProfileDefinition
from app.llm.base import BaseModelClient, ModelMessage, ModelResponse, ModelStreamEvent, ModelUnavailableError

FALLBACK_STATUS_CODES = {401, 403, 408, 409, 425, 429, 500, 502, 503, 504}
FALLBACK_ERROR_MARKERS = (
    "rate limit",
    "rate_limit",
    "too many requests",
    "quota",
    "timeout",
    "timed out",
    "temporarily unavailable",
    "service unavailable",
    "overloaded",
    "connection",
    "connect",
    "network",
    "unauthorized",
    "forbidden",
    "access denied",
    "429",
    "408",
    "401",
    "403",
    "500",
    "502",
    "503",
    "504",
)


class ModelFallbackExhaustedError(RuntimeError):
    """Raised after every fallback candidate has failed for a retryable reason."""

    def __init__(self, message: str, *, attempts: list[dict[str, Any]], last_error: Exception):
        super().__init__(message)
        self.attempts = attempts
        self.last_error = last_error


def fallback_error_category(exc: Exception) -> str | None:
    if isinstance(exc, ModelUnavailableError):
        return "service_unavailable"
    status_code = _exception_status_code(exc)
    if status_code == 404:
        return None
    if status_code in {401, 403}:
        return "auth"
    if status_code == 429 or "rate" in exc.__class__.__name__.lower():
        return "rate_limit"
    if status_code in {408, 425, 504}:
        return "timeout"
    if status_code in {409, 500, 502, 503}:
        return "service_unavailable"

    name = exc.__class__.__name__.lower()
    text = str(exc).lower()
    if "ratelimit" in name or "rate limit" in text or "rate_limit" in text or "too many requests" in text or "quota" in text or "429" in text:
        return "rate_limit"
    if "timeout" in name or "timeout" in text or "timed out" in text or "408" in text:
        return "timeout"
    if any(marker in name for marker in ("connection", "network")) or any(
            marker in text for marker in ("connection", "connect", "network")):
        return "network"
    if any(marker in text for marker in ("unauthorized", "forbidden", "access denied", "401", "403")):
        return "auth"
    if any(marker in text for marker in
           ("temporarily unavailable", "service unavailable", "overloaded", "500", "502", "503", "504")):
        return "service_unavailable"
    return None


def should_try_model_fallback(exc: Exception, policy: ModelFallbackPolicy | None = None) -> bool:
    category = fallback_error_category(exc)
    if category is None:
        return _exception_status_code(exc) != 404 and any(
            marker in str(exc).lower() for marker in FALLBACK_ERROR_MARKERS
        )
    if policy is not None and category not in set(policy.retry_on):
        return False
    return True


def discover_local_backups(profile: ModelProfileDefinition, client: BaseModelClient) -> bool:
    if profile.fallback_strategy != "auto" or profile.fallback_models or _provider_key(profile.provider) != "ollama":
        return False
    from app.llm.ollama import OllamaModelClient
    return isinstance(client, OllamaModelClient) and client.local_inference_configured


def build_fallback_profiles(profile: ModelProfileDefinition) -> list[ModelProfileDefinition]:
    if profile.fallback_strategy == "disabled":
        return []

    # A display catalog is not evidence of deployment, access or compatibility.
    # Local discovery is deferred until a retryable failure or health check.
    profiles: list[ModelProfileDefinition] = []
    seen = {(profile.provider, profile.model, profile.base_url)}
    for index, target in enumerate(profile.fallback_models[:5], start=1):
        if profile.fallback_policy.same_provider_only and target.provider and target.provider != profile.provider:
            continue
        if not _auto_target_compatible(profile, target):
            continue
        fallback_profile = _profile_from_target(profile, target, index=index)
        identity = (fallback_profile.provider, fallback_profile.model, fallback_profile.base_url)
        if identity in seen:
            continue
        seen.add(identity)
        profiles.append(fallback_profile)
    return profiles


class FallbackModelClient:
    """Try backup model profiles only for transient provider/access failures."""

    provider_key = "fallback"

    def __init__(
            self,
            *,
            primary_profile: ModelProfileDefinition,
            primary_client: BaseModelClient,
            fallback_profiles: list[ModelProfileDefinition],
            client_factory: Callable[[ModelProfileDefinition], BaseModelClient],
    ):
        self.profile = primary_profile
        self.primary_client = primary_client
        self.provider_key = str(getattr(primary_client, "provider_key", "fallback"))
        self._client_factory = client_factory
        self._fallback_clients: dict[str, BaseModelClient] = {}
        self._discover_local = discover_local_backups(primary_profile, primary_client)
        self.fallback_profiles = [] if self._discover_local else fallback_profiles

    def __getattr__(self, name: str) -> Any:
        return getattr(self.primary_client, name)

    def local_voice_timeout(self) -> float | None:
        timeout = self.profile.parameters.get("voice_primary_timeout_seconds")
        if (type(timeout) not in {int, float} or not 0 < timeout < float("inf")
                or self.provider_key != "ollama" or not getattr(self.primary_client, "local_inference_configured", False)
                or "timeout" not in self.profile.fallback_policy.retry_on or not self.fallback_profiles):
            return None
        # A shorter deadline can only select a configured backup on the same local endpoint.
        if any(target.provider != self.profile.provider or target.base_url != self.profile.base_url
               or target.model.casefold().endswith((":cloud", "-cloud")) for target in self.fallback_profiles):
            return None
        return float(timeout)

    def start_voice_preload(self, *, standby: bool = False) -> None:
        from app.llm.ollama import OllamaModelClient

        primary = self.primary_client
        if not isinstance(primary, OllamaModelClient):
            preload = getattr(primary, "start_voice_preload", None)
            if preload is not None:
                preload(standby=standby)
            return
        backups = ()
        if not standby and self.local_voice_timeout() is not None:
            backups = tuple(candidate for target in self.fallback_profiles
                            if isinstance(candidate := self._fallback_client(target), OllamaModelClient))
        primary.start_voice_preload(standby=standby, backups=backups)

    def generate_text(
            self,
            messages: list[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        return self._try_call(
            "generate_text",
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    async def agenerate_text(
            self,
            messages: list[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        return await self._atry_call(
            "generate_text",
            "agenerate_text",
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    def generate_structured(
            self,
            messages: list[ModelMessage],
            *,
            schema: dict[str, Any],
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        return self._try_call(
            "generate_structured",
            messages,
            schema=schema,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    async def agenerate_structured(
            self,
            messages: list[ModelMessage],
            *,
            schema: dict[str, Any],
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        return await self._atry_call(
            "generate_structured",
            "agenerate_structured",
            messages,
            schema=schema,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    def stream_text(
            self,
            messages: list[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> Iterator[str]:
        last_error: Exception | None = None
        for _profile, client in self._inference_clients():
            emitted = False
            try:
                stream = client.stream_text(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)
                for chunk in stream:
                    emitted |= bool(chunk)
                    yield chunk
                return
            except Exception as exc:
                if emitted or not should_try_model_fallback(exc, self.profile.fallback_policy):
                    raise
                last_error = exc
        if last_error is not None:
            raise last_error

    def stream_generate_text(
            self,
            messages: list[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> Iterator[ModelStreamEvent]:
        last_error: Exception | None = None
        attempts: list[dict[str, Any]] = []
        for index, (profile, client) in enumerate(self._inference_clients()):
            emitted_text = False
            try:
                stream_method = getattr(client, "stream_generate_text", None)
                if stream_method is None:
                    response = client.generate_text(
                        messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        **kwargs,
                    )
                    yield ModelStreamEvent(
                        response=self._annotate_response(response, profile, index=index, attempts=attempts)
                    )
                    return
                for event in stream_method(
                        messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        **kwargs,
                ):
                    if event.text_delta:
                        emitted_text = True
                    if event.response is not None:
                        event.response = self._annotate_response(
                            event.response,
                            profile,
                            index=index,
                            attempts=attempts,
                        )
                    yield event
                return
            except Exception as exc:
                attempts.append(self._attempt_record(profile, index=index, exc=exc))
                # Once a partial answer is visible, switching models would duplicate or
                # contradict it; surface the failure instead of silently restarting.
                if emitted_text or not should_try_model_fallback(exc, self.profile.fallback_policy):
                    raise
                last_error = exc
        if last_error is not None:
            raise ModelFallbackExhaustedError(
                f"All model fallback attempts failed after {len(attempts)} attempt(s): {last_error}",
                attempts=attempts,
                last_error=last_error,
            ) from last_error

    def count_tokens(self, messages: list[ModelMessage], **kwargs: Any) -> Optional[int]:
        return self.primary_client.count_tokens(messages, **kwargs)

    def embed_texts(self, texts: list[str], **kwargs: Any) -> list[list[float]]:
        return self._try_call("embed_texts", texts, **kwargs)

    def health_check(self) -> dict[str, Any]:
        primary_health = self.primary_client.health_check()
        payload = dict(primary_health)
        payload["primary"] = primary_health
        payload["fallbacks"] = []
        backups = self._installed_backups() if self._discover_local else self._clients(include_primary=False)
        for profile, client in backups:
            health = client.health_check()
            payload["fallbacks"].append(
                {
                    "profile_id": profile.id,
                    "provider": profile.provider,
                    "model": profile.model,
                    **health,
                }
            )
        payload["ok"] = bool(primary_health.get("ok")) or any(item.get("ok") for item in payload["fallbacks"])
        return payload

    def _try_call(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        last_error: Exception | None = None
        attempts: list[dict[str, Any]] = []
        for index, (profile, client) in enumerate(self._inference_clients()):
            try:
                method = getattr(client, method_name)
                response = method(*args, **kwargs)
                return self._annotate_response(response, profile, index=index, attempts=attempts)
            except Exception as exc:
                attempts.append(self._attempt_record(profile, index=index, exc=exc))
                if not should_try_model_fallback(exc, self.profile.fallback_policy):
                    raise
                last_error = exc
        if last_error is not None:
            raise ModelFallbackExhaustedError(
                f"All model fallback attempts failed after {len(attempts)} attempt(s): {last_error}",
                attempts=attempts,
                last_error=last_error,
            ) from last_error

    async def _atry_call(self, sync_method_name: str, async_method_name: str, *args: Any, **kwargs: Any) -> Any:
        last_error: Exception | None = None
        attempts: list[dict[str, Any]] = []
        primary_voice_timeout = kwargs.pop("primary_voice_timeout", None)
        preferred = kwargs.pop("preferred_voice_fallback", None)
        start_index = 0
        selection_reason = None
        grace = 0.0
        voice = primary_voice_timeout is not None and self.local_voice_timeout() is not None
        if voice:
            selection_started = time.perf_counter()
            start_index = self._voice_preference_index(preferred)
            if start_index:
                selection_reason = "same_voice_execution" if preferred.get("scope") == "execution" else "same_voice_turn"
            else:
                start_index, selection_reason, grace = await self._voice_placement(primary_voice_timeout)
            selection_ms = (time.perf_counter() - selection_started) * 1000
            failed_ms = 0.0
        async for index, (profile, client) in self._async_inference_clients(start_index):
            if voice:
                attempt_started = time.perf_counter()
            try:
                async_method = getattr(client, async_method_name, None)
                if async_method is not None:
                    attempt_options = kwargs
                    if index == 0 and primary_voice_timeout is not None:
                        attempt_options = {**kwargs, "primary_voice_timeout": primary_voice_timeout + grace}
                    elif index and voice:
                        from app.llm.ollama import OllamaModelClient
                        if isinstance(client, OllamaModelClient):
                            attempt_options = dict(kwargs)
                            if "service_unavailable" in self.profile.fallback_policy.retry_on:
                                attempt_options["voice_backup"] = True
                            if index == 1 and grace:
                                # Charge only time actually used beyond the fast-switch deadline.
                                spent = max(0.0, failed_ms / 1000 - primary_voice_timeout)
                                attempt_options["voice_backup_timeout"] = client.timeout_seconds - spent
                    response = await async_method(*args, **attempt_options)
                else:
                    sync_method = getattr(client, sync_method_name)
                    response = await asyncio.to_thread(sync_method, *args, **kwargs)
                response = self._annotate_response(response, profile, index=index, attempts=attempts)
                if selection_reason and index == start_index and isinstance(response, ModelResponse):
                    response.usage["model_fallback"]["selection_reason"] = selection_reason
                if voice and isinstance(response, ModelResponse):
                    response.provider_timing_ms["voice_selection_ms"] = selection_ms
                    if grace:
                        response.provider_timing_ms["voice_primary_grace_ms"] = grace * 1000
                    if attempts:
                        response.provider_timing_ms["voice_failed_attempts_ms"] = failed_ms
                return response
            except Exception as exc:
                if voice:
                    failed_ms += (time.perf_counter() - attempt_started) * 1000
                attempts.append(self._attempt_record(profile, index=index, exc=exc))
                if not should_try_model_fallback(exc, self.profile.fallback_policy):
                    raise
                last_error = exc
        if last_error is not None:
            raise ModelFallbackExhaustedError(
                f"All model fallback attempts failed after {len(attempts)} attempt(s): {last_error}",
                attempts=attempts,
                last_error=last_error,
            ) from last_error

    def _voice_preference_index(self, preferred: Any) -> int:
        if not isinstance(preferred, dict) or preferred.get("primary_model") != self.profile.model:
            return 0
        index = preferred.get("fallback_index")
        if type(index) is not int or not 1 <= index <= len(self.fallback_profiles):
            return 0
        target = self.fallback_profiles[index - 1]
        if preferred.get("fallback_model") == target.model and preferred.get("fallback_provider") == target.provider:
            return index
        return 0

    async def _voice_placement(self, timeout: float) -> tuple[int, str | None, float]:
        from app.llm.ollama import OllamaModelClient

        primary = self.primary_client
        if not isinstance(primary, OllamaModelClient):
            return 0, None, 0.0
        reason = primary.voice_preload_status()
        if reason is None:
            return 0, None, 0.0
        # A primary observed during capture can be replaced before recognition finishes.
        # The preload cooldown suppresses repeat loads, not a fresh placement check.
        backups = tuple(self._fallback_client(target) for target in self.fallback_profiles)
        ready = await primary.resident_voice_gpus(tuple(c for c in backups if isinstance(c, OllamaModelClient)))
        if ready and ready[0] is not primary:
            return backups.index(ready[0]) + 1, reason, 0.0
        # Switching away from the only warm GPU model can queue an eviction behind
        # other active requests. Share the first two attempts' existing budget, leaving
        # at least half of the backup's time for loading if the primary really stalls.
        if (ready == (primary,) and not primary.voice_preload_pending()
                and isinstance(backups[0], OllamaModelClient) and timeout == self.local_voice_timeout()):
            grace = min(max(0.0, primary.timeout_seconds - timeout), backups[0].timeout_seconds / 2)
            return 0, None, grace
        return 0, None, 0.0

    def _installed_backups(self) -> list[tuple[ModelProfileDefinition, BaseModelClient]]:
        models = self.primary_client.installed_chat_backups()
        candidates = []
        for index, model in enumerate(models, 1):
            target = ModelFallbackTarget(model=model)
            profile = _profile_from_target(self.profile, target, index=index)
            # An inventory change can assign a different model to the same
            # position. Never share a cached client by position across calls.
            candidates.append((profile, self._client_factory(profile)))
        return candidates

    def _inference_clients(self) -> Iterator[tuple[ModelProfileDefinition, BaseModelClient]]:
        yield self.profile, self.primary_client
        if self._discover_local:
            yield from self._installed_backups()
        else:
            yield from self._clients(include_primary=False)

    async def _async_inference_clients(self, start_index: int):
        if self._discover_local:
            yield 0, (self.profile, self.primary_client)
            for candidate in enumerate(await asyncio.to_thread(self._installed_backups), 1):
                yield candidate
            return
        candidates = enumerate(self._clients())
        if start_index:
            target = self.fallback_profiles[start_index - 1]
            yield start_index, (target, self._fallback_client(target))
        for entry in candidates:
            if not start_index or entry[0] != start_index:
                yield entry

    def _clients(self, *, include_primary: bool = True) -> Iterator[tuple[ModelProfileDefinition, BaseModelClient]]:
        if include_primary:
            yield self.profile, self.primary_client
        for profile in self.fallback_profiles:
            yield profile, self._fallback_client(profile)

    def _fallback_client(self, profile: ModelProfileDefinition) -> BaseModelClient:
        client = self._fallback_clients.get(profile.id)
        if client is None:
            client = self._client_factory(profile)
            self._fallback_clients[profile.id] = client
        return client

    def _attempt_record(self, profile: ModelProfileDefinition, *, index: int, exc: Exception) -> dict[str, Any]:
        return {
            "provider": profile.provider,
            "model": profile.model,
            "fallback_index": index,
            "error_type": exc.__class__.__name__,
            "error": str(exc),
            "retryable": should_try_model_fallback(exc, self.profile.fallback_policy),
            "category": fallback_error_category(exc),
        }

    def _annotate_response(
            self,
            response: Any,
            profile: ModelProfileDefinition,
            *,
            index: int,
            attempts: list[dict[str, Any]],
    ) -> Any:
        if not isinstance(response, ModelResponse) or index == 0:
            return response
        usage = dict(response.usage or {})
        usage["model_fallback"] = {
            "used": True,
            "primary_provider": self.profile.provider,
            "primary_model": self.profile.model,
            "fallback_provider": profile.provider,
            "fallback_model": profile.model,
            "fallback_index": index,
            "attempts": attempts,
        }
        response.usage = usage
        return response


def _profile_from_target(
        profile: ModelProfileDefinition,
        target: ModelFallbackTarget,
        *,
        index: int,
) -> ModelProfileDefinition:
    parameters = dict(profile.parameters)
    parameters.update(target.parameters)
    return ModelProfileDefinition(
        id=f"{profile.id}-fallback-{index}",
        name=target.name or f"{profile.name} fallback {index}",
        provider=(target.provider or profile.provider).strip(),
        model=target.model.strip(),
        description=target.description or f"Fallback model {index} for {profile.name}",
        base_url=target.base_url if target.base_url is not None else profile.base_url,
        api_key_ref=target.api_key_ref if target.api_key_ref is not None else profile.api_key_ref,
        temperature=target.temperature if target.temperature is not None else profile.temperature,
        max_tokens=target.max_tokens if target.max_tokens is not None else profile.max_tokens,
        context_window=target.context_window if target.context_window is not None else profile.context_window,
        top_p=target.top_p if target.top_p is not None else profile.top_p,
        supports_tools=target.supports_tools if target.supports_tools is not None else profile.supports_tools,
        supports_structured_output=(
            target.supports_structured_output
            if target.supports_structured_output is not None
            else profile.supports_structured_output
        ),
        supports_vision=target.supports_vision if target.supports_vision is not None else profile.supports_vision,
        supports_streaming=target.supports_streaming if target.supports_streaming is not None else profile.supports_streaming,
        parameters=parameters,
        fallback_strategy="disabled",
        fallback_models=[],
        fallback_policy=profile.fallback_policy,
        framework_hints=profile.framework_hints,
    )


def _exception_status_code(exc: Exception) -> int | None:
    status_code = getattr(exc, "status_code", None)
    if isinstance(status_code, int):
        return status_code
    response = getattr(exc, "response", None)
    response_status = getattr(response, "status_code", None)
    return response_status if isinstance(response_status, int) else None


def _provider_key(provider: str) -> str:
    return provider.strip().lower().replace("-", "_")


def _auto_target_compatible(profile: ModelProfileDefinition, target: ModelFallbackTarget) -> bool:
    if not profile.fallback_policy.require_capability_match:
        return True
    # Preserve the operator-verified, unannotated target contract. When a
    # target declares capabilities it must cover every required feature.
    flags = ("supports_tools", "supports_structured_output", "supports_vision", "supports_streaming")
    if all(getattr(target, flag) is None for flag in flags):
        return True
    return all(not getattr(profile, flag) or getattr(target, flag) for flag in flags)
