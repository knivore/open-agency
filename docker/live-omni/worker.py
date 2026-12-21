"""One GPU, one duplex session. Only the Agency backend connects to this worker."""
import base64
import gc
import io
import json
from pathlib import Path
import threading
import time
import traceback

import numpy as np
import soundfile as sf
import torch
from PIL import Image
from transformers import AutoModel, BitsAndBytesConfig
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve


CONFIG = json.loads(Path(__file__).with_name("profiles.json").read_text(encoding="utf-8"))
MODELS = CONFIG["agents"]
ROOT = Path("/models").resolve()


def asset(relative):
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or path == ROOT:
        raise ValueError("Expected a local model asset")
    return str(path)


REFERENCE = asset(CONFIG["reference_audio"])
GPU = threading.Lock()


def load_agent(agent_id):
    path = asset(MODELS[agent_id]["directory"])
    # Keep the speech, vision and projection modules in their original precision.
    quantization = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
        llm_int8_skip_modules=["vpm", "apm", "resampler", "audio_projection_layer", "tts", "lm_head"],
    )
    model = AutoModel.from_pretrained(
        path, trust_remote_code=True, local_files_only=True, use_safetensors=True,
        attn_implementation="sdpa", torch_dtype=torch.bfloat16, device_map={"": 0},
        quantization_config=quantization,
    ).eval()
    return model.as_duplex(force_listen_count=2, sliding_window_mode="basic")


def step(model, packet):
    started = time.monotonic()
    if not isinstance(packet, bytes) or len(packet) <= 32000:
        raise ValueError("Expected one second of PCM and a JPEG")
    audio = np.frombuffer(packet, dtype="<i2", count=16000).astype(np.float32) / 32768
    with Image.open(io.BytesIO(packet[32000:]), formats=["JPEG"]) as image:
        if image.width > 960 or image.height > 960:
            raise ValueError("Camera frame too large")
        frame = image.convert("RGB")
    prefill = model.streaming_prefill(audio_waveform=audio, frame_list=[frame], max_slice_nums=1)
    if not prefill["success"]:
        raise RuntimeError("Audio/video prefill failed")
    result = model.streaming_generate(prompt_wav_path=REFERENCE, decode_mode="greedy")
    wave = result["audio_waveform"]
    pcm = b""
    if wave is not None and not result["is_listen"]:
        if torch.is_tensor(wave):
            wave = wave.detach().float().cpu().numpy()
        pcm = (np.clip(wave, -1, 1) * 32767).astype("<i2").tobytes()
    return {
        "type": "result", "text": result["text"], "end": bool(result["end_of_turn"]),
        "listening": bool(result["is_listen"]), "audio": base64.b64encode(pcm).decode("ascii"),
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
    }


@torch.no_grad()
def session(socket):
    agent_id = socket.recv(timeout=8)
    if agent_id not in MODELS:
        socket.close(1008)
        return
    started = time.monotonic()
    torch.manual_seed(42)
    torch.cuda.reset_peak_memory_stats()
    model = load_agent(agent_id)
    reference, rate = sf.read(REFERENCE, dtype="float32")
    if rate != 16000:
        import librosa
        reference = librosa.resample(reference, orig_sr=rate, target_sr=16000)
    model.prepare(prefix_system_prompt="Streaming Omni Conversation. Answer briefly in English.",
                  ref_audio=reference, prompt_wav_path=REFERENCE)
    socket.send(json.dumps({"type": "ready", "agent": agent_id, "model": MODELS[agent_id]["model"],
                            "sample_rate": 24000,
                            "load_seconds": round(time.monotonic() - started, 2)}))
    while True:
        packet = socket.recv(timeout=30)
        socket.send(json.dumps(step(model, packet)))


def handle(socket):
    if not GPU.acquire(blocking=False):
        socket.close(1013, "Camera agent busy")
        return
    try:
        session(socket)
    except (ConnectionClosed, TimeoutError):
        pass
    except Exception:
        traceback.print_exc()
        socket.close(1011, "Camera agent failed")
    finally:
        gc.collect()
        torch.cuda.empty_cache()
        GPU.release()


if __name__ == "__main__":
    with serve(handle, "0.0.0.0", 8059, max_size=300_000, compression=None, max_queue=2) as server:
        print("Live worker ready", flush=True)
        server.serve_forever()
