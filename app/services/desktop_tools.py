"""Shared paired-desktop dispatch; local consent remains in the bridge client."""
import asyncio
from contextlib import suppress
from app.tools.consolidation import normalize_desktop_arguments

DESKTOP_TOOL_IDS = {"agency.connector.desktop_browser", "agency.connector.desktop_apps"}
_WINDOW_READ_GUIDANCE = (
    "The title field names the application window. For a question about document text or a heading, "
    "read the visible text from the returned elements. An editor element's value is its document text."
)


async def run_desktop_tool(context, *, owner_user_id, tool_id, arguments,
                           source_execution_id=None, workflow_id=None):
    if tool_id not in DESKTOP_TOOL_IDS or not owner_user_id:
        return {"status": "blocked", "message": "An authenticated desktop owner is required."}
    arguments = normalize_desktop_arguments(tool_id, arguments)
    if tool_id == "agency.connector.desktop_browser":
        from app.services.desktop_browser import broker
    else:
        from app.services.desktop_apps import broker
    source = None
    if source_execution_id and context is None:
        return {"status": "blocked", "message": "Desktop workflow tools require an application context."}
    if source_execution_id:
        source = await context.execution_store.get_execution(source_execution_id)
        if source is None or source.created_by != owner_user_id or source.workflow_id != workflow_id:
            return {"status": "blocked", "message": "A matching owned execution is required."}
    elif workflow_id:
        return {"status": "blocked", "message": "A matching owned execution is required."}

    async def permitted():
        if source is None:
            return True
        from app.services.workflow_proposals import execution_can_propose
        return await execution_can_propose(context, source.id, owner_user_id, workflow_id)

    # Stop remains available after a source stops, but cannot restart a pairing.
    if arguments.get("action") != "stop" and not await permitted():
        return {"status": "blocked", "message": "The source execution or goal no longer permits desktop work."}
    command = asyncio.create_task(broker.command(owner_user_id, arguments))
    try:
        while not command.done():
            await asyncio.wait({command}, timeout=0.25)
            if arguments.get("action") != "stop" and not await permitted():
                broker.stop(owner_user_id)
                command.cancel()
                with suppress(asyncio.CancelledError):
                    await command
                return {"status": "stopped", "message": "Source execution or goal stopped desktop control."}
        result = await command
        if (tool_id == "agency.connector.desktop_apps" and arguments.get("action") == "read"
                and result.get("status") == "ok"):
            return {**result, "next_action": _WINDOW_READ_GUIDANCE}
        return result
    except asyncio.CancelledError:
        # Chat Stop cancels the coroutine. Revoke pending local review as well;
        # clearing only the server future could leave a delivered action usable.
        broker.stop(owner_user_id)
        command.cancel()
        with suppress(asyncio.CancelledError):
            await command
        raise
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}
    finally:
        if not command.done():
            # Repository failures must not leave a pending local mutation behind.
            broker.stop(owner_user_id)
            command.cancel()
            with suppress(asyncio.CancelledError):
                await command
