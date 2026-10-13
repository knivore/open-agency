"""Private managed-browser snapshots for the conversation owner."""
import base64
from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response

from app.api.context import get_default_api_context
from app.api.identity import resolve_current_user
from app.browser_runtime.client import BrowserRuntimeClientError
from app.browser_runtime.contracts import OwnerClaims
from app.services.conversation_browser_scope import conversation_browser_execution_id
from app.tools.implementations.browser import get_browser_runtime_client


def create_conversation_browser_router(context=None):
    context = context or get_default_api_context()
    router = APIRouter(prefix="/conversations/{conversation_id}/browser-sessions", tags=["Conversation browser"])

    async def owner(conversation_id, request, write=False):
        user = await resolve_current_user(request, context,
                                          required_scopes=["conversations:write" if write else "conversations:read"])
        conversation = await context.conversation_repo.get(conversation_id)
        if conversation is None or conversation.created_by_user_id != user.id:
            raise HTTPException(404, "Conversation not found")
        return OwnerClaims(execution_id=conversation_browser_execution_id(conversation_id))

    async def runtime_call(method, *args, **kwargs):
        try:
            return await run_in_threadpool(method, *args, **kwargs)
        except BrowserRuntimeClientError as exc:
            raise HTTPException(503, "Browser session is unavailable or has ended") from exc

    @router.get("")
    async def sessions(conversation_id: str, request: Request):
        scope = await owner(conversation_id, request)
        result = await runtime_call(get_browser_runtime_client().status, owner=scope)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @router.get("/{session_id}/screenshot")
    async def screenshot(conversation_id: str, session_id: str, request: Request):
        scope = await owner(conversation_id, request)
        result = await runtime_call(get_browser_runtime_client().action, session_id, owner=scope, action="screenshot",
                                    full_page=False)
        try:
            data = base64.b64decode(result.get("screenshot_base64", ""), validate=True)
        except (ValueError, TypeError) as exc:
            raise HTTPException(502, "Browser returned an invalid screenshot") from exc
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise HTTPException(502, "Browser returned an invalid screenshot")
        return Response(data, media_type="image/png",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @router.delete("/{session_id}")
    async def close(conversation_id: str, session_id: str, request: Request):
        scope = await owner(conversation_id, request, True)
        return await runtime_call(get_browser_runtime_client().close, session_id, owner=scope)

    return router
