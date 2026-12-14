import asyncio
import io
import json
import math
import random
import struct
import sys
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import patch

from app.services.piper_speech import PiperReplyVoice
from app.services.recorded_speech import (
    _load_transcription_model, _transcribe_windows, TranscriptionUnavailable, UnclearSpeech, preview_recording,
    speakable_reply, synthesize_reply, transcribe_recording, warm_local_transcription_model,
)
from app.services.streamed_speech import start_pcm_reply


def mono_wav(samples: list[int]) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buffer.getvalue()


class RecordedSpeechTests(unittest.TestCase):
    def test_piper_stream_preserves_raw_samples_and_falls_back_on_empty_output(self):
        spawn = asyncio.create_subprocess_exec
        samples = b"\x01\x80\x03\x04"
        piper = PiperReplyVoice(("piper", "--model", "voice.onnx"), 22050)

        async def trial(piper_output: bytes, expected_rate: int, exit_code: int = 0):
            used = []

            async def render(command, *args, **streams):
                used.append((command, *args))
                audio = piper_output if command == "piper" else mono_wav([])[:44] + samples
                status = exit_code if command == "piper" else 0
                script = f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({audio!r}); sys.exit({status})"
                return await spawn(sys.executable, "-c", script, **streams)

            with (
                patch("app.services.streamed_speech.configured_piper_voice", return_value=piper),
                patch("app.services.streamed_speech.shutil.which",
                      side_effect=lambda name: "espeak-ng" if name == "espeak-ng" else None),
                patch("app.services.streamed_speech.asyncio.create_subprocess_exec", side_effect=render),
            ):
                stream = await start_pcm_reply("Speak the saved answer.", pace_reply=False)
            self.assertIsNotNone(stream)
            assert stream is not None
            try:
                self.assertEqual(stream.sample_rate, expected_rate)
                if exit_code:
                    chunks = stream.chunks()
                    self.assertEqual(await anext(chunks), samples[:2])
                    self.assertEqual(await anext(chunks), samples[2:])
                    with self.assertRaisesRegex(RuntimeError, "before completing playback"):
                        await anext(chunks)
                else:
                    self.assertEqual(b"".join([chunk async for chunk in stream.chunks()]), samples)
                self.assertEqual(used[0], (*piper.command, "--output-raw"))
                self.assertEqual(len(used), 1 if piper_output else 2)
            finally:
                await stream.close()

        asyncio.run(trial(samples, 22050))
        asyncio.run(trial(b"", 16000))
        asyncio.run(trial(samples, 22050, exit_code=6))

    def test_piper_wav_uses_saved_text_and_falls_back_if_the_engine_fails(self):
        wav = mono_wav([32, -32])
        piper = PiperReplyVoice(("piper", "--model", "voice.onnx"), 16000)
        with (
            patch("app.services.recorded_speech.configured_piper_voice", return_value=piper),
            patch("app.services.recorded_speech.subprocess.run",
                  side_effect=[CompletedProcess([], 0, stdout=wav), CompletedProcess([], 0, stdout=b"")]) as render,
            patch("app.services.recorded_speech.render_system_speech",
                  return_value=(SimpleNamespace(read_bytes=lambda: b"system fixture"), "audio/wav")) as system,
        ):
            self.assertEqual(synthesize_reply("**Ready.**"), (wav, "audio/wav"))
            self.assertEqual(render.call_args.args[0], [*piper.command, "--output-file", "-"])
            self.assertEqual(render.call_args.kwargs["input"], b"Ready.")
            system.assert_not_called()
            self.assertEqual(synthesize_reply("Ready."), (b"system fixture", "audio/wav"))
            system.assert_called_once()

    def test_piper_spelling_leads_with_code_words_and_keeps_word_boundaries(self):
        text = "Oak Hall is spelled **O-A-K- -H-A-L-L**."
        self.assertEqual(speakable_reply(text, code_words_first=True),
                         "Oak Hall is spelled Oscar, letter O. Alfa, letter A. Kilo, letter K. "
                         "Space. Hotel, letter H. Alfa, letter A. Lima, letter L. Lima, letter L.")

    def test_streaming_renderer_requires_and_preserves_the_first_pcm_sample(self):
        header = mono_wav([])[:44]
        spawn = asyncio.create_subprocess_exec

        async def start(raw):
            async def render(_command, *args, **streams):
                script = f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({raw!r})"
                return await spawn(sys.executable, "-c", script, **streams)

            with (
                patch("app.services.streamed_speech.shutil.which",
                      side_effect=lambda name: "espeak-ng" if name == "espeak-ng" else None),
                patch("app.services.streamed_speech.asyncio.create_subprocess_exec", side_effect=render),
            ):
                return await start_pcm_reply("Speak the saved answer.", pace_reply=False)

        async def trial():
            for samples in (b"", b"\x01"):
                with self.subTest(samples=samples):
                    self.assertIsNone(await start(header + samples))
            samples = b"\x01\x80\x03\x04"
            stream = await start(header + samples)
            self.assertIsNotNone(stream)
            assert stream is not None
            try:
                self.assertEqual(stream.sample_rate, 16000)
                self.assertEqual(b"".join([chunk async for chunk in stream.chunks()]), samples)
            finally:
                await stream.close()

        asyncio.run(trial())

    @patch("app.services.recorded_speech.configured_piper_voice", new=lambda: None)
    @patch("app.services.recorded_speech.render_system_speech")
    def test_speech_reads_table_values_with_their_labels(self, render):
        def audio_file(_speech, directory, *, espeak_pacing):
            path = directory / "reply.wav"
            path.write_bytes(b"wav fixture")
            return path, "audio/wav"

        render.side_effect = audio_file
        recording = synthesize_reply(
            "Found these shortages.\n\n"
            "| Item | Required | Missing |\n"
            "| --- | ---: | ---: |\n"
            "| **Tape** | 7 | 5 |\n"
            "| Clips | 5 | 2 |\n\n"
            "Source: [workshop inventory](https://example.com/stock).",
            pace_reply=True,
        )

        spoken = render.call_args.args[0]
        self.assertEqual(recording, (b"wav fixture", "audio/wav"))
        self.assertIn("Item Tape, Required 7, Missing 5.", spoken)
        self.assertIn("Item Clips, Required 5, Missing 2.", spoken)
        self.assertIn("workshop inventory", spoken)
        self.assertNotIn("|", spoken)
        self.assertNotIn("https://", spoken)
        self.assertEqual(render.call_args.kwargs["espeak_pacing"], (150, 4))

    @patch("app.services.recorded_speech.configured_piper_voice", new=lambda: None)
    @patch("app.services.recorded_speech.render_system_speech")
    def test_speech_spells_file_extensions_in_inline_names(self, render):
        render.return_value = (SimpleNamespace(read_bytes=lambda: b"wav"), "audio/wav")

        synthesize_reply("Please supply `workshop.ics` and `scores.csv`. URL `https://example.test/archive.ics`.")

        spoken = render.call_args.args[0]
        self.assertIn("workshop, with the I C S extension", spoken)
        self.assertIn("scores, with the C S V extension", spoken)
        self.assertIn("https://example.test/archive.ics", spoken)

    def test_speech_expands_marked_letter_sequences(self):
        alder = "A as in Alfa. L as in Lima. D as in Delta. E as in Echo. R as in Romeo"
        calloway = ("C as in Charlie. A as in Alfa. L as in Lima. L as in Lima. O as in Oscar. "
                    "W as in Whiskey. A as in Alfa. Y as in Yankee")
        self.assertIn("Alder is spelled " + alder,
                      speakable_reply("Alder is spelled **A-L-D-E-R**."))
        self.assertEqual(speakable_reply("spelled-A-L-D-E-R"), "spelled " + alder)
        self.assertEqual(speakable_reply("Spelling: C, A, L, L, O, W, A, Y."),
                         "Spelling: " + calloway + ".")
        self.assertEqual(speakable_reply("The name is spelled C-a-l-l-o-w-a-y."),
                         "The name is spelled " + calloway + ".")
        self.assertEqual(speakable_reply("The A-B-C project uses CSV and Room A-12."),
                         "The A-B-C project uses CSV and Room A-12.")
        maple_hall = (
            "M as in Mike. A as in Alfa. P as in Papa. L as in Lima. E as in Echo. Space. "
            "H as in Hotel. A as in Alfa. L as in Lima. L as in Lima"
        )
        self.assertEqual(speakable_reply("spelled-M-a-p-l-e- -H-a-l-l"), "spelled " + maple_hall)
        self.assertEqual(speakable_reply("Spelled M-A-P-L-E H-A-L-L."), "Spelled " + maple_hall + ".")
        self.assertEqual(speakable_reply("Spelled:\n\n**M-A-P-L-E H-A-L-L**"), "Spelled " + maple_hall)

    def test_speech_pauses_between_list_items_and_keeps_paragraph_line_wraps(self):
        self.assertEqual(speakable_reply(
            "## Workshop update\n\nThe organizer confirmed\nthe following changes:\n\n"
            "- **Room:** Maple Hall\n- **Check-in:** Bring photo ID\n\nSee you there!"
        ), "Workshop update. The organizer confirmed the following changes. "
           "Room: Maple Hall. Check-in: Bring photo ID. See you there!")

    @patch("app.services.recorded_speech.configured_piper_voice", new=lambda: None)
    @patch("app.services.recorded_speech.render_system_speech")
    def test_speech_says_equivalent_clock_formats_once(self, render):
        render.return_value = (SimpleNamespace(read_bytes=lambda: b"wav"), "audio/wav")

        synthesize_reply("Arrive at 14:15 (2:15 p.m.) in Cedar Hall. A discrepancy was 08:00 (8:00 p.m.).")

        self.assertEqual(render.call_args.args[0],
                         "Arrive at 2:15 p.m. in Cedar Hall. A discrepancy was 08:00 (8:00 p.m.).")

    def test_offline_whisper_requires_its_tokenizer_on_disk(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(TranscriptionUnavailable, "tokenizer.json"):
                _load_transcription_model(Path(directory))

    def test_warmup_preview_and_committed_recording_share_one_cold_model_load(self):
        gate = Barrier(3)
        first_load = Event()
        duplicate_load = Event()
        model = SimpleNamespace(
            transcribe=lambda *args, **kwargs: (
                [SimpleNamespace(text="Check the workshop.")], SimpleNamespace(language="en"),
            ),
        )

        def construct_model(*args, **kwargs):
            if first_load.is_set():
                duplicate_load.set()
            else:
                first_load.set()
                duplicate_load.wait(timeout=0.25)
            return model

        def recognize(recognizer):
            gate.wait(timeout=3)
            return recognizer(b"recording fixture", language="en")

        def warm():
            gate.wait(timeout=3)
            warm_local_transcription_model()

        _load_transcription_model.cache_clear()
        self.addCleanup(_load_transcription_model.cache_clear)
        with TemporaryDirectory() as directory:
            (Path(directory) / "tokenizer.json").touch()
            with (
                patch("app.services.recorded_speech.get_settings") as settings,
                patch.dict(sys.modules, {
                    "faster_whisper": SimpleNamespace(WhisperModel=construct_model),
                    "av.error": SimpleNamespace(FFmpegError=ValueError),
                }),
                ThreadPoolExecutor(max_workers=3) as workers,
            ):
                settings.return_value.agency_local_transcription_model_dir = directory
                startup = workers.submit(warm)
                preview = workers.submit(recognize, preview_recording)
                final = workers.submit(recognize, transcribe_recording)
                self.assertEqual(preview.result(timeout=4), final.result(timeout=4))
                startup.result(timeout=4)

        self.assertTrue(first_load.is_set())
        self.assertFalse(duplicate_load.is_set())

    @patch("app.services.recorded_speech.get_settings")
    @patch("app.services.recorded_speech._load_transcription_model")
    def test_faster_whisper_uses_beam_search_and_preserves_provider_metadata(self, load_model, settings):
        model = load_model.return_value
        model.transcribe.return_value = ([SimpleNamespace(text=" Team Oak.")], SimpleNamespace(language="en"))
        with TemporaryDirectory() as directory:
            settings.return_value.agency_local_transcription_model_dir = directory
            with patch.dict(sys.modules, {"av.error": SimpleNamespace(FFmpegError=ValueError)}):
                result = transcribe_recording(b"synthetic recording", language="en")

        self.assertEqual((result.text, result.language, result.provider), ("Team Oak.", "en", "faster-whisper"))
        self.assertEqual(model.transcribe.call_args.kwargs, {"language": "en", "beam_size": 5, "vad_filter": True})

    @patch("app.services.recorded_speech.shutil.which", return_value="powershell.exe")
    @patch("app.services.recorded_speech.subprocess.run")
    def test_steady_tone_never_reaches_windows_dictation(self, run, _powershell):
        samples = [round(4500 * math.sin(index * 0.11)) for index in range(16000)]
        with self.assertRaises(UnclearSpeech):
            _transcribe_windows(mono_wav([0] * 4000 + samples + [0] * 4000), language=None)
        run.assert_not_called()

    @patch("app.services.recorded_speech.shutil.which", return_value="powershell.exe")
    @patch("app.services.recorded_speech.subprocess.run")
    def test_windows_dictation_rejects_low_confidence_without_discarding_clear_results(self, run, _powershell):
        rng = random.Random(11)
        recording = mono_wav([rng.randint(-4000, 4000) for _ in range(8000)])
        for confidence in (0.28, 0.72):
            with self.subTest(confidence=confidence):
                run.return_value = CompletedProcess([], 0, stdout=json.dumps({
                    "text": "Check the list.", "confidence": confidence, "rejected": False, "language": "en",
                }))
                if confidence == 0.28:
                    with self.assertRaises(UnclearSpeech):
                        _transcribe_windows(recording, language=None)
                else:
                    self.assertEqual(_transcribe_windows(recording, language=None).text, "Check the list.")
