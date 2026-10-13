"""Connector tool parity for main chat and owned workflow executions."""


async def run_connector_tool(context, *, owner_user_id, tool, arguments,
                             source_execution_id=None, workflow_id=None):
    from app.services.agent_tools import connector_system_tool_ids
    if context is None or not owner_user_id or tool.id not in connector_system_tool_ids():
        return {"status": "blocked", "error": "A registered connector tool and authenticated owner are required."}
    from app.services.desktop_tools import DESKTOP_TOOL_IDS, run_desktop_tool
    if tool.id in DESKTOP_TOOL_IDS:
        # Desktop calls retain continuous source checks and bridge revocation.
        return await run_desktop_tool(context, owner_user_id=owner_user_id, tool_id=tool.id,
                                      arguments=arguments, source_execution_id=source_execution_id,
                                      workflow_id=workflow_id)
    if workflow_id or source_execution_id:
        from app.services.workflow_proposals import execution_can_propose
        if not source_execution_id or not workflow_id or not await execution_can_propose(
                context, source_execution_id, owner_user_id, workflow_id):
            return {"status": "blocked", "error": "An active owned execution with a runnable goal is required."}
    from app.services.desktop_vision import VISION_TOOL_IDS, run_snapshot_vision_tool
    if tool.id in VISION_TOOL_IDS:
        return await run_snapshot_vision_tool(context, owner_user_id=owner_user_id, tool_id=tool.id,
                                              arguments=arguments, source_execution_id=source_execution_id,
                                              workflow_id=workflow_id)
    # Keep one owner-scoped implementation of redaction, private credential
    # selection, setup paths and provider health checks; no synthetic chat/user.
    from app.services.conversations.core import ConversationService
    response = await ConversationService(context)._execute_owned_connector_tool(
        owner_user_id=owner_user_id, tool=tool, arguments=arguments)
    return response["result"]
