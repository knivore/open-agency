"""Install pinned local transcription and reply models for Compose."""

from __future__ import annotations

import argparse
import hashlib
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

MODEL_REVISION = "d1d751a5f8271d482d14ca55d9e2deeebbae577f"
MODEL_URL = f"https://huggingface.co/Systran/faster-whisper-small.en/resolve/{MODEL_REVISION}"
MODEL_FILES = {
    "config.json": (2657, "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
    "model.bin": (483545366, "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
    "tokenizer.json": (2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
    "vocabulary.txt": (422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
}


RECHECK_REVISION = "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf"
RECHECK_URL = f"https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/{RECHECK_REVISION}"
RECHECK_FILES = {
    "config.json": (2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
    "model.bin": (1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
    "preprocessor_config.json": (340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
    "tokenizer.json": (2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
    "vocabulary.json": (1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
}

PIPER_REVISION = "37f8763122312665f091d1fc760abaf1f79b02cc"
PIPER_URL = f"https://huggingface.co/jgkawell/jarvis/resolve/{PIPER_REVISION}/en/en_GB/jarvis/medium"
PIPER_FILES = {
    "jarvis-medium.onnx": (63511038, "3f6534bd4050931b4c7d16ef777bafa2d90eb1e7baa8af9358623ffe609506da"),
    "jarvis-medium.onnx.json": (7266, "f2c2d77f64ed6e771fc7d2defa59cd47d6bd03c3e7602c732d63ea46954f2553"),
}


def _verified_model(directory: Path, files: dict[str, tuple[int, str]]) -> bool:
    for name, (size, expected_hash) in files.items():
        path = directory / name
        if not path.is_file() or path.stat().st_size != size:
            return False
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected_hash:
                return False
    return True


def _download(base_url: str, path: Path, size: int, expected_hash: str) -> None:
    digest = hashlib.sha256()
    received = 0
    with urlopen(f"{base_url}/{path.name}?download=true", timeout=60) as response, path.open("wb") as target:
        while block := response.read(1024 * 1024):
            received += len(block)
            if received > size:
                raise ValueError(f"{path.name} exceeded its published size.")
            digest.update(block)
            target.write(block)
    if received != size or digest.hexdigest() != expected_hash:
        raise ValueError(f"{path.name} did not match the pinned model.")


def install_model(root: Path, *, piper: bool = False) -> Path:
    target = root / ("jarvis-medium" if piper else "small.en")
    files, base_url = (PIPER_FILES, PIPER_URL) if piper else (MODEL_FILES, MODEL_URL)
    return _install(target, files, base_url)


def _install(target: Path, files: dict[str, tuple[int, str]], base_url: str) -> Path:
    root = target.parent
    if target.exists():
        if _verified_model(target, files):
            return target
        raise ValueError(f"{target} contains a different or damaged model. Move it aside to install a clean copy.")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".speech-download-", dir=root) as temporary:
        staged = Path(temporary) / "model"
        staged.mkdir()
        for name, (size, digest) in files.items():
            print(f"Downloading {name} ({size:,} bytes)…", flush=True)
            _download(base_url, staged / name, size, digest)
        # Publish only the complete model. An overlapping successful install
        # can win the rename without exposing either partial download.
        try:
            staged.rename(target)
        except OSError:
            if not _verified_model(target, files):
                raise
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache_dir", type=Path)
    parser.add_argument("--startup", action="store_true", help="Allow startup with an unavailable voice model")
    parser.add_argument("--recheck", action="store_true", help="Install only the 1.62 GB address recognizer")
    args = parser.parse_args()
    if args.recheck:
        target = _install(args.cache_dir / "large-v3-turbo", RECHECK_FILES, RECHECK_URL)
        print(f"Verified local model at {target}.", flush=True)
        return
    failures = []
    for engine, setting, default in (
        ("PIPER", "AGENCY_LOCAL_PIPER_MODEL", "/app/data/local-speech/jarvis-medium/jarvis-medium.onnx"),
        ("SPEECH", "AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR", "/app/data/local-speech/small.en"),
    ):
        if os.getenv(f"AGENCY_INSTALL_LOCAL_{engine}", "true").lower() != "true":
            continue
        if os.getenv(setting) not in (None, "", default):
            continue  # An operator-supplied model lives outside this managed cache.
        try:
            target = install_model(args.cache_dir, piper=engine == "PIPER")
            print(f"Verified local model at {target}.", flush=True)
        except (OSError, ValueError) as exc:
            failures.append(engine)
            print(f"Local {engine} setup failed. {exc}", flush=True)
    if failures and not args.startup:
        parser.exit(1, "Could not install all enabled voice models.\n")


if __name__ == "__main__":
    main()
