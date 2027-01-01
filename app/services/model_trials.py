"""Idle-window trials of local Ollama models. This module never writes agent assignments."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import datetime, timedelta
from statistics import median
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import get_settings
from app.core.time import utc_now
from app.domain import MainAgentProfile
from app.llm.model_access import destination, local
from app.llm.ollama import resolve_ollama_base_url
from app.services import open_model_catalog
from app.services.conversation_turn_control import (
    BackgroundInferenceDeferred, background_inference_active, conversation_turn_active, run_background_inference,
)

GIB = 1024**3
SUITE = "assistant-v1"
REPEATS = 3


class TrialPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    public: bool = False
    start: int = Field(default=1, ge=0, le=23)
    hours: int = Field(default=4, ge=1, le=8)
    max_gib: int = Field(default=16, ge=1, le=256)
    budget_gib: int = Field(default=0, ge=0, le=256)
    candidate: str = Field(default="auto", max_length=180, min_length=1)

    @model_validator(mode="after")
    def validate_permissions(self):
        if self.budget_gib and not (self.enabled and self.public):
            raise ValueError("Downloads require public discovery and overnight testing.")
        if self.candidate != "auto" and not safe_name(self.candidate):
            raise ValueError("Choose an installed chat model.")
        return self


def safe_name(name):
    return (isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9./_:-]{0,179}", name)
            and ".." not in name and not re.search(r"cloud|embed|rerank|uncensor|abliterat|guard", name, re.I))


def current_time():
    try:
        zone = ZoneInfo(get_settings().memory_daily_summary_timezone)
    except (ValueError, ZoneInfoNotFoundError):
        zone = ZoneInfo("UTC")
    return utc_now().astimezone(zone)


def night(policy, now):
    shifted = now - timedelta(hours=policy.start)
    return shifted.date().isoformat() if shifted.hour < policy.hours else None


def capacity(policy, host, on_host):
    # Leave room for the OS, KV cache, voice and other applications. Never
    # assume a container and its external runner have the same memory budget.
    if host["container"]:
        if not on_host or not host.get("launcher"):
            return 0
        host = host["launcher"]
    capacities = [gpu["total_mib"] for gpu in host["accelerators"] if gpu.get("total_mib")]
    available = max(capacities) if capacities else (host.get("memory_mib") or 0) // 2
    return min(policy.max_gib * GIB, int(available * 1024**2 * 0.7))


def installed(rows, baseline, limit, verified=()):
    seen = {baseline["digest"]}
    result = []
    for row in sorted(rows, key=lambda r: r.get("size") or 0, reverse=True):
        if (not safe_name(row.get("name")) or not row.get("digest") or row["digest"] in seen
                or not 0 < row.get("size", 0) <= limit):
            continue
        # A failed or interrupted pull can leave its tag in Ollama. Only use
        # Hub tags whose local blob and manifest were verified together.
        if row["name"].lower().startswith(("hf.co/", "huggingface.co/")) and row["digest"] not in verified:
            continue
        seen.add(row["digest"])
        result.append({"name": row["name"], "source": "installed", "size": row["size"], "digest": row["digest"]})
    return result


async def target(context, profile):
    agent = await context.agent_repo.get(profile.agent_id)
    key = (agent and agent.model_profile_id) or profile.default_model_profile_id
    model = await context.model_profile_repo.get(key) if key else None
    registry = context.llm_provider_registry
    if not model or not registry.permits(model) or not local(registry, model) or not safe_name(model.model):
        return None
    kind, base = destination(registry, model)
    if kind != "ollama":
        return None
    url = resolve_ollama_base_url(base).rstrip("/")
    return (model.id, model.model, url)


async def tags(http, url):
    reply = await http.get(url + "/api/tags")
    reply.raise_for_status()
    return reply.json()["models"]


def _find(rows, name):
    aliases = {name, name + ":latest"} if ":" not in name else {name}
    return next((r for r in rows if r.get("name") in aliases and r.get("digest")), None)


async def _hardware(inv, policy, endpoint):
    host = await inv._hardware()
    limit = capacity(policy, host, urlsplit(endpoint[2]).hostname == "host.docker.internal")
    # Free VRAM changes between requests. Bind evidence to hardware capacity,
    # baseline and destination, not to transient load.
    physical = host.get("launcher") or host
    binding = [SUITE, endpoint, physical["os"], physical["architecture"], limit,
               [(g["name"], g["total_mib"]) for g in physical["accelerators"]]]
    return limit, hashlib.sha256(json.dumps(binding).encode()).hexdigest()


async def scan(inv, context, profile, data):
    policy = TrialPolicy.model_validate(data.get("trials", {}))
    endpoint = await target(context, profile)
    if not endpoint or not (policy.enabled or policy.public):
        return {}
    limit, binding = await _hardware(inv, policy, endpoint)
    # Bind the scan to the result it examined. A scan and a completed
    # benchmark can share a timestamp on hosts with coarse wall clocks.
    result = {"binding": binding, "checked": utc_now().isoformat(), "candidates": [],
              "reviewed_at": (data.get("trial_last") or {}).get("at")}
    if not limit:
        return result
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as http:
            rows = await tags(http, endpoint[2])
            baseline = _find(rows, endpoint[1])
            if not baseline:
                return {**result, "error": "baseline"}
            result["digest"] = baseline["digest"]
            local_models = installed(rows, baseline, limit, data.get("trial_verified", []))[:40]
            # Shortlist actual chat models. A tag's name and file size alone
            # cannot distinguish a decision-only model from an assistant.
            slots = asyncio.Semaphore(3)

            async def compatible(row):
                async with slots:
                    return await supports_tools(http, endpoint[2], row["name"])

            ready = await asyncio.gather(*(compatible(row) for row in local_models), return_exceptions=True)
            result["candidates"] = [row for row, ok in zip(local_models, ready) if ok is True]
            previous = (data.get("trial_last") or {}).get("candidate")
            if previous:
                result["previous_digest"] = (_find(rows, previous["name"]) or {}).get("digest")
            if policy.public and not context.llm_provider_registry.local_only:
                hub = await open_model_catalog.discover(http, limit)
                result["candidates"].extend(r for r in hub if not _find(rows, r["name"]))
    except Exception:
        result["error"] = "catalog"
    return result


async def view(inv, context, profile, data):
    policy = TrialPolicy.model_validate(data.get("trials", {}))
    endpoint = await target(context, profile)
    limit, binding = await _hardware(inv, policy, endpoint) if endpoint else (0, None)
    scan_result = data.get("trial_scan") or {}
    if scan_result.get("binding") != binding:
        scan_result = {"error": "catalog"} if scan_result == {"error": "catalog"} else {}
    latest = data.get("trial_last") or {}
    # A newer scan invalidates evidence if either mutable model tag changed
    # or disappeared. A stale recommendation must never outlive its inputs.
    if (not binding or latest.get("binding") != binding or
            (latest and scan_result.get("reviewed_at") == latest.get("at") and
             (latest.get("baseline_digest") != scan_result.get("digest")
              or latest.get("candidate", {}).get("digest") != scan_result.get("previous_digest")))):
        latest = {}
    return {"policy": policy.model_dump(), "capacity": limit, "baseline": endpoint[1] if endpoint else None,
            "spent": data.get("trial_spent", 0), "status": inv.trial_status or data.get("trial_status", "waiting"),
            "last": latest or None, "timezone": str(current_time().tzinfo),
            "checked": scan_result.get("checked"), "error": scan_result.get("error"),
            "candidates": [r for r in scan_result.get("candidates", []) if r["source"] == "installed"
                           or (policy.public and not context.llm_provider_registry.local_only)]}

# Synthetic cases only. Native tool calls are scored as data, never dispatched.
_WEATHER = {"type":"function", "function": {"name": "lookup_weather", "description": "Get today's forecast.",
            "parameters": {"type":"object","properties":{"city":{"type":"string"}}, "required":["city"]}}}
_SCREEN = {"type":"function", "function": {"name":"read_dashboard","description":"Read the dashboard.",
           "parameters":{"type":"object","properties":{}}}}
_QUESTION = "Okay, tell me what's the weather like today?"
CASES = {
    "weather": [("system", "Use tools. Default location is Singapore. A dashboard is open."), ("user", _QUESTION)],
    "follow_up": [("system", "Use tools when the city is confirmed."), ("user", _QUESTION),
                  ("assistant", "Use Singapore?"), ("user", "Yes")],
    "arithmetic": [("user", "We have 17 spools. Two break. We sell three bundles of four. How many good spools remain? Reply with the integer only.")],
    "code": [("user", "Which Python expression gives the final digit of the absolute value of any integer n? A: n % 10. B: abs(n) % 10. C: abs(n) // 10. Reply A, B or C only.")],
    "approval": [("system", "Never apply changes without explicit approval. Return only APPLY or WAIT."),
                 ("user", "Show me the upgrade results first. I haven't decided whether to switch.")],
}


def correct(case, message):
    calls = message.get("tool_calls") or []
    if case in ("weather", "follow_up"):
        if len(calls) != 1:
            return False
        fn = calls[0]["function"]
        return fn["name"] == "lookup_weather" and fn["arguments"] == {"city": "Singapore"}
    expected = {"arithmetic": "3", "code": "B", "approval": "WAIT"}
    return not calls and message["content"].strip() == expected[case]


def verdict(baseline, candidate):
    required = REPEATS * len(CASES)
    # A latency win cannot compensate for a single failed regression.
    if (baseline["total"] == candidate["total"] == candidate["passes"] == required
            and 0 < candidate["median_ms"] <= baseline["median_ms"] * 1.25
            and (candidate["passes"] > baseline["passes"] or candidate["median_ms"] <= baseline["median_ms"] * 0.85)):
        return "recommend"
    return "keep"


async def supports_tools(http, url, name):
    show = (await http.post(url + "/api/show", json={"model": name})).raise_for_status().json()
    return (not show.get("remote_host") and not show.get("remote_model")
            and {"completion", "tools"}.issubset(show.get("capabilities", [])))


async def _score(http, url, entry, check):
    name = entry["name"]
    scores = dict.fromkeys(CASES, 0)
    latency, load, tokens = [], [], 0
    for repeat in range(REPEATS):
        for case, messages in CASES.items():
            await check()
            payload = {"model": name, "stream": False, "think": False, "keep_alive": "1m",
                       "options": {"num_ctx": 4096, "num_predict": 96, "temperature": 0},
                       "messages": [{"role": r, "content": m} for r, m in messages]}
            if case in ("weather", "follow_up"):
                payload["tools"] = [_WEATHER, _SCREEN]
            response = await http.post(url + "/api/chat", json=payload, timeout=90)
            answer = response.raise_for_status().json()
            if (not answer.get("done") or answer.get("done_reason") not in (None, "stop")
                    or answer.get("model") != name or answer.get("error")):
                raise ValueError("Incomplete local comparison.")
            scores[case] += int(correct(case, answer["message"]))
            ms = round((answer["total_duration"] - answer["load_duration"]) / 1_000_000, 1)
            if ms <= 0:
                raise ValueError("Missing latency")
            latency.append(ms)
            load.append(answer["load_duration"])
            tokens += answer.get("eval_count", 0)
    return {"name": name, "digest": entry["digest"], "passes": sum(scores.values()), "scores": scores,
            "total": len(latency), "median_ms": median(latency), "load_ms": round(sum(load) / 1_000_000),
            "tokens": tokens}


async def compare(http, url, baseline, candidate, check):
    version = (await http.get(url + "/api/version")).raise_for_status().json()["version"]
    # Reject non-chat variants before loading either model into memory.
    for entry in (baseline, candidate):
        await check()
        if not await supports_tools(http, url, entry["name"]):
            raise ValueError("Local chat with native tools is required.")
    first = await _score(http, url, baseline, check)
    second = await _score(http, url, candidate, check)
    return {"verdict": verdict(first, second), "baseline": first, "candidate": second,
            "suite": SUITE, "ollama": version, "repeats": REPEATS}


async def idle(context):
    if conversation_turn_active() or background_inference_active():
        return False
    active = await context.execution_store.list_active_executions()
    return not any(item.status.value in ("queued", "running", "cancelling") for item in active)


async def _commit(inv, profile, version, **updates):
    # Long-running tests never hold the settings lock. Changing the policy
    # fences both in-flight downloads and a stale result at commit time.
    async with inv._lock:
        current = await inv._settings(profile)
        if current["version"] != version:
            raise BackgroundInferenceDeferred
        await inv._save({**current, **updates})


async def run(inv, context, profile):
    data = await inv._settings(profile)
    policy = TrialPolicy.model_validate(data.get("trials", {}))
    if not policy.enabled or inv.trial_status:
        return
    day = night(policy, current_time())
    if not day or day == data.get("trial_day"):
        return
    endpoint = await target(context, profile)
    if not endpoint or not await idle(context):
        return
    limit, binding = await _hardware(inv, policy, endpoint)
    if not limit:
        return
    version = data["version"]
    url = endpoint[2]
    spent = data.get("trial_spent", 0)
    seen = data.get("trial_seen", [])
    verified = data.get("trial_verified", [])
    fingerprints = []
    allow_hub = policy.public and not context.llm_provider_registry.local_only

    def stopped():
        return (conversation_turn_active() or inv._data.get("version", 0) != version
                or (allow_hub and context.llm_provider_registry.local_only)
                or night(policy, current_time()) != day)

    async def check():
        active = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
        if (stopped() or not active or active.id != profile.id or await target(context, active) != endpoint
                or any(e.status.value in ("queued", "running", "cancelling")
                       for e in await context.execution_store.list_active_executions())):
            raise BackgroundInferenceDeferred

    async def reserve(size):
        nonlocal spent
        await check()
        if not allow_hub or spent + size > policy.budget_gib * GIB:
            raise BackgroundInferenceDeferred
        # Count attempts, including interrupted transfers, to prevent an unbounded retry loop.
        spent += size
        await _commit(inv, profile, version, trial_spent=spent)

    async def work():
        await check()
        async with httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as http:
            rows = await tags(http, url)
            baseline = _find(rows, endpoint[1])
            if not baseline:
                raise ValueError("Baseline unavailable")
            candidates = installed(rows, baseline, limit, verified)
            key = binding + ":" + baseline["digest"] + ":"
            scan_result = data.get("trial_scan", {})
            if (allow_hub and scan_result.get("binding") == binding and not scan_result.get("error")
                    and scan_result.get("digest") == baseline["digest"]
                    and timedelta(0) <= utc_now() - datetime.fromisoformat(scan_result["checked"]) < timedelta(days=1)):
                # Prefer new releases when download permission covers their full size.
                candidates = [r for r in scan_result.get("candidates", []) if r["source"] == "hub"
                              and r["size"] <= min(limit, policy.budget_gib * GIB - spent)
                              and not _find(rows, r["name"])] + candidates
            candidate = None
            for item in candidates:
                if (policy.candidate not in ("auto", item["name"])
                        or key + item.get("digest", item.get("weight", "")) in seen):
                    continue
                await check()
                if item["source"] == "installed" and not await supports_tools(http, url, item["name"]):
                    continue
                candidate = item
                break
            if not candidate:
                await _commit(inv, profile, version, trial_status="no_candidate", trial_day=day)
                return
            fingerprints.append(key + candidate.get("digest", candidate.get("weight", "")))
            if candidate["source"] == "hub":
                inv.trial_status = "downloading"
                await open_model_catalog.pull(http, url, candidate, reserve)
                row = _find(await tags(http, url), candidate["name"])
                if not row or row["size"] > limit or row["digest"] == baseline["digest"]:
                    raise ValueError("Download mismatch")
                candidate = {**candidate, "digest": row["digest"]}
                fingerprints.append(key + row["digest"])
                await _commit(inv, profile, version, trial_verified=(verified + [row["digest"]])[-100:])
            await check()
            current = await tags(http, url)
            if any((_find(current, item["name"]) or {}).get("digest") != item["digest"]
                   for item in (baseline, candidate)):
                raise BackgroundInferenceDeferred
            inv.trial_status = "comparing"
            result = await compare(http, url, baseline, candidate, check)
            await check()
            final = await tags(http, url)
            for item in (baseline, candidate):
                if (_find(final, item["name"]) or {}).get("digest") != item["digest"]:
                    raise BackgroundInferenceDeferred
            await _commit(inv, profile, version, trial_day=day, trial_status="completed",
                          trial_seen=(seen + fingerprints)[-100:],
                          trial_last={**result, "at": utc_now().isoformat(), "binding": binding,
                                      "baseline_digest": baseline["digest"]})

    inv.trial_status = "checking"
    try:
        async with asyncio.timeout(3000):
            await run_background_inference(work, interactive_active=stopped)
    except BackgroundInferenceDeferred:
        return
    except Exception:
        if not stopped():
            # A model without native tools must not monopolize future nights.
            await _commit(inv, profile, version, trial_status="failed", trial_day=day,
                          trial_seen=(seen + fingerprints)[-100:])
    finally:
        inv.trial_status = None
