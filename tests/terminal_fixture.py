"""Test-local Unix command dependencies for the shell and conversation fixtures."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil


@contextmanager
def fixture_terminal_path():
    # On Windows, system32/bash.exe can be a WSL launcher with no distro.
    # The fixtures exercise actual Bash and expect cat/ls to be available.
    # Limit Git for Windows' Unix tools to these tests, preserving validation.
    original = os.environ.get("PATH", "")
    git = shutil.which("git") if os.name == "nt" else None
    tools = Path(git).resolve().parent.parent / "usr" / "bin" if git else None
    if not tools or not all((tools / name).is_file() for name in ("bash.exe", "cat.exe", "ls.exe")):
        yield
        return
    try:
        os.environ["PATH"] = os.pathsep.join((str(tools), original))
        yield
    finally:
        os.environ["PATH"] = original
