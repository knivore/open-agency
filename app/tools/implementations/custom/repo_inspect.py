from __future__ import annotations

import fnmatch
import os
import stat
import subprocess
from pathlib import Path
from pydantic import BaseModel, Field
from typing import Any, Literal

from app.core.config import get_settings
from app.runtime.workspace_paths import default_repo_write_mounts
from app.tools.policies.paths import blocked_path_reason


class RepoInspectInput(BaseModel):
    action: Literal["inspect", "list"] = "inspect"
    repo: str | None = Field(default=None, description="Listed alias or allowed absolute repository or folder path.")
    query: str | None = Field(default=None, description="Optional case-insensitive text to search for in files.")
    focus_paths: list[str] = Field(
        default_factory=list,
        description="Optional repo-relative files or glob patterns to prioritize in the result.",
    )
    include_patterns: list[str] = Field(
        default_factory=list,
        description="Optional repo-relative glob patterns to include in addition to the default scan set.",
    )
    exclude_patterns: list[str] = Field(
        default_factory=list,
        description="Optional repo-relative glob patterns to exclude from the scan.",
    )
    max_files: int = Field(default=24, ge=1, le=200, description="Maximum number of files to scan for matches.")
    max_hits: int = Field(default=40, ge=1, le=200, description="Maximum number of TODO or query hits to return.")
    excerpt_line_limit: int = Field(
        default=24,
        ge=4,
        le=120,
        description="Maximum number of lines to include in each file excerpt.",
    )
    excerpt_start_line: int | None = Field(
        default=None, ge=1,
        description="Optional 1-based excerpt start. Omit to show context around the first query hit, or the file header when there is no hit.",
    )


DEFAULT_EXCLUDE_PATTERNS = {
    ".git/*",
    ".next/*",
    ".venv/*",
    "__pycache__/*",
    "build/*",
    "coverage/*",
    "dist/*",
    "node_modules/*",
    "out/*",
    "tmp/*",
}
DEFAULT_PRIORITY_FILES = (
    "README.md",
    "docs/*.md",
    "app/**/*.py",
    "src/**/*",
    "package.json",
    "pnpm-lock.yaml",
    "package-lock.json",
    "pyproject.toml",
    "requirements*.txt",
)
TEXT_FILE_SUFFIXES = {
    ".c",
    ".cc",
    ".cfg",
    ".css",
    ".env",
    ".example",
    ".go",
    ".h",
    ".html",
    ".java",
    ".js",
    ".json",
    ".jsx",
    ".md",
    ".mjs",
    ".py",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
    ".svg",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".vue",
    ".xml",
    ".yaml",
    ".yml",
}
TODO_MARKERS = ("TODO", "FIXME", "HACK", "XXX", "BUG")
STATUS_PREVIEW_LIMIT = 80
FOLDER_ENTRY_LIMIT = 4_000
SOURCE_BYTES_LIMIT = 1_048_576
SKIPPED_DIRECTORIES = {pattern.removesuffix("/*") for pattern in DEFAULT_EXCLUDE_PATTERNS}
PRIVATE_DIRECTORIES = {".aws", ".codex", ".config", ".gnupg", ".kube", ".ssh", "credentials"}


def inspect_repo(
        repo: str | None = None,
        query: str | None = None,
        focus_paths: list[str] | None = None,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        max_files: int = 24,
        max_hits: int = 40,
        excerpt_line_limit: int = 24,
        excerpt_start_line: int | None = None,
        action: Literal["inspect", "list"] = "inspect",
        **_: Any,
) -> dict[str, Any]:
    payload = RepoInspectInput(
        repo=repo,
        action=action,
        query=query,
        focus_paths=focus_paths or [],
        include_patterns=include_patterns or [],
        exclude_patterns=exclude_patterns or [],
        max_files=max_files,
        max_hits=max_hits,
        excerpt_line_limit=excerpt_line_limit,
        excerpt_start_line=excerpt_start_line,
    )
    if payload.action == "list":
        return {"status": "ok", "sources": _list_sources()}
    repo_id, repo_path = _resolve_repo(payload.repo or "")
    is_git = _is_git_worktree(repo_path)
    folder_scan_truncated = False
    if is_git:
        tracked_files = _git_stdout(repo_path, "ls-files", "-z").split("\x00")
        untracked_files = _git_stdout(repo_path, "ls-files", "--others", "--exclude-standard", "-z").split("\x00")
        tracked_files = [path for path in tracked_files if path]
        untracked_files = [path for path in untracked_files if path]
        files = [*tracked_files, *untracked_files]
    else:
        tracked_files, untracked_files = [], []
        files, folder_scan_truncated = _walk_folder(repo_path)
    all_files = _filter_repo_files(
        repo_path=repo_path,
        files=files,
        include_patterns=payload.include_patterns,
        exclude_patterns=payload.exclude_patterns,
    )
    prioritized = _prioritize_files(
        files=all_files,
        focus_paths=payload.focus_paths,
        query=payload.query,
    )
    scan_files = prioritized[: payload.max_files]
    # Keep the returned file list bounded for readability, but search the full
    # prioritized set so daily review workflows do not miss late-sorted hits.
    todo_hits, query_hits = _collect_hits(
        repo_path=repo_path,
        files=prioritized,
        query=payload.query,
        max_hits=payload.max_hits,
    )
    excerpt_paths = _excerpt_paths(scan_files, todo_hits, query_hits, payload.focus_paths)
    # A search must show the matching implementation, not always the file header.
    # Explicit offsets let callers inspect later matches without widening budgets.
    first_hits = {}
    for hit in query_hits:
        first_hits.setdefault(hit["path"], hit["line"])
    file_excerpts = [
        excerpt for relative_path in excerpt_paths
        if (excerpt := _read_excerpt(
            relative_path, repo_path=repo_path, line_limit=payload.excerpt_line_limit,
            start_line=payload.excerpt_start_line or max(1, first_hits.get(relative_path, 4) - 3),
        )) is not None
    ]

    status_short = _git_lines(repo_path, "status", "--short", "--branch") if is_git else []
    head = _git_stdout(repo_path, "rev-parse", "--verify", "HEAD", allow_failure=True) if is_git else ""
    return {
        "status": "ok",
        "repo_id": repo_id,
        "repo_path": str(repo_path),
        "source_kind": "git" if is_git else "folder",
        "branch": _git_stdout(repo_path, "branch", "--show-current") if is_git else "",
        "head_commit": head,
        # A dirty checkout can contain hundreds of generated or unrelated changes.
        # Keep the inspection result useful to the model without allowing git status
        # to crowd the actual source excerpts out of the context window.
        "status_short": status_short[:STATUS_PREVIEW_LIMIT],
        "status_short_total": len(status_short),
        "status_short_truncated": len(status_short) > STATUS_PREVIEW_LIMIT,
        "recent_commits": _recent_commits(repo_path) if head else [],
        "tracked_file_count": len(tracked_files),
        "untracked_file_count": len(untracked_files),
        "scanned_files": scan_files,
        "folder_scan_truncated": folder_scan_truncated,
        "todo_hits": todo_hits,
        "query_hits": query_hits,
        "file_excerpts": file_excerpts,
    }


def _resolve_repo(repo: str) -> tuple[str, Path]:
    candidate = repo.strip()
    if not candidate:
        raise ValueError("repo is required")
    if ".." in candidate.replace("\\", "/").split("/"):
        raise ValueError("Use a source alias or path without parent traversal.")

    # The coaching workflow must be able to inspect the canonical repos on a schedule
    # without going through the approval-gated shell tool. Resolve only explicit
    # allowlisted repos, plus local development mirrors for the standard repo aliases.
    allowed_candidates = _allowed_repo_candidates()
    folder_roots = _folder_roots()
    resolved_candidates: dict[str, Path] = {}
    for item in (*allowed_candidates, *folder_roots):
        resolved_candidates[str(item)] = item
        # Reserve basename aliases for the first matching allowlisted repo so an
        # explicit temp repo named "agency" is not shadowed by local fallbacks.
        resolved_candidates.setdefault(item.name, item)

    exact_path = Path(candidate).expanduser()
    if not exact_path.is_absolute() and "/" in candidate.replace("\\", "/"):
        alias, relative = candidate.replace("\\", "/").split("/", 1)
        if (root := resolved_candidates.get(alias)) in folder_roots:
            exact_path = root / relative
    if exact_path.is_absolute():
        resolved = exact_path.resolve()
        for allowed in (*allowed_candidates, *folder_roots):
            if resolved == allowed.resolve():
                # Preserve the caller-facing path spelling on macOS, where /var resolves through /private/var.
                if _inspectable_path(exact_path) and _inspectable_path(resolved):
                    return allowed.name, exact_path
        if (any(root in resolved.parents for root in folder_roots)
                and _inspectable_path(exact_path) and _inspectable_path(resolved) and resolved.is_dir()):
            return resolved.name, resolved
        raise ValueError(f"Repository or folder is not allowlisted: {repo}")

    resolved = resolved_candidates.get(candidate)
    if resolved is None:
        raise ValueError(
            f"Unknown repo '{repo}'. Run the list action to discover available repositories and folders."
        )
    return resolved.name, resolved


def _inspectable_path(path: Path) -> bool:
    parts = tuple(part.casefold() for part in path.parts)
    # Managed Coding worktrees belong to individual conversations. Use the scoped terminal for them.
    return (not blocked_path_reason(str(path).casefold()) and not PRIVATE_DIRECTORIES.intersection(parts)
            and ("var", "coding-worktrees") not in zip(parts, parts[1:]))


def _is_git_worktree(path: Path) -> bool:
    dot_git = path / ".git"
    return not dot_git.is_symlink() and (dot_git.is_file() or dot_git.is_dir())


def _folder_roots() -> list[Path]:
    roots = []
    for value in get_settings().parsed_repo_inspect_allowed_roots:
        path = Path(value).expanduser()
        if path.is_absolute() and _inspectable_path(path):
            resolved = path.resolve()
            if resolved != Path(resolved.anchor) and resolved.is_dir() and _inspectable_path(resolved):
                if resolved not in roots:
                    roots.append(resolved)
    return roots


def _list_sources() -> list[dict]:
    folder_roots = _folder_roots()
    sources = {}
    aliases = set()
    for item in (*_allowed_repo_candidates(), *folder_roots):
        path = item.resolve()
        if path in sources:
            continue
        sources[path] = {
            "alias": item.name if item.name not in aliases else str(path),
            "path": str(path),
            "kind": "git" if _is_git_worktree(path) else "folder",
            "includes_subfolders": path in folder_roots,
        }
        aliases.add(item.name)
    return list(sources.values())


def _walk_folder(root: Path) -> tuple[list[str], bool]:
    files = []
    entries = 0
    for folder, directories, names in os.walk(root, followlinks=False):
        parent = Path(folder)
        entries += len(directories)
        directories[:] = sorted(name for name in directories
                                if name.casefold() not in SKIPPED_DIRECTORIES and _inspectable_path(parent / name))
        for name in sorted(names):
            entries += 1
            if entries > FOLDER_ENTRY_LIMIT:
                return files, True
            files.append((parent / name).relative_to(root).as_posix())
        if entries > FOLDER_ENTRY_LIMIT:
            return files, True
    return files, False


def _allowed_repo_candidates() -> list[Path]:
    settings = get_settings()
    configured_candidates = [
        Path(item).expanduser().absolute()
        for item in settings.parsed_sandbox_edit_allowed_repos
        if item.strip()
    ]
    candidates = [
        item for item in configured_candidates if _is_git_worktree(item)
    ]
    repo_root = Path(__file__).resolve().parents[4]
    # Local mirrors are a convenience for developer environments that do not have
    # a usable allowlist configured. Once an explicit repo exists, do not widen
    # inspection scope with extra fallback aliases.
    if not candidates:
        # Containerized backends run from /app, which is not the repository root.
        # Include the canonical runtime mount targets before source-tree fallbacks.
        runtime_targets = [Path(mount["target"]).expanduser() for mount in default_repo_write_mounts()]
        for fallback in (*runtime_targets, repo_root, repo_root.parent / "open-agency-fe"):
            if _is_git_worktree(fallback):
                candidates.append(fallback.resolve())
    unique: list[Path] = []
    seen: set[str] = set()
    for item in candidates:
        key = str(item.resolve())
        if key in seen or not _inspectable_path(item) or not _inspectable_path(Path(key)):
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _git_stdout(repo_path: Path, *args: str, allow_failure: bool = False) -> str:
    result = subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
        cwd=repo_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode != 0:
        if allow_failure:
            return ""
        error = (result.stderr or result.stdout).strip() or f"git {' '.join(args)} failed"
        raise ValueError(error)
    return result.stdout if "-z" in args else result.stdout.strip()


def _git_lines(repo_path: Path, *args: str) -> list[str]:
    output = _git_stdout(repo_path, *args)
    if not output:
        return []
    return [line for line in output.splitlines() if line.strip()]


def _recent_commits(repo_path: Path, *, limit: int = 5) -> list[dict[str, str]]:
    raw = _git_lines(repo_path, "log", f"-n{limit}", "--date=iso-strict", "--pretty=format:%H%x1f%ad%x1f%s")
    commits: list[dict[str, str]] = []
    for line in raw:
        sha, authored_at, subject = (line.split("\x1f", 2) + ["", "", ""])[:3]
        commits.append(
            {
                "sha": sha,
                "short_sha": sha[:10],
                "authored_at": authored_at,
                "subject": subject,
            }
        )
    return commits


def _filter_repo_files(
        *,
        repo_path: Path,
        files: list[str],
        include_patterns: list[str],
        exclude_patterns: list[str],
) -> list[str]:
    normalized_excludes = {pattern.strip() for pattern in [*DEFAULT_EXCLUDE_PATTERNS, *exclude_patterns] if
                           pattern.strip()}
    include_globs = [pattern.strip() for pattern in include_patterns if pattern.strip()]
    filtered: list[str] = []
    for relative_path in files:
        normalized = relative_path.replace("\\", "/")
        if any(fnmatch.fnmatch(normalized, pattern) for pattern in normalized_excludes):
            continue
        file_path = repo_path / normalized
        if not _inspectable_path(file_path) or not _is_text_file(file_path):
            continue
        if file_path.is_symlink() or not file_path.is_file():
            continue
        if include_globs and not any(fnmatch.fnmatch(normalized, pattern) for pattern in include_globs):
            continue
        filtered.append(normalized)
    return filtered


def _prioritize_files(files: list[str], *, focus_paths: list[str], query: str | None) -> list[str]:
    query_lower = (query or "").strip().lower()
    focus_patterns = [pattern.strip().replace("\\", "/") for pattern in focus_paths if pattern.strip()]

    def score(path: str) -> tuple[int, str]:
        value = 0
        if any(path == pattern or fnmatch.fnmatch(path, pattern) for pattern in focus_patterns):
            value += 100
        if any(fnmatch.fnmatch(path, pattern) for pattern in DEFAULT_PRIORITY_FILES):
            value += 25
        if query_lower and query_lower in path.lower():
            value += 20
        if "/docs/" in f"/{path}":
            value += 10
        if path.endswith(("README.md", "package.json", "pyproject.toml")):
            value += 10
        return -value, path

    return sorted(files, key=score)


def _collect_hits(
        *,
        repo_path: Path,
        files: list[str],
        query: str | None,
        max_hits: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    todo_hits: list[dict[str, Any]] = []
    query_hits: list[dict[str, Any]] = []
    query_lower = (query or "").strip().lower()
    for relative_path in files:
        lines = _read_source_lines(repo_path, relative_path)
        if lines is None:
            continue
        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            if len(todo_hits) < max_hits and any(marker in line for marker in TODO_MARKERS):
                todo_hits.append({"path": relative_path, "line": index, "text": stripped[:240]})
            if query_lower and len(query_hits) < max_hits and query_lower in line.lower():
                query_hits.append({"path": relative_path, "line": index, "text": stripped[:240]})
            if len(todo_hits) >= max_hits and (not query_lower or len(query_hits) >= max_hits):
                return todo_hits, query_hits
    return todo_hits, query_hits


def _excerpt_paths(
        scan_files: list[str],
        todo_hits: list[dict[str, Any]],
        query_hits: list[dict[str, Any]],
        focus_paths: list[str],
) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    # Keep explicitly focused files first; otherwise a query hit beyond the
    # preview must not be crowded out by six unrelated high-priority headers.
    focused = [path for path in scan_files if any(
        path == pattern or fnmatch.fnmatch(path, pattern)
        for pattern in (item.strip().replace("\\", "/") for item in focus_paths))]
    candidates = [*focused, *(str(item.get("path") or "") for item in query_hits),
                  *scan_files, *(str(item.get("path") or "") for item in todo_hits)]
    for path in candidates:
        if path and path not in seen:
            seen.add(path)
            ordered.append(path)
    return ordered[:6]


def _read_excerpt(
    relative_path: str, *, repo_path: Path, line_limit: int, start_line: int = 1,
) -> dict[str, Any] | None:
    lines = _read_source_lines(repo_path, relative_path)
    if lines is None:
        return None
    excerpt_lines = lines[start_line - 1:start_line - 1 + line_limit]
    return {
        "path": relative_path,
        "line_start": start_line,
        "line_end": start_line - 1 + len(excerpt_lines),
        "total_lines": len(lines),
        "has_more_lines": start_line - 1 + len(excerpt_lines) < len(lines),
        "excerpt": "\n".join(excerpt_lines),
    }


def _read_source_lines(root: Path, relative_path: str) -> list[str] | None:
    file = root / relative_path
    try:
        expected = file.lstat()
        resolved_root = root.resolve()
        canonical = resolved_root / relative_path
        if (not stat.S_ISREG(expected.st_mode) or expected.st_size > SOURCE_BYTES_LIMIT
                or not canonical.is_relative_to(resolved_root) or file.resolve(strict=True) != canonical
                or not _inspectable_path(canonical)):
            return None
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with open(file, "rb", opener=lambda path, _: os.open(path, flags)) as stream:
            if not os.path.samestat(expected, os.fstat(stream.fileno())) or file.resolve(strict=True) != canonical:
                return None
            data = stream.read(SOURCE_BYTES_LIMIT + 1)
    except (OSError, ValueError, RuntimeError):
        return None
    if len(data) > SOURCE_BYTES_LIMIT or b"\x00" in data:
        return None
    return data.decode("utf-8", errors="ignore").splitlines()


def _is_text_file(file_path: Path) -> bool:
    if file_path.suffix.lower() in TEXT_FILE_SUFFIXES:
        return True
    return file_path.name.lower() in {"dockerfile", "makefile", ".gitignore", ".dockerignore", ".env.example"}
