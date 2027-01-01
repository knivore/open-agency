"""Opt-in evaluator presets. The hosted client can only contact NVIDIA's catalog."""
from __future__ import annotations

import json

import httpx

from app.domain import ModelProfileDefinition
from app.services import reviewer_key
from app.llm.base import ModelResponse
from app.llm.model_access import local
from app.services.improvement_rules import TARGETS, compile_rule, review_context

GEMMA = "gemma4:12b"
NEMOTRON = "nvidia/nemotron-3.5-super-vl-120b-a12b"
NVIDIA_ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"


def nvidia_ready():
    return reviewer_key.source() in ("saved", "environment")


def preset(context, policy, name):
    if name == "gemma":
        # Avoid retaining a second model alongside a voice model on laptop GPUs.
        model = ModelProfileDefinition(
            id="review-gemma", name="Local Gemma", provider="ollama", model=GEMMA,
            parameters={"think": False, "num_ctx": 4096, "keep_alive": 0, "request_timeout_seconds": 105},
            supports_structured_output=True, fallback_strategy="disabled")
        if not local(context.llm_provider_registry, model):
            raise ValueError("Gemma needs a local Ollama address.")
        return model
    if (name != "nemotron" or policy.connectivity not in ("hybrid", "cloud") or not policy.nvidia
            or not nvidia_ready()):
        raise ValueError("Hosted review requires NVIDIA consent and a backend key.")
    return ModelProfileDefinition(id="review-nvidia", name="Hosted Nemotron", provider="nvidia",
                                  model=NEMOTRON, supports_structured_output=True, fallback_strategy="disabled")


TASK = ("Compare the numbered test cases. The host already applied all scope and safety guards. "
        "Approve when every actual result equals expected, with failure 0. Otherwise reject, "
        "give the first mismatched case number as failure and a short reason. "
        "Return only the requested JSON verdict.")


def public_cases(target, expression):
    # Rebuild the entire outbound dataset from the finite, bundled vocabulary.
    # No free-form prompts, agent instructions, code, chats, page data or drafts.
    spec = TARGETS[target]
    terms = compile_rule(spec, expression)
    canonical = " or ".join(f"'{term}' in words" for term in terms)
    return {"goal": spec.title, "terms": terms, "cases": review_context(spec, canonical)["examples"]}


async def nvidia_vote(target, expression, *, api_key=None):
    from app.services.agent_improvements import Evidence
    body = {
        "model": NEMOTRON, "temperature": 0, "max_tokens": 2048,
        "messages": [{"role": "system", "content": TASK},
                     {"role": "user", "content": json.dumps(public_cases(target, expression))}],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "evaluation", "strict": True, "schema": Evidence.model_json_schema()}},
    }
    async with httpx.AsyncClient(timeout=75, follow_redirects=False, trust_env=False) as client:
        result = await client.post(NVIDIA_ENDPOINT, json=body, headers={
            "Authorization": "Bearer " + (api_key or reviewer_key.read())})
        result.raise_for_status()
        raw = result.json()
    choice = raw["choices"][0]
    if choice.get("finish_reason") != "stop" or choice["message"].get("tool_calls"):
        raise ValueError("Incomplete evaluation.")
    return ModelResponse(content=json.loads(choice["message"]["content"]), usage=raw.get("usage") or {})
