"""Persistent Git checkouts for Coding conversations."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from filelock import FileLock, Timeout

from app.domain import Conversation, ToolDefinition
from app.runtime.native.errors import ToolExecutionError
from app.tools.executors.shell_command import ShellCommandToolExecutor

CODING_PROJECTS = {"backend": "AGENCY_BACKEND_WORKSPACE", "frontend": "AGENCY_FRONTEND_WORKSPACE"}


def coding_project(conversation: Conversation | None) -> str | None:
    project = conversation.metadata.get("coding_workspace") if conversation else None
    return project if isinstance(project, str) and project in CODING_PROJECTS else None


@dataclass(frozen=True, slots=True)
class CodingWorktree:
    repository: Path
    path: Path
    branch: str

    @classmethod
    def for_session(cls, conversation: Conversation, tool: ToolDefinition) -> CodingWorktree:
        project = coding_project(conversation)
        if project is None or not conversation.created_by_user_id:
            raise ToolExecutionError("A Coding session needs a project and an owner.")
        source = os.environ.get(CODING_PROJECTS[project])
        backend = os.environ.get(CODING_PROJECTS["backend"])
        if not source or not backend:
            raise ToolExecutionError("The selected Coding repository or worktree storage is unavailable.")
        repository = ShellCommandToolExecutor.resolve_cwd(source, tool)
        storage = ShellCommandToolExecutor.resolve_cwd(backend, tool) / "var" / "coding-worktrees"
        # Include the owner so that imported or externally supplied session IDs cannot reuse another owner's checkout.
        identity = json.dumps([conversation.created_by_user_id, conversation.id]).encode()
        key = hashlib.sha256(identity).hexdigest()[:24]
        path = storage / project / key
        if ShellCommandToolExecutor.resolve_cwd(path, tool) != path:
            raise ToolExecutionError("The Coding worktree storage path was redirected.")
        return cls(repository=repository, path=path, branch=f"agency/coding/{key}")

    @property
    def ready_marker(self) -> Path:
        return self.path.with_suffix(".ready")

    def ensure(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with FileLock(str(self.path.with_suffix(".lock")), timeout=90):
                if self.ready_marker.is_file():
                    self.require_ready()
                    return
                if self.path.exists():
                    raise ToolExecutionError("This Coding worktree is incomplete. Its files have been preserved.")
                revision = _git(self.repository, "rev-parse", "--verify", "HEAD^{commit}")
                _git(self.repository, "worktree", "add", "--lock", "--reason", "Open Agency Coding session",
                     "-b", self.branch, str(self.path), revision, timeout=90)
                self.ready_marker.touch(exist_ok=False)
        except (OSError, Timeout) as exc:
            raise ToolExecutionError("Could not prepare the Coding worktree.") from exc

    def require_ready(self) -> None:
        # This path must still be the linked checkout created for the session at the time of execution.
        if (not self.ready_marker.is_file() or not (self.path / ".git").is_file()
                or (self.path / ".git").is_symlink()):
            raise ToolExecutionError("This Coding worktree is unavailable. Its files have been preserved.")
        common_dir = Path(_git(self.repository, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        identity = _git(self.path, "rev-parse", "--path-format=absolute", "--show-toplevel",
                        "--git-common-dir").splitlines()
        if len(identity) != 2 or [Path(item).resolve() for item in identity] != [self.path, common_dir]:
            raise ToolExecutionError("The Coding worktree no longer belongs to the selected repository.")

    def command_arguments(self, arguments: dict, tool: ToolDefinition) -> dict:
        supplied = arguments.get("cwd")
        path = Path(supplied) if supplied else self.path
        if not path.is_absolute():
            path = self.path / path
        cwd = ShellCommandToolExecutor.resolve_cwd(path, tool)
        if cwd != self.path and self.path not in cwd.parents:
            raise ToolExecutionError("Use this Coding session's worktree for the terminal working directory.")
        return {**arguments, "cwd": str(cwd)}

    def guidance(self, *, plan: bool) -> str:
        task = ("Plan only for this turn. Inspect with read-only commands and provide a plan."
                if plan else "Follow the user's coding task and its requested scope.")
        return (f"Use this session's isolated Git worktree at {json.dumps(str(self.path))} for all terminal work. "
                f"Its branch is {self.branch}. It starts from the selected checkout's committed HEAD. "
                f"{task}")


def _git(directory: Path, *arguments: str, timeout: int = 15) -> str:
    try:
        result = subprocess.run(
            ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "submodule.recurse=false",
             "-C", str(directory), *arguments],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout).strip().splitlines()
        raise ToolExecutionError(f"Git could not prepare or verify the Coding worktree. {detail[-1] if detail else ''}".strip()) from exc
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolExecutionError("Git was unavailable or timed out while preparing the Coding worktree.") from exc
    return result.stdout.strip()
