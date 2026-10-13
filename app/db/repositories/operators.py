"""Atomic operator persistence; stale setup edits require a fresh read."""
from sqlalchemy import select, update

from app.db.models.operators import OperatorORM
from app.domain.operators import OperatorRecord


class OperatorRevisionConflict(ValueError):
    pass


class SQLOperatorRepository:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def create(self, item: OperatorRecord) -> OperatorRecord:
        async with self.session_factory() as session:
            session.add(OperatorORM(id=item.id, workspace_id=item.operator.workspace_id,
                                    owner_actor_id=item.operator.created_by_actor_id, revision=item.revision,
                                    payload=item.model_dump(mode="json")))
            await session.commit()
        return item.model_copy(deep=True)

    async def get(self, item_id: str) -> OperatorRecord | None:
        async with self.session_factory() as session:
            row = await session.get(OperatorORM, item_id)
            return OperatorRecord.model_validate(row.payload) if row else None

    async def list(self) -> list[OperatorRecord]:
        async with self.session_factory() as session:
            rows = (await session.scalars(select(OperatorORM))).all()
            return [OperatorRecord.model_validate(row.payload) for row in rows]

    async def save(self, item: OperatorRecord) -> OperatorRecord:
        saved = item.model_copy(deep=True, update={"revision": item.revision + 1})
        async with self.session_factory() as session:
            result = await session.execute(update(OperatorORM).where(
                OperatorORM.id == item.id, OperatorORM.revision == item.revision,
                OperatorORM.workspace_id == item.operator.workspace_id,
                OperatorORM.owner_actor_id == item.operator.created_by_actor_id,
            ).values(revision=saved.revision, payload=saved.model_dump(mode="json")))
            if result.rowcount != 1:
                raise OperatorRevisionConflict("Operator changed; reload before applying this edit")
            await session.commit()
        return saved
