from __future__ import annotations

from pathlib import Path


class GitSandboxError(RuntimeError):
    pass


def ensure_allowed_git_repo(repo: str, allowed_repos: list[str]) -> Path:
    resolved = Path(repo).expanduser().resolve()
    allowed = {Path(item).expanduser().resolve() for item in allowed_repos}
    if resolved not in allowed:
        raise GitSandboxError(f"Repository is not allowlisted: {repo}")
    if not (resolved / ".git").exists():
        raise GitSandboxError(f"Repository is not a git repository: {resolved}")
    return resolved
