"""Install the companion wake models and browser inference runtime."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

OPEN_WAKE_WORD = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1"
ONNX_RUNTIME = "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.22.0/dist"
ASSETS = {
    "melspectrogram.onnx": (
        OPEN_WAKE_WORD, 1087958, "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
    ),
    "embedding_model.onnx": (
        OPEN_WAKE_WORD, 1326578, "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
    ),
    "hey_jarvis_v0.1.onnx": (
        OPEN_WAKE_WORD, 1271370, "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb",
    ),
    "ort.wasm.min.mjs": (
        ONNX_RUNTIME, 48259, "6ef726f355b791129f7ddf3f62e7877a16b9b777abe87004b8ab306e6b9cf265",
    ),
    "ort-wasm-simd-threaded.mjs": (
        ONNX_RUNTIME, 20856, "30dd851d9c00622940500f71ddd2ff8820c5cb65270816080175b958705385a8",
    ),
    "ort-wasm-simd-threaded.wasm": (
        ONNX_RUNTIME, 11210254, "71aef04959c5c1b6de461b6538e2058e306610034a85aad2742d0c7fd4533fe4",
    ),
}


def install(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as staging:
        staged = []
        for name, (source, size, digest) in ASSETS.items():
            destination = directory / name
            if destination.is_file() and destination.stat().st_size == size:
                with destination.open("rb") as existing:
                    if hashlib.file_digest(existing, "sha256").hexdigest() == digest:
                        continue
            with urlopen(f"{source}/{name}", timeout=60) as response:
                data = response.read(size + 1)
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                raise RuntimeError(f"Wake asset failed integrity verification: {name}")
            temporary = Path(staging) / name
            temporary.write_bytes(data)
            staged.append((temporary, destination))
        for temporary, destination in staged:
            temporary.replace(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(".agency/voice-wake"))
    args = parser.parse_args()
    install(args.directory)
    print(f"Local wake assets verified in {args.directory.resolve()}")
