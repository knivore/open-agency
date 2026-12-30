"""Read-only model discovery for the actual inference client. No prompts or token refresh."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from dataclasses import dataclass

import httpx

from app.llm.ollama import OllamaModelClient
from app.llm.openai_codex import OpenAICodexModelClient
from app.llm.openai_compatible import OpenAICompatibleModelClient


@dataclass(frozen=True)
class Availability:
    status: str = "unverified"
    reason: str | None = None
    capabilities: set[str] | None = None


@dataclass(frozen=True)
class CodexCatalog:
    # None means the CLI could not establish an account-specific inventory.
    models: tuple[str, ...] | None = None
    error: str | None = None


def _codex_catalog() -> CodexCatalog:
    # Only the operator's binary and login are used by exec. A preset or agent
    # must never supply a command, cwd, flags, credentials or environment here.
    binary = shutil.which(os.getenv("CODEX_CLI_BINARY") or "codex")
    if not binary:
        return CodexCatalog(error="The backend cannot find the Codex CLI.")

    def run(*args: str):
        return subprocess.run(
            [binary, *args], stdin=subprocess.DEVNULL, capture_output=True,
            encoding="utf-8", errors="replace", timeout=3, check=False,
        )

    def models(*flags: str):
        result = run("debug", "models", *flags)
        if result.returncode:
            return None
        value = json.loads(result.stdout)
        rows = value.get("models") if isinstance(value, dict) else None
        if not isinstance(rows, list) or not rows:
            return None
        if not all(isinstance(row, dict) and isinstance(row.get("slug"), str)
                   and isinstance(row.get("visibility"), str) for row in rows):
            return None
        return tuple(row["slug"] for row in rows if row["visibility"] == "list")

    try:
        login = run("login", "status")
        if login.returncode:
            if "not logged in" in (login.stderr + login.stdout).lower():
                return CodexCatalog(error="Sign in to Codex on the backend to use this model.")
            return CodexCatalog()
        live = models()
        if live is None:
            return CodexCatalog()
        # Some CLI versions silently return their bundled list on refresh
        # failure. It can still contain retired models. Never use it as proof.
        bundled = models("--bundled")
        if bundled is None or set(live) == set(bundled):
            return CodexCatalog()
        return CodexCatalog(live)
    except (OSError, subprocess.SubprocessError, ValueError):
        return CodexCatalog()


async def codex_catalog() -> CodexCatalog:
    # Concurrent desk opens in one worker can share the same in-flight
    # discovery. Do not retain the result across logins or subsequent sends.
    loop = asyncio.get_running_loop()
    task = _checks.get(loop)
    if task is None or task.done():
        task = loop.create_task(asyncio.to_thread(_codex_catalog))
        _checks[loop] = task

        def clear(done):
            if _checks.get(loop) is done:
                del _checks[loop]

        task.add_done_callback(clear)
    return await asyncio.shield(task)


_checks: dict[asyncio.AbstractEventLoop, asyncio.Task[CodexCatalog]] = {}


async def _api_model(client) -> Availability:
    # The registry already validated this endpoint and bound a credential to
    # it. Never forward credentials to a redirect or guess a different host.
    base = (client.base_url or str(client.client.base_url)).rstrip("/")
    official = base == "https://api.openai.com/v1"
    if not client.api_key or client.api_key == "not-required":
        if official:
            return Availability("unavailable", "The OpenAI API key is missing.")
        headers = {}
    else:
        headers = {"Authorization": f"Bearer {client.api_key}"}
    async with httpx.AsyncClient(timeout=2.5, follow_redirects=False) as http:
        response = await http.get(base + "/models", headers=headers)
    if response.status_code == 401:
        return Availability("unavailable", "The model provider rejected its credentials.")
    if response.status_code != 200:
        return Availability()
    payload = response.json()
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return Availability()
    ids = {row["id"] for row in rows if isinstance(row, dict) and isinstance(row.get("id"), str)}
    if client.profile.model in ids:
        return Availability("available")
    # Compatible gateways may support private aliases absent from their lists.
    if official and ids and not payload.get("has_more"):
        return Availability("unavailable", "This model is missing from the configured OpenAI API catalog.")
    return Availability()


async def check_model(client) -> Availability:
    """Do not infer chat or tool capabilities from catalog membership."""
    try:
        async with asyncio.timeout(5):
            if isinstance(client, OllamaModelClient):
                flags = await client.local_model_capabilities()
                if flags is None:
                    return Availability()
                if not flags:
                    return Availability("unavailable", "This model is unavailable on the local server.")
                return Availability("available", capabilities=flags)
            if isinstance(client, OpenAICodexModelClient):
                # A saved OAuth account and an API key use different catalogs.
                await client._load_provider_oauth_state()
                if client.auth_mode == "chatgpt":
                    catalog = await codex_catalog()
                    if catalog.error:
                        return Availability("unavailable", catalog.error)
                    if catalog.models is None:
                        return Availability()
                    if client.profile.model not in catalog.models:
                        return Availability("unavailable", "This model isn’t offered by the signed-in Codex account. "
                                            "Choose a listed Codex model in Models.")
                    return Availability("available")
                if client.auth_mode == "api":
                    return await _api_model(client)
            if isinstance(client, OpenAICompatibleModelClient):
                return await _api_model(client)
    except (httpx.ConnectError, httpx.ConnectTimeout, ConnectionError):
        return Availability("unavailable", "The model server is unreachable. Check its connection and try again.")
    except Exception:
        # Diagnostics may include credentials or provider output. Optional
        # discovery failing must never take down saved history.
        return Availability()
    return Availability()
