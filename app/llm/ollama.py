"""Ollama client for local generation, voice model preloading and embeddings.

OllamaModelClient handles chat, structured output, streaming and health checks.
It detects local runners for vision and System One routing, recovers the voice
runner and shares its GPU layer limit across local clients. Background inference
yields to foreground turns through conversation_turn_control.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import ssl
import time
from copy import copy
from contextlib import contextmanager
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import Event
from typing import Any, Dict, Iterator, List, Optional
from urllib.parse import urlparse, urlunparse
from uuid import uuid4

import httpx

from app.core.config import get_settings
from app.domain import ModelProfileDefinition
from app.llm.base import ModelMessage, ModelResponse, ModelToolCall, ModelUnavailableError
from app.llm.registry import LLMEnvironmentConfig
from app.services.conversation_turn_control import (
    SCHEDULED_INFERENCE, background_inference_active, run_when_foreground_idle,
)

logger = logging.getLogger(__name__)
_LOCAL_OLLAMA_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}
_VOICE_PRELOAD_RETRY_SECONDS = 15
_VOICE_STANDBY_PRELOAD_SECONDS = 180
_VOICE_CUDA_RETRY_SECONDS = 60

# Separate sockets handle live media and voice tasks. Share the active GPU
# limit across clients of the same local runner without editing its profile.
_LIVE_LIMITS: dict[tuple[str, str], dict[object, int]] = {}


@contextmanager
def share_live_gpu(base_url: str, model: str, layers: int):
    key = (base_url, model)
    ticket = object()
    limits = _LIVE_LIMITS.setdefault(key, {})
    limits[ticket] = layers
    try:
        yield
    finally:
        limits.pop(ticket)
        if not limits:
            _LIVE_LIMITS.pop(key, None)


@lru_cache(maxsize=128)
def _cpu_recovery_hint(base_url: str, model: str, num_ctx: int | None, num_gpu: int | None) -> Event:
    return Event()


@dataclass
class _RunnerPreload:
    chat_load_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task[None] | None = None
    next_attempt: float = 0
    waiters: int = 0
    cuda_retry_after: float = 0
    preview_retry_after: float = 0
    deferred_to_backup: bool = False


class OllamaVoiceRunnerCoolingDown(RuntimeError):
    """A recently failed local primary can defer to the configured voice backup."""


@lru_cache(maxsize=64)
def _runner_preload(base_url: str, model: str, num_ctx: int | None, num_gpu: int | None,
                    cpu_fallback: bool) -> _RunnerPreload:
    return _RunnerPreload()


def resolve_ollama_base_url(configured: str | None) -> str:
    base_url = configured or "http://localhost:11434"
    parsed = urlparse(base_url)
    if (Path("/.dockerenv").exists() and parsed.hostname in {"localhost", "127.0.0.1"}
            and (parsed.port or 11434) == 11434):
        netloc = f"host.docker.internal:{parsed.port}" if parsed.port else "host.docker.internal"
        return urlunparse(parsed._replace(netloc=netloc))
    return base_url


class OllamaModelClient:
    provider_key = "ollama"
    voice_runner_uses_cpu = False
    _preview_state: _RunnerPreload | None = None

    def __init__(self, profile: ModelProfileDefinition, env_config: LLMEnvironmentConfig):
        self.profile = profile
        self.base_url = resolve_ollama_base_url(profile.base_url or env_config.ollama_base_url)
        self.timeout_seconds = self._timeout_seconds()

    async def local_model_capabilities(self) -> set[str] | None:
        """Ask the configured local server for metadata only, without loading the model."""
        if not self.local_inference_configured:
            return None
        try:
            async with self._inference_client(timeout=1.5) as client:
                result = await client.post(self.base_url.rstrip("/") + "/api/show", json={"model": self.profile.model})
                if result.status_code == 404:
                    # Older installations may lack the show API. Only an explicit
                    # missing model response is evidence of an unavailable tag.
                    body = result.json()
                    if isinstance(body, dict) and "not found" in str(body.get("error", "")).lower():
                        return set()
                body = result.raise_for_status().json()
        except (httpx.ConnectError, httpx.ConnectTimeout):
            raise
        except (httpx.HTTPError, ValueError):
            return None
        flags = body.get("capabilities") if isinstance(body, dict) else None
        if not isinstance(flags, list) or not flags or not all(isinstance(flag, str) for flag in flags):
            return None
        return set(flags)

    @property
    def local_vision_configured(self) -> bool:
        return self.profile.supports_vision and self.local_inference_configured

    @property
    def local_inference_configured(self) -> bool:
        url = urlparse(self.base_url)
        return (url.scheme in {"http", "https"}
                and url.hostname in _LOCAL_OLLAMA_HOSTS
                and not self.profile.model.casefold().endswith((":cloud", "-cloud"))
                and not (url.username or url.password or url.path.rstrip("/") or url.query or url.fragment))

    @property
    def system_one_routing_enabled(self) -> bool:
        return self.profile.parameters.get("system_one_router") is True

    async def ascore_system_one(self, *, state: dict[str, Any], questions: dict[str, Any]) -> dict[str, Any]:
        if not self.system_one_routing_enabled or not self.local_inference_configured:
            raise ValueError("System One routing requires a configured local Ollama decision model.")
        async with self._inference_client(timeout=self.timeout_seconds) as client:
            response = await client.post(
                f"{self.base_url.rstrip('/')}/v1/systemone",
                json={"model": self.profile.model, "state": state, "questions": questions},
            )
            response.raise_for_status()
            result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Invalid Ollama System One response.")
        return result

    def require_installed_vision_model(self) -> None:
        if not self.local_vision_configured:
            raise ValueError("A local Ollama vision profile is required.")
        self.require_installed_model()

    def require_installed_model(self) -> None:
        if not self.local_inference_configured:
            raise ValueError("An installed local Ollama model is required.")
        response = httpx.get(self.base_url.rstrip("/") + "/api/tags", timeout=min(self.timeout_seconds, 10),
                             trust_env=False, verify=self._http_verification())
        response.raise_for_status()
        model_name = self.profile.model if ":" in self.profile.model.rsplit("/", 1)[-1] else self.profile.model + ":latest"
        if not any(item.get("name") == model_name and item.get("size", 0) > 0
                   and (item.get("details") or {}).get("format") == "gguf"
                   and not (item.get("remote_model") or item.get("remote_host"))
                   for item in response.json().get("models", [])):
            raise ValueError("The selected model is not installed on the local Ollama server.")

    def installed_chat_backups(self) -> list[str]:
        """Inspect local metadata on failure or explicit health checks, without pulling models or sending prompts."""
        if not self.local_inference_configured:
            return []
        deadline = time.monotonic() + min(self.timeout_seconds, 2)
        name = self.profile.model
        if ":" not in name.rsplit("/", 1)[-1]:
            name += ":latest"
        required = {"completion"}
        if self.profile.fallback_policy.require_capability_match:
            if self.profile.supports_tools:
                required.add("tools")
            if self.profile.supports_vision:
                required.add("vision")
            if self.profile.parameters.get("think", self.profile.parameters.get("enable_thinking")):
                required.add("thinking")
        context = self.profile.parameters.get("num_ctx") or self.profile.context_window
        found = []
        with httpx.Client(base_url=self.base_url, trust_env=False) as http:
            try:
                listing = http.get("/api/tags", timeout=min(self.timeout_seconds, 1)).raise_for_status().json()
            except (httpx.HTTPError, ValueError):
                return []
            if not isinstance(listing, dict) or not isinstance(listing.get("models"), list):
                return []
            local = {row["name"]: row for row in listing["models"]
                     if isinstance(row, dict) and isinstance(row.get("name"), str)
                     and row["name"] and row["name"] == row["name"].strip()
                     and isinstance(row.get("digest"), str) and row["digest"]
                     and not row["name"].casefold().endswith((":cloud", "-cloud"))
                     and not (row.get("remote_model") or row.get("remote_host"))
                     and isinstance(row.get("details"), dict) and row["details"].get("format") == "gguf"
                     and type(row.get("size")) is int and row["size"] > 0}
            primary = local.pop(name, None)
            # A removed tag has no size to match. Start with the smallest local
            # candidates in that case. Never treat an invalid or remote entry
            # for the selected model as a missing tag.
            if primary is None and any(isinstance(row, dict) and row.get("name") == name
                                       for row in listing["models"]):
                return []
            candidates = sorted(
                (model for model, row in local.items() if not primary or row["size"] <= primary["size"]),
                key=lambda model: (-local[model]["size"] if primary else local[model]["size"], model),
            )
            seen = {primary["digest"]} if primary else set()
            probes = 0
            for model in candidates:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or len(found) == 2 or probes == 6:
                    break
                digest = local[model]["digest"]
                if digest in seen:
                    continue
                seen.add(digest)
                probes += 1
                try:
                    info = http.post("/api/show", json={"model": model}, timeout=remaining).raise_for_status().json()
                except (httpx.HTTPError, ValueError):
                    continue
                if (not isinstance(info, dict) or info.get("remote_model") or info.get("remote_host")
                        or not isinstance(info.get("capabilities"), list)
                        or not all(cap in info["capabilities"] for cap in required)):
                    continue
                if type(context) is int and context > 0:
                    details = info.get("model_info")
                    if not isinstance(details, dict) or not any(
                            key.endswith(".context_length") and type(value) is int and value >= context
                            for key, value in details.items()):
                        continue
                found.append(model)
        return found

    def _timeout_seconds(self) -> float:
        raw = self.profile.parameters.get("request_timeout_seconds")
        if raw is None:
            raw = self.profile.parameters.get("timeout_seconds")
        if raw is None:
            return get_settings().llm_request_timeout_seconds
        try:
            timeout = float(raw)
        except (TypeError, ValueError):
            return get_settings().llm_request_timeout_seconds
        return max(timeout, 0.1)

    def _payload(
            self,
            messages: List[ModelMessage],
            *,
            temperature: Optional[float],
            max_tokens: Optional[int],
            stream: bool,
            format_schema: Optional[Dict[str, Any]] = None,
            tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.profile.model,
            "messages": self._to_ollama_messages(messages),
            "stream": stream,
            "options": {},
        }
        # Ollama's chat API accepts the same function-tool shape used by the
        # OpenAI-compatible adapters. Preserve tool calls/results across turns
        # so local models can actually invoke Agency tools instead of emitting
        # textual pseudo-calls.
        if tools:
            payload["tools"] = tools
        if temperature is not None or self.profile.temperature is not None:
            payload["options"]["temperature"] = temperature if temperature is not None else self.profile.temperature
        if max_tokens is not None or self.profile.max_tokens is not None:
            payload["options"]["num_predict"] = max_tokens if max_tokens is not None else self.profile.max_tokens
        for option, minimum in (("num_gpu", 0), ("num_ctx", 1)):
            value = self.profile.parameters.get(option)
            if type(value) is int and value >= minimum:
                payload["options"][option] = value
        limits = _LIVE_LIMITS.get((self.base_url, self.profile.model))
        if limits and self.local_inference_configured:
            cap = min(limits.copy().values())
            payload["options"]["num_gpu"] = min(cap, payload["options"].get("num_gpu", cap))
        if format_schema is not None:
            payload["format"] = format_schema
        think = self.profile.parameters.get("think")
        if think is None and (enabled := self.profile.parameters.get("enable_thinking")) is not None:
            think = bool(enabled)
        if think is not None:
            payload["think"] = think if isinstance(think, str) and think else bool(think)
        keep_alive = self.profile.parameters.get("keep_alive")
        # An empty chat with a zero duration is an unload, not a speculative preload.
        if messages and (type(keep_alive) in {int, float} or isinstance(keep_alive, str) and keep_alive.strip()):
            payload["keep_alive"] = keep_alive
        return payload

    @staticmethod
    def _to_ollama_messages(messages: List[ModelMessage]) -> List[Dict[str, Any]]:
        payload: List[Dict[str, Any]] = []
        for message in messages:
            item: Dict[str, Any] = {
                "role": message.role,
                "content": message.content,
            }
            if isinstance(message.content, list):
                text_parts = []
                images = []
                for part in message.content:
                    if part.get("type") == "text":
                        text_parts.append(part["text"])
                    elif part.get("type") == "image_url":
                        header, _, encoded = part["image_url"]["url"].partition(",")
                        if header not in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"} or not encoded:
                            raise ValueError("Ollama image input requires an inline PNG, JPEG, or WebP image.")
                        images.append(encoded)
                    else:
                        raise ValueError("Unsupported Ollama content block.")
                item["content"] = "\n".join(text_parts)
                if images:
                    item["images"] = images
            if message.name:
                item["tool_name" if message.role == "tool" else "name"] = message.name
            if message.tool_call_id:
                item["tool_call_id"] = message.tool_call_id
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "function": {
                            "name": tool_call.name,
                            "arguments": tool_call.arguments or {},
                        }
                    }
                    for tool_call in message.tool_calls
                ]
            payload.append(item)
        return payload

    def _recovery_hint(self, payload: dict[str, Any]) -> Event | None:
        options = payload["options"]
        if (options.get("num_gpu") == 0
                or self.profile.parameters.get("cuda_recovery") == "retry"
                or self.profile.parameters.get("cpu_fallback_on_cuda_error", True) is not True
                or urlparse(self.base_url).hostname not in _LOCAL_OLLAMA_HOSTS
                or any(message.get("images") for message in payload["messages"])):
            return None
        return _cpu_recovery_hint(self.base_url.rstrip("/"), self.profile.model, options.get("num_ctx"),
                                  options.get("num_gpu"))

    @staticmethod
    def _runner_error(response: httpx.Response) -> str | None:
        if response.status_code != 500:
            return None
        try:
            error = response.json()
        except ValueError:
            return None
        if not isinstance(error, dict) or set(error) != {"error"} or not isinstance(error["error"], str):
            return None
        detail = error["error"].casefold()
        # The local server can observe either the runner's closed response
        # or its process exit first. A bare EOF can also be a parsing error.
        if (detail == "an error was encountered while running the model: unexpected eof"
                or detail.partition(",")[0] == "model runner has unexpectedly stopped"):
            return "runner"
        return "cuda" if "cuda error" in detail else None

    def _runner_retry(self, response: httpx.Response, payload: dict[str, Any], hint: Event | None,
                      *, allow_same_device: bool = True, voice_backup: bool = False) -> tuple[dict[str, Any], str] | None:
        """Retry only inference. No model output has been delivered and tool receipts stay in place."""
        failure = self._runner_error(response)
        if self._preview_state is not None:
            # /api/ps may briefly list a dead worker. A second preview must
            # not start a cold load while Ollama is removing that entry.
            if failure:
                self._preview_state.preview_retry_after = time.monotonic() + 5
            return None
        if not failure or (failure == "cuda" and payload["options"].get("num_gpu") == 0):
            return None
        recovery = self.profile.parameters.get("cuda_recovery")
        retry_first = voice_backup and hint is not None and recovery is None
        if (allow_same_device and (failure == "runner" or retry_first or recovery == "retry")
                and self.local_inference_configured and payload["messages"] and not payload["stream"]
                and not any(message.get("images") for message in payload["messages"])
                and "service_unavailable" in self.profile.fallback_policy.retry_on):
            # Ollama can replace a crashed runner on the next request. Leave device placement to the profile.
            logger.warning("Local Ollama returned a %s error for %s. Retrying with unchanged settings.",
                           failure, self.profile.model)
            return payload, failure
        if failure == "cuda" and hint is not None:
            logger.warning("Local Ollama returned a CUDA error for %s. Retrying on CPU.", self.profile.model)
            return {**payload, "options": {**payload["options"], "num_gpu": 0}}, failure
        return None

    def _has_resident_cpu_runner(self, response: httpx.Response, payload: dict[str, Any]) -> bool:
        return any(type(row.get("size_vram")) is int and row["size_vram"] == 0
                   for row in self._resident_runners(response, payload))

    def _resident_runners(self, response: httpx.Response, payload: dict[str, Any]) -> list[dict[str, Any]]:
        response.raise_for_status()
        data = response.json()
        models = data.get("models") if isinstance(data, dict) else None
        if not isinstance(models, list):
            return []
        name = self.profile.model
        if ":" not in name.rsplit("/", 1)[-1]:
            name += ":latest"
        requested_context = payload["options"].get("num_ctx")
        return [
            row for row in models if isinstance(row, dict) and row.get("name") == name
            and (requested_context is None or row.get("context_length") == requested_context)
        ]

    def _preload_state(self, payload: dict[str, Any]) -> _RunnerPreload:
        options = payload["options"]
        return _runner_preload(self.base_url.rstrip("/"), self.profile.model, options.get("num_ctx"),
                               options.get("num_gpu"), self._recovery_hint(payload) is not None)

    async def prepare_chat_runner(self, on_loading: Callable[[], Awaitable[None]]) -> None:
        """Load a cold local runner without sending the user's prompt or spending its reply budget."""
        if not self.local_inference_configured:
            return
        limit = get_settings().ollama_chat_load_timeout_seconds
        if not limit:
            return
        payload = self._payload([], temperature=None, max_tokens=None, stream=False)
        # Match the real runner's context and placement. Empty messages must never unload it.
        payload["options"] = {k: v for k, v in payload["options"].items() if k in {"num_ctx", "num_gpu"}}
        state = self._preload_state(payload)
        try:
            async with asyncio.timeout(limit), state.chat_load_lock, self._inference_client() as http:
                listing = await http.get(self.base_url.rstrip("/") + "/api/ps", timeout=min(2, limit))
                if self._resident_runners(listing, payload):
                    return
                await on_loading()
                await self._apost_chat(http, payload, time.perf_counter(), timeout=limit)
        except (httpx.HTTPError, ValueError, ModelUnavailableError):
            # Older servers may lack the residency probe or empty chat support.
            # Leave inference, recovery and model fallback to the normal request.
            logger.info("Could not pre-load %s, continuing with normal chat.", self.profile.model)

    def voice_preload_pending(self) -> bool:
        payload = self._payload([], temperature=None, max_tokens=None, stream=False)
        task = self._preload_state(payload).task
        return bool(task and task.get_loop() is asyncio.get_running_loop() and not task.done() and not task.cancelling())

    def voice_preload_status(self) -> str | None:
        """Describe the preparation stage for the fallback audit, independent of placement."""
        if self.profile.parameters.get("voice_preload", True) is not True:
            return None
        if self.voice_preload_pending():
            return "resident_backup_during_preload"
        payload = self._payload([], temperature=None, max_tokens=None, stream=False)
        state = self._preload_state(payload)
        if time.monotonic() < state.next_attempt:
            return "resident_backup_before_preload" if state.deferred_to_backup else "resident_backup_after_preload"
        # A long transcription or workflow handoff can outlast the preload cooldown.
        return "resident_backup_at_dispatch"

    def _gpu_runner_in(self, listing: httpx.Response) -> dict[str, Any] | None:
        if not self.local_inference_configured:
            return None
        payload = self._payload([], temperature=None, max_tokens=None, stream=False)
        hint = self._recovery_hint(payload)
        if payload["options"].get("num_gpu") == 0 or (hint is not None and hint.is_set()):
            return None
        return next((row for row in self._resident_runners(listing, payload)
                     if type(row.get("size_vram")) is int and row["size_vram"] > 0), None)

    def _voice_state(self) -> _RunnerPreload:
        return self._preload_state(self._payload([], temperature=None, max_tokens=None, stream=False))

    def for_voice_preview(self) -> OllamaModelClient:
        """Preview checks have no recovery budget. Keep the main agent's settings intact."""
        judge = copy(self)
        judge._preview_state = self._preview_state or self._voice_state()
        judge.profile = self.profile.model_copy(update={
            "parameters": {**self.profile.parameters, "think": False, "cpu_fallback_on_cuda_error": False},
        })
        return judge

    def _http_verification(self) -> bool | ssl.SSLContext:
        if self.local_inference_configured and urlparse(self.base_url).scheme == "http":
            # Loading a CA bundle for each plain HTTP request on Windows can take
            # longer than the voice probe itself. Include the installation check
            # and router in this fast path. Unexpected TLS must still fail closed.
            return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        return True

    def _inference_client(self, **options: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(trust_env=False, verify=self._http_verification(), **options)

    async def _voice_listing(self) -> httpx.Response:
        async with asyncio.timeout(0.5), self._inference_client() as client:
            return await client.get(self.base_url.rstrip("/") + "/api/ps", timeout=0.5)

    async def resident_voice_gpus(
            self, backups: tuple[OllamaModelClient, ...],
    ) -> tuple[OllamaModelClient, ...]:
        """Use one placement snapshot for both dispatch order and the cold-start decision."""
        if not self.local_inference_configured:
            return ()
        try:
            listing = await self._voice_listing()
            return tuple(model for model in (self, *backups)
                         if model.base_url == self.base_url and model._gpu_runner_in(listing))
        except (TimeoutError, httpx.HTTPError, ValueError):
            return ()

    async def resident_voice_runner(
            self, backups: tuple[OllamaModelClient, ...], *, allow_cpu: bool = False,
    ) -> OllamaModelClient | None:
        """Prefer any configured resident GPU. Only bounded interruption checks opt into CPU."""
        if not self.local_inference_configured:
            return None
        try:
            response = await self._voice_listing()
            local = [model for model in (self, *backups)
                     if model.base_url == self.base_url and model.local_inference_configured]
            if allow_cpu:
                now = time.monotonic()
                local = [model for model in local if now >= model._voice_state().preview_retry_after]
            for model in local:
                row = model._gpu_runner_in(response)
                if row:
                    if allow_cpu and type(row.get("size")) is int and row["size_vram"] < row["size"]:
                        # A partially offloaded runner also needs time for CPU decoding.
                        runner = copy(model)
                        runner.voice_runner_uses_cpu = True
                        return runner
                    return model
            if allow_cpu:
                for model in local:
                    payload = model._payload([], temperature=None, max_tokens=None, stream=False)
                    if payload["options"].get("num_gpu") != 0 and model._recovery_hint(payload) is None:
                        continue
                    if model._has_resident_cpu_runner(response, payload):
                        # A CUDA fallback can outlive the request that loaded it.
                        # Match that placement without changing the next answer.
                        runner = copy(model)
                        runner.voice_runner_uses_cpu = True
                        runner._preview_state = model._voice_state()
                        runner.profile = model.profile.model_copy(update={
                            "parameters": {**model.profile.parameters, "num_gpu": 0},
                        })
                        return runner
            return None
        except (TimeoutError, httpx.HTTPError, ValueError):
            return None

    def start_voice_preload(self, *, standby: bool = False, backups: tuple[OllamaModelClient, ...] = ()) -> None:
        if (not self.local_inference_configured or self.profile.parameters.get("voice_preload", True) is not True
                or background_inference_active()):
            return
        # A decode prepares the GPU for the first reply without sending standby audio.
        messages = [ModelMessage(role="user", content="Ready?")] if standby else []
        payload = self._payload(messages, temperature=None, max_tokens=1 if standby else None, stream=False)
        payload["options"] = {name: value for name, value in payload["options"].items()
                              if name in {"num_ctx", "num_gpu"} or standby and name == "num_predict"}
        state = self._preload_state(payload)
        now = time.monotonic()
        # A speech preview may yield to a hot backup. A later idle standby can still prepare the primary.
        if ((state.task is not None and not state.task.done()) or now < state.cuda_retry_after
                or (now < state.next_attempt and not (standby and state.deferred_to_backup))):
            return
        state.deferred_to_backup = False
        state.task = asyncio.create_task(self._preload_voice_runner(payload, state, standby=standby, backups=backups))

    async def _preload_voice_runner(self, payload: dict[str, Any], state: _RunnerPreload, *, standby: bool,
                                    backups: tuple[OllamaModelClient, ...]) -> None:
        started_at = time.perf_counter()
        timeout = max(self.timeout_seconds, _VOICE_STANDBY_PRELOAD_SECONDS) if standby else self.timeout_seconds
        try:
            async with asyncio.timeout(timeout), self._inference_client() as client:
                base_url = self.base_url.rstrip("/")
                if not standby:
                    try:
                        listing = await client.get(base_url + "/api/ps", timeout=min(2, self.timeout_seconds))
                        runners = self._resident_runners(listing, payload)
                        # Loading a cold primary can evict the only ready runner before speech is transcribed.
                        # Share a short-lived hint only. Each turn rechecks its own configured candidates.
                        if (backups and not self._gpu_runner_in(listing)
                                and any(model._gpu_runner_in(listing) for model in backups)):
                            state.deferred_to_backup = True
                            return
                    except (httpx.HTTPError, ValueError):
                        runners = []
                    hint = self._recovery_hint(payload)
                    use_cpu = payload["options"].get("num_gpu") == 0 or (hint is not None and hint.is_set())
                    if any(type(row.get("size_vram")) is int and (row["size_vram"] == 0) == use_cpu for row in runners):
                        return
                await asyncio.to_thread(self.require_installed_model)
                await self._apost_chat(client, payload, started_at, timeout=timeout)
                logger.info("Preloaded local Ollama voice runner %s in %.2f seconds.",
                            self.profile.model, time.perf_counter() - started_at)
        except Exception:
            logger.info("Local Ollama voice preload unavailable for %s. The normal turn can still run.",
                        self.profile.model)
        finally:
            # Several previews can arrive for one utterance. Do not probe the same runner for each one.
            state.next_attempt = time.monotonic() + _VOICE_PRELOAD_RETRY_SECONDS
            state.task = None

    def generate_text(
            self,
            messages: List[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        started_at = time.perf_counter()
        url = self.base_url.rstrip("/") + "/api/chat"
        payload = self._payload(
            messages, temperature=temperature, max_tokens=max_tokens, stream=False,
            format_schema=kwargs.get("format"), tools=kwargs.get("tools"),
        )
        has_images = any(message.get("images") for message in payload["messages"])
        if has_images:
            self.require_installed_vision_model()
        hint = self._recovery_hint(payload)
        if hint is not None and hint.is_set():
            try:
                resident = httpx.get(self.base_url.rstrip("/") + "/api/ps", timeout=min(2, self.timeout_seconds),
                                     trust_env=False)
                if self._has_resident_cpu_runner(resident, payload):
                    payload["options"]["num_gpu"] = 0
                else:
                    hint.clear()
            except (httpx.HTTPError, ValueError):
                hint.clear()
        response = httpx.post(url, json=payload, timeout=self.timeout_seconds, trust_env=False)
        elapsed = time.perf_counter() - started_at
        remaining = self.timeout_seconds - elapsed
        recovery = self._runner_retry(response, payload, hint) if remaining > 0 else None
        failed_attempt = None
        if recovery is not None:
            retry, failure = recovery
            failed_attempt = (failure, elapsed)
            response = httpx.post(url, json=retry, timeout=remaining, trust_env=False)
            if hint is not None and response.is_success:
                hint.set()
        if hint is not None and payload["options"].get("num_gpu") == 0 and not response.is_success:
            hint.clear()
        self._raise_chat_error(response, payload["model"])
        return self._chat_response(response.json(), started_at, failed_attempt)

    def _chat_response(self, data: dict[str, Any], started_at: float,
                       failed_attempt: tuple[str, float] | None = None) -> ModelResponse:
        message = data.get("message", {})
        content = message.get("content")
        if isinstance(content, str):
            # Some local runners put a draft in content even with thinking disabled.
            # Only recognize the standalone boundary outside quoted code examples.
            separator = r"(?m)^[ \t]*</think>[ \t]*\r?$"
            boundary = re.search(separator, content)
            if boundary:
                before = content[:boundary.start()]
                if not re.search(r"(?m)^\s*(?:```|~~~)", before) and (
                        "<think>" not in before or before.lstrip().startswith("<think>")):
                    content = content[boundary.end():].strip()
                    # A runner can repeat the same final segment to the token cap.
                    # Preserve ordinary repetition, distinct answers and code samples.
                    if "</think>" in content and not re.search(r"(?m)^\s*(?:```|~~~)", content):
                        parts = [part.strip() for part in re.split(separator, content) if part.strip()]
                        if len(parts) > 1 and len(set(parts)) == 1:
                            content = parts[0]
        tool_calls: List[ModelToolCall] = []
        for tool_call in message.get("tool_calls", []) or []:
            function = tool_call.get("function", {}) if isinstance(tool_call, dict) else {}
            if not isinstance(function, dict):
                continue
            name = function.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            arguments = function.get("arguments", {})
            if not isinstance(arguments, dict):
                try:
                    decoded = json.loads(arguments)
                except (TypeError, json.JSONDecodeError):
                    decoded = None
                arguments = decoded if isinstance(decoded, dict) else {"raw": str(arguments)}
            tool_calls.append(
                ModelToolCall(
                    # The first anonymous call in every round is not the same
                    # reviewed invocation. Keep its receipt independent.
                    id=str(tool_call.get("id") or f"ollama-call-{uuid4()}"),
                    name=name,
                    arguments=arguments,
                    raw=tool_call,
                )
            )
        usage = {}
        for source, target in (("prompt_eval_count", "prompt_tokens"), ("eval_count", "completion_tokens"),
                               ("prompt_eval_cached_count", "cached_tokens")):
            count = data.get(source)
            if type(count) is int and count >= 0:
                usage[target] = count
        timing_ns = {}
        for source, target in (
                ("total_duration", "provider_total_ms"),
                ("load_duration", "provider_load_ms"),
                ("prompt_eval_duration", "provider_prompt_eval_ms"),
                ("eval_duration", "provider_eval_ms"),
        ):
            duration = data.get(source)
            if type(duration) is int and duration >= 0:
                timing_ns[target] = duration
        if len(timing_ns) == 4:
            # The provider reports only these phases. A remainder has no known cause.
            remainder = timing_ns["provider_total_ms"] - sum(
                timing_ns[key] for key in ("provider_load_ms", "provider_prompt_eval_ms", "provider_eval_ms")
            )
            if remainder >= 0:
                timing_ns["provider_unattributed_ms"] = remainder
        timing_ms = {key: value / 1_000_000 for key, value in timing_ns.items()}
        if failed_attempt is not None:
            failure, seconds = failed_attempt
            timing_ms[f"{failure}_failed_attempt_ms"] = seconds * 1000
        return ModelResponse(
            content=content,
            tool_calls=tool_calls,
            usage=usage,
            raw_response=data,
            provider=self.profile.provider,
            model=self.profile.model,
            latency_ms=(time.perf_counter() - started_at) * 1000,
            provider_timing_ms=timing_ms,
        )

    def generate_structured(
            self,
            messages: List[ModelMessage],
            *,
            schema: Dict[str, Any],
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        request_kwargs = dict(kwargs)
        tools = request_kwargs.pop("tools", None)
        response = self.generate_text(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            format=schema,
            tools=tools,
            **request_kwargs,
        )
        return self._decode_structured_content(response)

    async def agenerate_structured(
            self,
            messages: List[ModelMessage],
            *,
            schema: Dict[str, Any],
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        return self._decode_structured_content(await self.agenerate_text(
            messages, temperature=temperature, max_tokens=max_tokens, format=schema, **kwargs,
        ))

    async def agenerate_text(
            self,
            messages: List[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> ModelResponse:
        """Allow cancellation to close the Ollama request before any reply is consumed."""
        async def request() -> ModelResponse:
            return await self._agenerate_chat(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)

        check_running = SCHEDULED_INFERENCE.get()
        if check_running is not None and self.local_inference_configured:
            # Apply priority at the local provider, including through a fallback wrapper.
            # Retrying inference preserves the workflow's prior tool receipts.
            return await run_when_foreground_idle(request, check_running=check_running, scheduled=True)
        return await request()

    async def _agenerate_chat(
            self,
            messages: List[ModelMessage],
            *,
            temperature: Optional[float],
            max_tokens: Optional[int],
            **kwargs: Any,
    ) -> ModelResponse:
        voice_timeout = kwargs.get("primary_voice_timeout")
        # A partially CPU-resident model needs its normal inference budget.
        if voice_timeout and (self.base_url, self.profile.model) in _LIVE_LIMITS:
            voice_timeout = min(90, self.timeout_seconds)
        voice_budget = (
            min(voice_timeout, self.timeout_seconds)
            if type(voice_timeout) in {int, float} and voice_timeout > 0 else None
        )
        voice_backup = kwargs.get("voice_backup") is True and voice_budget is None
        request_budget = self.timeout_seconds if voice_backup else voice_budget
        if (remaining := kwargs.get("voice_backup_timeout")) is not None:
            request_budget = min(self.timeout_seconds, remaining)
            if request_budget <= 0:
                raise TimeoutError("Local voice inference budget exhausted")
        payload = self._payload(messages, temperature=temperature, max_tokens=max_tokens,
                                stream=False, format_schema=kwargs.get("format"), tools=kwargs.get("tools"))
        # A bounded tool verdict or final answer must fit JSON in the same completion
        # allowance. Preserve an explicit profile choice and normal chat defaults.
        if kwargs.get("schema_name") in {"catalog_scope", "tool_summary"} and kwargs.get("format"):
            payload.setdefault("think", False)
        # Use the existing empty-answer retry for the visible reply within the same output limit.
        if kwargs.get("retry_without_thinking") and payload.get("think") is True:
            payload["think"] = False
        has_images = any(message.get("images") for message in payload["messages"])
        state = self._preload_state(payload) if self.local_inference_configured and not has_images else None
        can_skip_cuda = (
            voice_budget is not None and state is not None
            and "service_unavailable" in self.profile.fallback_policy.retry_on
        )
        if can_skip_cuda and time.monotonic() < state.cuda_retry_after:
            raise OllamaVoiceRunnerCoolingDown("Local Ollama GPU temporarily unavailable after a CUDA error.")

        preload = state.task if state is not None else None
        joined_preload = False
        preload_ms = None
        try:
            async with asyncio.timeout(request_budget):
                if has_images:
                    await asyncio.to_thread(self.require_installed_vision_model)
                elif (preload is not None and preload.get_loop() is asyncio.get_running_loop()
                      and not preload.done() and not preload.cancelling()):
                    joined_preload = True
                    state.waiters += 1
                    waiting = time.perf_counter()
                    try:
                        await asyncio.shield(preload)
                    finally:
                        state.waiters -= 1
                        preload_ms = (time.perf_counter() - waiting) * 1000
                async with self._inference_client() as client:
                    started_at = time.perf_counter()
                    response, failed_attempt = await self._apost_chat(
                        client, payload, started_at, timeout=request_budget, allow_same_device=voice_budget is None,
                        voice_backup=voice_backup,
                    )
        except TimeoutError:
            # The accepted turn spent its budget waiting. Release an abandoned
            # speculative load without interrupting any other attached turn.
            if joined_preload and not preload.done() and state.waiters == 0:
                state.next_attempt = time.monotonic() + _VOICE_PRELOAD_RETRY_SECONDS
                preload.cancel()
            raise
        except httpx.HTTPStatusError as exc:
            if can_skip_cuda and payload["options"].get("num_gpu") != 0 and self._runner_error(exc.response) == "cuda":
                state.cuda_retry_after = time.monotonic() + _VOICE_CUDA_RETRY_SECONDS
            raise
        if state is not None and payload["options"].get("num_gpu") != 0:
            state.cuda_retry_after = 0
        result = self._chat_response(response.json(), started_at, failed_attempt)
        if preload_ms is not None:
            result.provider_timing_ms["voice_preload_wait_ms"] = preload_ms
        return result

    async def _apost_chat(self, client: httpx.AsyncClient, payload: dict[str, Any],
                          started_at: float, *, timeout: float | None = None,
                          allow_same_device: bool = False,
                          voice_backup: bool = False) -> tuple[httpx.Response, tuple[str, float] | None]:
        # Speculative preloads and deadline-bound voice primaries yield to the real turn or backup.
        url = self.base_url.rstrip("/") + "/api/chat"
        if timeout is None:
            timeout = self.timeout_seconds
        hint = self._recovery_hint(payload)
        if hint is not None and hint.is_set():
            try:
                resident = await client.get(self.base_url.rstrip("/") + "/api/ps", timeout=min(2, timeout))
                if self._has_resident_cpu_runner(resident, payload):
                    payload["options"]["num_gpu"] = 0
                else:
                    hint.clear()
            except (httpx.HTTPError, ValueError):
                hint.clear()
        try:
            response = await client.post(url, json=payload, timeout=timeout)
        except httpx.TimeoutException:
            if hint is not None and payload["options"].get("num_gpu") == 0:
                hint.clear()
            raise
        # A replacement GPU runner can finish several reviewed rounds before a CPU runner
        # evaluates its first prompt. Retry inference only, inside the original backup budget.
        failed_attempt = None
        for attempt in range(2):
            elapsed = time.perf_counter() - started_at
            remaining = timeout - elapsed
            if remaining <= 0:
                break
            recovery = self._runner_retry(response, payload, hint, allow_same_device=allow_same_device and attempt == 0,
                                          voice_backup=voice_backup)
            if recovery is None:
                break
            retry, failure = recovery
            failed_attempt = (failure, elapsed)
            async with asyncio.timeout(remaining):
                response = await client.post(url, json=retry, timeout=remaining)
            if failure == "runner":
                break
            if retry["options"].get("num_gpu") == 0:
                if hint is not None and response.is_success:
                    hint.set()
                    payload["options"]["num_gpu"] = 0
                break
        if hint is not None and payload["options"].get("num_gpu") == 0 and not response.is_success:
            hint.clear()
        self._raise_chat_error(response, payload["model"])
        return response, failed_attempt

    @staticmethod
    def _raise_chat_error(response: httpx.Response, model: str) -> None:
        if response.status_code == 404:
            try:
                problem = response.json()
            except ValueError:
                problem = None
            if isinstance(problem, dict) and problem.get("error") == f"model '{model}' not found":
                raise ModelUnavailableError(f"Ollama model {model!r} is unavailable.")
        response.raise_for_status()

    @staticmethod
    def _decode_structured_content(response: ModelResponse) -> ModelResponse:
        if isinstance(response.content, str):
            try:
                response.content = json.loads(response.content)
            except json.JSONDecodeError:
                pass
        return response

    def stream_text(
            self,
            messages: List[ModelMessage],
            *,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            **kwargs: Any,
    ) -> Iterator[str]:
        payload = self._payload(messages, temperature=temperature, max_tokens=max_tokens, stream=True)
        if any(message.get("images") for message in payload["messages"]):
            self.require_installed_vision_model()
        with httpx.stream(
                "POST",
                self.base_url.rstrip("/") + "/api/chat",
                json=payload,
                timeout=self.timeout_seconds,
                trust_env=False,
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                data = json.loads(line)
                content = data.get("message", {}).get("content")
                if content:
                    yield content

    def count_tokens(self, messages: List[ModelMessage], **kwargs: Any) -> Optional[int]:
        return None

    def embed_texts(self, texts: List[str], **kwargs: Any) -> List[List[float]]:
        payload: Dict[str, Any] = {
            "model": kwargs.get("model") or self.profile.model,
            "input": texts,
        }
        dimensions = kwargs.get("dimensions") or self.profile.parameters.get("embedding_dimensions")
        if dimensions is not None:
            payload["dimensions"] = dimensions
        response = httpx.post(self.base_url.rstrip("/") + "/api/embed", json=payload, timeout=self.timeout_seconds)
        if response.status_code == 404 and len(texts) == 1:
            legacy = httpx.post(
                self.base_url.rstrip("/") + "/api/embeddings",
                json={"model": payload["model"], "prompt": texts[0]},
                timeout=self.timeout_seconds,
            )
            legacy.raise_for_status()
            embedding = legacy.json().get("embedding")
            return [embedding] if isinstance(embedding, list) else []
        response.raise_for_status()
        data = response.json()
        embeddings = data.get("embeddings")
        if isinstance(embeddings, list):
            return [list(item) for item in embeddings if isinstance(item, list)]
        embedding = data.get("embedding")
        return [embedding] if isinstance(embedding, list) else []

    def health_check(self) -> Dict[str, Any]:
        try:
            response = httpx.get(self.base_url.rstrip("/") + "/api/tags", timeout=5.0, trust_env=False)
            return {
                "ok": response.status_code < 500,
                "provider": self.profile.provider,
                "base_url": self.base_url,
                "status_code": response.status_code,
            }
        except Exception as exc:
            return {"ok": False, "provider": self.profile.provider, "base_url": self.base_url, "error": str(exc)}
