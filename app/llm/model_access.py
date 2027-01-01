"""Model access is granted for a specific profile, model and destination.

The API installs a local-only gate before startup. Ordinary inference, review
jobs and fallback construction all use the same registry gate. Browser and
other tool permissions remain independent of model access.
"""
from __future__ import annotations

import hashlib
import json
from urllib.parse import urlsplit

from app.domain import MainAgentProfile


def destination(registry, model):
    try:
        key = registry.resolve_provider_key(model)
    except KeyError:
        key = model.provider.strip().lower().replace("-", "_")
    config = registry._env_config
    url = model.base_url
    if key == "ollama":
        url = url or config.ollama_base_url or "http://localhost:11434"
    elif key in ("openai_compatible", "lm_studio", "vllm"):
        url = url or config.local_openai_base_url
    return key, url or ""


def local(registry, model):
    key, url = destination(registry, model)
    if key not in ("ollama", "openai_compatible", "lm_studio", "vllm"):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return False
    # A local Ollama daemon can itself route cloud-tagged models off-device.
    name = model.model.strip().casefold()
    return bool(parsed.scheme in ("http", "https") and host in {
        "localhost", "127.0.0.1", "::1", "host.docker.internal"
    } and port != 0 and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
        and parsed.path.rstrip("/") in (("",) if key == "ollama" else ("", "/v1"))
        and not (name.endswith(("-cloud", ":cloud")) or "-cloud:" in name or name.startswith("cloud/")))


def grant(registry, model):
    # Never include credentials in a grant or expose raw endpoint addresses.
    identity = [model.id, model.provider, model.model, destination(registry, model)]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def allowed(registry, model, mode, grants):
    return local(registry, model) or (mode in ("hybrid", "cloud") and grant(registry, model) in grants)


def apply_access(context, profile):
    from app.services.improvement_rules import state
    policy = state(profile).get("policy") or {}
    context.llm_provider_registry.set_access(policy.get("connectivity", "local"), policy.get("cloud_profiles", []))


async def load_access(context):
    profile = MainAgentProfile.select_active(await context.main_agent_profile_repo.list())
    apply_access(context, profile)
