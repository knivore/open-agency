"""Authenticated owner setup; pairing tokens never grant general API access."""
import base64
import io
import zipfile
from fastapi import APIRouter, HTTPException, Request, Response
from pathlib import Path
from pydantic import BaseModel, ConfigDict, StrictInt
from typing import Literal

from app.api.context import get_default_api_context
from app.api.identity import resolve_current_user
from app.services.desktop_apps import broker as windows
from app.services.desktop_browser import broker as chrome


class ConnectionAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["chrome", "apps", "windows"]
    action: Literal["pair", "stop"]


class ChromeViewAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["tabs", "screenshot"]
    tab_id: StrictInt | None = None


def create_local_access_router(context=None):
    context = context or get_default_api_context()
    router = APIRouter(prefix="/local-access", tags=["Local access"])

    @router.get("")
    async def status(request: Request, response: Response):
        user = await resolve_current_user(request, context, required_scopes=["conversations:read"])
        response.headers["Cache-Control"] = "no-store"
        # Keep the legacy Windows key for existing callers; apps is platform-neutral.
        apps = windows.status(user.id)
        return {"chrome": chrome.status(user.id), "apps": apps, "windows": apps}

    @router.post("")
    async def action(payload: ConnectionAction, request: Request, response: Response):
        user = await resolve_current_user(request, context, required_scopes=["conversations:write"])
        broker = chrome if payload.target == "chrome" else windows
        response.headers["Cache-Control"] = "no-store"
        return broker.begin_pairing(user.id) if payload.action == "pair" else broker.stop(user.id)

    @router.post("/chrome-view")
    async def chrome_view(payload: ChromeViewAction, request: Request, response: Response):
        user = await resolve_current_user(request, context, required_scopes=["conversations:write"])
        response.headers["Cache-Control"] = "no-store"
        try:
            return await chrome.command(user.id, payload.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @router.get("/chrome-snapshots/{snapshot_id}")
    async def chrome_snapshot(snapshot_id: str, request: Request):
        user = await resolve_current_user(request, context, required_scopes=["conversations:read"])
        try:
            data = chrome.snapshot(user.id, snapshot_id)
        except LookupError as exc:
            raise HTTPException(404, "Browser snapshot unavailable") from exc
        return Response(data, media_type="image/jpeg",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @router.get("/download/{target}")
    async def download(target: Literal["chrome", "windows", "windows-installer", "macos", "macos-installer"],
                       request: Request):
        await resolve_current_user(request, context, required_scopes=["conversations:read"])
        root = Path(__file__).resolve().parents[3]
        mounted = Path("/workspace/open-agency")
        if mounted.is_dir(): root = mounted
        # Fixed source inventory; never let a URL choose arbitrary local files.
        if target == "chrome":
            paths = ["extensions/agency-chrome/" + name for name in (
                "manifest.json", "background.js", "popup.js", "popup.html", "setup-bridge.js", "connect.html",
                "connect.js")]
        else:
            native = ("macos.py",) if target.startswith("macos") else ("windows.py", "Start-Companion.cmd")
            paths = ["desktop_companion/" + name for name in (
                "__init__.py", "app.py", "client.py", "access.py", "connect_bridge.py", "requirements.txt", *native)]
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name in paths:
                bundle.write(root / name, name)
        if target in {"windows-installer", "macos-installer"}:
            macos = target == "macos-installer"
            template_name = "install-template-macos.command" if macos else "install-template.ps1"
            filename = "Install-AgencyConnect.command" if macos else "Install-AgencyConnect.ps1"
            template = (root / "desktop_companion" / template_name).read_text(encoding="utf-8")
            installer = template.replace("__AGENCY_ARCHIVE__", base64.b64encode(archive.getvalue()).decode("ascii"))
            return Response(installer, media_type="text/plain; charset=utf-8", headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        return Response(archive.getvalue(), media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="agency-{target}-connection.zip"',
            "Cache-Control": "no-store"})

    return router
