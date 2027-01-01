"""One-use speech process for Agency's bundled Piper virtual environment."""
from __future__ import annotations

import argparse
import json
import os
import sys
import wave
from pathlib import Path


def render(voice, config, lines, output, *, raw):
    samples = (chunk.audio_int16_bytes for line in lines if line.strip()
               for chunk in voice.synthesize(line.strip(), config))
    if raw:
        for data in samples:
            output.write(data)
            output.flush()
        return
    # stdout is not seekable. Give wave the full frame count on its first write.
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, voice.config.sample_rate, 0, "NONE", ""))
        audio.writeframes(b"".join(samples))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True, type=Path)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--output-raw", action="store_true")
    output.add_argument("--output-file", choices=["-"])
    args = parser.parse_args()
    try:
        import onnxruntime as ort
        from piper_tts import PiperVoice
        from piper_tts.config import PiperConfig, SynthesisConfig
    except ImportError:
        # Older bundled installations may only provide the legacy command.
        cli = "/opt/piper/bin/piper"
        os.execv(cli, [cli, "--noise-scale", "0", "--noise-w-scale", "0", *sys.argv[1:]])

    # Default ONNX pools use host core counts even under small container quotas.
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(args.model), sess_options=options, providers=["CPUExecutionProvider"])
    metadata = json.loads(Path(f"{args.model}.json").read_text(encoding="utf-8"))
    voice = PiperVoice(session=session, config=PiperConfig.from_dict(metadata))
    synthesis = SynthesisConfig(noise_scale=0, noise_w_scale=0)
    lines = (line.decode("utf-8") for line in sys.stdin.buffer)
    render(voice, synthesis, lines, sys.stdout.buffer, raw=args.output_raw)


if __name__ == "__main__":
    main()
