"""Explicit, one-agent desk assignments executed by the normal native runner."""

from __future__ import annotations

from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict

from app.core.config import get_settings
from app.db.repositories.agent_chat import AgentThread
from app.domain import Execution, NodeType, TaskDefinition, WorkflowDefinition, WorkflowNodeDefinition
from app.runtime.execution_lifecycle import build_execution_lifecycle_metadata, resolve_execution_runtime_policy
from app.services.agent_chat import ChatUnavailable, Message, _agent, desk_model, desk_tools, task_restriction


class DeskTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message
    request_id: UUID


class AssignmentConflict(Exception):
    pass


async def assign_desk_task(context, user, agent_id: str, request: DeskTaskRequest):
    # Only independent catalog agents may start a standalone task. Extracting a
    # workflow member would skip the enclosing task's tool and approval policy.
    agent = await _agent(context, user, agent_id, None)
    if not agent:
        return None
    execution_id = str(uuid5(NAMESPACE_URL, f"desk-task:{user.id}:{request.request_id}"))
    execution = await context.execution_store.get_execution(execution_id)
    if execution is None:
        model = await desk_model(context, agent)
        reason = task_restriction(agent, model, None)
        if reason:
            raise ChatUnavailable(reason)
        tools = await desk_tools(context, agent, model)
        # The browser supplies a task, never a model, tool grant, host or system
        # prompt. The native executor resolves live tool definitions and approvals.
        worker = agent.model_copy(update={
            "model_profile_id": model.profile.id, "tool_ids": [tool.id for tool in tools],
            "handoff_agent_ids": [],
        })
        name = agent.display_name or agent.name
        title = " ".join(request.message.split())
        title = title[:93] + "…" if len(title) > 96 else title
        task = TaskDefinition(
            id="assignment", name=title, description=request.message, agent_id=agent.id,
            instructions="Work on this assignment. Report the result and any limitations. "
                         "Never claim an action succeeded without evidence from the available tools.",
        )
        node = WorkflowNodeDefinition(id="work", name=title, node_type=NodeType.TASK,
                                      agent_id=agent.id, task_id=task.id)
        workflow = WorkflowDefinition(
            id=f"desk-{execution_id}", name=f"{name} · {title}", entrypoint=node.id, nodes=[node],
            task_definitions=[task], agent_definitions=[worker], metadata={"created_by": user.id},
        )
        trigger = {"type": "desk_task", "created_by": user.id, "agent_id": agent.id}
        execution = Execution(
            id=execution_id, workflow_id=None, created_by=user.id, runtime_adapter_id="native",
            trigger_type="desk_task", trigger_payload=trigger, input_payload={"assignment": request.message},
            metadata={
                "office_run_title": workflow.name,
                "agent_ids": [agent.id], "trigger": trigger, "workflow_snapshot": workflow.model_dump(mode="json"),
                "execution_lifecycle": build_execution_lifecycle_metadata(trigger=trigger, workflow_metadata=workflow.metadata),
            },
        )
        execution.metadata["runtime_policy"] = resolve_execution_runtime_policy(
            settings=get_settings(), workflow=workflow, execution=execution, include_workflow_member_maxima=True,
        ).model_dump()
        await context.ensure_runtime_adapter_seed_data()
        execution = await context.runtime_registry.get("native").prepare_execution_once(execution)

    # The persisted run ID is the cross-worker duplicate guard. Check the winner
    # before linking or starting it, including when two requests raced.
    if (execution.created_by != user.id or execution.trigger_type != "desk_task"
            or execution.trigger_payload.get("agent_id") != agent_id
            or execution.input_payload.get("assignment") != request.message):
        raise AssignmentConflict("This task request already belongs to a different assignment.")
    turn = await context.agent_chat_repo.append(
        AgentThread(user.id, agent_id), request.message, f"Assigned to {agent.display_name or agent.name}.",
        execution_id=execution.id,
    )
    queued = await context.control_plane.queue_start(execution.id, created_only=True)
    return {"id": turn.id, "agent_id": agent_id, "reply": turn.reply, "execution_id": execution.id,
            "status": queued.status.value}
