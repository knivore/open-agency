"""Keep HTTP integration tests on the explicit test-only auth policy."""

from __future__ import annotations

import os

# Test modules intentionally exercise legacy route-local bypasses; pinning this
# prevents a developer's ignored .env from changing authorization semantics.
os.environ["APP_ENV"] = "test"
# A developer's .env commonly sets a shared internal API key; when present, identity-header
# requests must also carry it and every route test without the header gets a 403. Blank it
# here (env vars outrank .env); tests that exercise the key set it explicitly.
os.environ["AGENCY_INTERNAL_API_KEY"] = ""
