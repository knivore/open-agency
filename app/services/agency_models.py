"""Resolve the model each saved assignment actually uses. Never mutate catalog records."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain import ModelProfileDefinition
from app.llm.model_access import destination, grant, local
from app.llm.ollama import resolve_ollama_base_url
from app.services.inference_environment import inference_kind


class Coverage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["off", "advisory", "supervised"] = "supervised"
    # Existing installations only consented to testing the primary model.
    scope: Literal["main", "agents", "workflows", "agency"] = "main"
    focus: str = Field(default="auto", max_length=64)
    profiles: list[str] = Field(default_factory=list, max_length=30)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def role(text):
    for suite, pattern in (
        ("embedding", r"embed|vector index"), ("voice", r"\bvoice\b|\bspeech\b|transcri"),
        ("vision", r"camera|vision|visual|image analysis"), ("review", r"review|evaluat|audit|quality assurance"),
        ("coding", r"\bcod(er|ing|e)\b|software|programmer|developer|debug"),
        ("research", r"research|search|news|sources?|fact.check"),
    ):
        if re.search(pattern, text or "", re.I):
            return suite
    return "assistant"


def selected(policy, row):
    in_scope = (policy.scope == "agency" or (policy.scope == "main" and row["main"])
                or (policy.scope == "agents" and not row["workflow_id"])
                or (policy.scope == "workflows" and bool(row["workflow_id"])))
    return in_scope and policy.focus in ("auto", row["key"])


def endpoint(registry, model):
    kind, base = destination(registry, model)
    if kind == "ollama" and local(registry, model):
        return (model.id, model.model, resolve_ollama_base_url(base).rstrip("/"))
    return None


def profile_kind(model):
    if re.search("embed|bge-|e5-|nomic-|rerank", model.model, re.I):
        return "embedding"
    if re.search("speech|tts|realtime|whisper|audio|omni|voice", model.model, re.I):
        return "voice"
    if model.supports_vision:
        return "vision"
    return "assistant"


async def roster(context, profile, policy):
    from app.services.improvement_rules import state
    from app.services import review_models, model_trials
    registry = context.llm_provider_registry
    agents = await context.agent_repo.list()
    workflows = await context.workflow_repo.list()
    models = {m.id: m for m in await context.model_profile_repo.list()}
    duties = state(profile).get("policy") or {}
    issues = {r["id"]: r["issues"] for r in context.agent_health.rows(
        agents, profile, owner_id=None, admin=True, enabled=True)}
    targets, summaries = [], []
    permitted = [m for m in models.values() if registry.permits(m)]
    # Remote benchmarking is a separate grant, even for a profile already
    # authorized for ordinary conversations. Bind it to the exact destination.
    options = [{"id": m.id, "name": m.name, "model": m.model, "kind": inference_kind(registry, m),
                "type": profile_kind(m), "tools": m.supports_tools,
                "grant": grant(registry, m) if not local(registry, m) and not registry.local_only
                         and m.supports_tools and profile_kind(m) in ("assistant", "vision") else None}
               for m in permitted]
    approved = {o["grant"]: models[o["id"]] for o in options if o["grant"] and o["grant"] in policy.profiles}

    def add(agent, *, wf=None, node=None, task=None, key=None, model=None, preset=None):
        aid = agent.id if agent else key
        main = not wf and aid == profile.agent_id and not preset
        task_key = None
        if task:
            raw = task.metadata.get("task_runtime_overrides")
            task_key = task.model_profile_id if task.model_profile_id is not None else (
                raw.get("model_profile_id") if isinstance(raw, dict) else None)
        elif node and node.node_type.value == "agent":
            task_key = node.config.get("model_profile_id")
        task_key = task_key.strip() if isinstance(task_key, str) else None
        mid = task_key or (agent.model_profile_id if agent else None) or (profile.default_model_profile_id if main else None)
        model = model or models.get(mid)
        source = "preset" if preset else "task" if task_key else "workflow" if wf else "agent"
        agent_name = agent.display_name or agent.name if agent else aid or "Missing agent"
        task_role = role(task.name if task else (node.name if node else ""))
        assigned = role(" ".join([str(agent.metadata.get("agent_kind", "")), agent.role or "", agent_name])) if agent else "assistant"
        if preset or aid == duties.get("reviewer") and aid:
            assigned = "review"
        elif aid == duties.get("coder") and aid:
            assigned = "coding"
        suite = ("assistant" if main else task_role if task_role != "assistant" and assigned not in
                 ("embedding", "voice", "vision") else assigned)
        if model and profile_kind(model) in ("embedding", "voice"):
            suite = profile_kind(model)
        identity = [wf.id if wf else None, node.id if node else None, task.id if task else None, aid, preset]
        model_key = grant(registry, model) if model else None
        local_target = endpoint(registry, model) if model else None
        if not agent or agent.metadata.get("enabled") is False or (wf and wf.is_rejected_draft):
            status = "disabled"
        elif not model:
            status = "unassigned" if not mid else "missing"
        elif not registry.permits(model):
            status = "blocked"
        elif suite == "voice":
            status = "voice"
        elif local_target:
            status = "ready" if model_trials.safe_name(model.model, embedding=suite=="embedding") else "excluded"
        elif model_key in approved and len(approved) >= 2 and suite in ("assistant","review","coding","research"):
            status = "approved"
        else:
            status = "manual"
        row = {"key": fingerprint(identity), "main": main, "agent_id": aid, "agent": agent_name,
               "workflow_id": wf.id if wf else None, "workflow": wf.name if wf else None,
               "node_id": node.id if node else None, "task_id": task.id if task else None,
               "label": preset or (node.name if node else task.name if task else agent_name),
               "source": source, "suite": suite, "profile_id": model.id if model else mid,
               "model": model.model if model else None, "kind": inference_kind(registry, model) if model else "unknown",
               "issues": issues.get(aid, 0) if not wf else 0, "status": status,
               "_model": model, "_endpoint": local_target,
               "_signature": fingerprint([identity, source, suite, model_key, model.model_dump(mode="json") if model else None,
                                          wf.versioning.revision if wf else None, status])}
        row["included"] = selected(policy, row)
        targets.append(row)

    for agent in sorted(agents, key=lambda a: (a.id != profile.agent_id, a.id)):
        add(agent)
    # A dedicated improvement-review preset can differ from the evaluator's
    # everyday assignment. Never silently substitute one for the other.
    reviewer = next((a for a in agents if a.id == duties.get("reviewer")), None)
    if reviewer and duties.get("review_model") in ("gemma", "nemotron"):
        hosted = duties["review_model"] == "nemotron"
        add(reviewer, preset="Improvement reviewer", model=ModelProfileDefinition(
            id="review-nvidia" if hosted else "review-gemma", name="Reviewer",
            provider="nvidia" if hosted else "ollama", model=review_models.NEMOTRON if hosted else review_models.GEMMA))

    for wf in sorted(workflows, key=lambda w: w.id):
        start = len(targets)
        # Native execution uses the workflow snapshot, never a same-ID catalog
        # agent. A task pin takes precedence over the embedded agent default.
        embedded = {a.id: a for a in wf.agent_definitions}
        tasks = {t.id: t for t in wf.task_definitions}
        used_agents, used_tasks = set(), set()
        for node in wf.nodes:
            if node.node_type.value not in ("agent", "task"):
                continue
            task = tasks.get(node.task_id)
            aid = node.agent_id or (task.agent_id if task else None)
            used_agents.add(aid)
            used_tasks.add(node.task_id)
            add(embedded.get(aid), wf=wf, node=node, task=task, key=aid)
        for task in tasks.values():
            if task.id not in used_tasks:
                used_agents.add(task.agent_id)
                add(embedded.get(task.agent_id), wf=wf, task=task, key=task.agent_id)
        for agent in embedded.values():
            if agent.id not in used_agents:
                add(agent, wf=wf)
        summaries.append({"workflow_id": wf.id, "name": wf.name, "count": len(targets)-start,
                          "concurrency": wf.concurrency_limit})
    return targets, summaries, options, approved


async def validate(context, profile, policy):
    targets, _, _, approved = await roster(context, profile, policy)
    if policy.focus != "auto" and not any(r["included"] for r in targets):
        raise ValueError("Choose a current assignment within scope.")
    if (len(approved) != len(policy.profiles) or len(approved) == 1
            or (approved and policy.mode != "supervised")):
        raise ValueError("Select at least two permitted profiles for a supervised endpoint comparison.")


def queue(rows, policy, cursor):
    eligible = [r for r in rows if r["included"] and r["status"] in ("ready", "approved")]
    # Rotate after each attempt. The same busy agent cannot starve a workflow.
    i = next((i + 1 for i, r in enumerate(eligible) if r["key"] == cursor), 0)
    return eligible[i:] + eligible[:i]


async def report(inv, context, profile, data):
    from app.services import model_trials as trials
    policy = Coverage.model_validate(data.get("coverage", {}))
    rows, workflows, options, approved = await roster(context, profile, policy)
    entries = data.get("agency_results", {})
    runners = {m.id:endpoint(context.llm_provider_registry, m) for m in await context.model_profile_repo.list()}
    limits = trials.TrialPolicy.model_validate(data.get("trials", {}))
    hardware = {}
    for row in rows:
        record = entries.get(row["key"], {})
        row["last"] = None
        if record and record["signature"] == row["_signature"] and row["status"] in ("ready","approved"):
            ep = row["_endpoint"]
            if ep and ep not in hardware:
                hardware[ep] = await trials._hardware(inv, limits, ep)
            if (ep and hardware[ep][1] == record["binding"]) or (
                    not ep and record["binding"] in approved):
                row["last"] = record["result"]
        row["candidate_profile"] = None
        if row["last"] and row["last"]["verdict"] == "recommend":
            candidate = row["last"]["candidate"]["name"]
            matches = [m for m in options if m["model"] == candidate and
                       ((row["_endpoint"] and runners.get(m["id"]) and runners[m["id"]][2] == row["_endpoint"][2]) or
                        (m["grant"] and m["grant"] == record["binding"]))]
            if len(matches) == 1:
                row["candidate_profile"] = matches[0]["id"]
    from app.core.time import utc_now
    health = context.agent_health
    issues = Counter(signal.workflow_id for signal in health.snapshot if signal.workflow_id
                     and signal.status == "failed" and (utc_now()-signal.at).total_seconds() <= health.window_seconds)
    # A shared model is resident once even if several tasks use it. Exclude
    # unknown sizes and hosted weights from the local working-set estimate.
    sizes = {name: item["size"] for c in data.get("catalog", {}).values() if c.get("status") == "live"
             for name,item in c.get("models",{}).items() if item.get("size")}
    by_workflow = {}
    for row in rows:
        by_workflow.setdefault(row["workflow_id"], []).append(row)
    workflow_counts = Counter()
    for wf in workflows:
        assigned = by_workflow.get(wf["workflow_id"], [])
        wf["issues"] = issues[wf["workflow_id"]]
        local_models = {r["model"] for r in assigned if r["kind"]=="local"}
        wf["weight_bytes"] = sum(sizes.get(name,0) for name in local_models)
        ids = {r["profile_id"] for r in assigned if r["profile_id"]}
        wf["profiles"] = len(ids)
        workflow_counts.update(ids)
    for row in rows:
        row["shared_workflows"] = workflow_counts[row["profile_id"]]
    return {"policy": {**policy.model_dump(), "profiles": list(approved)},
            "targets": [{k:v for k,v in r.items() if not k.startswith("_")} for r in rows],
            "workflows": workflows, "options": options, "running": inv.trial_target}


async def verified_results(context, profile, data):
    """Expire both sides of a local result when an Ollama tag is replaced."""
    import asyncio
    import httpx
    from app.services import model_trials as trials
    entries = data.get("agency_results") or {}
    if not entries:
        return {}
    policy = Coverage.model_validate(data.get("coverage", {}))
    rows, _, _, approved = await roster(context, profile, policy)
    current = {r["key"]: r for r in rows}
    urls = {r["_endpoint"][2] for r in rows if r["_endpoint"] and r["key"] in entries}
    async with httpx.AsyncClient(timeout=4, trust_env=False, follow_redirects=False) as client:
        samples = await asyncio.gather(*(trials.tags(client,url) for url in urls), return_exceptions=True)
    snapshots = dict(zip(urls,samples))
    valid = {}
    for key, evidence in entries.items():
        row = current.get(key)
        if not row or evidence["signature"] != row["_signature"]:
            continue
        if not row["_endpoint"]:
            if evidence["binding"] in approved:
                valid[key] = evidence
            continue
        tags = snapshots[row["_endpoint"][2]]
        if not isinstance(tags, list):
            continue
        result = evidence["result"]
        if all(entry and (trials._find(tags,entry["name"]) or {}).get("digest") == entry["digest"]
               for entry in (result.get("baseline"), result.get("candidate"))):
            valid[key] = evidence
    return valid


async def advice(context, profile, owner_id, query):
    # Tool arguments cannot nominate an administrator. Resolve the principal
    # from the conversation owner or authenticated runtime actor.
    from app.services.execution_access import can_read_workflow
    owner = await context.user_repo.get(owner_id) if owner_id and context.user_repo else None
    if not owner or "admin" not in owner.roles or not can_read_workflow(
            await context.workflow_repo.get(profile.default_workflow_id), owner):
        return None
    inv = context.model_inventory
    inventory = await report(inv, context, profile, await inv._settings(profile))
    policy = inventory["policy"]
    if policy["mode"] == "off":
        return {"mode": "off", "assignments": []}
    assignments = []
    for row in inventory["targets"]:
        if not row["included"]:
            continue
        info = {k:row[k] for k in ("agent","agent_id","workflow","label","source","model","suite","status","issues",
                                  "shared_workflows","candidate_profile")}
        if row["last"]:
            last = row["last"]
            info["verdict"] = last["verdict"]
            info["tested"] = last["at"]
            for k in ("baseline","candidate"):
                info[k] = {field:last[k][field] for field in ("name","passes","total","median_ms")}
        if query and not all(word in str(info).casefold() for word in query.split()):
            continue
        assignments.append(info)
    assignments.sort(key=lambda a: (a.get("verdict") != "recommend", -a["issues"]))
    return {"mode":policy["mode"], "scope":policy["scope"], "matches":len(assignments),
            "assignments":assignments[:16], "approval_required":True}


async def second_opinion(context, profile, agent_id, result, http, check):
    """A separate local reviewer may veto a recommendation, never activate one."""
    from app.services import model_trials, review_models
    from app.services.improvement_rules import state
    from app.services.conversation_turn_control import BackgroundInferenceDeferred
    policy = state(profile).get("policy") or {}
    judge_id = policy.get("reviewer")
    if not judge_id or judge_id == agent_id or policy.get("review_model") == "nemotron":
        return "manual"
    try:
        judge = await context.agent_repo.get(judge_id)
        if not judge or judge.metadata.get("enabled") is False:
            return "manual"
        if policy.get("review_model") == "gemma":
            model = ModelProfileDefinition(id="review-gemma", name="Reviewer", provider="ollama",model=review_models.GEMMA)
        else:
            model = await context.model_profile_repo.get(judge.model_profile_id) if judge.model_profile_id else None
        if not model or not context.llm_provider_registry.permits(model):
            return "manual"
        ep = endpoint(context.llm_provider_registry, model)
        if not ep or not model_trials.safe_name(model.model):
            return "manual"
        await check()
        rows = await model_trials.tags(http,ep[2])
        item = model_trials._find(rows, model.model)
        if not item or any(item["digest"] == result[k]["digest"] or model.model == result[k]["name"]
                           for k in ("baseline","candidate")):
            return "manual"
        if not await model_trials.supports_tools(http, ep[2], model.model):
            return "manual"
        facts = {k:{field:result[k][field] for field in ("passes","total","median_ms")}
                 for k in ("baseline","candidate")}
        prompt = ("Check the proposed upgrade independently. Require 15/15 correct. If accuracy improved, "
                  "allow up to 25 percent more median time. For tied accuracy require at least 15 percent less time. "
                  "Reply only ACCEPT or REJECT. " + json.dumps(facts))
        await check()
        response = await http.post(ep[2]+"/api/chat",json={"model":model.model,"think":False,"stream":False,
            "keep_alive":0,"messages":[{"role":"user","content":prompt}],
            "options":{"temperature":0,"num_ctx":2048,"num_predict":12}},timeout=75)
        raw = response.raise_for_status().json()
        if (not raw.get("done") or raw.get("model") != model.model or raw.get("done_reason") not in (None,"stop")
                or raw["message"].get("tool_calls") or raw.get("error")):
            return "manual"
        return {"ACCEPT":"accept","REJECT":"reject"}.get(raw["message"]["content"].strip(),"manual")
    except BackgroundInferenceDeferred:
        raise
    except Exception:
        return "manual"
