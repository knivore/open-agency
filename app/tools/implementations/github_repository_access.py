"""Reviewed, per-agent access to anonymous GitHub repository reads."""

from __future__ import annotations

import base64
import binascii
import json
import re
from urllib.parse import quote, urlsplit

import httpx

from app.domain import AgentDefinition, ApprovalStatus
from app.runtime.native.errors import ToolExecutionError

GITHUB_READ_TOOL = "agency.github.read"
GITHUB_GRANTS = "public_github_repository_grants"
GITHUB_REVIEW = "public_github_repository_review"
GITHUB_GRANT_PATCH = "grant_public_github_repository"
_GITHUB_API = "https://api.github.com"
_REPOSITORY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}/[a-zA-Z0-9_.-]{1,100}")
_RESPONSE_LIMIT = 2 * 1024 * 1024
_TEXT_LIMIT = 16_384
_DIRECTORY_LIMIT = 100


def repository_name(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Supply a GitHub repository URL or owner/repository.")
    name = value.strip().rstrip("/")
    if "://" in name:
        url = urlsplit(name)
        if (url.scheme != "https" or url.netloc.casefold() != "github.com"
                or url.query or url.fragment):
            raise ValueError("Supply an HTTPS github.com repository URL without credentials or query parameters.")
        name = url.path.removeprefix("/")
    name = name.removesuffix(".git")
    if not _REPOSITORY.fullmatch(name) or name.rsplit("/", 1)[-1] in {".", ".."}:
        raise ValueError("Supply the repository root as owner/repository or https://github.com/owner/repository.")
    return name.casefold()


def _owner_grants(agent: AgentDefinition, owner: str) -> dict:
    pins = agent.metadata.get(GITHUB_GRANTS)
    scoped = pins.get(owner) if isinstance(pins, dict) else None
    return scoped.copy() if isinstance(scoped, dict) else {}


async def _reviewed_scope(context, *, agent: AgentDefinition, owner: str, repo: str) -> dict | None:
    if GITHUB_READ_TOOL not in agent.tool_ids:
        return None
    approval_id = _owner_grants(agent, owner).get(repo)
    if not isinstance(approval_id, str) or not approval_id:
        return None
    approval = await context.conversation_approval_repo.get(approval_id)
    if (approval is None or approval.status != ApprovalStatus.APPROVED or not approval.approved_by_user_id
            or approval.target_id != agent.id or approval.metadata.get("action") != "agent_update"):
        return None
    review = (approval.proposed_payload or {}).get(GITHUB_REVIEW)
    if (not isinstance(review, dict) or review.get("owner_user_id") != owner
            or review.get("repository") != repo or type(review.get("repository_id")) is not int
            or review["repository_id"] <= 0):
        return None
    return review


async def prepare_github_repository_grant(
    context, *, agent: AgentDefinition, owner: str | None, request_text: str, value: str, approval_id: str,
) -> tuple[AgentDefinition, dict | None]:
    repo = repository_name(value)
    # Take the repository name from the owner's request, as well as from the model's proposed patch.
    if not owner or not re.search(
        rf"(?<![a-z0-9_.-]){re.escape(repo)}(?=$|[^a-z0-9_.-]|\.(?:git\b|\s|$))",
        request_text, re.IGNORECASE,
    ):
        raise ValueError("Ask the user for the exact public GitHub repository URL before proposing access.")
    async with _github_client() as client:
        info = await _public_repository(client, repo)
    current = await _reviewed_scope(context, agent=agent, owner=owner, repo=repo)
    if current and current["repository_id"] == info["id"]:
        return agent, None

    grants = agent.metadata.get(GITHUB_GRANTS)
    grants = grants.copy() if isinstance(grants, dict) else {}
    grants[owner] = {**_owner_grants(agent, owner), repo: approval_id}
    proposed = agent.model_copy(update={
        "tool_ids": list(dict.fromkeys([*agent.tool_ids, GITHUB_READ_TOOL])),
        "metadata": {**agent.metadata, GITHUB_GRANTS: grants},
    })
    return proposed, {"repository": repo, "repository_id": info["id"], "owner_user_id": owner}


def retain_github_grants(current: AgentDefinition, proposed: AgentDefinition) -> AgentDefinition:
    if GITHUB_GRANTS not in current.metadata and GITHUB_GRANTS not in proposed.metadata:
        return proposed
    metadata = dict(proposed.metadata)
    metadata.pop(GITHUB_GRANTS, None)
    if GITHUB_READ_TOOL in proposed.tool_ids and GITHUB_GRANTS in current.metadata:
        metadata[GITHUB_GRANTS] = current.metadata[GITHUB_GRANTS]
    return proposed.model_copy(update={"metadata": metadata})


def _github_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=_GITHUB_API, timeout=12, follow_redirects=False,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "open-agency-public-repository"},
    )


async def _github_json(client: httpx.AsyncClient, endpoint: str, *, params: dict | None = None):
    try:
        async with client.stream("GET", endpoint, params=params) as response:
            if response.status_code in {403, 429}:
                raise ValueError("GitHub denied or rate-limited the anonymous repository read.")
            if response.status_code != 200:
                raise ValueError(f"GitHub did not return this public repository resource (HTTP {response.status_code}).")
            data = bytearray()
            async for block in response.aiter_bytes():
                if len(data) + len(block) > _RESPONSE_LIMIT:
                    raise ValueError("The GitHub response is too large. Choose a smaller file or directory.")
                data.extend(block)
            return json.loads(data)
    except (httpx.HTTPError, json.JSONDecodeError) as error:
        raise ValueError("The public GitHub API did not return a readable response.") from error


async def _public_repository(client: httpx.AsyncClient, repo: str) -> dict:
    response = await _github_json(client, f"/repos/{repo}")
    if (not isinstance(response, dict) or response.get("private") is not False
            or str(response.get("full_name", "")).casefold() != repo
            or type(response.get("id")) is not int or response["id"] <= 0):
        raise ValueError("GitHub did not confirm this exact repository as public.")
    return response


async def read_public_github_repository(
    repo: str, path: str | None = None, ref: str | None = None, *, tool_context=None,
) -> dict:
    """Read a README, text file, or directory from the acting agent's reviewed repository."""
    try:
        repo = repository_name(repo)
        context = getattr(getattr(tool_context, "api_tool_runtime_executor", None), "context", None)
        agent = await context.agent_repo.get(tool_context.agent_id) if context and tool_context.agent_id else None
        owner = tool_context.actor_user_id if agent else None
        if agent and tool_context.workflow_id:
            execution = await context.execution_store.get_execution(tool_context.execution_id)
            owner = execution.created_by if execution and execution.workflow_id == tool_context.workflow_id else None
        scope = await _reviewed_scope(context, agent=agent, owner=owner, repo=repo) if agent and owner else None
        if not scope:
            raise ValueError(f"This agent has no approved public GitHub read grant for {repo}.")
        return await _read_contents(repo, scope["repository_id"], path, ref)
    except ValueError as error:
        raise ToolExecutionError(str(error)) from error


async def _read_contents(repo: str, repository_id: int, path: str | None, ref: str | None) -> dict:
    if path and (any(segment in {"", ".", ".."} for segment in path.split("/")) or "\\" in path
                 or any(ord(char) < 32 for char in path)):
        raise ValueError("Use a repository-relative path without parent traversal. Use an empty path for the root.")
    async with _github_client() as client:
        info = await _public_repository(client, repo)
        if info["id"] != repository_id:
            raise ValueError("The repository at this URL changed identity. Request a new review.")
        ref = ref or info.get("default_branch")
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError("The repository has no readable Git reference.")
        # Resolve contents by the reviewed immutable ID so a renamed or reclaimed slug cannot change the target.
        base = f"/repositories/{repository_id}"
        endpoint = "/readme" if path is None else "/contents" + (f"/{quote(path, safe='/')}" if path else "")
        resource = await _github_json(client, base + endpoint, params={"ref": ref})
    result = {"status": "ok", "repo": info["full_name"], "repository_id": repository_id, "ref": ref}
    source = f"https://github.com/{info['full_name']}"
    if isinstance(resource, list):
        return {**result, "kind": "directory", "path": path, "source_url": f"{source}/tree/{quote(ref, safe='')}"
                + (f"/{quote(path, safe='/')}" if path else ""),
                "entries": [{key: entry[key] for key in ("name", "path", "type") if key in entry}
                            for entry in resource[:_DIRECTORY_LIMIT] if isinstance(entry, dict)],
                "truncated": len(resource) > _DIRECTORY_LIMIT}
    if not isinstance(resource, dict) or resource.get("encoding") != "base64":
        raise ValueError("GitHub did not return a supported text file or directory.")
    file_path, content = resource.get("path"), resource.get("content")
    if not isinstance(file_path, str) or not isinstance(content, str):
        raise ValueError("GitHub did not provide readable file content.")
    try:
        data = base64.b64decode("".join(content.split()), validate=True)
        if b"\x00" in data:
            raise ValueError("This repository file is binary.")
        text = data.decode("utf-8")
    except (binascii.Error, UnicodeDecodeError) as error:
        raise ValueError("This repository file is not readable UTF-8 text.") from error
    return {**result, "kind": "file", "path": file_path, "blob_sha": resource.get("sha"),
            "source_url": f"{source}/blob/{quote(ref, safe='')}/{quote(file_path, safe='/')}",
            "text": text[:_TEXT_LIMIT], "truncated": len(text) > _TEXT_LIMIT}
