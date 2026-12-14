"""Recognize complete file reads already recorded by the terminal."""

import re
from pathlib import PureWindowsPath
from typing import Any


_FULL_FILE_READ = re.compile(
    r"""(?:cat\s+(?:--\s+)?|Get-Content\s+-LiteralPath\s+)"""
    r"""(?:"([^"$`\r\n]+)"|'([^'\r\n]+)'|([^\s'"`$;&|<>*?\[\]{}()]+))""",
    re.IGNORECASE,
)


_REPORTED_MISSING_READ = re.compile(
    r"""(?P<read>cat\s+.+?)\s+2\s*>\s*/dev/null\s*\|\|\s*echo\s+"""
    r"""(?:"(?P<double>[^"\r\n]{1,240})"|'(?P<single>[^'\r\n]{1,240})'"""
    r"""|(?P<bare>[\w./\\ -]{1,240}))""",
    re.IGNORECASE,
)
_MISSING_FILE_ERROR = re.compile(r"\b(?:no such file or directory|cannot find path|itemnotfoundexception)\b",
                                 re.IGNORECASE)


def missing_file_from_read(receipt: Any) -> PureWindowsPath | None:
    """Recognize a direct file read whose receipt reports the source was unavailable."""
    if not isinstance(receipt, dict) or receipt.get("truncated"):
        return None
    command = str(receipt.get("command") or "").strip()
    exit_code = receipt.get("exit_code")
    if exit_code == 0:
        reported = _REPORTED_MISSING_READ.fullmatch(command)
        if reported is None:
            return None
        path = _file_read_path(reported["read"])
        if path is None:
            return None
        message = next(reported[key] for key in ("double", "single", "bare") if reported[key] is not None)
        message = message.strip().casefold()
        if (message not in {"file not found", f"{path.name.casefold()} not found"}
                or str(receipt.get("stdout") or "").strip().casefold() != message):
            return None
        return path
    elif type(exit_code) is not int or not _MISSING_FILE_ERROR.search(str(receipt.get("stderr") or "")):
        return None
    return _file_read_path(command)


def _file_read_path(command: str) -> PureWindowsPath | None:
    read = _FULL_FILE_READ.fullmatch(command)
    if read is None:
        return None
    path = PureWindowsPath(next(group for group in read.groups() if group is not None))
    return path if not path.name.startswith("-") else None


def reviewed_file_read(receipt: Any) -> tuple[PureWindowsPath, str] | None:
    if not isinstance(receipt, dict) or receipt.get("exit_code") != 0 or receipt.get("truncated"):
        return None
    path = _file_read_path(str(receipt.get("command") or "").strip())
    stdout = receipt.get("stdout")
    if path is None or not isinstance(stdout, str) or not stdout.strip():
        return None
    return path, stdout


def reviewed_read_path(receipt: Any) -> str | None:
    """Identify a complete read by its recorded path and working directory."""
    if not (read := reviewed_file_read(receipt)):
        return None
    path, _ = read
    cwd = receipt.get("cwd")
    if isinstance(cwd, str) and cwd:
        path = PureWindowsPath(cwd) / path
    return path.as_posix()
