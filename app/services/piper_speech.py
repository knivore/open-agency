"""Resolve the operator's local Piper voice for conversation replies."""

import json
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PiperReplyVoice:
    command: tuple[str, ...]
    sample_rate: int
    english: bool = False
    bundled_revision: tuple[int, ...] | None = None


def configured_piper_voice() -> PiperReplyVoice | None:
    settings = get_settings()
    if not settings.agency_local_piper_model:
        return None
    model = Path(settings.agency_local_piper_model).expanduser()
    executable = shutil.which(settings.agency_local_piper_executable.strip() or "piper")
    try:
        if not executable or not model.is_file():
            raise ValueError("Piper executable or model is missing")
        sidecar = Path(f"{model}.json")
        revision = None
        if executable == "/opt/piper/bin/piper":
            # Invalidate prepared speech even when a model is replaced at the same path.
            revision = tuple(value for info in (model.stat(), sidecar.stat())
                             for value in (info.st_ino, info.st_size, info.st_mtime_ns))
        config = json.loads(sidecar.read_text(encoding="utf-8"))
        rate = config["audio"]["sample_rate"]
        if type(rate) is not int or not 8000 <= rate <= 96000:
            raise ValueError("Unsupported Piper sample rate")
    except (OSError, TypeError, KeyError, ValueError):
        logger.warning("The configured local Piper voice is unavailable. Using system speech.")
        return None
    command = (executable,)
    if revision is not None:
        python = "/opt/piper/bin/python"
        renderer = Path(__file__).with_name("piper_renderer.py")
        if os.access(python, os.X_OK) and renderer.is_file():
            command = (python, "-I", "-B", str(renderer))
        else:
            command = (executable, "--noise-scale", "0", "--noise-w-scale", "0")
    language = config.get("language")
    english = isinstance(language, dict) and language.get("family") == "en"
    return PiperReplyVoice((*command, "--model", str(model)), rate, english, revision)
