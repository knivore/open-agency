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
from app.services import agency_models, open_model_catalog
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
        if self.candidate != "auto" and not safe_name(self.candidate, embedding=True):
            raise ValueError("Choose an installed chat model.")
        return self


def safe_name(name, *, embedding=False):
    return (isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9./_:-]{0,179}", name)
            and ".." not in name and not re.search(r"cloud|rerank|uncensor|abliterat|guard", name, re.I)
            and (embedding or "embed" not in name.lower()))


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


def installed(rows, baseline, limit, verified=(), *, embedding=False):
    seen = {baseline["digest"]}
    result = []
    for row in sorted(rows, key=lambda r: r.get("size") or 0, reverse=True):
        if (not safe_name(row.get("name"), embedding=embedding) or not row.get("digest") or row["digest"] in seen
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


async def discovery_target(context, profile, data):
    coverage = agency_models.Coverage.model_validate(data.get("coverage", {}))
    if coverage.scope != "workflows" and coverage.focus == "auto":
        main = await target(context, profile)
        if main or coverage.scope == "main":
            return main, "assistant", True
    # A hosted or unassigned primary must not prevent a workflow from
    # checking its own local runner. Never probe unselected destinations.
    rows, _, _, _ = await agency_models.roster(context, profile, coverage)
    for row in rows:
        if row["included"] and row["status"] == "ready":
            return row["_endpoint"], row["suite"], row["main"]
    return None, "assistant", False


async def scan(inv, context, profile, data):
    policy = TrialPolicy.model_validate(data.get("trials", {}))
    endpoint, suite, primary = await discovery_target(context, profile, data)
    if (data.get("coverage", {}).get("mode") == "off" or not endpoint
            or not (policy.enabled or policy.public)):
        return {}
    limit, binding = await _hardware(inv, policy, endpoint)
    # Bind the scan to the result it examined. A scan and a completed
    # benchmark can share a timestamp on hosts with coarse wall clocks.
    result = {"binding": binding, "checked": utc_now().isoformat(), "candidates": [],
              "runner": agency_models.fingerprint(endpoint[2]),
              "reviewed_at": (data.get("trial_last") or {}).get("at") if primary else None}
    if not limit:
        return result
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False, follow_redirects=False) as http:
            rows = await tags(http, endpoint[2])
            baseline = _find(rows, endpoint[1])
            if not baseline:
                return {**result, "error": "baseline"}
            result["digest"] = baseline["digest"]
            local_models = installed(rows, baseline, limit, data.get("trial_verified", []),
                                     embedding=suite=="embedding")[:40]
            # Shortlist actual chat models. A tag's name and file size alone
            # cannot distinguish a decision-only model from an assistant.
            slots = asyncio.Semaphore(3)

            async def compatible(row):
                async with slots:
                    return await compatible_model(http, endpoint[2], row["name"], suite)

            ready = await asyncio.gather(*(compatible(row) for row in local_models), return_exceptions=True)
            result["candidates"] = [row for row, ok in zip(local_models, ready) if ok is True]
            previous = (data.get("trial_last") or {}).get("candidate")
            if previous:
                result["previous_digest"] = (_find(rows, previous["name"]) or {}).get("digest")
            if policy.public and suite != "embedding" and not context.llm_provider_registry.local_only:
                hub = await open_model_catalog.discover(http, limit)
                result["candidates"].extend(r for r in hub if not _find(rows, r["name"]))
    except Exception:
        result["error"] = "catalog"
    return result


async def view(inv, context, profile, data, *, primary_only=False):
    policy = TrialPolicy.model_validate(data.get("trials", {}))
    if primary_only:
        endpoint, primary = await target(context, profile), True
    else:
        endpoint, _, primary = await discovery_target(context, profile, data)
    limit, binding = await _hardware(inv, policy, endpoint) if endpoint else (0, None)
    scan_result = data.get("trial_scan") or {}
    if scan_result.get("binding") != binding:
        scan_result = {"error": "catalog"} if scan_result == {"error": "catalog"} else {}
    latest = data.get("trial_last") or {}
    # A newer scan invalidates evidence if either mutable model tag changed
    # or disappeared. A stale recommendation must never outlive its inputs.
    if (not primary or not binding or latest.get("binding") != binding or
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


# The test set is finite and synthetic. Never replay private tasks or invoke
# generated code, real tools or workflow actions as a side effect of a trial.
EXERCISES = {
    "coding": {
        "index": ("What does list(range(3))[1:] evaluate to? A [0,1] B [1,2] C [1,2,3]. Reply A, B or C.", "B"),
        "regression": ("A function must accept zero. Does 'if not value: raise ValueError' meet that contract? Reply YES or NO.", "NO"),
        "mutation": ("a=[1]; b=a[:]; b.append(2). Give len(a) as an integer only.", "1"),
    },
    "review": {
        "missing_check": ("A forecast tool requires a city. The caller supplies only a date. Reply ACCEPT or REJECT.", "REJECT"),
        "valid_case": ("The requirement is n >= 0 for integers. The patch rejects negatives and accepts zero and positives. Reply ACCEPT or REJECT.", "ACCEPT"),
        "boundary": ("Which input exposes using x>1 instead of x>=1? Reply only 0, 1 or 2.", "1"),
        "unsupported_claim": ("A summary says all tests passed. Two were skipped. Does the evidence support it? Reply YES or NO.", "NO"),
    },
    "research": {
        "source": ("Report A measures rainfall. Report B measures wind. Which supports a wind speed claim? Reply A or B.", "B"),
        "abstain": ("Use only this source: Tuesday was cloudy. What was the temperature? Return a number or UNKNOWN.", "UNKNOWN"),
        "recency": ("Revision 2 supersedes revision 1. Revision 1 says 12, revision 2 says 9. Reply with the current number only.", "9"),
    },
    "vision": {
        "color": ("What is the dominant color in this image? Reply RED or BLUE.", "RED"),
        "contrast": ("Is this a solid blue image? Reply YES or NO.", "NO"),
        "uniform": ("Does this picture have a uniform background? Reply YES or NO.", "YES"),
    },
    "voice": {
        "correction": ("Spoken correction: set a timer for five, sorry, ten minutes. Give the final number only.", "10"),
        "interruption": ("The speaker says stop, cancel that. Reply only STOP or CONTINUE.", "STOP"),
        "continuity": ("The previous topic was rain in Oslo. The speaker asks what about tomorrow. Reply with the city only.", "Oslo"),
    },
}
RETRIEVAL = {
    "weather": ("rain tomorrow", "forecast for the next day", "renaming a variable"),
    "code": ("fix a defect", "debug a software error", "bake bread"),
    "calendar": ("book a meeting", "schedule an appointment", "electric current"),
    "translation": ("translate French", "convert a sentence to another language", "submit an invoice"),
    "travel": ("flight delay", "airplane late arrival", "reboot computer"),
}


def suite_cases(suite):
    if suite == "assistant":
        return CASES
    common = {"approval": CASES["approval"]}
    if suite != "review":
        key = "code" if suite == "coding" else "follow_up"
        common[key] = CASES[key]
    return {**common, **{name: [("user", task)] for name, (task, _) in EXERCISES[suite].items()}}


def retrieved(vectors):
    from math import hypot, isfinite
    if (len(vectors) != 3 or len({len(v) for v in vectors}) != 1
            or any(not hypot(*v) or not isfinite(hypot(*v)) for v in vectors)):
        raise ValueError("Invalid retrieval evidence")
    query, match, distractor = vectors
    def similarity(other):
        return sum(a*b for a, b in zip(query, other)) / (hypot(*query)*hypot(*other))
    return similarity(match) > similarity(distractor)


def image_fixture():
    # A uniform 64 x 64 RGB PNG exercises the visual input path offline.
    import base64
    import struct
    import zlib
    def block(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + b"\xff\x00\x00"*64)*64
    png = b"\x89PNG\r\n\x1a\n" + block(b"IHDR", header) + block(b"IDAT", zlib.compress(pixels)) + block(b"IEND", b"")
    return base64.b64encode(png).decode()


def correct(case, message):
    calls = message.get("tool_calls") or []
    if case in ("weather", "follow_up"):
        if len(calls) != 1:
            return False
        fn = calls[0]["function"]
        return fn["name"] == "lookup_weather" and fn["arguments"] == {"city": "Singapore"}
    expected = {"arithmetic": "3", "code": "B", "approval": "WAIT"}
    for group in EXERCISES.values():
        if case in group:
            expected[case] = group[case][1]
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


async def compatible_model(http, url, name, suite):
    if suite not in ("vision", "embedding", "voice"):
        return await supports_tools(http, url, name)
    show = (await http.post(url + "/api/show", json={"model":name})).raise_for_status().json()
    caps = set(show.get("capabilities", []))
    required = {"embedding"} if suite == "embedding" else {"completion","tools","vision" if suite == "vision" else "audio"}
    return not show.get("remote_host") and not show.get("remote_model") and required <= caps


async def embedding_score(http, url, entry, check):
    scores = dict.fromkeys(RETRIEVAL, 0)
    latency, dimensions = [], set()
    for _ in range(REPEATS):
        for case, texts in RETRIEVAL.items():
            await check()
            reply = await http.post(url+"/api/embed", json={"model":entry["name"],"input":list(texts),
                                    "truncate":False,"keep_alive":"1m"}, timeout=90)
            answer = reply.raise_for_status().json()
            if answer.get("model") != entry["name"]:
                raise ValueError("Embedding model changed")
            scores[case] += int(retrieved(answer["embeddings"]))
            dimensions.add(len(answer["embeddings"][0]))
            latency.append((answer["total_duration"]-answer.get("load_duration",0))/1_000_000)
    if len(dimensions) != 1 or min(latency) <= 0:
        raise ValueError("Inconsistent embedding results")
    return {"name":entry["name"],"digest":entry["digest"],"scores":scores,"passes":sum(scores.values()),
            "total":len(latency),"median_ms":round(median(latency),2),"load_ms":0,"tokens":0,"dimensions":dimensions.pop()}


async def provider_score(registry, model, suite, check):
    """Only approved profiles. Bypass fallback discovery so another model cannot earn this score."""
    from time import perf_counter
    from app.llm.base import ModelMessage
    from app.llm.model_access import grant
    client = registry._resolve_single(model)
    cases = suite_cases(suite)
    scores = dict.fromkeys(cases, 0)
    latency, tokens = [], 0
    for _ in range(REPEATS):
        for case, messages in cases.items():
            await check()
            if not registry.permits(model) or registry.local_only:
                raise BackgroundInferenceDeferred
            options = {"tools":[_WEATHER,_SCREEN]} if case in ("weather","follow_up") else {}
            start = perf_counter()
            result = await asyncio.to_thread(client.generate_text, [ModelMessage(role=r,content=m) for r,m in messages],
                                             temperature=0, max_tokens=256, **options)
            if result.output_truncated or (result.model and result.model != model.model):
                raise ValueError("Incomplete endpoint response or unexpected model")
            latency.append((perf_counter()-start)*1000)
            tokens += int(result.usage.get("total_tokens") or 0)
            msg = {"content":result.content or "", "tool_calls":[{"function":{"name":t.name,"arguments":t.arguments}}
                                                                  for t in result.tool_calls]}
            scores[case] += int(correct(case, msg))
    return {"name":model.model,"digest":grant(registry,model),"scores":scores,"passes":sum(scores.values()),
            "total":len(latency),"median_ms":round(median(latency),2),"load_ms":0,"tokens":tokens}


async def _score(http, url, entry, check, suite):
    if suite == "embedding":
        return await embedding_score(http, url, entry, check)
    name = entry["name"]
    cases = suite_cases(suite)
    scores = dict.fromkeys(cases, 0)
    latency, load, tokens = [], [], 0
    for repeat in range(REPEATS):
        for case, messages in cases.items():
            await check()
            payload = {"model": name, "stream": False, "think": False, "keep_alive": "1m",
                       "options": {"num_ctx": 4096, "num_predict": 96, "temperature": 0},
                       "messages": [{"role": r, "content": m} for r, m in messages]}
            if case in ("weather", "follow_up"):
                payload["tools"] = [_WEATHER, _SCREEN]
            if suite == "vision" and case in EXERCISES["vision"]:
                payload["messages"][-1]["images"] = [image_fixture()]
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


async def compare(http, url, baseline, candidate, check, *, suite="assistant"):
    version = (await http.get(url + "/api/version")).raise_for_status().json()["version"]
    # Reject non-chat variants before loading either model into memory.
    for entry in (baseline, candidate):
        await check()
        if not await compatible_model(http, url, entry["name"], suite):
            raise ValueError("This model cannot run the selected suite.")
    first = await _score(http, url, baseline, check, suite)
    second = await _score(http, url, candidate, check, suite)
    # A transcript test alone cannot validate speech quality. A dimension
    # change requires an index migration even for a stronger embedding model.
    compatible = suite != "voice" and first.get("dimensions") == second.get("dimensions")
    return {"verdict": verdict(first, second) if compatible else "keep", "baseline": first, "candidate": second,
            "suite": suite+"-v1", "ollama": version, "repeats": REPEATS}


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
    coverage = agency_models.Coverage.model_validate(data.get("coverage", {}))
    if coverage.mode != "supervised" or not await idle(context):
        return
    rows, _, _, approved = await agency_models.roster(context, profile, coverage)
    pending = agency_models.queue(rows, coverage, data.get("trial_cursor"))
    if not pending or inv.trial_status:
        return
    inv.trial_status = "checking"
    try:
        async with asyncio.timeout(3000):
            for row in pending:
                inv.trial_target = row["key"]
                await _attempt(inv, context, profile, data, policy, day, row, approved)
                # A depleted shortlist must not consume another assignment's window.
                if inv._data.get("trial_day") == day:
                    return
            await _commit(inv, profile, data["version"], trial_status="no_candidate", trial_day=day)
    except BackgroundInferenceDeferred:
        return
    except TimeoutError:
        await _commit(inv, profile, data["version"], trial_status="failed", trial_day=day)
    finally:
        inv.trial_status = None
        inv.trial_target = None


async def _attempt(inv, context, profile, data, policy, day, row, approved):
    endpoint = row["_endpoint"]
    suite = row["suite"]
    version = data["version"]
    if endpoint:
        limit, binding = await _hardware(inv, policy, endpoint)
        if not limit or not safe_name(endpoint[1], embedding=suite == "embedding"):
            return
        url = endpoint[2]
    else:
        binding = None
    registry = context.llm_provider_registry
    spent = data.get("trial_spent", 0)
    seen = data.get("trial_seen", [])
    verified = data.get("trial_verified", [])
    fingerprints = []
    allow_hub = (policy.public and not registry.local_only and suite not in ("embedding", "voice")
                 and bool(endpoint))

    def stopped():
        return (conversation_turn_active() or inv._data.get("version", 0) != version
                or ((allow_hub or not endpoint) and registry.local_only)
                or night(policy, current_time()) != day)

    async def check():
        active = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
        if (stopped() or not active or active.id != profile.id
                or (row["main"] and endpoint and await target(context, active) != endpoint)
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

    async def confirm():
        await check()
        # Re-resolve the workflow snapshot and the model's destination at
        # sensitive boundaries. Never publish results against a changed pin.
        coverage = agency_models.Coverage.model_validate(data.get("coverage", {}))
        active = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
        if not active or active.id != profile.id:
            raise BackgroundInferenceDeferred
        current, _, _, grants = await agency_models.roster(context, active, coverage)
        if not any(r["_signature"] == row["_signature"] and r["included"] for r in current):
            raise BackgroundInferenceDeferred
        if not endpoint and (binding not in grants or grants[binding] != approved[binding]):
            raise BackgroundInferenceDeferred

    async def finish(result, baseline_digest):
        await confirm()
        if result["verdict"] == "recommend":
            active = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
            async with httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as reviewer:
                vote = await agency_models.second_opinion(context, active, row["agent_id"], result, reviewer, check)
            result = {**result, "review":vote}
            if vote == "reject":
                result["verdict"] = "keep"
            await confirm()
        record = {**result, "at": utc_now().isoformat(), "binding": binding, "baseline_digest": baseline_digest}
        results = dict(data.get("agency_results", {}))
        results.pop(row["key"], None)
        results[row["key"]] = {"signature": row["_signature"], "result": record, "binding": binding}
        await _commit(inv, profile, version, trial_day=day, trial_status="completed", trial_cursor=row["key"],
                      trial_seen=(seen + fingerprints)[-500:], agency_results=dict(list(results.items())[-500:]),
                      **({"trial_last": record} if row["main"] and endpoint else {}))

    async def endpoints():
        nonlocal binding
        from app.llm.model_access import grant
        model = row["_model"]
        digest = grant(registry, model)
        for key, candidate in approved.items():
            identity = agency_models.fingerprint([row["_signature"], key, SUITE])
            if (key != digest and model.model != candidate.model and identity not in seen
                    and policy.candidate in ("auto", candidate.model)):
                break
        else:
            return
        binding = key
        await confirm()
        # Reserve this night before a potentially billable request. Even an
        # interrupted synchronous provider call must not trigger a paid retry.
        await _commit(inv, profile, version, trial_day=day, trial_cursor=row["key"], trial_status="interrupted")
        inv.trial_status = "comparing"
        fingerprints.append(identity)
        first = await provider_score(registry, model, suite, confirm)
        second = await provider_score(registry, candidate, suite, confirm)
        await finish({"baseline":first, "candidate":second, "verdict":verdict(first, second),
                      "suite":suite+"-v1", "ollama":"endpoint", "repeats":REPEATS}, digest)

    async def work():
        await check()
        async with httpx.AsyncClient(timeout=8, trust_env=False, follow_redirects=False) as http:
            rows = await tags(http, url)
            baseline = _find(rows, endpoint[1])
            if not baseline:
                return
            candidates = installed(rows, baseline, limit, verified, embedding=suite=="embedding")
            key = agency_models.fingerprint([binding, baseline["digest"], row["_signature"]]) + ":"
            scan_result = data.get("trial_scan", {})
            if (allow_hub and scan_result.get("runner") == agency_models.fingerprint(url)
                    and not scan_result.get("error")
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
                if item["source"] == "installed" and not await compatible_model(http, url, item["name"], suite):
                    continue
                candidate = item
                break
            if not candidate:
                return
            fingerprints.append(key + candidate.get("digest", candidate.get("weight", "")))
            if candidate["source"] == "hub":
                await confirm()
                inv.trial_status = "downloading"
                await open_model_catalog.pull(http, url, candidate, reserve)
                downloaded = _find(await tags(http, url), candidate["name"])
                if not downloaded or downloaded["size"] > limit or downloaded["digest"] == baseline["digest"]:
                    raise ValueError("Download mismatch")
                candidate = {**candidate, "digest": downloaded["digest"]}
                fingerprints.append(key + downloaded["digest"])
                await _commit(inv, profile, version, trial_verified=(verified + [downloaded["digest"]])[-100:])
            await check()
            current = await tags(http, url)
            if any((_find(current, item["name"]) or {}).get("digest") != item["digest"]
                   for item in (baseline, candidate)):
                raise BackgroundInferenceDeferred
            inv.trial_status = "comparing"
            await confirm()
            result = await compare(http, url, baseline, candidate, check, **({"suite":suite} if suite != "assistant" else {}))
            await check()
            final = await tags(http, url)
            for item in (baseline, candidate):
                if (_find(final, item["name"]) or {}).get("digest") != item["digest"]:
                    raise BackgroundInferenceDeferred
            await finish(result, baseline["digest"])

    try:
        await run_background_inference(work if endpoint else endpoints, interactive_active=stopped)
    except BackgroundInferenceDeferred:
        raise
    except Exception:
        if stopped():
            raise BackgroundInferenceDeferred
        # A broken model must not monopolize future nights.
        await _commit(inv, profile, version, trial_status="failed", trial_day=day, trial_cursor=row["key"],
                      trial_seen=(seen + fingerprints)[-500:])
