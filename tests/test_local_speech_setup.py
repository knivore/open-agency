from __future__ import annotations

import hashlib
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import setup_local_speech


class LocalSpeechSetupTests(unittest.TestCase):
    def test_recheck_install_only_downloads_the_requested_model_once(self):
        weights = b"address model"
        manifest = {"model.bin": (len(weights), hashlib.sha256(weights).hexdigest())}
        with (
            TemporaryDirectory() as directory,
            patch("sys.argv", ["setup", directory, "--recheck"]),
            patch.object(setup_local_speech, "RECHECK_FILES", manifest),
            patch.object(setup_local_speech, "urlopen", return_value=io.BytesIO(weights)) as fetch,
        ):
            setup_local_speech.main()
            setup_local_speech.main()
            fetch.assert_called_once()
            self.assertEqual((Path(directory) / "large-v3-turbo/model.bin").read_bytes(), weights)

    def test_first_start_installs_both_models_then_reuses_them_offline(self):
        with (
            TemporaryDirectory() as directory,
            patch.dict("os.environ", {}, clear=True),
            patch("sys.argv", ["setup_local_speech.py", directory, "--startup"]),
            patch.object(setup_local_speech, "urlopen") as fetch,
        ):
            assets = {"jarvis-medium.onnx": b"voice", "jarvis-medium.onnx.json": b"config"}
            manifest = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in assets.items()}
            with patch.object(setup_local_speech, "PIPER_FILES", manifest), patch.object(
                setup_local_speech, "MODEL_FILES", {"model.bin": manifest["jarvis-medium.onnx"]}
            ):
                fetch.side_effect = [io.BytesIO(b"voice"), io.BytesIO(b"config"), io.BytesIO(b"voice")]
                setup_local_speech.main()
                setup_local_speech.main()
                self.assertEqual(fetch.call_count, 3)
                self.assertEqual((Path(directory) / "jarvis-medium/jarvis-medium.onnx").read_bytes(), b"voice")
                self.assertEqual((Path(directory) / "small.en/model.bin").read_bytes(), b"voice")

    def test_custom_voice_and_disabled_recognizer_skip_downloads(self):
        settings = {"AGENCY_INSTALL_LOCAL_SPEECH": "false", "AGENCY_LOCAL_PIPER_MODEL": "/other/voice.onnx"}
        with (
            patch.dict("os.environ", settings, clear=True),
            patch("sys.argv", ["setup", "/models"]),
            patch.object(setup_local_speech, "urlopen") as fetch,
        ):
            setup_local_speech.main()
            fetch.assert_not_called()

    def test_startup_continues_after_download_failure_but_manual_retry_reports_it(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch.object(setup_local_speech, "install_model", side_effect=[OSError("offline"), "small.en"] * 2) as install,
        ):
            with patch("sys.argv", ["setup", "/models", "--startup"]):
                setup_local_speech.main()
            with patch("sys.argv", ["setup", "/models"]), self.assertRaises(SystemExit) as error:
                setup_local_speech.main()
            self.assertEqual(error.exception.code, 1)
            self.assertEqual(install.call_count, 4)

    def test_bad_download_is_never_published_and_retry_reuses_verified_files(self):
        assets = {"config.json": b"config", "model.bin": b"weights"}
        manifest = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in assets.items()}
        with (
            TemporaryDirectory() as directory,
            patch.object(setup_local_speech, "MODEL_FILES", manifest),
            patch.object(setup_local_speech, "urlopen") as download,
        ):
            cache = Path(directory)
            target = cache / "small.en"
            download.side_effect = [io.BytesIO(assets["config.json"]), io.BytesIO(b"invalid")]
            with self.assertRaisesRegex(ValueError, "did not match the pinned model"):
                setup_local_speech.install_model(cache)
            self.assertEqual(list(cache.iterdir()), [])

            download.side_effect = [io.BytesIO(asset) for asset in assets.values()]
            self.assertEqual(setup_local_speech.install_model(cache), target)
            self.assertEqual({path.name: path.read_bytes() for path in target.iterdir()}, assets)
            self.assertEqual(setup_local_speech.install_model(cache), target)
            self.assertEqual(download.call_count, 4)
