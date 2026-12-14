"""Resolve the operator's local Piper voice for conversation replies."""

import json
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PiperReplyVoice:
    command: tuple[str, ...]
    sample_rate: int


def configured_piper_voice() -> PiperReplyVoice | None:
    settings = get_settings()
    if not settings.agency_local_piper_model:
        return None
    model = Path(settings.agency_local_piper_model).expanduser()
    executable = shutil.which(settings.agency_local_piper_executable.strip() or "piper")
    try:
        if not executable or not model.is_file():
            raise ValueError("Piper executable or model is missing")
        config = json.loads(Path(f"{model}.json").read_text(encoding="utf-8"))
        rate = config["audio"]["sample_rate"]
        if type(rate) is not int or not 8000 <= rate <= 96000:
            raise ValueError("Unsupported Piper sample rate")
    except (OSError, TypeError, KeyError, ValueError):
        logger.warning("The configured local Piper voice is unavailable. Using system speech.")
        return None
    return PiperReplyVoice((executable, "--model", str(model)), rate)
