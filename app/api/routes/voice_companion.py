"""Serve the same-origin browser companion for paired voice conversations."""

from html import escape
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from app.coding_agent.workspaces import BACKEND_WORKSPACE
from app.core.config import get_settings


_DIRECTORY = Path(__file__).resolve().parents[2] / "web" / "voice_companion"
_ASSETS = {
    "live-camera.js": "text/javascript",
    "companion.js": "text/javascript", "capture.js": "text/javascript", "pcm-playback.js": "text/javascript",
    "hands-free.js": "text/javascript", "wake-worker.js": "text/javascript", "companion.css": "text/css",
}
_WAKE_ASSETS = {
    "agent-worker.js": "text/javascript",
    "kws.wasm": "application/wasm",
    "en.phone": "text/plain",
    "tokens.txt": "text/plain",
    "NOTICE.txt": "text/plain",
    "encoder": "application/octet-stream",
    "decoder": "application/octet-stream",
    "joiner": "application/octet-stream",
    "ort.wasm.min.mjs": "text/javascript",
    "ort-wasm-simd-threaded.mjs": "text/javascript",
    "ort-wasm-simd-threaded.wasm": "application/wasm",
    "melspectrogram.onnx": "application/octet-stream",
    "embedding_model.onnx": "application/octet-stream",
    "hey_jarvis_v0.1.onnx": "application/octet-stream",
}
VOICE_COMPANION_PATHS = frozenset({
    "/voice-companion", *(f"/voice-companion/{name}" for name in _ASSETS),
    *(f"/voice-companion/wake/{name}" for name in _WAKE_ASSETS),
})


def create_voice_companion_router() -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.get("/voice-companion")
    async def companion_page():
        from app.api.routes.conversations.live_camera import CAMERA_PROFILES

        options = "".join(
            f'<option value="{escape(key)}">{escape(entry["label"])}</option>'
            for key, entry in CAMERA_PROFILES.items()
        )
        template = (_DIRECTORY / "index.html").read_text(encoding="utf-8")
        page = template.replace("<!-- camera-options -->", options)
        return HTMLResponse(page, headers={
            "Cache-Control": "no-store",
            "Permissions-Policy": "microphone=(self), camera=(self), geolocation=()",
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "worker-src 'self'; media-src blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
        })

    @router.get("/voice-companion/{name}")
    async def companion_asset(name: str):
        media_type = _ASSETS.get(name)
        if not media_type:
            raise HTTPException(status_code=404, detail="Companion asset not found")
        headers = {"Cache-Control": "no-cache"}
        if name == "wake-worker.js":
            headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
            )
        return FileResponse(_DIRECTORY / name, media_type=media_type, headers=headers)

    @router.get("/voice-companion/wake/{name}")
    async def wake_asset(name: str):
        media_type = _WAKE_ASSETS.get(name)
        if media_type is None:
            raise HTTPException(status_code=404, detail="Local wake asset was not found")
        override = get_settings().agency_voice_wake_assets_dir
        directory = Path(override).expanduser() if override else BACKEND_WORKSPACE / ".agency" / "voice-wake"
        path = directory / name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Local wake asset was not found")
        headers = {"Cache-Control": "no-cache"}
        if name == "agent-worker.js":
            headers["Content-Security-Policy"] = (
                "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
            )
        return FileResponse(path, media_type=media_type, headers=headers)

    return router
