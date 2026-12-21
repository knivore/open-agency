from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.vision import create_vision_router
from app.core.config import Settings
from app.vision.vision_client import VisionClient, VisionConfigurationError


class AmbientVisionTests(unittest.TestCase):
    def test_missing_configuration_returns_service_unavailable(self):
        app = FastAPI()
        app.include_router(create_vision_router(context=object()))
        settings = Settings(AGENCY_VISION_PROVIDER="openai", OPENAI_API_KEY="test", AGENCY_VISION_MODEL="")
        with (patch("app.api.routes.vision.resolve_current_user_if_present") as authenticate,
              patch("app.vision.vision_client.get_settings", return_value=settings),
              patch("app.vision.vision_client.OpenAI") as openai,
              TestClient(app) as client):
            response = client.post("/api/vision/analyse-snapshot", json={"imageBase64": "aW1hZ2U="})
            self.assertEqual(response.status_code, 503)
            self.assertIn("AGENCY_VISION_MODEL", response.json()["detail"])
            authenticate.assert_awaited_once()
            openai.assert_not_called()

    @patch("app.vision.vision_client.OpenAI")
    def test_operator_can_rename_the_vision_model(self, openai):
        generate = openai.return_value.chat.completions.create
        generate.return_value.choices[0].message.content = '{"summary":"A lamp."}'
        for name in ("custom-vision", "new-deployment"):
            settings = Settings(AGENCY_VISION_PROVIDER="openai", OPENAI_API_KEY="test", AGENCY_VISION_MODEL=name)
            result = VisionClient(settings).analyse_image(b"image", media_type="image/png")
            self.assertEqual(result["summary"], "A lamp.")
            self.assertEqual(generate.call_args.kwargs["model"], name)

    @patch("app.vision.vision_client.OpenAI")
    def test_missing_model_never_sends_an_image_to_a_default(self, openai):
        settings = Settings(AGENCY_VISION_PROVIDER="openai", OPENAI_API_KEY="test", AGENCY_VISION_MODEL="  ")
        with self.assertRaisesRegex(VisionConfigurationError, "AGENCY_VISION_MODEL"):
            VisionClient(settings).analyse_image(b"image", media_type="image/png")
        settings.agency_vision_provider = "local"
        self.assertEqual(VisionClient(settings).analyse_image(b"image", media_type="image/png")["confidence"], "low")
        openai.assert_not_called()
