"""Extension-only endpoints authenticated with an ephemeral scoped pairing token."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from app.services.desktop_browser import broker


class PairInput(BaseModel):
    code: str = Field(min_length=20, max_length=100)


class DesktopPairInput(PairInput):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["windows", "macos"] = "windows"


class CommandInput(BaseModel):
    command_id: str = Field(min_length=1, max_length=100)


class ResultInput(BaseModel):
    command_id: str = Field(max_length=100)
    result: dict


def create_desktop_browser_router(broker_instance=None, prefix="/desktop-browser/extension"):
    def active_broker():
        return broker_instance if broker_instance is not None else broker

    router = APIRouter(prefix=prefix, tags=["Desktop browser"])

    def owner(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            raise HTTPException(401, "Browser pairing required")
        try:
            return active_broker().authenticate(header[7:])
        except ValueError as exc:
            raise HTTPException(401, str(exc)) from exc

    pair_input = DesktopPairInput if prefix == "/desktop-apps/companion" else PairInput

    @router.post("/pair")
    async def pair(payload: pair_input):
        try:
            if isinstance(payload, DesktopPairInput):
                return active_broker().pair(payload.code, platform=payload.platform)
            return active_broker().pair(payload.code)
        except ValueError as exc:
            raise HTTPException(401, str(exc)) from exc

    @router.post("/poll")
    async def poll(request: Request):
        return active_broker().poll(owner(request))

    @router.post("/authorize")
    async def authorize(payload: CommandInput, request: Request):
        try:
            return active_broker().authorize_command(owner(request), payload.command_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/result")
    async def result(payload: ResultInput, request: Request):
        who = owner(request)
        import json
        session = active_broker().sessions.get(who)
        command = session.get("command") if session else None
        limit = 2900000 if command and command["id"] == payload.command_id and command[
            "action"] == "screenshot" else 100000
        if len(json.dumps(payload.result)) > limit:
            raise HTTPException(413, "Browser result too large")
        try:
            return active_broker().finish(who, payload.command_id, payload.result)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/stop")
    async def stop(request: Request):
        return active_broker().stop(owner(request))

    return router
