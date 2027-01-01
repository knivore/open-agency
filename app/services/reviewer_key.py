"""Installation-scoped NVIDIA credential. Never serialize it into graphs or agent profiles."""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _directory() -> Path:
    # Compose already persists this backend-only volume across container replacements.
    db = os.environ.get("AGENCY_MODULE_DB")
    root = Path(db).parent if db else Path.home() / ".agency"
    return root / ".reviewer-secrets"


def _create(path: Path, content: bytes) -> None:
    # Exclusive creation prevents a slow second connection test replacing a saved key.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
    except OSError:
        path.unlink(missing_ok=True)
        raise


def _cipher(*, create: bool = False) -> Fernet:
    configured = get_settings().agency_runtime_secret_key
    if configured:
        return Fernet(configured.strip().encode())
    # Never use the development plaintext fallback. A local install trusts its
    # backend account and volume. Operators can supply a separately managed key.
    master = _directory() / "local.key"
    if create and not master.exists():
        _create(master, Fernet.generate_key())
    return Fernet(master.read_bytes())


def read() -> str:
    provided = os.environ.get("NVIDIA_API_KEY", "").strip()
    if provided:
        return provided
    encrypted = (_directory() / "nvidia.enc").read_bytes()
    return _cipher().decrypt(encrypted).decode()


def source() -> str:
    if os.environ.get("NVIDIA_API_KEY", "").strip():
        return "environment"
    try:
        if not (_directory() / "nvidia.enc").exists():
            return "missing"
        return "saved" if read() else "unreadable"
    except (ValueError, OSError, InvalidToken):
        return "unreadable"


def connect(key: str) -> None:
    path = _directory()
    path.mkdir(mode=0o700, exist_ok=True, parents=True)
    _create(path / "nvidia.enc", _cipher(create=True).encrypt(key.encode()))


def disconnect() -> None:
    (_directory() / "nvidia.enc").unlink()
