import asyncio
import importlib.util
import io
import unittest
import wave
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from app.api.routes.conversations.live_voice import pcm_recording
from app.api.routes.conversations.speech_response import PcmSpeechResponse
from app.services.conversations.playback_echo import PlaybackReferences, align_overlap_silence, remove_playback_echo
from app.services.conversations.voice_interruption import recognize_overlap, recheck_directed_request
from app.services.piper_speech import PiperReplyVoice
from app.services.recorded_speech import NoSpeechDetected, RecordingTranscript
from app.services.streamed_speech import PreparedCue


class PlaybackReferenceTests(unittest.IsolatedAsyncioTestCase):
    def test_overlap_alignment_moves_only_complete_zero_samples_on_the_decoder_copy(self):
        # The first nonzero sample has a zero low byte. Preserve it and every subsequent gap.
        signal = b"\0\x01" + b"\x01\0" * 16000 + bytes(4000) + b"\xff\xff" * 16000
        expected = pcm_recording(bytes(5120) + signal + bytes(2000))
        for extra in (2, 160, 192, 2000):
            raw = bytes(5120 + extra) + signal + bytes(2000 - extra)
            clip = pcm_recording(raw)
            decoder = Mock(return_value=RecordingTranscript("Hello", "en", "local"))
            recognize_overlap(decoder, clip, name="Blue", reply="", playback=(16000, b"reference"))
            self.assertEqual(decoder.call_args.args[0], expected)
            self.assertEqual(clip[44:], raw)
            decoder.reset_mock()
            recognize_overlap(decoder, clip, name="Blue", reply="")
            self.assertEqual(decoder.call_args.args[0], clip)

    def test_overlap_alignment_leaves_short_quiet_and_noncanonical_audio_untouched(self):
        for clip in (pcm_recording(bytes(7000) + b"\x01\0" * 1000),
                     pcm_recording(bytes(96000)), pcm_recording(bytes(5000) + b"\x01\0" * 32000),
                     pcm_recording(b"\x01\0" + bytes(96000)),
                     pcm_recording(bytes(8000) + b"\x01\0" * 32000)[:-2],
                     b"other" + bytes(96000)):
            self.assertIs(align_overlap_silence(clip), clip)

    async def test_spoken_cue_lives_only_with_its_authorized_audio(self):
        refs = PlaybackReferences()
        append = refs.stream("chat", "origin", 16000, spoken_cue="Review the lunch check.")
        self.assertIsNone(refs.spoken_cue("chat", "origin"))
        append(b"aa" * 8000)
        self.assertEqual(refs.spoken_cue("chat", "origin"), "Review the lunch check.")
        self.assertIsNone(refs.spoken_cue("chat", "other"))
        self.assertIsNone(refs.spoken_cue("other", "origin"))
        with patch.object(asyncio.get_running_loop(), "call_later") as schedule:
            refs.remember_wav("chat", "origin", pcm_recording(b"bb" * 16000), spoken_cue="Review the dinner check.")
            append(b"stale")
            self.assertEqual(refs.spoken_cue("chat", "origin"), "Review the dinner check.")
            delay, expire, *args = schedule.call_args.args
            self.assertEqual(delay, 11)
            expire(*args)
            self.assertIsNone(refs.spoken_cue("chat", "origin"))
            self.assertIsNone(refs.snapshot("chat", "origin"))

    async def test_wav_replay_uses_only_bounded_mono_samples_and_replaces_previous_playback(self):
        refs = PlaybackReferences()
        refs.stream("chat", "reply", 16000)(b"earlier")
        samples = b"\x02\x01" * (25 * 22050)
        output = io.BytesIO()
        with wave.open(output, "wb") as writer:
            writer.setparams((1, 2, 22050, 0, "NONE", ""))
            writer.writeframes(samples)
        with patch.object(asyncio.get_running_loop(), "call_later") as schedule:
            refs.remember_wav("chat", "reply", output.getvalue())
            delay, expire, *args = schedule.call_args.args
            self.assertEqual(delay, 34)
            self.assertEqual(refs.snapshot("chat", "reply"), (22050, samples[:24 * 22050 * 2]))
            self.assertIsNone(refs.snapshot("another", "reply"))
            self.assertIsNone(refs.snapshot("chat", "another"))
            expire(*args)
            self.assertIsNone(refs.snapshot("chat", "reply"))

    async def test_unusable_wavs_never_enter_echo_matching(self):
        refs = PlaybackReferences()
        for channels, width, rate in ((2, 2, 16000), (1, 1, 16000), (1, 2, 96000)):
            output = io.BytesIO()
            with wave.open(output, "wb") as writer:
                writer.setparams((channels, width, rate, 0, "NONE", ""))
                writer.writeframes(bytes(16000))
            refs.remember_wav("chat", "reply", output.getvalue())
            self.assertIsNone(refs.snapshot("chat", "reply"))
        for invalid in (b"RIFF", b"not a wav file", pcm_recording(bytes(16000))[:-2]):
            refs.remember_wav("chat", "reply", invalid)
            self.assertIsNone(refs.snapshot("chat", "reply"))

    async def test_only_authorized_chunks_enter_the_scoped_reference(self):
        refs = PlaybackReferences()
        samples = b"\x01\x00" * 9000
        speech = PreparedCue(PiperReplyVoice(("test",), 16000), samples)
        response = PcmSpeechResponse(speech, AsyncMock(side_effect=[True, False]), verify_completion=True,
                                     on_audio=refs.stream("one", "answer", 16000))
        self.assertIsNone(refs.snapshot("one", "answer"))
        self.assertEqual([part async for part in response.body_iterator], [samples[:8192]])
        self.assertIsNone(refs.snapshot("two", "answer"))
        self.assertIsNone(refs.snapshot("one", "other"))
        self.assertEqual(refs.snapshot("one", "answer"), (16000, samples[:8192]))

    async def test_replay_replaces_audio_and_expiry_does_not_restore_the_old_stream(self):
        refs = PlaybackReferences()
        old = refs.stream("one", "answer", 16000)
        old(b"before")
        latest = refs.stream("one", "answer", 16000)
        with patch.object(asyncio.get_running_loop(), "call_later") as schedule:
            latest(b"a" * 32000)
            delay, expire, *args = schedule.call_args.args
            self.assertEqual(delay, 11)
            old(b"late chunk")
            self.assertEqual(refs.snapshot("one", "answer"), (16000, b"a" * 32000))
            expire(*args)
            latest(b"after expiry")
            self.assertIsNone(refs.snapshot("one", "answer"))

    async def test_audio_and_total_stream_limits(self):
        refs = PlaybackReferences()
        self.assertIsNone(refs.stream("chat", "unsupported", 96000))
        first = refs.stream("chat", "0", 8000)
        first(b"a" * 500000)
        self.assertEqual(len(refs.snapshot("chat", "0")[1]), 24 * 8000 * 2)
        for i in range(1, 9):
            refs.stream("chat", str(i), 16000)(b"sample")
        first(b"stale")
        self.assertIsNone(refs.snapshot("chat", "0"))
        self.assertIsNotNone(refs.snapshot("chat", "8"))


class PlaybackFilterTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(13)
        self.signal = rng.integers(-1200, 1200, size=48000, dtype=np.int16)
        self.playback = (16000, (self.signal * 8).tobytes())
        self.voice = np.zeros(16000, dtype=np.int16)
        self.voice[6000:9600] = rng.integers(-5000, 5000, size=3600, dtype=np.int16)

    def test_unknown_delay_and_polarity_preserve_foreground_and_capture(self):
        for lag, polarity in ((-1191, 1), (0, -1), (18301, 1)):
            with self.subTest(lag=lag):
                bleed = np.zeros_like(self.voice)
                bleed[max(-lag, 0):] = polarity * self.signal[max(0, lag):len(bleed) + lag]
                mixed = (self.voice + bleed).tobytes()
                wav = pcm_recording(mixed)
                self.assertEqual(remove_playback_echo(wav, self.playback), pcm_recording(self.voice.tobytes()))
                self.assertEqual(wav, pcm_recording(mixed))

    def test_no_match_and_brief_coincidence_leave_the_samples_alone(self):
        brief = self.voice.copy()
        brief[:640] = self.signal[:640]
        for raw in (self.voice.tobytes(), brief.tobytes(), bytes(32000), self.signal[::-1].tobytes(), b""):
            wav = pcm_recording(raw)
            self.assertIs(remove_playback_echo(wav, self.playback), wav)
        self.assertEqual(remove_playback_echo(b"not a wav", self.playback), b"not a wav")

    def test_long_screening_requires_a_stable_match_across_the_clip(self):
        # A short coincidence or a change in volume must not affect a longer utterance.
        partial = np.zeros_like(self.signal)
        partial[:6400] = self.signal[:6400]
        shifted = self.signal.copy()
        shifted[24000:] *= 2
        for audio in (partial, shifted):
            clip = pcm_recording(audio.tobytes())
            self.assertIs(remove_playback_echo(clip, self.playback), clip)

        # A consistent delayed, inverted reference leaves the voice intact.
        speech = np.zeros_like(self.signal)
        speech[100:3200] = 90
        speech[20000:30000] = 2200
        mixed = speech.copy()
        mixed[1536:] -= self.signal[:-1536]
        clip = pcm_recording(mixed.tobytes())
        self.assertEqual(remove_playback_echo(clip, self.playback), pcm_recording(speech.tobytes()))
        self.assertEqual(clip[44:], mixed.tobytes())
        echo = pcm_recording(self.signal.tobytes())
        self.assertEqual(remove_playback_echo(echo, self.playback), pcm_recording(bytes(len(echo) - 44)))

    @unittest.skipUnless(importlib.util.find_spec("av"), "local speech resampler unavailable")
    def test_long_screening_resamples_only_the_playback_reference(self):
        # Synthesize the same three seconds below 5 kHz at two sample rates.
        spectrum = np.fft.rfft(self.signal)
        spectrum[3 * 5000:] = 0
        echo = np.rint(np.fft.irfft(spectrum)).astype("<i2")
        reference = np.fft.irfft(spectrum, n=3 * 22050) * (8 * 22050 / 16000)
        playback = (22050, np.rint(reference).astype("<i2").tobytes())
        speech = np.zeros_like(echo)
        speech[16000:26000] = 3000
        clip = pcm_recording((speech + echo).tobytes())
        with patch.dict("sys.modules", {"av": None}):
            self.assertIs(remove_playback_echo(clip, playback), clip)
        result = remove_playback_echo(clip, playback)
        self.assertEqual(result[:44], clip[:44])
        samples = np.frombuffer(result, dtype="<i2", offset=44)
        self.assertLess(np.mean(np.abs(samples - speech)), 2)

    def test_filtered_question_checks_the_original_for_a_disputed_listener(self):
        voice = np.zeros_like(self.signal)
        voice[600:15000] = 2300
        capture = pcm_recording((voice + self.signal).tobytes())
        first = RecordingTranscript("Turn it north please", "en", "test", -0.3)
        other = RecordingTranscript("Sam, north please", "en", "test", -0.4)
        decoder = Mock(side_effect=[first, other])
        result = recognize_overlap(decoder, capture, name="Sky", reply="North or south?", playback=self.playback)
        self.assertEqual([c.args[0] for c in decoder.call_args_list], [pcm_recording(voice.tobytes()), capture])
        self.assertTrue(result.uncertain_addressee)
        self.assertEqual(result.text, first.text)

    def test_matched_dictation_slows_only_the_retry_copy(self):
        foreground = np.zeros_like(self.signal)
        foreground[9000:18000] = 2400
        mixed = (self.signal + foreground).tobytes()
        clip = pcm_recording(mixed)
        screened = remove_playback_echo(clip, self.playback)
        self.assertEqual(screened, pcm_recording(foreground.tobytes()))
        filtered = remove_playback_echo(clip, self.playback, dictation_retry=True)
        samples = np.frombuffer(filtered, dtype="<i2", offset=44)
        self.assertEqual(len(samples), 53333)
        self.assertTrue(np.all(samples[10000:19999] == 2400))
        self.assertFalse(samples[20000:].any())
        self.assertEqual(filtered, pcm_recording(samples.tobytes()))
        self.assertEqual(clip, pcm_recording(mixed))

        heard = RecordingTranscript("Hey Main, add a note about the sun flower seeds.", "en", "test", -0.6)
        corrected = RecordingTranscript("Hey Main, add a note about the sunflower seeds.", "en", "test", -0.4)
        decoder = Mock(side_effect=[heard, corrected])
        first = recognize_overlap(decoder, clip, reply="Your route.", name="Main", playback=self.playback)
        decoder.assert_called_once_with(align_overlap_silence(screened))
        result = recheck_directed_request(decoder, clip, first, name="Main", playback=self.playback)
        self.assertIs(result, corrected)
        self.assertEqual(decoder.call_count, 2)
        decoder.assert_called_with(filtered)

    def test_long_unmatched_and_over_limit_recordings_are_unchanged(self):
        for data in (self.signal.tobytes() + bytes(16000 * 5 * 2 + 2), bytes(96000),
                     self.signal[:32000].tobytes()):
            clip = pcm_recording(data)
            self.assertIs(remove_playback_echo(clip, self.playback, dictation_retry=True), clip)

    def test_one_recheck_of_missed_short_speech_keeps_every_original_sample(self):
        clip = pcm_recording((self.voice + self.signal[:16000]).tobytes())
        heard = RecordingTranscript("Stop.", "en", "test")
        for miss in (None, NoSpeechDetected()):
            decoder = Mock(side_effect=[miss, heard])
            self.assertEqual(recognize_overlap(decoder, clip, reply="Your route.", name="Main",
                                               playback=self.playback), heard)
            self.assertEqual(decoder.call_count, 2)
            self.assertEqual(decoder.call_args.args[0], pcm_recording(bytes(512) + self.voice.tobytes()))

    def test_no_recheck_for_pure_echo_or_unmatched_audio(self):
        for raw in (self.voice, self.signal[:16000]):
            decoder = Mock(side_effect=NoSpeechDetected())
            with self.assertRaises(NoSpeechDetected):
                recognize_overlap(decoder, pcm_recording(raw.tobytes()), reply="Your route.", name="Main",
                                  playback=self.playback)
            decoder.assert_called_once()
