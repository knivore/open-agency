"""Resolve scoped project instructions from a completed terminal review."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import stat
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING

from app.domain import ApprovalStatus, Conversation, ToolDefinition
from app.llm.fallback import FallbackModelClient
from app.llm.ollama import OllamaModelClient
from app.observability.redaction import Redactor
from app.runtime.native.errors import ToolExecutionError
from app.services.conversations.saved_tool_results import RECEIPT_ID_KEY, approved_tool_receipt
from app.tools.executors.shell_command import ShellCommandToolExecutor

if TYPE_CHECKING:
    from app.api.context import ApiContext


_PROJECT_INSTRUCTION_NAMES = ("AGENTS.override.md", "AGENTS.md", "CLAUDE.md")


def uses_local_project_model(client: object) -> bool:
    primary = client.primary_client if isinstance(client, FallbackModelClient) else client
    if not isinstance(primary, OllamaModelClient) or not primary.local_inference_configured:
        return False
    return not isinstance(client, FallbackModelClient) or all(
        target.provider == "ollama" and target.base_url == primary.profile.base_url
        and not target.model.casefold().endswith((":cloud", "-cloud"))
        for target in client.fallback_profiles
    )


async def project_instructions(
        context: ApiContext, conversation: Conversation, command: ToolDefinition, *, worktree: Path | None = None,
) -> tuple[str, dict]:
    if not conversation.created_by_user_id or command.implementation.target != "agency.system.command":
        return "", {}
    if not (command.security.allow_shell and command.security.allow_filesystem
            and command.security.requires_approval and command.security.sandbox_required):
        return "", {}

    approvals = await context.conversation_approval_repo.list_by_conversation(conversation.id)
    for approval in reversed(approvals):
        arguments = (approval.proposed_payload or {}).get("arguments") or {}
        selected = arguments.get("cwd") if isinstance(arguments, dict) else None
        if (approval.status != ApprovalStatus.APPROVED or approval.target_id != command.id
                or approval.approved_by_user_id != conversation.created_by_user_id
                or not approval.metadata.get(RECEIPT_ID_KEY) or not isinstance(selected, str) or not selected):
            continue
        receipt = await approved_tool_receipt(context, approval)
        if receipt is None:
            continue
        result = receipt.content["result"]
        cwd = result.get("cwd")
        if result.get("exit_code") != 0 or not isinstance(cwd, str) or not Path(cwd).is_absolute():
            continue
        if worktree is not None and not Path(cwd).is_relative_to(worktree):
            continue
        prompt, evidence = await asyncio.to_thread(_read_project, Path(cwd), command)
        if evidence:
            evidence.update(approval_id=approval.id, receipt_id=receipt.id)
        return prompt, evidence
    return "", {}


def _read_project(cwd: Path, command: ToolDefinition) -> tuple[str, dict]:
    directories = []
    for directory in islice((cwd, *cwd.parents), 32):
        try:
            if ShellCommandToolExecutor.resolve_cwd(directory, command) != directory or not directory.is_dir():
                break
            git = directory / ".git"
            at_git_root = not git.is_symlink() and (git.is_dir() or git.is_file())
        except (OSError, ValueError, ToolExecutionError):
            break
        directories.append(directory)
        if at_git_root:
            break
    if not directories:
        return "", {}
    root = directories[-1]
    if root == Path(root.anchor):
        return "", {}

    sources = []
    budget = 12_288
    for directory in directories:
        if not budget:
            break
        for name in _PROJECT_INSTRUCTION_NAMES:
            file = directory / name
            source = read_guidance_file(file, min(budget, 6_144))
            if source is not None:
                text, raw = source
                sources.append({"path": file.relative_to(root).as_posix(), "text": text,
                                "sha256": hashlib.sha256(raw).hexdigest()})
                budget -= len(raw)
                break
    if not sources:
        return "", {}
    sources.reverse()
    evidence = {
        "root": str(root), "cwd": str(cwd),
        "sources": [{"path": item["path"], "sha256": item["sha256"]} for item in sources],
    }
    prompt = (
        "Apply these project instructions only to work in their project and directory scope. "
        "On a conflict the current user request takes precedence, then the nearest applicable file. "
        "Agency defines tool grants, reviews, and policy independently of these files. "
        "The active terminal folder is recorded below. Use its cwd when working there.\n"
        + json.dumps({"root": str(root), "cwd": str(cwd), "files": sources}, ensure_ascii=False)
    )
    return prompt, evidence


def read_guidance_file(file: Path, limit: int) -> tuple[str, bytes] | None:
    try:
        expected = file.lstat()
        if not stat.S_ISREG(expected.st_mode) or not 0 < expected.st_size <= limit:
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        flags |= getattr(os, "O_BINARY", 0)
        with open(file, "rb", opener=lambda path, _: os.open(path, flags)) as stream:
            opened = os.fstat(stream.fileno())
            if not os.path.samestat(expected, opened) or file.resolve(strict=True) != file:
                return None
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return None
        text = raw.decode("utf-8-sig").strip()
    except (OSError, ValueError, RuntimeError):
        return None
    if not text or "\x00" in text or Redactor().redact_text(text)[1]:
        return None
    return text, raw
