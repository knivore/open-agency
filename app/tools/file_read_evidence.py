"""Recognize complete file reads already recorded by the terminal."""

import re
from pathlib import PureWindowsPath
from typing import Any, NamedTuple


_LITERAL = re.compile(r"""(?:"([^"$`\r\n]+)"|'([^'\r\n]+)'|([^\s'"`$;&|<>*?\[\]{}()]+))""")
_FULL_FILE_READ = re.compile(
    r"(?:cat[ \t]+(?:--[ \t]+)?|Get-Content[ \t]+-LiteralPath[ \t]+)(?P<operand>.+)",
    re.IGNORECASE,
)

_LINE_PREVIEW = re.compile(
    r"(?:head|tail)(?:[ \t]+-(?:n[ \t]*)?(?P<lines>[1-9]\d{0,5}))?[ \t]+(?:--[ \t]+)?"
    r"""(?P<operand>"[^"\r\n]+"|'[^'\r\n]+'|[^\s|;&<>]+)"""
)
_POWERSHELL_PREVIEW = re.compile(
    r"Get-Content\b[^\r\n|;&>]*?(?P<limit>\s-(?:TotalCount|Head|First|Tail)\s+(?P<lines>[1-9]\d{0,5}))"
    r"(?=\s|$)[^\r\n|;&>]*",
    re.IGNORECASE,
)


class LinePreview(NamedTuple):
    path: PureWindowsPath | None
    limit: int


def line_preview(command: str, shell: str | None = None) -> LinePreview | None:
    """Recognize a line limit, but attribute output only to a single literal file."""
    if match := _LINE_PREVIEW.fullmatch(command):
        path = _literal_path(match["operand"]) if shell in (None, "bash", "sh", "zsh") else None
        return LinePreview(path, int(match["lines"] or "10"))
    if match := _POWERSHELL_PREVIEW.fullmatch(command):
        # Only remove a leading or trailing option. It could otherwise be inside a filename.
        start, end = match.span("limit")
        path = None
        if _file_read_path(command):
            return None
        if shell in (None, "powershell", "pwsh") and (start == len("Get-Content") or end == len(command)):
            path = _file_read_path(command[:start] + command[end:])
        return LinePreview(path, int(match["lines"]))
    return None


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
    return _file_read_path(command, receipt.get("shell"))


def _file_read_path(command: str, shell: str | None = None) -> PureWindowsPath | None:
    read = _FULL_FILE_READ.fullmatch(command)
    if not read:
        return None
    operand = read["operand"]
    # PowerShell binds bare comma-separated paths as an array, even with
    # -LiteralPath or the cat alias. Quoting preserves a filename's comma.
    if ("," in operand and not operand.startswith(("'", '"'))
            and (shell not in ("bash", "sh", "zsh") or command.lower().startswith("get-content"))):
        return None
    return _literal_path(operand)


def _literal_path(operand: str) -> PureWindowsPath | None:
    read = _LITERAL.fullmatch(operand)
    if read is None:
        return None
    path = PureWindowsPath(next(group for group in read.groups() if group is not None))
    return path if not path.name.startswith("-") else None


def reviewed_file_read(receipt: Any) -> tuple[PureWindowsPath, str] | None:
    if not isinstance(receipt, dict) or receipt.get("truncated") or receipt.get("stderr"):
        return None
    # Some callers only record exit_code. When both codes exist they must agree.
    for code in (receipt.get("exit_code"), receipt.get("returncode", 0)):
        if type(code) is not int or code != 0:
            return None
    command = str(receipt.get("command") or "").strip()
    path = _file_read_path(command, receipt.get("shell"))
    stdout = receipt.get("stdout")
    if (path is None and receipt.get("file_coverage") == "entire file"
            and isinstance(stdout, str) and (preview := line_preview(command, receipt.get("shell")))
            and len(stdout.splitlines()) < preview.limit):
        path = preview.path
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
