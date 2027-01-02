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
from unittest.mock import AsyncMock, Mock, patch

from app.services.piper_speech import PiperReplyVoice, configured_piper_voice
from app.services.recorded_speech import (
    _load_transcription_model, _transcribe_windows, RecordingTranscript, TranscriptionUnavailable, UnclearSpeech,
    faster_speech_copy, prepare_overlap_audio, reduce_playback_tail,
    preview_recording,
    speakable_reply, spell_saved_reply, synthesize_reply, transcribe_recording, warm_local_transcription_model,
)
from app.services.streamed_speech import (
    PROGRESS_CUES, TERMINAL_APPROVAL_CUE, PiperStandby, PreparedCue, start_pcm_reply, warm_speech_cues,
)
from app.tools.implementations.voice import LocalVoiceUnavailable


def mono_wav(samples: list[int]) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        output.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buffer.getvalue()


class PiperStandbyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Echo the exact bytes each child received. No installed speech engine is needed.
        script = "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())"
        self.voice = PiperReplyVoice((sys.executable, "-c", script), 22050, bundled_revision=(1,))
        self.config = self.enterContext(patch("app.services.streamed_speech.configured_piper_voice",
                                             return_value=self.voice))
        self.standby = PiperStandby()

    async def ready(self):
        async with asyncio.timeout(5):
            while self.standby._slot is None:
                await asyncio.sleep(0.005)
        return self.standby._slot[1]

    async def test_early_render_is_one_shot_and_bound_to_the_committed_turn(self):
        task = asyncio.create_task(self.standby.maintain())
        try:
            await self.ready()
            self.standby.prepare_opening("chat", "first", "East")
            self.assertIsNone(await self.standby.take_opening("other", "first", "East"))
            self.assertIsNone(await self.standby.take_opening("chat", "next", "East"))
            self.assertIsNone(await self.standby.take_opening("chat", "first", "West"))
            clip = await self.standby.take_opening("chat", "first", "East")
            self.assertEqual(b"".join([chunk async for chunk in clip.chunks()]), b"East")
            self.assertIsNone(await self.standby.take_opening("chat", "first", "East"))
            await self.ready()
            self.standby.prepare_opening("chat", "next", "West")
            self.config.return_value = PiperReplyVoice(self.voice.command, 22050, bundled_revision=(2,))
            self.assertIsNone(await self.standby.take_opening("chat", "next", "West"))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_each_process_handles_only_one_reply_and_shutdown_reaps_the_spare(self):
        task = asyncio.create_task(self.standby.maintain())
        try:
            first = await self.ready()
            self.assertIsNone(first.returncode)
            streams = await asyncio.gather(*(start_pcm_reply(t, pace_reply=True, standby=self.standby)
                                             for t in ("East", "West")))
            try:
                self.assertIn(first, [s.process for s in streams])
                self.assertIsNot(streams[0].process, streams[1].process)
                for stream, expected in zip(streams, (b"East", b"West")):
                    self.assertEqual(b"".join([chunk async for chunk in stream.chunks()]), expected)
            finally:
                for stream in streams:
                    await stream.close()
            await self.ready()
            audio = await self.standby.wav("Next", pace_reply=True)
            with wave.open(io.BytesIO(audio)) as wav:
                self.assertEqual(wav.getparams()[:3], (1, 2, 22050))
                self.assertEqual(wav.readframes(2), b"Next")
            spare = await self.ready()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertIsNotNone(spare.returncode)
        self.assertIsNone(self.standby._slot)

    async def test_changed_model_discards_unused_process_and_custom_voice_stays_on_demand(self):
        task = asyncio.create_task(self.standby.maintain())
        try:
            stale = await self.ready()
            self.config.return_value = PiperReplyVoice(self.voice.command, 22050, bundled_revision=(2,))
            self.assertIsNone(await self.standby.wav("East", pace_reply=True))
            await asyncio.wait_for(stale.wait(), 5)
            second = await self.ready()
            self.config.return_value = PiperReplyVoice(("custom",), 22050)
            self.assertIsNone(await self.standby.wav("West", pace_reply=True))
            await asyncio.wait_for(task, 5)
            self.assertIsNotNone(second.returncode)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        with patch("app.services.streamed_speech._spawn_renderer") as spawn:
            await self.standby.maintain()
            spawn.assert_not_called()

    async def test_incomplete_standby_audio_never_becomes_a_wav(self):
        for script in ("pass", "import sys;sys.stdout.buffer.write(b'abc')",
                       "import sys;sys.stdout.buffer.write(b'ab');sys.exit(6)"):
            self.config.return_value = PiperReplyVoice((sys.executable, "-c", script), 22050, bundled_revision=(1,))
            task = asyncio.create_task(self.standby.maintain())
            try:
                await self.ready()
                self.assertIsNone(await self.standby.wav("Test", pace_reply=True))
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_cancelling_playback_before_audio_reaps_child_without_stopping_standby(self):
        script = "import sys,time;sys.stdin.buffer.read();time.sleep(30)"
        self.config.return_value = PiperReplyVoice((sys.executable, "-c", script), 22050, bundled_revision=(1,))
        task = asyncio.create_task(self.standby.maintain())
        try:
            claimed = await self.ready()
            playback = asyncio.create_task(self.standby.wav("Stop this", pace_reply=True))
            async with asyncio.timeout(5):
                while self.standby._slot is not None:
                    await asyncio.sleep(0.005)
            playback.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await playback
            self.assertIsNotNone(claimed.returncode)
            self.assertIsNot(await self.ready(), claimed)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class RecordedSpeechTests(unittest.TestCase):
    def test_echo_matches_spoken_filenames_and_a_repeated_recognition_error(self):
        from app.services.conversations.voice_interruption import _echo

        reply = "I found two plans in this folder. `trip-plan-north.txt` and `trip-plan-south.txt`. Which one?"
        spoken = speakable_reply(reply).replace("plan dash", "time dash")
        self.assertTrue(_echo(spoken, reply))
        self.assertFalse(_echo("The south one please.", reply))
        self.assertFalse(_echo("Hey Jarvis, stop.", reply))

    def test_echo_matches_transcribed_filename_separators_without_swallowing_a_correction(self):
        from app.services.conversations.voice_interruption import _echo

        reply = "I found `trip-plan_north.txt` and `trip-plan_south.txt`. Which one should I read?"
        transcript = "I found trip-plan_north text file and trip-plan_south text file. Which one should I read?"
        self.assertTrue(_echo(transcript, reply))
        self.assertFalse(_echo("Read trip-plan_south text file instead.", reply))
        self.assertFalse(_echo(transcript + " No, stop.", reply))

    def test_long_replay_with_combined_transcription_changes_preserves_new_speech(self):
        from app.services.conversations.voice_interruption import _echo

        for pair, transcript in (
            (("`1-trip-plan-north.txt`", "`2-trip-plan-south.txt`"),
             "The search finished. I found two plans in the current folder. One dash trip dash time dash north text file. "
             "Two dash trip dash time dash south text file. Which one should I use for the pickup?"),
            (("`trip-plan-north.txt`", "`trip-plan-south.txt`"),
             "The search finished. I've found two plans in the current folder. Trip-plan-north text file. "
             "Trip-plan-south text file. Which one should I use for the pickup?"),
        ):
            reply = (f"The search finished. I found two plans in the current folder. {pair[0]}. {pair[1]}. "
                     "Which one should I use for the pickup?")
            self.assertTrue(_echo(transcript, reply))
            self.assertFalse(_echo("Stop. " + transcript, reply))
            self.assertFalse(_echo(transcript + " Actually, the second one.", reply))
            if "dash" in transcript:
                replay = transcript.replace("in the current", "in a current")
                self.assertTrue(_echo(replay, reply))
                self.assertFalse(_echo("Stop. " + replay, reply))
                self.assertFalse(_echo(replay + " Read the first.", reply))
                self.assertFalse(_echo(replay.replace("time dash north", "plan dash west"), reply))

    def test_followup_confirmation_requires_the_same_words_or_a_stronger_proposal(self):
        from app.services.conversations import voice_interruption as voice

        original = RecordingTranscript("Stop and run the garden check.", "en", "test", -0.6)
        strong = RecordingTranscript(original.text, "en", "test", -0.25)
        recovered = RecordingTranscript(original.text, "en", "test", -0.7, recovered_address=True)
        with patch.object(voice, "independent_transcription_available", return_value=False):
            self.assertTrue(voice.needs_followup_check(original))
            self.assertFalse(voice.needs_followup_check(strong))
        with patch.object(voice, "independent_transcription_available", return_value=True):
            self.assertTrue(voice.needs_followup_check(strong))
            self.assertFalse(voice.needs_followup_check(recovered))
        for second, expected in (
            (RecordingTranscript("Stop. Run the garden check!", "en", "test", -0.7), "run the garden check."),
            (RecordingTranscript("Stop and run the garage check.", "en", "test", -0.59), None),
            (RecordingTranscript("Stop and run the garage check.", "en", "test", -0.5), "run the garage check."),
            (RecordingTranscript("Stop and run the garden check.", "fr", "test", -0.35), None),
            (RecordingTranscript("Stop and run the garden check.", "en", "test", -0.35,
                                 uncertain_addressee=True), None),
            (RecordingTranscript("Sam, stop and run the garden check.", "en", "test", -0.35), None),
            (RecordingTranscript("Stop.", "en", "test", -0.35), None),
            (None, None),
        ):
            with self.subTest(second=second):
                self.assertEqual(voice.rechecked_followup(original, second, name="Kite"), expected)

    def test_overlap_recheck_keeps_commands_and_requires_a_better_matching_word(self):
        from app.services.conversations.voice_interruption import recognize_overlap

        clip = mono_wav([820] * 1000)
        question = "Which file?\n- plan-red.txt\n- plan-blue.txt\nWhich should I use?"
        def heard(text, score=-0.5):
            return RecordingTranscript(text, "en", "faster-whisper", score)

        for phrase in ("Stop.", "Hey Jarvis, stop.", "Hey Jarvis, read that again.", "Stop and read the other."):
            decoder = Mock(return_value=heard(phrase))
            self.assertEqual(recognize_overlap(decoder, clip, reply=question, name="Jarvis").text, phrase)
            decoder.assert_called_once_with(clip)
        original = heard("The read one, please.")
        for answer, expected in (
            (heard("The red one, please.", -0.3), "The red one, please."),
            (heard("The red one, please.", -0.6), original.text),
            (heard("The green one, please.", -0.3), original.text),
            (heard("Red read one, please.", -0.3), original.text),
            (heard("The red two, please.", -0.3), original.text),
            (TranscriptionUnavailable(), original.text),
            (None, original.text),
        ):
            decoder = Mock(side_effect=[original, answer])
            self.assertEqual(recognize_overlap(decoder, clip, reply=question, name="Jarvis").text, expected)
        decoder = Mock(side_effect=[heard("The red one, please."), heard("The blue one, please.", -0.1)])
        self.assertEqual(recognize_overlap(decoder, clip, reply=question, name="Jarvis").text, "The red one, please.")

    def test_filtered_overlap_can_flag_an_uncertain_listener_but_never_supply_the_choice(self):
        from app.services.conversations.voice_interruption import recognize_overlap

        recording = mono_wav([900] * 35200)
        filtered = mono_wav([500] * 35200)
        for heard, alternate, uncertain in (
            ("Turn it north please", "Sam, north please", True),
            ("The fourth one please", "The north one please", False),
            ("The south one please", "Sam, north please", False),
        ):
            first = RecordingTranscript(heard, "en", "test", -0.5)
            decoder = Mock(side_effect=[first, RecordingTranscript(alternate, "en", "test", -0.4)])
            with patch("app.services.conversations.voice_interruption.remove_playback_echo",
                       side_effect=[recording, filtered]) as remove:
                result = recognize_overlap(decoder, recording, reply="North or south?", name="Jarvis",
                                           playback=(16000, recording[44:]))
            self.assertTrue(remove.call_args.kwargs["dictation_retry"])
            self.assertIs(decoder.call_args.args[0], filtered)
            self.assertEqual(result.text, heard)
            self.assertEqual(result.uncertain_addressee, uncertain)

    def test_speed_recheck_is_bounded_and_preserves_the_original(self):
        samples = [900, -600, 300, -300] * 8800
        source = mono_wav(samples)
        with wave.open(io.BytesIO(faster_speech_copy(source))) as audio:
            self.assertEqual((audio.getframerate(), audio.getnframes()), (16000, 32000))
            self.assertEqual(struct.unpack("<hh", audio.readframes(2)), (900, -510))
        self.assertEqual(source, mono_wav(samples))
        for clip in (b"RIFF" + bytes(65000), mono_wav([0] * 31999), mono_wav([0] * 128001)):
            self.assertIsNone(faster_speech_copy(clip))

    def test_address_recovery_requires_two_recognizers_and_a_local_judge(self):
        from app.services.conversations.voice_interruption import classify_overlap, recognize_overlap, recheck_directed_request

        clip = mono_wav([600] * 48000)
        body = "read just the final two words on this card, spring garden."
        first = RecordingTranscript("Blue Jay, " + body, "en", "test", -0.43)
        verified = RecordingTranscript("Hey Blue Jay, " + body, "en", "test", -0.25)

        def recognize(result, audio=clip):
            return recognize_overlap(Mock(return_value=result), audio, reply="Your route.", name="Blue Jay",
                                     hotwords="Blue Jay.", language="en", interruption=True)

        with patch("app.services.conversations.voice_interruption.recheck_address_audio") as retry:
            for line in ("Hey Blue Jay, " + body, "Blue Jay, stop and " + body,
                         "I asked Blue Jay to " + body, "Blue Jay.", "Blue Jay, repeat that."):
                original = RecordingTranscript(line, "en", "test", -0.4)
                self.assertIs(recognize(original), original)
            for audio in (mono_wav([1] * 32000), mono_wav([1] * 128001)):
                self.assertIs(recognize(first, audio), first)
            retry.assert_not_called()
            retry.return_value = verified
            result = recognize(first)
            self.assertTrue(result.recovered_address)
            self.assertEqual(result.text, verified.text)
            retry.assert_called_once_with(clip, language="en", hotwords="Blue Jay.")
            self.assertEqual(asyncio.run(classify_overlap(None, text=result.text, name="Blue Jay",
                                                           reply="Your route.", recovered_address=True)), "ignore")
            decoder = Mock()
            self.assertIs(recheck_directed_request(decoder, clip, result, name="Blue Jay"), result)
            decoder.assert_not_called()
            for text in ("Hey Alex, " + body, "Blue Jay, " + body, "Hey Blue Jay, stop and " + body,
                         verified.text.replace("read", "send"), verified.text.replace("spring garden", "green meadow"),
                         verified.text.replace("spring", "12"), verified.text.replace("spring", "never")):
                retry.return_value = RecordingTranscript(text, "en", "test", -0.2)
                self.assertIs(recognize(first), first)
            for candidate in (None, RecordingTranscript(verified.text, "en", "test", -0.5),
                              RecordingTranscript(verified.text, "fr", "test", -0.1)):
                retry.return_value = candidate
                self.assertIs(recognize(first), first)
            # A single close word may differ on a long utterance. A number
            # or negation elsewhere in the request still rules out the edit.
            for qualifier in ("the", "the 12", "not the"):
                line = f"Blue Jay, please read back only {qualifier} last words on this card, spring garden."
                original = RecordingTranscript(line, "en", "test", -0.43)
                alternate = "Hey " + line.replace("garden", "gardens")
                retry.return_value = RecordingTranscript(alternate, "en", "test", -0.21)
                self.assertEqual(recognize(original).text, alternate if qualifier == "the" else line)

    def test_overlapping_cue_needs_acoustic_evidence_and_the_same_whole_correction(self):
        from app.services.conversations import voice_interruption as voice

        cue = "Still working. You can review the request."
        task = "Stop and check gate 16 instead."
        original = RecordingTranscript("Still working. " + task, "en", "test")
        verified = RecordingTranscript(task, "en", "test", -0.43)
        recording, filtered = b"mixed", b"without-playback"
        playback = (16000, b"speaker")

        def recognize(first=original, second=verified, reference=playback, spoken=cue):
            decoder = Mock(side_effect=[first, second])
            result = voice.recognize_overlap(decoder, recording, reply="", name="Sky",
                                             spoken_cue=spoken, playback=reference, hotwords="Sky", language="en")
            if decoder.call_count == 2:
                self.assertEqual(decoder.call_args.args, (filtered,))
                self.assertIsNone(decoder.call_args.kwargs["hotwords"])
            return result

        with patch.object(voice, "remove_playback_echo", side_effect=lambda audio, ref, **kw:
                          filtered if kw.get("dictation_retry") else audio):
            result = recognize()
            self.assertEqual(result.text, task)
            self.assertTrue(result.recovered_address)
            self.assertEqual(asyncio.run(voice.classify_overlap(
                None, text=result.text, name="Sky", reply="", wake_detected=True, recovered_address=True)), "ignore")
            for second in (None, UnclearSpeech("noise"), TranscriptionUnavailable("busy"),
                           RecordingTranscript(task, "fr", "test"),
                           RecordingTranscript(task, "en", "test", uncertain_addressee=True),
                           RecordingTranscript(task.replace("16", "60"), "en", "test"),
                           RecordingTranscript("Stop and check gate 16.", "en", "test")):
                self.assertTrue(recognize(second=second).uncertain_addressee)
            for prefix in ("Sam, ", "Please don't "):
                first = RecordingTranscript("Still working. Stop. " + prefix + "check the gate.", "en", "test")
                shorter = RecordingTranscript("Stop. Check the gate.", "en", "test")
                self.assertTrue(recognize(first, shorter).uncertain_addressee)
            self.assertIs(recognize(reference=None), original)
            self.assertIs(recognize(spoken="Try again. " + task), original)
            self.assertIs(recognize(spoken=original.text), original)
            for text in ("He said. " + task, "Still working. Stop.", "Still working. All good."):
                first = RecordingTranscript(text, "en", "test")
                self.assertIs(recognize(first), first)
        with patch.object(voice, "remove_playback_echo", return_value=recording):
            self.assertTrue(recognize().uncertain_addressee)

    def test_mixed_stop_correction_needs_unprompted_agreement_and_a_local_judge(self):
        from app.services.conversations import voice_interruption as voice

        clip = mono_wav([600] * 48000)
        clean = mono_wav([300] * 48000)
        playback = (16000, b"reference")
        name = "Blue Jay"
        original = RecordingTranscript("Strange Blue Jay. Stop and run the train chat workflow instead.", "en", "test", -0.5)
        candidate = RecordingTranscript("Hey Blue Jay, stop and run the train check workflow instead.", "en", "test", -0.3)

        def recognize(first=original, second=candidate, reference=playback):
            decoder = Mock(side_effect=[first, second])
            result = voice.recognize_overlap(decoder, clip, reply="", name=name, playback=reference,
                                             hotwords="Blue Jay.", language="en", interruption=True)
            if decoder.call_count == 2:
                self.assertEqual(decoder.call_args.args, (clean,))
                self.assertIsNone(decoder.call_args.kwargs["hotwords"])
            return result

        with (patch.object(voice, "remove_playback_echo", side_effect=lambda audio, ref, **kw:
                          clean if kw.get("dictation_retry") else audio) as subtract,
              patch.object(voice, "begin_address_recheck", return_value=None),
              patch.object(voice, "recheck_address_audio", return_value=candidate) as independent):
            recovered = recognize()
            self.assertTrue(recovered.recovered_address)
            self.assertEqual(recovered.text, candidate.text)
            independent.assert_called_once_with(clip, language="en")
            self.assertEqual(asyncio.run(voice.classify_overlap(
                None, text=recovered.text, name=name, reply="", recovered_address=True)), "ignore")
            # A clear address still needs a local decision for a second
            # clause during active work. A standalone Stop remains immediate.
            self.assertEqual(asyncio.run(voice.classify_overlap(
                None, text=candidate.text, name=name, reply="")), "ignore")
            self.assertEqual(asyncio.run(voice.classify_overlap(
                None, text="Hey Blue Jay, stop.", name=name, reply="")), "stop")
            self.assertEqual(asyncio.run(voice.classify_overlap(
                None, text=candidate.text, name=name, reply="", completed=True)), "request")

            independent.reset_mock()
            self.assertIs(recognize(reference=None), original)
            for text in ("Stop.", "Hey Blue Jay, stop.", "Sam, stop and run the train check workflow instead.",
                         "I told Blue Jay. Stop and run the train check workflow instead.",
                         "Strange Blue Jay. Stop.", "Strange Blue Jay. Please continue."):
                first = RecordingTranscript(text, "en", "test", -0.5)
                self.assertIs(recognize(first), first)
            for second in (None, TranscriptionUnavailable("busy"),
                           RecordingTranscript(candidate.text, "en", "test", -0.51),
                           RecordingTranscript(candidate.text, "fr", "test", -0.1),
                           RecordingTranscript(candidate.text, "en", "test", -0.1, uncertain_addressee=True)):
                self.assertIs(recognize(second=second), original)
            for text in (candidate.text.replace("run", "delete"), candidate.text.replace("check", "12"),
                         candidate.text.replace("check", "not"), candidate.text.replace("Blue Jay", "Sam"),
                         candidate.text.replace("stop and ", "")):
                self.assertIs(recognize(second=RecordingTranscript(text, "en", "test", -0.2)), original)
            independent.assert_not_called()
            for other in (None, RecordingTranscript(candidate.text, "en", "test", -0.49),
                          RecordingTranscript(candidate.text.replace("train", "hotel"), "en", "test", -0.2)):
                independent.return_value = other
                disputed = recognize()
                self.assertTrue(disputed.uncertain_addressee)
                self.assertEqual(disputed.text, original.text)
                self.assertFalse(disputed.recovered_address)
            independent.reset_mock()
            subtract.side_effect = lambda audio, ref, **kw: audio
            self.assertIs(recognize(), original)
            independent.assert_not_called()

    def test_concurrent_stop_checks_agree_before_acceptance_and_never_queue(self):
        from app.services import recorded_speech as speech
        from app.services.conversations import voice_interruption as voice

        clip = mono_wav([600] * 48000)
        clean = mono_wav([300] * 48000)
        original = RecordingTranscript("Strange Blue Jay. Stop and run the train chat workflow instead.", "en", "test", -0.5)
        candidate = RecordingTranscript("Hey Blue Jay, stop and run the train check workflow instead.", "en", "test", -0.3)
        other = RecordingTranscript(candidate.text.replace("train", "hotel"), "en", "test", -0.2)
        with (TemporaryDirectory() as directory, patch.dict(speech.os.environ, {"OMP_NUM_THREADS": "6"}),
              patch.object(speech, "_available_cpus", return_value=16) as cores,
              patch.object(speech, "get_settings", return_value=SimpleNamespace(
                  agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch.object(speech, "_load_transcription_model"), patch.object(speech, "_transcribe_local") as secondary,
              patch.object(voice, "remove_playback_echo", return_value=clean)):
            (Path(directory) / "tokenizer.json").touch()
            for result in (candidate, other, None):
                simultaneous = Barrier(2, timeout=3)

                def verify(audio, *args, **options):
                    self.assertEqual(audio, clip)
                    self.assertIsNone(options["hotwords"])
                    simultaneous.wait()
                    return result

                def primary(audio, **options):
                    self.assertEqual(audio, clean)
                    self.assertIsNone(options["hotwords"])
                    self.assertIsNone(speech.begin_address_recheck(clip, "en"))
                    self.assertIsNone(speech.recheck_address_audio(clip))
                    simultaneous.wait()
                    return candidate

                secondary.side_effect = verify
                heard = voice._recheck_correction(primary, clip, (16000, b"ref"), original,
                                                  "Blue Jay", {"hotwords": "Blue Jay."})
                self.assertEqual(heard.recovered_address, result is candidate)
                if result is not candidate:
                    self.assertTrue(heard.uncertain_addressee)
                    self.assertEqual(heard.text, original.text)
            self.assertEqual(secondary.call_count, 3)
            cores.return_value = 8
            self.assertIsNone(speech.begin_address_recheck(clip, "en"))
            cores.return_value = 10  # The configured two six-thread decoders would oversubscribe.
            self.assertIsNone(speech.begin_address_recheck(clip, "en"))
            cores.return_value = 16
            with patch.object(speech._ADDRESS_WORKER, "submit", side_effect=RuntimeError("closed")):
                self.assertIsNone(speech.begin_address_recheck(clip, "en"))
            self.assertTrue(speech._ADDRESS_SLOT.acquire(blocking=False))
            speech._ADDRESS_SLOT.release()

    def test_one_address_check_can_share_a_cold_load_without_queuing_other_audio(self):
        from app.services import recorded_speech as speech

        started, resume = Event(), Event()
        model = object()

        def initialize(*args, **kwargs):
            started.set()
            self.assertTrue(resume.wait(5))
            return model

        _load_transcription_model.cache_clear()
        self.addCleanup(_load_transcription_model.cache_clear)
        constructor = Mock(side_effect=initialize)
        with (TemporaryDirectory() as directory, patch.dict(speech.os.environ, {"OMP_NUM_THREADS": "4"}),
              patch.object(speech, "_available_cpus", return_value=16),
              patch.object(speech, "get_settings", return_value=SimpleNamespace(
                  agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=constructor)}),
              patch.object(speech, "_transcribe_local") as decode, ThreadPoolExecutor(max_workers=1) as pool):
            (Path(directory) / "tokenizer.json").touch()
            startup = pool.submit(speech.recheck_address_audio)
            try:
                self.assertTrue(started.wait(2))
                first = speech.begin_address_recheck(b"first", "en")
                self.assertIsNotNone(first)
                self.assertIsNone(speech.begin_address_recheck(b"second", "en"))
                self.assertIsNone(speech.recheck_address_audio(b"third"))
                decode.assert_not_called()
            finally:
                resume.set()
            startup.result(timeout=3)
            self.assertIs(first.result(timeout=3), decode.return_value)
            constructor.assert_called_once()
            decode.assert_called_once_with(b"first", Path(directory), language="en", beam_size=5,
                                           hotwords=None, model=model)

    def test_startup_deadline_releases_the_microphone_slot_without_a_second_load(self):
        from app.services import recorded_speech as speech

        with (TemporaryDirectory() as directory,
              patch.object(speech, "get_settings", return_value=SimpleNamespace(
                  agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch.object(speech, "_ADDRESS_STARTUP_GRACE_SECONDS", 0),
              patch.object(speech, "_load_transcription_model") as load,
              patch.object(speech, "_transcribe_local") as decode):
            (Path(directory) / "tokenizer.json").touch()
            with speech._ADDRESS_LOAD_LOCK:
                self.assertIsNone(speech.recheck_address_audio(b"expired"))
                load.assert_not_called()
                decode.assert_not_called()
            self.assertIs(speech.recheck_address_audio(b"next"), decode.return_value)
            decode.assert_called_once_with(b"next", Path(directory), language=None, beam_size=5,
                                           hotwords=None, model=load.return_value)

    def test_cpu_quota_prevents_parallel_recognition_even_with_full_host_affinity(self):
        from app.services import recorded_speech as speech

        # A two-CPU container can still see all 24 host processors.
        for quota, period in ((200000, 100000), (999999, 100000), (12500, 100000)):
            with (self.subTest(quota=quota), patch.object(sys, "platform", "linux"),
                  patch.object(speech, "os", SimpleNamespace(environ={"OMP_NUM_THREADS": "2"},
                                                            cpu_count=lambda: 24)),
                  patch.object(Path, "read_text", return_value=f"{quota} {period}\n"),
                  patch.object(speech, "_address_model_directory", return_value=Path("model")),
                  patch.object(speech, "_ADDRESS_WORKER") as pool,
                  patch.object(speech, "_ADDRESS_SLOT")):
                self.assertIsNone(speech.begin_address_recheck(b"retry", "en"))
                pool.submit.assert_not_called()

    def test_speech_cpu_budget_honors_affinity_unlimited_and_legacy_cpu_limits(self):
        from app.services import recorded_speech as speech

        for fields, expected, threads in (
            ({"cpu.max": "max 100000"}, 16, 8),
            ({"cpu.max": "2000000 100000"}, 16, 8),
            ({"cpu.max": "1100000 100000"}, 11, 5),
            ({"cpu.max": "15000 100000"}, 1, 0),
            ({"cpu.max": "bad"}, 16, 8),
            ({"cpu.max": "100000 0"}, 16, 8),
            ({"cpu.cfs_quota_us": "250000", "cpu.cfs_period_us": "100000"}, 2, 0),
            ({"cpu.cfs_quota_us": "-1", "cpu.cfs_period_us": "100000"}, 16, 8),
            ({}, 16, 8),
        ):
            def read(path):
                if path.name not in fields:
                    raise FileNotFoundError
                return fields[path.name]

            with (self.subTest(fields=fields), patch.object(sys, "platform", "linux"),
                  patch.object(speech, "os", SimpleNamespace(environ={}, cpu_count=lambda: 32,
                                                            sched_getaffinity=lambda _: range(16))),
                  patch.object(Path, "read_text", read)):
                self.assertEqual(speech._available_cpus(), expected)
                self.assertEqual(speech._address_threads(), threads)

    def test_local_recognition_warms_the_visible_gpu_and_retries_a_failed_stream_once_on_cpu(self):
        from app.services import recorded_speech as speech

        events = []
        capabilities = SimpleNamespace(get_cuda_device_count=lambda: 1,
                                       get_supported_compute_types=lambda device: {"int8_float32"})

        class Recognizer:
            def __init__(self, directory, *, device, local_files_only, **options):
                self.device = device
                self.model = SimpleNamespace(n_mels=80)
                self.feature_extractor = SimpleNamespace(nb_max_frames=3000)
                events.append((device, local_files_only))

            def encode(self, features):
                events.append(("ready", features.shape))

            def transcribe(self, stream, **options):
                clip = stream.read()

                def segments():
                    events.append((self.device, clip, options["beam_size"], options["hotwords"]))
                    if clip == b"invalid":
                        raise ValueError("invalid input")
                    if clip == b"lost" and self.device == "cuda":
                        yield SimpleNamespace(text="partial")
                        raise RuntimeError("device allocation failed")
                    yield SimpleNamespace(text=clip.decode())

                return segments(), SimpleNamespace(language="en")

        _load_transcription_model.cache_clear()
        self.addCleanup(_load_transcription_model.cache_clear)
        with (TemporaryDirectory() as directory, patch.object(speech, "get_settings", return_value=SimpleNamespace(
                agency_local_transcription_model_dir=directory)),
              patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=Recognizer),
                                       "ctranslate2": capabilities,
                                       "av.error": SimpleNamespace(FFmpegError=ValueError)})):
            (Path(directory) / "tokenizer.json").touch()
            warm_local_transcription_model()
            self.assertEqual(events, [("cuda", True), ("ready", (80, 3000))])
            with self.assertRaises(speech.InvalidRecording):
                transcribe_recording(b"invalid", hotwords="Blue.")
            for audio in (b"valid", b"lost", b"later"):
                self.assertEqual(transcribe_recording(audio, hotwords="Blue.").text, audio.decode())
            self.assertEqual(events[2:], [
                ("cuda", b"invalid", 5, "Blue."), ("cuda", b"valid", 5, "Blue."),
                ("cuda", b"lost", 5, "Blue."), ("cpu", True),
                ("cpu", b"lost", 5, "Blue."), ("cpu", b"later", 5, "Blue."),
            ])

    def test_secondary_missing_cuda_library_during_warmup_keeps_one_cpu_worker(self):
        from app.services import recorded_speech as speech

        loads = []

        def create(directory, *, device, num_workers, **kwargs):
            loads.append((device, num_workers))
            return SimpleNamespace(model=SimpleNamespace(n_mels=128),
                                   feature_extractor=SimpleNamespace(nb_max_frames=3000),
                                   encode=Mock(side_effect=RuntimeError("missing CUDA library")),
                                   transcribe=lambda *a, **kw: ([SimpleNamespace(text="Hello")],
                                                                SimpleNamespace(language="en")))

        _load_transcription_model.cache_clear()
        self.addCleanup(_load_transcription_model.cache_clear)
        with (TemporaryDirectory() as directory, patch.object(speech, "get_settings", return_value=SimpleNamespace(
                agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=create),
                                       "ctranslate2": SimpleNamespace(get_cuda_device_count=lambda: 1,
                                            get_supported_compute_types=lambda device: {"int8_float32"}),
                                       "av.error": SimpleNamespace(FFmpegError=ValueError)})):
            (Path(directory) / "tokenizer.json").touch()
            speech.recheck_address_audio()
            self.assertEqual(speech.recheck_address_audio(b"hello").text, "Hello")
            self.assertEqual(loads, [("cuda", 1), ("cpu", 1)])

    def test_only_the_serial_address_check_uses_extra_threads_on_larger_hosts(self):
        from app.services import recorded_speech as speech

        constructor = Mock()
        _load_transcription_model.cache_clear()
        self.addCleanup(_load_transcription_model.cache_clear)
        with (TemporaryDirectory() as directory,
              patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=constructor)}),
              patch.object(sys, "platform", "darwin"),
              patch.object(speech, "os", SimpleNamespace(environ={}, cpu_count=lambda: 64,
                                                        sched_getaffinity=Mock(return_value=range(24))))):
            path = Path(directory)
            (path / "tokenizer.json").touch()
            _load_transcription_model(path)
            self.assertEqual(constructor.call_args.kwargs["num_workers"], 2)
            self.assertEqual(constructor.call_args.kwargs["cpu_threads"], 0)
            _load_transcription_model(path, address_check=True)
            self.assertEqual(constructor.call_args.kwargs["num_workers"], 1)
            self.assertEqual(constructor.call_args.kwargs["cpu_threads"], 8)
            for available, expected in ((64, 8), (16, 8), (12, 6), (9, 0), (8, 0), (2, 0)):
                speech.os.sched_getaffinity.return_value = range(available)
                self.assertEqual(speech._address_threads(), expected)
            speech.os.sched_getaffinity.side_effect = OSError
            self.assertEqual(speech._address_threads(), 0)
            del speech.os.sched_getaffinity
            self.assertEqual(speech._address_threads(), 8)
            speech.os.environ["OMP_NUM_THREADS"] = "3"
            self.assertEqual(speech._address_threads(), 0)

    def test_address_model_is_optional_and_busy_or_failed_loads_do_not_block(self):
        from app.services import recorded_speech as speech

        with (TemporaryDirectory() as directory,
              patch.object(speech, "get_settings", return_value=SimpleNamespace(
                  agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch.object(speech, "_load_transcription_model") as load):
            self.assertIsNone(speech.recheck_address_audio(b"audio"))
            (Path(directory) / "tokenizer.json").touch()
            with speech._ADDRESS_SLOT:
                self.assertIsNone(speech.recheck_address_audio(b"audio"))
            load.assert_not_called()
            load.side_effect = TranscriptionUnavailable("missing weights")
            self.assertIsNone(speech.recheck_address_audio(b"audio"))
            load.side_effect = None
            with patch.object(speech, "_transcribe_local") as decode:
                self.assertIs(speech.recheck_address_audio(b"audio"), decode.return_value)
                load.assert_called_with(Path(directory).resolve(), address_check=True)
                self.assertIs(decode.call_args.kwargs["model"], load.return_value)

    def test_recheck_only_repairs_a_close_word_boundary_in_a_directed_request(self):
        from app.services.conversations.voice_interruption import recheck_directed_request

        clip = mono_wav([500] * 33000)
        def heard(text, score=-0.6):
            return RecordingTranscript(text, "en", "fixture", score)

        initial = heard("Hey Blue Jay, write a note about the sun flower seeds.")
        better = heard("Blue Jay, write a note about the sunflower seeds.", -0.38)
        decoder = Mock(return_value=better)
        result = recheck_directed_request(decoder, clip, initial, name="Blue Jay", language="en")
        self.assertIs(result, better)
        decoder.assert_called_once_with(faster_speech_copy(clip), language="en")
        for attempt in (None, TranscriptionUnavailable(), heard(better.text, -0.58),
                        heard("Alex, write a note about the sunflower seeds.", -0.2),
                        heard("Blue Jay, write a note about 3 sunflower seeds.", -0.2),
                        heard("Blue Jay, write a note about no sunflower seeds.", -0.2),
                        heard("Blue Jay, write a note about the sun garden seeds.", -0.2),
                        heard("Blue Jay, write a note about sun flower seeds.", -0.2),
                        heard("Blue Jay, share a note about the sunflower seeds.", -0.2),
                        heard("Blue Jay, stop and write a note about the sunflower seeds.", -0.2)):
            with self.subTest(attempt=attempt):
                self.assertIs(recheck_directed_request(Mock(side_effect=[attempt]), clip, initial,
                                                      name="Blue Jay"), initial)
        for first in (heard(initial.text, -0.3), heard("Stop."), heard("Hey Blue Jay, stop and " + initial.text),
                      heard("Blue Jay, add 5 things to my shopping list."),
                      heard("Blue Jay, do not add these things to my shopping list."),
                      heard("I asked Blue Jay to write about the sun flower seeds.")):
            decoder = Mock()
            self.assertIs(recheck_directed_request(decoder, clip, first, name="Blue Jay"), first)
            decoder.assert_not_called()

    def test_overlapping_choice_with_a_disputed_addressee_stays_out_of_chat(self):
        from app.services.conversations.voice_interruption import recognize_overlap

        clip = mono_wav([820] * 1000)
        for first, second, uncertain in (
            ("Air, blue please.", "Claire, blue please.", True),
            ("Clear air blue please.", "Claire, blue please.", True),
            ("Send it in blue please.", "Claire, blue please.", True),
            ("Send it in blue please.", "Send it in blue please.", False),
            ("Send it in blue please.", "Claire, please.", False),
            ("Clear up the second one.", "Claire, the second one.", True),
            ("Clear up the first one.", "Claire, the second one.", False),
            ("The second one.", "The second one.", False),
            ("Claire, blue please.", "Clear air blue please.", True),
            ("Clear air blue please.", "Claire blue please.", False),
            ("Red and blue please.", "Claire, blue please.", False),
            ("Clear air red please.", "Claire, blue please.", False),
            ("Claire, blue please.", "Claire, blue please.", False),
            ("Blue, yes please.", "Red, yes please.", False),
            ("Air, blue please.", "Claire, red please.", False),
            ("The blue one.", "A blue one.", False),
        ):
            with self.subTest(first=first, second=second):
                decoder = Mock(side_effect=[RecordingTranscript(first, "en", "fixture", -0.6),
                                            RecordingTranscript(second, "en", "fixture", -0.4)])
                result = recognize_overlap(decoder, clip, name="Main", reply="Red or blue?")
                self.assertEqual(result.text, first)
                self.assertEqual(result.uncertain_addressee, uncertain)

        # A weaker second pass still casts doubt on a possible addressee.
        decoder = Mock(side_effect=[RecordingTranscript("Claire, blue please.", "en", "fixture", -0.4),
                                    RecordingTranscript("Air blue please.", "en", "fixture", -0.6)])
        result = recognize_overlap(decoder, clip, name="Main", reply="Red or blue?")
        self.assertTrue(result.uncertain_addressee)

    def test_long_spoken_choice_checks_a_possible_name_on_a_half_frame(self):
        from app.services.conversations.voice_interruption import recognize_overlap

        clip = mono_wav([820] * 34000)
        for first, second, uncertain in (("Air", "Claire", True), ("Yes", "Yes", False)):
            with self.subTest(first=first):
                decoder = Mock(side_effect=[RecordingTranscript(f"{word}, the first one, please.", "en", "fixture", -0.5)
                                            for word in (first, second)])
                result = recognize_overlap(decoder, clip, name="Main", reply="Which one do you want?")
                self.assertEqual(result.uncertain_addressee, uncertain)
                self.assertEqual(decoder.call_count, 2)
                self.assertEqual(len(decoder.call_args.args[0]) - len(clip), 16 * 16 * 2)

    def test_playback_tail_preserves_lead_in_and_gaps_and_keeps_original_capture(self):
        frame = 320
        quiet = [0] * (30 * frame)
        word = [5000, -5000] * (6 * frame)
        bleed = [320, -320] * (7 * frame)
        foreground = quiet + word + bleed + word
        capture = mono_wav(foreground + bleed)
        expected = foreground + bleed[:3 * frame] + [32, -32] * (11 * frame // 2)
        self.assertEqual(reduce_playback_tail(capture), mono_wav(expected))
        self.assertEqual(capture, mono_wav(foreground + bleed))

    def test_playback_tail_skips_long_speech_quiet_endings_clicks_and_other_formats(self):
        frame = 320
        word = [5000] * (20 * frame)
        bleed = [320] * (15 * frame)
        for recording in (mono_wav(word * 3 + bleed), mono_wav(word + [10] * len(bleed)),
                          mono_wav(word + bleed[:6 * frame]), mono_wav([20000] + bleed),
                          mono_wav([]), b"not a wav", b"RIFF"):
            self.assertIs(reduce_playback_tail(recording), recording)

    def test_request_with_speech_in_the_first_frame_preserves_the_whole_word(self):
        from app.api.routes.conversations import core

        samples = [1200, -900] * 1300
        original = mono_wav(samples)
        with patch.object(core, "transcribe_recording") as decode:
            core._transcribe_request(original, language="en", hotwords="Towels")
        decoded, = decode.call_args.args
        with wave.open(io.BytesIO(decoded)) as source:
            self.assertEqual(source.getframerate(), 16000)
            self.assertEqual(source.readframes(800), bytes(1600))
            self.assertEqual(source.readframes(3000), struct.pack("<2600h", *samples))
        self.assertEqual(original, mono_wav(samples))
        decode.assert_called_once_with(decoded, language="en", hotwords="Towels")

    def test_request_keeps_existing_lead_in_or_unsupported_audio_for_the_regular_decoder(self):
        from app.api.routes.conversations import core

        samples = [1200, -900] * 1300
        high_rate = bytearray(mono_wav(samples))
        struct.pack_into("<I", high_rate, 24, 0x7fffffff)
        for recording in (mono_wav([10] * 160 + samples), mono_wav([0] * 2400),
                          mono_wav(samples[:20]), b"RIFF", b"other codec", bytes(high_rate),
                          mono_wav(samples)[:-8]):
            with self.subTest(length=len(recording)), patch.object(core, "transcribe_recording") as decode:
                core._transcribe_request(recording, language=None)
                decode.assert_called_once_with(recording, language=None)

    def test_live_overlap_lead_in_preserves_samples_and_existing_quiet(self):
        samples = [900, -720] * 900
        original = mono_wav(samples)
        prepared = prepare_overlap_audio(original)
        self.assertEqual(prepared, mono_wav([0] * 800 + samples))
        self.assertIs(prepare_overlap_audio(prepared), prepared)
        quiet = mono_wav([18, -17] * 400 + samples)
        self.assertIs(prepare_overlap_audio(quiet), quiet)
        self.assertEqual(original, mono_wav(samples))

    def test_only_fixed_cues_are_prepared_and_access_is_checked_between_chunks(self):
        from app.api.routes.conversations.speech_response import PcmSpeechResponse

        async def trial():
            voice = PiperReplyVoice(("piper",), 16000)
            samples = b"\x01\x00" * 9000
            source = PreparedCue(voice, samples)
            with (
                patch("app.services.streamed_speech._prepared_cues", {}) as prepared,
                patch("app.services.streamed_speech.configured_piper_voice", return_value=voice) as configured,
                patch("app.services.streamed_speech._start_pcm_process", return_value=source) as render,
            ):
                await warm_speech_cues()
                await warm_speech_cues()
                allowed = {*PROGRESS_CUES.values(), TERMINAL_APPROVAL_CUE}
                self.assertEqual(set(prepared), allowed)
                self.assertEqual(render.await_count, len(allowed))
                for text in allowed:
                    self.assertIs(await start_pcm_reply(text, pace_reply=False), prepared[text])
                cue = await start_pcm_reply(TERMINAL_APPROVAL_CUE, pace_reply=False)
                self.assertEqual(b"".join([chunk async for chunk in cue.chunks()]), samples)
                response = PcmSpeechResponse(cue, AsyncMock(side_effect=[True, False]), verify_completion=True)
                self.assertEqual([chunk async for chunk in response.body_iterator], [samples[:8192]])
                self.assertEqual(b"".join([chunk async for chunk in cue.chunks()]), samples)
                await start_pcm_reply("My personal answer.", pace_reply=True)
                await start_pcm_reply("Review private workflow.", pace_reply=False)
                await start_pcm_reply(TERMINAL_APPROVAL_CUE, pace_reply=True)
                self.assertEqual(set(prepared), allowed)
                self.assertEqual(render.await_count, len(allowed) + 3)
                configured.return_value = PiperReplyVoice(("other",), 22050)
                await start_pcm_reply(TERMINAL_APPROVAL_CUE, pace_reply=False)
                self.assertEqual(render.await_count, len(allowed) + 4)
                self.assertEqual(render.await_args.args[0], ("other", "--output-raw"))

        asyncio.run(trial())

    def test_failed_or_incomplete_preparation_still_renders_the_receipt_on_demand(self):
        async def trial():
            voice = PiperReplyVoice(("piper",), 16000)
            prepared = PreparedCue(voice, b"\x01\x00")
            for failed in (OSError(), None, PreparedCue(voice, b"\x01"), PreparedCue(voice, b"x" * 320002)):
                with (
                    patch("app.services.streamed_speech._prepared_cues", {}) as cache,
                    patch("app.services.streamed_speech.configured_piper_voice", return_value=voice),
                    patch("app.services.streamed_speech._start_pcm_process",
                          side_effect=[failed, *([prepared] * (len(PROGRESS_CUES) + 1))]) as render,
                ):
                    await warm_speech_cues()
                    self.assertNotIn(PROGRESS_CUES["received"], cache)
                    self.assertIn(TERMINAL_APPROVAL_CUE, cache)
                    self.assertIs(await start_pcm_reply(PROGRESS_CUES["received"], pace_reply=False), prepared)
                    self.assertEqual(render.await_count, len(PROGRESS_CUES) + 2)

        asyncio.run(trial())

    def test_bundled_renderer_keeps_line_order_and_same_samples_for_file_and_stream(self):
        from app.services.piper_renderer import render

        voice = Mock()
        voice.config.sample_rate = 22050
        voice.synthesize.side_effect = lambda text, config: [
            SimpleNamespace(audio_int16_bytes=struct.pack("<h", ord(char))) for char in text]
        raw, wav = io.BytesIO(), io.BytesIO()
        for output, streaming in [(raw, True), (wav, False)]:
            render(voice, None, [" abc ", "", "d"], output, raw=streaming)
        self.assertEqual(raw.getvalue(), struct.pack("<hhhh", 97, 98, 99, 100))
        wav.seek(0)
        with wave.open(wav, "rb") as audio:
            self.assertEqual(audio.getparams()[:3], (1, 2, 22050))
            self.assertEqual(audio.readframes(4), raw.getvalue())

    def test_bundled_voice_runs_isolated_renderer_when_venv_is_available(self):
        with TemporaryDirectory() as folder:
            model = Path(folder) / "voice.onnx"
            model.touch()
            Path(f"{model}.json").write_text('{"audio":{"sample_rate":22050}}', encoding="utf8")
            settings = SimpleNamespace(agency_local_piper_model=str(model), agency_local_piper_executable="piper")
            with (patch("app.services.piper_speech.get_settings", return_value=settings),
                  patch("app.services.piper_speech.shutil.which", return_value="/opt/piper/bin/piper"),
                  patch("app.services.piper_speech.os.access", return_value=True)):
                voice = configured_piper_voice()
            self.assertEqual(voice.command[:3], ("/opt/piper/bin/python", "-I", "-B"))
            self.assertTrue(Path(voice.command[3]).is_file())
            self.assertEqual(Path(voice.command[3]).name, "piper_renderer.py")
            self.assertEqual(voice.command[4:], ("--model", str(model)))

    def test_bundled_piper_uses_stable_noise_settings_without_changing_custom_commands(self):
        with TemporaryDirectory() as folder:
            model = Path(folder) / "example.onnx"
            model.touch()
            config = {"audio": {"sample_rate": 22050}, "language": {"family": "en"}}
            Path(f"{model}.json").write_text(json.dumps(config), encoding="utf-8")
            settings = SimpleNamespace(agency_local_piper_model=str(model), agency_local_piper_executable="piper")
            with (
                patch("app.services.piper_speech.get_settings", return_value=settings),
                patch("app.services.piper_speech.shutil.which", side_effect=["/opt/piper/bin/piper"] * 3 + ["/custom/piper"]),
                patch("app.services.piper_speech.os.access", return_value=False),
            ):
                voice = configured_piper_voice()
                self.assertTrue(voice.english)
                self.assertEqual(voice.command, ("/opt/piper/bin/piper", "--noise-scale", "0",
                                                 "--noise-w-scale", "0", "--model", str(model)))
                model.write_bytes(b"updated model")
                replaced = configured_piper_voice()
                self.assertNotEqual(voice, replaced)
                Path(f"{model}.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
                self.assertNotEqual(replaced, configured_piper_voice())
                del config["language"]
                Path(f"{model}.json").write_text(json.dumps(config), encoding="utf-8")
                self.assertEqual(configured_piper_voice(), PiperReplyVoice(("/custom/piper", "--model", str(model)), 22050))

    def test_english_piper_reads_explicit_clock_minutes_instead_of_decimal_digits(self):
        from app.services.recorded_speech import piper_reply_text

        for text, expected in (
            ("11.45am", "11 45 AM"),
            ("Open at **09.05 a.m.**", "Open at 9 oh 5 AM."),
            ("From 7:00pm to 10.20 PM.", "From 7 P M to 10 20 P M."),
            ("At 12:01 AM, start.", "At 12 oh 1 AM, start."),
        ):
            with self.subTest(text=text):
                self.assertEqual(piper_reply_text(text, pace_english=True), expected)
                self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))

    def test_english_piper_leaves_ambiguous_numbers_and_literal_times_alone(self):
        from app.services.recorded_speech import piper_reply_text

        for text in ("Pass 1740", "11.45", "9:15", "11.45 kg", "0.45am", "13:45pm", "9:60pm", "2.30 amp",
                     "file-9.15am", "9.15am.log", "https://example.org/9.15pm", "[9.15pm](#target)",
                     "`9.15pm`", "```\n9.15pm\n```", "Arrive at 14:15 (2:15 p.m.) in Cedar Hall."):
            with self.subTest(text=text):
                self.assertEqual(piper_reply_text(text, pace_english=True), speakable_reply(text))

    def test_english_piper_speaks_zoned_times_without_changing_literals(self):
        from app.services.recorded_speech import piper_reply_text

        stamp = "2026-12-30T12:00:00+00:00"
        for text, expected in (
            (f"Starts at `{stamp}`.", "Starts at December 30, 2026 at 12:00 PM UTC."),
            ("2024-02-29T00:06:00Z", "February 29, 2024 at 12:06 AM UTC"),
            ("2027-03-05T15:07:08+05:30", "March 5, 2027 at 3:07 PM and 8 seconds UTC plus 5 hours and 30 minutes"),
            ("2025-01-01T08:15:01-01:00", "January 1, 2025 at 8:15 AM and 1 second UTC minus 1 hour"),
        ):
            self.assertEqual(piper_reply_text(text, pace_english=True), expected)
            self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))
        for literal in ("2025-02-29T12:00:00Z", "2026-12-30T12:00:00", "2026-12-30T12:00:00-00:00",
                        f"trace-{stamp}", f"https://example.org/{stamp}", f"`echo {stamp}`",
                        f"```\n{stamp}\n```"):
            self.assertEqual(piper_reply_text(literal, pace_english=True), speakable_reply(literal))

    def test_english_piper_distinguishes_precise_clock_times_with_and_without_dates(self):
        from app.services.recorded_speech import piper_reply_text

        for text, expected in (
            ("At `12:00:00.000100Z` and 12:00:00.000200Z.",
             "At 12:00 PM and 100 microseconds UTC and 12:00 PM and 200 microseconds UTC."),
            ("Ended at 12:01:00Z.", "Ended at 12:01 PM UTC."),
            ("2026-12-31T01:02:03.5+08:00",
             "December 31, 2026 at 1:02 AM and 3 seconds and 500 milliseconds UTC plus 8 hours"),
            ("00:00:00.001Z", "12:00 AM and 1 millisecond UTC"),
            ("02:03:00.000001-03:00", "2:03 AM and 1 microsecond UTC minus 3 hours"),
            ("16:30:00.000000Z", "4:30 PM UTC"),
        ):
            with self.subTest(text=text):
                self.assertEqual(piper_reply_text(text, pace_english=True), expected)
                self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))

        for literal in ("12:01:00", "12:01:00-00:00", "25:00:00Z", "12:61:00Z",
                        "12:00:00.1234567Z", "trace-12:00:00Z", "12:00:00Z.log",
                        "`echo 12:00:00.000100Z`", "https://example.org/12:00:00Z"):
            self.assertEqual(piper_reply_text(literal, pace_english=True), speakable_reply(literal))

    def test_english_piper_finishes_an_isolated_integer_without_changing_other_replies(self):
        from app.services.recorded_speech import piper_reply_text

        for text in ("8", "42", "150"):
            self.assertEqual(piper_reply_text(text, pace_english=True), text + ".")
            self.assertEqual(piper_reply_text(text, pace_english=False), text)
            self.assertEqual(speakable_reply(text), text)
        for text in ("8.", "2.5", "0042", "Gate 42", "14:20", "Run `echo 42`."):
            self.assertEqual(piper_reply_text(text, pace_english=True), speakable_reply(text))

    def test_english_reply_pacing_separates_a_single_final_name_without_changing_its_words(self):
        from app.services.recorded_speech import piper_reply_text

        for phrase in ("The meeting place is **River Park**.", "The meeting place is River Park."):
            self.assertEqual(piper_reply_text(phrase, pace_english=True), "The meeting place is, River Park.")
            self.assertEqual(piper_reply_text(phrase, pace_english=False), "The meeting place is River Park.")
        for phrase in ("River Park.", "The pickup is at the River Park.", "Is the meeting at River Park?",
                       "Choose River Park or Amber Court.",
                       "The file is `River Park.txt`.", "Run `cd River Park`."):
            self.assertEqual(piper_reply_text(phrase, pace_english=True), speakable_reply(phrase))

    def test_piper_paces_inline_measurements_only_in_english_reply_prose(self):
        from app.services.recorded_speech import piper_reply_text

        for text, expected in (
            ("**East Wing**: 7.5 hours, North: 0 hours.", "For East Wing, 7.5 hours. For North, 0 hours."),
            ("Farm: 48kg, Mill: 72kg", "For Farm, 48 kg. For Mill, 72 kg."),
            ("North: 2 tiles, East: 8 tiles, South: 12 tiles", "For North, 2 tiles. For East, 8 tiles. For South, 12 tiles."),
        ):
            self.assertEqual(piper_reply_text(text, pace_english=True), expected)
            self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))
        for text in ("Name: 8 kg, note: omit", "A: 7 kg, B: 5 units remaining", "A: 5kg, B: 4km",
                     "Version: 2.4, patch: 1.5", "A: 08:30, B: 09:15", "A: 08Z, B: 19Z",
                     "Blue: 1st, Red: 21st", "Lane: 04b, Track: 02b",
                     "[East](#x): 8 kg, West: 0 kg", "East: `8 kg`, West: 9 kg", "East: 8 kg, West: 9 kg?"):
            self.assertEqual(piper_reply_text(text, pace_english=True), speakable_reply(text))

    def test_inline_counts_and_statuses_keep_each_label_attached_to_its_value(self):
        from app.services.recorded_speech import piper_reply_text

        for text, expected in (
            ("April: 4, May: pending, June: 0", "For April, 4. For May, pending. For June, 0."),
            ("North: 9, South: 12.", "For North, 9. For South, 12."),
            ("**Day**: 13 hours, Night: 0 hours, Other: unknown",
             "For Day, 13 hours. For Night, 0 hours. For Other, unknown."),
        ):
            self.assertEqual(piper_reply_text(text, pace_english=True), expected)
            self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))
        for text in ("ID: 001, Slot: 007", "Note: later, status: open", "Day: 4, Night: 5 hours",
                     "Name: Sam, Age: 24", "Left: 4, Right: 5, Note: ask later", "Left: `4`, Right: 5"):
            self.assertEqual(piper_reply_text(text, pace_english=True), speakable_reply(text))

    def test_english_piper_separates_names_and_plain_measurements_in_lists(self):
        from app.services.recorded_speech import piper_reply_text

        text = "- **Upper Ridge**: 61 grams\n- West: **6.4 kg**\n- South: 0 g."
        self.assertEqual(piper_reply_text(text, pace_english=True),
                         "For Upper Ridge, 61 grams. For West, 6.4 kg. For South, 0 g.")
        self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))
        for literal in ("East: 15 boxes", "- Path: `7 files`", "- [East](#x): 7 kg",
                        "- Note: 13 items remain", "- Version: 4.2", "- Meet: 11:30 AM",
                        "- ID-44: 5 days", "- Name: 4 kg\n  - Rain", "- West — 61 g", "- South – 24 boxes"):
            self.assertEqual(piper_reply_text(literal, pace_english=True), speakable_reply(literal))

    def test_english_piper_separates_labels_and_results_in_calculation_lists(self):
        from app.services.recorded_speech import piper_reply_text

        text = "- **East Wing**: 18 + 8 = **26 boxes**\n- West: 9.5 - 1 = 8.5 kg."
        self.assertEqual(piper_reply_text(text, pace_english=True),
                         "For East Wing, 18 + 8, equals 26 boxes. For West, 9.5 - 1, equals 8.5 kg.")
        self.assertEqual(piper_reply_text(text, pace_english=False), speakable_reply(text))
        result_first = "- **East Wing**: **26 boxes** (18 + 8)\n- West: 8.5 kg (9.5 - 1)."
        self.assertEqual(piper_reply_text(result_first, pace_english=True),
                         "For East Wing, 26 boxes, (18 + 8). For West, 8.5 kg, (9.5 - 1).")
        self.assertEqual(piper_reply_text(result_first, pace_english=False), speakable_reply(result_first))
        for literal in ("- File: 7 (draft)", "- Total: 3 (2)", "- A: 8 (x + 3)", "- A: `3 (1 + 2)`",
                        "Example: 2 + 2 = 4", "- Example: `2 + 2 = 4`", "- [Example](#x): 2 + 2 = 4",
                        "- Example: 2 + 2 = four", "- notes.txt: 2 + 2 = 4", "- Time: 18:00",
                        "- Example: 2 + 2 = 4\n  - Detail", "- Example: x + 2 = 4", "- 部门: 2 + 2 = 4"):
            self.assertEqual(piper_reply_text(literal, pace_english=True), speakable_reply(literal))

    def test_english_piper_pauses_before_trailing_prose_asides(self):
        from app.services.recorded_speech import piper_reply_text

        answer = "1. **Place** — **North Pier** (formerly East Wharf)\n2. Arrive early."
        self.assertEqual(piper_reply_text(answer, pace_english=True),
                         "Place — North Pier, (formerly East Wharf). Arrive early.")
        self.assertEqual(piper_reply_text(answer, pace_english=False), speakable_reply(answer))
        for text in ("Total (4 + 2).", "Take the train (if possible) home.", "Meet here, (west entrance).",
                     "Already done. (No action needed)", "Use `echo (hello world)`.",
                     "[Title (new edition)](https://example.test)",
                     "The time is 14:30 (2:30 PM)."):
            self.assertEqual(piper_reply_text(text, pace_english=True), speakable_reply(text))

    def test_english_piper_whole_dollars_are_distinct_from_decimal_amounts(self):
        self.assertEqual(speakable_reply("Pay **$19**, then $1. Total $1,000.", whole_dollars=True),
                         "Pay 19 dollars, then 1 dollar. Total 1,000 dollars.")
        for text in ("$1.19 or $40.00", "$2.5 million", "**$5** million", "$40k", "S$19 and US$20",
                     "Use `echo $1`.", "$19-$40", "$0.05", "$12,34", "$19 dollars"):
            self.assertEqual(speakable_reply(text, whole_dollars=True), speakable_reply(text))
        for english, pace, expected in [(True, True, b"19 dollars."), (False, True, b"$19."), (True, False, b"$19.")]:
            voice = PiperReplyVoice(("piper",), 16000, english=english)
            with (
                patch("app.services.recorded_speech.configured_piper_voice", return_value=voice),
                patch("app.services.recorded_speech.subprocess.run",
                      return_value=CompletedProcess([], 0, stdout=mono_wav([15]))) as render,
            ):
                synthesize_reply("$19.", pace_reply=pace)
                self.assertEqual(render.call_args.kwargs["input"], expected)

    def test_short_spelling_is_bounded_and_shared_across_renderers(self):
        phrase = spell_saved_reply("  Oak Hall.  ")
        self.assertEqual(phrase, "The letters are O-A-K- -H-A-L-L.")
        self.assertIn("Kilo, letter K. Space. Hotel, letter H", speakable_reply(phrase, code_words_first=True))
        self.assertIn("K as in Kilo. Space. H as in Hotel", speakable_reply(phrase))
        self.assertIsNotNone(spell_saved_reply("A" * 24))
        for invalid in ("A" * 25, "A.", "week 42", "a\nb", "two. words", "[link](x)", "A & B", "Zoë", ""):
            self.assertIsNone(spell_saved_reply(invalid))

    def test_spelling_a_single_name_in_a_sentence_keeps_the_original_word_boundaries(self):
        for text in ("The pickup location is Garden Room.", "Your meeting room is **Garden Room**.",
                     "The last train leaves from Garden Room"):
            self.assertEqual(spell_saved_reply(text), "The letters are G-A-R-D-E-N- -R-O-O-M.")
        for text in ("The choice is Maple Hall or Garden Room.", "Your next stop is Garden Room?",
                     "The answer is `Garden Room`.", "Your new destination is Garden Room 2.",
                     "The room is ready. Meet at Garden Room.", "I met Jane Smith in Garden Room.",
                     "The pickup location is [Garden Room](https://example.com)", "The venue is **Garden Room.",
                     "The pickup location is Anextremelylongplacename Hall.", "The place is\nGarden Room."):
            self.assertIsNone(spell_saved_reply(text), text)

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
                    expected = piper_output if expected_rate == piper.sample_rate else samples
                    self.assertEqual(b"".join([chunk async for chunk in stream.chunks()]), expected)
                self.assertEqual(used[0], (*piper.command, "--output-raw"))
                self.assertEqual(len(used), 1 if expected_rate == piper.sample_rate else 2)
            finally:
                await stream.close()

        asyncio.run(trial(samples, 22050))
        asyncio.run(trial(bytes(4096) + samples, 22050))
        asyncio.run(trial(bytes(4096), 16000))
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
                  return_value=(SimpleNamespace(read_bytes=lambda: mono_wav([42])), "audio/wav")) as system,
        ):
            self.assertEqual(synthesize_reply("**Ready.**"), (wav, "audio/wav"))
            self.assertEqual(render.call_args.args[0], [*piper.command, "--output-file", "-"])
            self.assertEqual(render.call_args.kwargs["input"], b"Ready.")
            system.assert_not_called()
            self.assertEqual(synthesize_reply("Ready."), (mono_wav([42]), "audio/wav"))
            system.assert_called_once()

    def test_silent_or_truncated_piper_file_retries_at_system_voice(self):
        piper = PiperReplyVoice(("piper", "--model", "voice.onnx"), 16000)
        valid = mono_wav([0] * 256 + [350, -350])
        fallback = mono_wav([42, -42])
        for audio in (mono_wav([0] * 512), valid[:-2], valid[:-1], valid):
            with (
                self.subTest(size=len(audio)),
                patch("app.services.recorded_speech.configured_piper_voice", return_value=piper),
                patch("app.services.recorded_speech.subprocess.run", return_value=CompletedProcess([], 0, stdout=audio)),
                patch("app.services.recorded_speech.render_system_speech",
                      return_value=(SimpleNamespace(read_bytes=lambda: fallback), "audio/wav")) as system,
            ):
                self.assertEqual(synthesize_reply("Ready."), (valid if audio == valid else fallback, "audio/wav"))
                self.assertEqual(system.call_count, int(audio != valid))

    @patch("app.services.recorded_speech.configured_piper_voice", new=lambda: None)
    @patch("app.services.recorded_speech.render_system_speech")
    def test_system_wav_must_have_complete_nonsilent_audio(self, render):
        valid = mono_wav([35] + [0] * 16400)
        for audio in (b"", mono_wav([]), mono_wav([0] * 100), valid[:-2]):
            render.return_value = (SimpleNamespace(read_bytes=lambda: audio), "audio/wav")
            with self.subTest(size=len(audio)), self.assertRaises(LocalVoiceUnavailable):
                synthesize_reply("Ready.")
        render.return_value = (SimpleNamespace(read_bytes=lambda: valid), "audio/x-wav")
        self.assertEqual(synthesize_reply("Ready.")[0], valid)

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
            for samples in (b"", b"\x01", bytes(512)):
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
            path.write_bytes(mono_wav([42]))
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
        self.assertEqual(recording, (mono_wav([42]), "audio/wav"))
        self.assertIn("Item Tape, Required 7, Missing 5.", spoken)
        self.assertIn("Item Clips, Required 5, Missing 2.", spoken)
        self.assertIn("workshop inventory", spoken)
        self.assertNotIn("|", spoken)
        self.assertNotIn("https://", spoken)
        self.assertEqual(render.call_args.kwargs["espeak_pacing"], (150, 4))

    @patch("app.services.recorded_speech.configured_piper_voice", new=lambda: None)
    @patch("app.services.recorded_speech.render_system_speech")
    def test_speech_spells_file_extensions_in_inline_names(self, render):
        render.return_value = (SimpleNamespace(read_bytes=lambda: mono_wav([42])), "audio/wav")

        synthesize_reply("Please supply `workshop.ics` and `scores.csv`. URL `https://example.test/archive.ics`.")

        spoken = render.call_args.args[0]
        self.assertIn("workshop, with the I C S extension", spoken)
        self.assertIn("scores, with the C S V extension", spoken)
        self.assertIn("https://example.test/archive.ics", spoken)

    def test_speech_separates_inline_filename_choices_only(self):
        spoken = speakable_reply(
            "Choose `travel-plan-friday.TXT` or `travel_plan_monday.txt`.\n\n"
            "Keep `cat travel-plan-friday.txt` and `/tmp/travel-plan-friday.txt`.\n\n"
            "```\ntravel-plan-friday.txt\n```"
        )
        self.assertIn("travel dash plan dash friday, text file", spoken)
        self.assertIn("travel underscore plan underscore monday, text file", spoken)
        self.assertIn("text file. Or travel underscore", spoken)
        self.assertEqual(speakable_reply("Open `plan.txt` or `cat plan.txt`."),
                         "Open plan, text file or cat plan.txt.")
        self.assertEqual(speakable_reply("Open `plan.txt` or ask."), "Open plan, text file or ask.")
        self.assertIn("cat travel-plan-friday.txt", spoken)
        self.assertIn("/tmp/travel-plan-friday.txt", spoken)
        self.assertTrue(spoken.endswith("travel-plan-friday.txt"))
        self.assertEqual(speakable_reply("- plan-east.txt\n- plan-west.txt"),
                         "plan dash east, text file. plan dash west, text file")
        self.assertEqual(speakable_reply("- **plan-east.txt**\n- *plan-west.txt*"),
                         "plan dash east, text file. plan dash west, text file")

    def test_speech_separates_a_heading_and_labeled_fields(self):
        card = "Train booking\nPlatform: 7\nDeparture: 10:30"
        self.assertEqual(speakable_reply(card), "Train booking. Platform: 7, Departure: 10:30")
        self.assertEqual(speakable_reply("**Parcel details**\n**Floor:** 2\n**Boxes:** 3"),
                         "Parcel details. Floor: 2, Boxes: 3")
        self.assertEqual(speakable_reply("An ordinary\nline break\nin prose."), "An ordinary line break in prose.")
        self.assertEqual(speakable_reply(f"~~~\n{card}\n~~~"), "Train booking Platform: 7 Departure: 10:30")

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
        render.return_value = (SimpleNamespace(read_bytes=lambda: mono_wav([42])), "audio/wav")

        synthesize_reply("Arrive at 14:15 (2:15 p.m.) in Cedar Hall. A discrepancy was 08:00 (8:00 p.m.).")

        self.assertEqual(render.call_args.args[0],
                         "Arrive at 2:15 p.m. in Cedar Hall. A discrepancy was 08:00 (8:00 p.m.).")

    def test_offline_whisper_requires_its_tokenizer_on_disk(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(TranscriptionUnavailable, "tokenizer.json"):
                _load_transcription_model(Path(directory))

    def test_interruption_can_run_during_a_draft_but_each_preview_kind_is_bounded(self):
        draft, overlap, release = Event(), Event(), Event()

        def transcribe(recording, directory, **options):
            self.assertEqual(options["beam_size"], 1)
            (draft if recording == b"draft" else overlap).set()
            self.assertTrue(release.wait(5))
            if recording == b"interrupt":
                raise TranscriptionUnavailable("Recognizer busy")
            return RecordingTranscript("Partial speech", "en", "fixture")

        with (
            patch("app.services.recorded_speech.get_settings",
                  return_value=SimpleNamespace(agency_local_transcription_model_dir=".")),
            patch("app.services.recorded_speech._transcribe_local", side_effect=transcribe) as decode,
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            try:
                first = executor.submit(preview_recording, b"draft")
                self.assertTrue(draft.wait(2))
                second = executor.submit(preview_recording, b"interrupt", interruption=True)
                self.assertTrue(overlap.wait(2))
                self.assertIsNone(preview_recording(b"another draft"))
                self.assertIsNone(preview_recording(b"another interruption", interruption=True))
                self.assertEqual(decode.call_count, 2)
            finally:
                release.set()
            self.assertEqual(first.result().text, "Partial speech")
            self.assertIsNone(second.result())
            self.assertIsNotNone(preview_recording(b"next", interruption=True))
            self.assertIsNotNone(preview_recording(b"draft"))

    def test_stop_can_finish_while_the_address_decoder_is_still_running(self):
        from app.services.conversations.voice_interruption import classify_overlap, recognize_overlap

        checking, release = Event(), Event()
        body = "please tell me when the next train arrives."
        request = mono_wav([600] * 48000)
        stop = mono_wav([600] * 12000)

        def transcribe(audio, directory, **options):
            if options.get("model") is not None:
                checking.set()
                self.assertTrue(release.wait(5))
                return RecordingTranscript("Hey Main, " + body, "en", "fixture", -0.2)
            if audio == request:
                return RecordingTranscript("Main, " + body, "en", "fixture", -0.4)
            return RecordingTranscript("Stop.", "en", "fixture", -0.1)

        def screen(audio):
            return recognize_overlap(preview_recording, audio, name="Main", reply="Tomorrow.",
                                     interruption=True, hotwords="Main.")

        with (TemporaryDirectory() as directory,
              patch("app.services.recorded_speech.get_settings", return_value=SimpleNamespace(
                  agency_local_transcription_model_dir=".", agency_local_transcription_recheck_dir=directory)),
              patch("app.services.recorded_speech._load_transcription_model"),
              patch("app.services.recorded_speech._transcribe_local", side_effect=transcribe),
              ThreadPoolExecutor(max_workers=2) as executor):
            (Path(directory) / "tokenizer.json").touch()
            first = executor.submit(screen, request)
            try:
                self.assertTrue(checking.wait(2))
                second = executor.submit(screen, stop).result(timeout=2)
                self.assertEqual(asyncio.run(classify_overlap(None, text=second.text, name="Main",
                                                               reply="Tomorrow.")), "stop")
                self.assertFalse(first.done())
            finally:
                release.set()
            self.assertTrue(first.result().recovered_address)

    def test_only_complete_longer_overlaps_use_commit_beam_in_preview(self):
        with (patch("app.services.recorded_speech.get_settings",
                    return_value=SimpleNamespace(agency_local_transcription_model_dir=".")),
              patch("app.services.recorded_speech._transcribe_local") as decode):
            for samples, interruption, expected in ((48000, False, 1), (32000, True, 1), (32001, True, 5),
                                                    (128000, True, 5), (128001, True, 1)):
                preview_recording(mono_wav([1] * samples), interruption=interruption)
                self.assertEqual(decode.call_args.kwargs["beam_size"], expected)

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
