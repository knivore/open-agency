from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.config import reset_settings_cache
from app.core.tls import onecli_tls_verify
from app.tools.implementations.http_integrations import execute_custom_api


class OneCLITlsVerifyTests(unittest.TestCase):
    def test_combines_public_and_onecli_certificate_authorities(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            onecli_ca = Path(directory) / "onecli-ca.pem"
            onecli_ca.write_text("ONECLI TEST CA\n", encoding="utf-8")

            merged = onecli_tls_verify(str(onecli_ca))

            self.assertIsNotNone(merged)
            self.assertNotEqual(merged, str(onecli_ca))
            self.assertTrue(os.path.isfile(merged))
            self.assertIn("ONECLI TEST CA", Path(merged).read_text(encoding="utf-8"))

    def test_onecli_http_request_merges_an_explicit_ca_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            onecli_ca = Path(directory) / "onecli-ca.pem"
            onecli_ca.write_text("ONECLI EXPLICIT CA\n", encoding="utf-8")
            with patch.dict(
                os.environ, {"ONECLI_ENABLED": "true", "TOOL_HTTP_ALLOWED_HOSTS": "discord.com"}, clear=False
            ), patch(
                "app.tools.implementations.http_integrations.requests.request"
            ) as request:
                reset_settings_cache()
                request.return_value.status_code = 200
                request.return_value.headers = {"Content-Type": "application/json"}
                request.return_value.json.return_value = {"ok": True}
                execute_custom_api(
                    url="https://discord.com/api/v10/channels/1/messages",
                    method="POST",
                    credential_mode="onecli",
                    ca_bundle_path=str(onecli_ca),
                    emit_onecli_events=False,
                )

            reset_settings_cache()
            merged_verify = request.call_args.kwargs["verify"]
            self.assertNotEqual(merged_verify, str(onecli_ca))
            self.assertIn("ONECLI EXPLICIT CA", Path(merged_verify).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
