"""Read-only model inventory. Changes are observations, never automatic model switches."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import tempfile
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.core.time import utc_now
from app.domain import MainAgentProfile, ModelProfileDefinition
from app.llm.model_access import destination
from app.llm.ollama import resolve_ollama_base_url
from app.services.inference_environment import detect_host, fit, inference_kind, read_launcher
from app.services import agency_models, model_trials


class DiscoveryAction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["refresh", "configure"]
    profile_id: str
    version: int = Field(ge=0)
    deployment: Literal["auto", "workstation", "server", "cloud"] | None = None
    nightly: bool | None = None
    remote: list[str] | None = Field(default=None, max_length=200)
    trials: model_trials.TrialPolicy | None = None
    coverage: agency_models.Coverage | None = None


def _schedule():
    settings = get_settings()
    try:
        zone = ZoneInfo(settings.memory_daily_summary_timezone)
    except (ValueError, ZoneInfoNotFoundError):
        zone = ZoneInfo("UTC")
    hour, minute = settings.memory_daily_summary_target_hour, settings.memory_daily_summary_target_minute
    now = utc_now().astimezone(zone)
    # A sleeping laptop catches up once, without replaying every missed night.
    day = (now - timedelta(hours=hour, minutes=minute)).date().isoformat()
    return day, f"{hour:02d}:{minute:02d} {zone.key}"


def _storage_path():
    if get_settings().app_env == "test":
        return None
    db = os.environ.get("AGENCY_MODULE_DB")
    parent = Path(db).parent if db else Path.home() / ".agency"
    return parent / "model-inventory.json"


def _write(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        json.dump(state, temp)
    try:
        os.replace(temp.name, path)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def _snapshot(result, previous, checked):
    # Only a complete live lookup is evidence. Preserve the last known list
    # across outages, malformed responses, rate limits and curated fallbacks.
    def failed():
        return {**previous, "attempt": checked, "status": "stale" if previous.get("checked") else "unverified"}

    if result.get("source") != "live" or result.get("error"):
        return failed()
    items = result.get("models")
    if not isinstance(items, list) or len(items) > 10000:
        return failed()
    models = {}
    for item in items:
        key = item.get("id") if isinstance(item, dict) else None
        if not isinstance(key, str) or not key.strip() or len(key) > 256:
            return failed()
        models[key] = {k: item[k][:256] for k in ("digest", "version", "quantization", "name")
                       if isinstance(item.get(k), str)}
        if type(item.get("size")) is int and 0 < item["size"] < 2**60:
            models[key]["size"] = item["size"]
    old = previous.get("models", models)
    return {"status": "live", "attempt": checked, "checked": checked, "models": models,
            "added": sorted(models.keys() - old.keys()), "missing": sorted(old.keys() - models.keys()),
            "changed": sorted(k for k in old.keys() & models.keys() if old[k] != models[k])}


def _connection(service, provider):
    registry = service.context.llm_provider_registry
    model = service._profile_for_provider_health(provider)
    kind = inference_kind(registry, model)
    family = service._provider_family(provider)
    if family in {"xai", "qwen", "deepseek", "huggingface"} and kind != "local":
        kind = "api"
    # Never persist the URL, credential, or provider configuration. A changed
    # destination or account needs separate approval for background requests.
    identity = [provider.id, family, model.provider, model.base_url, destination(registry, model),
                model.parameters.get("oauth_profile_id"), model.parameters.get("account_id")]
    grant = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    # The Ollama adapter maps the standard loopback server to the Docker host.
    base = destination(registry, model)[1]
    if family == "ollama":
        base = resolve_ollama_base_url(base)
    host_model = kind == "local" and urlsplit(base).hostname == "host.docker.internal"
    return {"grant": grant, "name": provider.name, "kind": kind, "on_host": host_model}


class ModelInventory:
    """One writer per backend, independent of graph revision and active review locks."""

    def __init__(self):
        self.path = _storage_path()
        self._data = None
        self._lock = asyncio.Lock()
        self._probe = asyncio.Lock()
        self._host = None
        self.trial_status = None
        self.trial_target = None

    async def _load(self):
        if self._data is None:
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            except (FileNotFoundError, ValueError):
                self._data = {}
        return self._data

    async def _save(self, data):
        if self.path:
            await asyncio.to_thread(_write, self.path, data)
        self._data = data

    async def _hardware(self, force=False):
        async with self._probe:
            if force or self._host is None:
                self._host = await asyncio.to_thread(detect_host)
            if self._host["container"]:
                return {**self._host, "launcher": read_launcher()}
            return self._host

    async def _connections(self, context):
        from app.services.models import ModelCatalogService
        service = ModelCatalogService(context)
        providers = await context.model_provider_repo.list()
        names = Counter(p.name for p in providers)
        result = []
        for provider in providers:
            info = _connection(service, provider)
            if names[provider.name] > 1:
                info["name"] += " · " + provider.id
            result.append((provider, info))
        return result

    async def _settings(self, profile):
        data = await self._load()
        setup_id = profile.metadata.get("supervised_setup_id")
        if data.get("profile_id") == profile.id and data.get("setup_id") == setup_id:
            return data
        defaults = {"profile_id": profile.id, "version": 0, "nightly": True, "deployment": "auto", "remote": []}
        # Only newly provisioned installations opt into local idle comparisons.
        # Missing settings on older profiles retain their main-only, inactive policy.
        if setup_id:
            defaults.update(setup_id=setup_id, coverage=agency_models.Coverage(scope="agency").model_dump(),
                            trials=model_trials.TrialPolicy(enabled=True).model_dump())
        return defaults

    async def configure(self, context, profile, command):
        from app.services.main_agent_graph import GraphConflict
        if self._lock.locked():
            raise GraphConflict("A model inventory update is running.")
        async with self._lock:
            data = await self._settings(profile)
            if command.profile_id != profile.id or command.version != data["version"]:
                raise GraphConflict("Refresh model management first.")
            if command.deployment is None or command.nightly is None or command.remote is None:
                raise ValueError("Missing discovery settings.")
            available = {c["grant"] for _, c in await self._connections(context) if c["kind"] != "local"}
            if (command.remote and context.llm_provider_registry.local_only) or set(command.remote) - available:
                raise ValueError("Check the remote connection and model access policy.")
            trials = command.trials or model_trials.TrialPolicy.model_validate(data.get("trials", {}))
            if trials.public and context.llm_provider_registry.local_only:
                raise ValueError("Public discovery requires Hybrid or Cloud enabled.")
            if command.coverage is not None:
                await agency_models.validate(context, profile, command.coverage)
                data = {**data, "coverage": command.coverage.model_dump()}
            if trials.model_dump() != data.get("trials"):
                data = {**data, "trial_scan": {}, "trial_status": "waiting"}
            await self._save({**data, "nightly": command.nightly, "version": command.version + 1,
                              "trials": trials.model_dump(), "deployment": command.deployment,
                              "remote": sorted(set(command.remote))})

    async def refresh(self, context, profile, *, scheduled=False, command=None):
        from app.services.models import ModelCatalogService
        from app.services.main_agent_graph import GraphConflict
        if self._lock.locked():
            if scheduled:
                return
            raise GraphConflict("A model inventory update is running.")
        async with self._lock:
            data = await self._settings(profile)
            if command and (command.profile_id != profile.id or command.version != data["version"]):
                raise GraphConflict("Refresh model management first.")
            day, _ = _schedule()
            if scheduled and (not data["nightly"] or data.get("day") == day):
                return
            await self._hardware(force=True)
            service = ModelCatalogService(context)
            catalog = {}
            slots = asyncio.Semaphore(4)
            # Manual requests share a 15s browser budget. Nightly checks may
            # wait longer for pagination without blocking other providers.
            deadline = asyncio.get_running_loop().time() + 10

            async def check(provider, info):
                key = info["grant"]
                old = data.get("catalog", {}).get(key, {})
                if info["kind"] != "local" and (context.llm_provider_registry.local_only or key not in data["remote"]):
                    if old:
                        catalog[key] = old
                    return
                try:
                    async with slots:
                        remaining = 25 if scheduled else deadline - asyncio.get_running_loop().time()
                        if remaining <= 0:
                            raise TimeoutError
                        async with asyncio.timeout(remaining):
                            result = await service.fetch_catalog(provider)
                except Exception:
                    result = {}
                catalog[key] = _snapshot(result, old, utc_now().isoformat())

            async def shortlist():
                try:
                    async with asyncio.timeout(35 if scheduled else 10):
                        return await model_trials.scan(self, context, profile, data)
                except Exception:
                    return {"error": "catalog"}

            trial_scan, *_ = await asyncio.gather(shortlist(), *(check(p, c) for p, c in await self._connections(context)))
            verified = await agency_models.verified_results(context, profile, data)
            await self._save({**data, "agency_results":verified, "catalog": catalog, "trial_scan": trial_scan, "day": day,
                              "last_check": utc_now().isoformat()})

    async def summary(self, context, profile):
        from app.services import review_models
        from app.services.improvement_rules import state
        data = await self._settings(profile)
        registry = context.llm_provider_registry
        policy = state(profile).get("policy", {})
        assignments = []
        for role in ("main", "coder", "reviewer"):
            agent_id = profile.agent_id if role == "main" else policy.get(role)
            if not agent_id:
                continue
            agent = await context.agent_repo.get(agent_id)
            model_id = agent.model_profile_id if agent else None
            if role == "main":
                model_id = model_id or profile.default_model_profile_id
            model = await context.model_profile_repo.get(model_id) if model_id else None
            preset = policy.get("review_model") if role == "reviewer" else None
            if preset == "nemotron":
                assignments.append({"role": role, "model": review_models.NEMOTRON, "kind": "api",
                                    "permitted": bool(policy.get("nvidia") and not registry.local_only
                                                      and review_models.nvidia_ready())})
                continue
            if preset == "gemma":
                model = ModelProfileDefinition(id="review-gemma", name="Gemma", model=review_models.GEMMA,
                                               provider="ollama")
            if model:
                kind = inference_kind(registry, model)
                permitted = registry.permits(model) and (preset != "gemma" or kind == "local")
                assignments.append({"role": role, "model": model.model, "kind": kind, "permitted": permitted})
        trials = await model_trials.view(self, context, profile, data, primary_only=True)
        return {"host": await self._hardware(), "deployment": data["deployment"], "assignments": assignments,
                "upgrade_review": {"enabled": trials["policy"]["enabled"], "status": trials["status"],
                                   "last": trials["last"], "capacity": trials["capacity"],
                                   "checked": trials["checked"], "baseline": trials["baseline"],
                                   "shortlist": [{k: c[k] for k in ("name", "source", "size")}
                                                 for c in trials["candidates"][:12]]},
                "local_only": registry.local_only, "last_check": data.get("last_check")}

    async def view(self, context, profile):
        summary = await self.summary(context, profile)
        data = await self._settings(profile)
        connections = []
        for _, info in await self._connections(context):
            key = info["grant"]
            record = data.get("catalog", {}).get(key, {})
            models = record.get("models", {})
            enabled = info["kind"] == "local" or (not summary["local_only"] and key in data["remote"])
            changes = {k: record.get(k, []) for k in ("added", "changed", "missing")}
            machine = summary["host"]
            if info["on_host"] and machine.get("launcher"):
                machine = machine["launcher"]
            # Bound the graph payload even with thousands of provider models.
            connections.append({**info, "count": len(models), "checked": record.get("checked"),
                                "status": record.get("status", "pending") if enabled else "paused",
                                "changes": sum(len(rows) for rows in changes.values()),
                                **{k: rows[:12] for k, rows in changes.items()},
                                "installed": [{"id": name, "size": item.get("size"),
                                               "quantization": item.get("quantization"),
                                               "fit": fit(info["kind"], item.get("size"), machine)}
                                              for name, item in list(models.items())[:40] if item.get("size")]})
        return {**summary, **{k: data[k] for k in ("profile_id", "version", "nightly")},
                "trials": await model_trials.view(self, context, profile, data),
                "coverage": await agency_models.report(self, context, profile, data),
                "remote": [c["grant"] for c in connections if c["grant"] in data["remote"]
                           and not summary["local_only"]], "schedule": _schedule()[1], "connections": connections}

    async def run(self, context):
        while True:
            try:
                profile = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
                if profile:
                    await self.refresh(context, profile, scheduled=True)
                    await model_trials.run(self, context, profile)
            except Exception:
                logging.getLogger(__name__).warning("Model inventory check failed. Retrying at the next interval.")
            await asyncio.sleep(300)
