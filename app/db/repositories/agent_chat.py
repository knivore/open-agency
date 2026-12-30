"""Owner-scoped desk history, newest turns first for cursor paging and model context."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.models import AgentChatTurnORM, ExecutionORM


TERMINAL = ("completed", "failed", "cancelled")


@dataclass(frozen=True)
class AgentThread:
    owner_id: str
    agent_id: str
    workflow_id: str | None = None


@dataclass(frozen=True)
class ChatTurn:
    id: int
    message: str
    reply: str
    execution_id: str | None = None
    execution_status: str | None = None


class SQLAgentChatRepository:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def recent(self, thread: AgentThread, *, limit: int, before: int | None = None) -> list[ChatTurn]:
        turn = AgentChatTurnORM
        query = select(turn.id, turn.message, turn.reply, turn.execution_id).where(
            turn.owner_id == thread.owner_id,
            turn.agent_id == thread.agent_id,
            turn.workflow_id == thread.workflow_id,
        )
        if before is not None:
            query = query.where(turn.id < before)
        async with self.session_factory() as session:
            rows = await session.execute(query.order_by(turn.id.desc()).limit(limit))
            return [ChatTurn(*row) for row in rows]

    async def task_results(self, thread: AgentThread, ids: set[str]) -> dict[str, tuple[str, object]]:
        # Fetch only final answers for this page. Full executions also contain private
        # intermediate tool data, workflow snapshots and potentially large logs.
        run = ExecutionORM
        query = select(run.id, run.status, run.output_json["final_output"]).where(
            run.id.in_(ids), run.created_by == thread.owner_id, run.trigger_type == "desk_task",
            run.workflow_id.is_(None), run.status.in_(TERMINAL),
            run.trigger_payload_json["payload"]["agent_id"].as_string() == thread.agent_id,
        )
        async with self.session_factory() as session:
            rows = await session.execute(query)
            return {key: (status, answer) for key, status, answer in rows}

    async def append(self, thread: AgentThread, message: str, reply: str, *, execution_id: str | None = None) -> ChatTurn:
        try:
            async with self.session_factory.begin() as session:
                row = AgentChatTurnORM(owner_id=thread.owner_id, agent_id=thread.agent_id, execution_id=execution_id,
                                       workflow_id=thread.workflow_id, message=message, reply=reply)
                session.add(row)
                await session.flush()
                return ChatTurn(row.id, message, reply, execution_id)
        except IntegrityError:
            if not execution_id:
                raise
            # A retry after a lost response may already have saved its run link.
            async with self.session_factory() as session:
                turn = AgentChatTurnORM
                existing = await session.scalar(select(turn).where(
                    turn.execution_id == execution_id, turn.owner_id == thread.owner_id,
                    turn.agent_id == thread.agent_id, turn.workflow_id == thread.workflow_id,
                ))
                if existing is None:
                    raise
                return ChatTurn(existing.id, existing.message, existing.reply, execution_id)


class InMemoryAgentChatRepository:
    def __init__(self, execution_store=None):
        self.execution_store = execution_store
        self.threads: dict[AgentThread, list[ChatTurn]] = {}

    async def task_results(self, thread: AgentThread, ids: set[str]) -> dict[str, tuple[str, object]]:
        results = {}
        if self.execution_store is None:
            return results
        for key in ids:
            run = await self.execution_store.get_execution(key)
            if (run and run.created_by == thread.owner_id and run.trigger_type == "desk_task"
                    and run.workflow_id is None and run.status.value in TERMINAL
                    and run.trigger_payload.get("agent_id") == thread.agent_id):
                results[key] = (run.status.value, (run.output_payload or {}).get("final_output"))
        return results

    async def recent(self, thread: AgentThread, *, limit: int, before: int | None = None) -> list[ChatTurn]:
        turns = self.threads.get(thread, [])
        return [turn for turn in reversed(turns) if before is None or turn.id < before][:limit]

    async def append(self, thread: AgentThread, message: str, reply: str, *, execution_id: str | None = None) -> ChatTurn:
        turns = self.threads.setdefault(thread, [])
        if execution_id:
            for existing in turns:
                if existing.execution_id == execution_id:
                    return existing
        turn = ChatTurn(len(turns) + 1, message, reply, execution_id)
        turns.append(turn)
        return turn
