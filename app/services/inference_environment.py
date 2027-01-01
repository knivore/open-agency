"""Describe only resources visible to this backend, never the browser or a remote worker."""
from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path

import psutil

from app.llm.model_access import destination, local

MIB = 1024 ** 2
GATEWAYS = {"ollama", "vllm", "openai_compatible", "lm_studio"}


# The local launcher supplies a snapshot inside this container only. A new
# container cannot inherit a previous workstation's GPU from a database backup.
_REPORT = Path("/tmp/agency-launcher-hardware")


def launcher_report(text: str) -> dict | None:
    lines = text.splitlines()
    if len(lines) < 3 or lines[0] not in {"Darwin", "Windows", "Linux"}:
        return None
    system, arch, ram = lines[:3]
    if arch not in {"arm64", "aarch64", "x86_64", "AMD64"} or not ram.isdecimal():
        return None
    devices = []
    if system == "Darwin" and arch == "arm64":
        devices.append({"name": (lines[3][:96] if len(lines) > 3 else "") or "Apple silicon",
                        "total_mib": int(ram) // MIB or None, "free_mib": None, "memory_type": "unified"})
    else:
        for row in lines[3:35]:
            name, _, size = row.rpartition(",")
            if name.strip() and size.strip().isdigit() and len(size.strip()) < 10:
                devices.append({"name": name.strip()[:96], "total_mib": int(size.strip()),
                                "free_mib": None, "memory_type": "dedicated"})
    return {"os": "macOS" if system == "Darwin" else system, "architecture": arch,
            "container": False, "accelerators": devices}


def record_launcher():
    import sys
    import tempfile
    payload = sys.stdin.read(4096)
    if not launcher_report(payload):
        _REPORT.unlink(missing_ok=True)
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=_REPORT.parent, delete=False, encoding="utf-8") as f:
        f.write(payload)
    os.replace(f.name, _REPORT)


def read_launcher():
    try:
        if _REPORT.is_file() and not _REPORT.is_symlink():
            with _REPORT.open(encoding="utf-8") as f:
                return launcher_report(f.read(4096))
    except (OSError, ValueError):
        pass
    return None


def _command(*args: str) -> str:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=2, check=False,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def _memory() -> int | None:
    try:
        total = psutil.virtual_memory().total
    except (OSError, psutil.Error, NotImplementedError):
        return None
    # The VM memory reported by psutil can be larger than a container's limit.
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            limit = int(Path(path).read_text().strip())
            if limit > 0:
                total = min(total, limit)
        except (OSError, ValueError):
            continue
    return total // MIB


def detect_host() -> dict:
    system, arch = platform.system(), platform.machine()
    total = _memory()
    accelerators = []
    if system == "Darwin" and arch.lower() in {"arm64", "aarch64"}:
        chip = _command("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")
        accelerators.append({"name": chip[:96] or "Apple silicon", "memory_type": "unified",
                             "total_mib": total, "free_mib": None})
    else:
        output = _command("nvidia-smi", "--query-gpu=name,memory.total,memory.free",
                          "--format=csv,noheader,nounits")
        for row in output.splitlines()[:32]:
            try:
                name, capacity, free = row.rsplit(",", 2)
                capacity, free = int(capacity), int(free)
                if 0 <= free <= capacity and capacity > 0:
                    accelerators.append({"name": name.strip()[:96], "memory_type": "dedicated",
                                         "total_mib": capacity, "free_mib": free})
            except ValueError:
                continue
    return {"os": "macOS" if system == "Darwin" else system, "architecture": arch,
            "container": system == "Linux" and (Path("/.dockerenv").exists()
                          or Path("/run/.containerenv").exists() or bool(os.getenv("KUBERNETES_SERVICE_HOST"))),
            "memory_mib": total, "accelerators": accelerators}


def fit(kind: str, size: int | None, host: dict) -> str | None:
    # File size is only a lower bound. Do not pool GPUs, assume a context
    # window fits, or attribute a container's GPU to a separate model server.
    if kind != "local" or not size or host["container"]:
        return None
    capacities = [a["total_mib"] for a in host["accelerators"] if a["total_mib"]]
    if not capacities:
        return None
    if size > max(capacities) * MIB:
        return "exceeds"
    free = [a["free_mib"] for a in host["accelerators"] if a["free_mib"] is not None]
    return "busy" if free and size > max(free) * MIB else "test"


def inference_kind(registry, model) -> str:
    key, url = destination(registry, model)
    if local(registry, model):
        return "local"
    if key in GATEWAYS:
        if key == "ollama" and (model.model.endswith(("-cloud", ":cloud")) or "-cloud:" in model.model):
            return "api"
        return "endpoint" if url else "unknown"
    if key in {"openai", "openai_codex", "google", "anthropic", "openrouter",
               "azure_openai", "aws_bedrock", "qwen", "deepseek", "xai", "nvidia"}:
        return "api"
    # A custom provider ID can have a known endpoint before its adapter loads.
    return "endpoint" if url else "unknown"
