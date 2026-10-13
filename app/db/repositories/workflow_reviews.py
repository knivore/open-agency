"""Atomic queue claims with fenced completion for SQL and test contexts."""
from datetime import timedelta
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.exc import IntegrityError
from uuid import uuid4

from app.core.time import ensure_utc, utc_now
from app.db.models.workflow_reviews import WorkflowReviewJobORM
from app.domain.workflow_reviews import WorkflowReviewJob


def _domain(row):
    return WorkflowReviewJob.model_validate({key: getattr(row, key) for key in WorkflowReviewJob.model_fields})


class SQLWorkflowReviewRepository:
    def __init__(self, session_factory):
        self.session_factory = session_factory

    async def enqueue(self, job):
        async with self.session_factory() as session:
            session.add(WorkflowReviewJobORM(**job.model_dump()))
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                existing = await session.scalar(select(WorkflowReviewJobORM).where(
                    WorkflowReviewJobORM.source_event_id == job.source_event_id))
                if existing is None:
                    raise
                return _domain(existing)
            return job

    async def list(self, workflow_id=None):
        async with self.session_factory() as session:
            query = select(WorkflowReviewJobORM).order_by(WorkflowReviewJobORM.created_at)
            if workflow_id:
                query = query.where(WorkflowReviewJobORM.workflow_id == workflow_id)
            return [_domain(row) for row in (await session.scalars(query)).all()]

    async def retry(self, job_id):
        async with self.session_factory() as session:
            result = await session.execute(update(WorkflowReviewJobORM).where(
                WorkflowReviewJobORM.id == job_id,
                WorkflowReviewJobORM.status.in_(["dead_letter", "needs_review"])).values(
                status="queued", attempts=0, error=None, available_at=utc_now()))
            await session.commit()
            return result.rowcount == 1

    async def claim(self, lease_seconds=300):
        now = utc_now()
        due = or_(
            and_(WorkflowReviewJobORM.status == "queued", WorkflowReviewJobORM.available_at <= now),
            and_(WorkflowReviewJobORM.status == "running", WorkflowReviewJobORM.lease_until <= now),
        )
        async with self.session_factory() as session:
            candidate = await session.scalar(select(WorkflowReviewJobORM.id).where(due)
                                             .order_by(case(
                (WorkflowReviewJobORM.source_kind.in_(
                    ["workflow.feedback.received", "outbound_webhook.failed", "monitor.finding.created"]), 0),
                (WorkflowReviewJobORM.source_kind == "execution.failed", 1), else_=2),
                WorkflowReviewJobORM.created_at.desc()).limit(1))
            if candidate is None:
                return None
            token = str(uuid4())
            result = await session.execute(update(WorkflowReviewJobORM).where(
                WorkflowReviewJobORM.id == candidate, due).values(status="running", lease_token=token,
                                                                  lease_until=now + timedelta(seconds=lease_seconds),
                                                                  attempts=WorkflowReviewJobORM.attempts + 1))
            await session.commit()
            if result.rowcount != 1:
                return None
            return _domain(await session.get(WorkflowReviewJobORM, candidate))

    async def finish(self, job, **patch):
        async with self.session_factory() as session:
            result = await session.execute(update(WorkflowReviewJobORM).where(
                WorkflowReviewJobORM.id == job.id, WorkflowReviewJobORM.lease_token == job.lease_token,
                WorkflowReviewJobORM.status == "running").values(**patch, lease_token=None, lease_until=None))
            await session.commit()
            return result.rowcount == 1


class InMemoryWorkflowReviewRepository:
    def __init__(self):
        self.jobs = {}

    async def enqueue(self, job):
        for existing in self.jobs.values():
            if existing.source_event_id == job.source_event_id:
                return existing.model_copy(deep=True)
        self.jobs[job.id] = job.model_copy(deep=True)
        return job

    async def list(self, workflow_id=None):
        return [job.model_copy(deep=True) for job in self.jobs.values()
                if workflow_id is None or job.workflow_id == workflow_id]

    async def retry(self, job_id):
        job = self.jobs.get(job_id)
        if job is None or job.status not in {"dead_letter", "needs_review"}:
            return False
        self.jobs[job_id] = job.model_copy(update={"status": "queued", "attempts": 0,
                                                   "error": None, "available_at": utc_now()})
        return True

    async def claim(self, lease_seconds=300):
        now = utc_now()

        def priority(item):
            severity = 0 if item.source_kind in {"workflow.feedback.received", "outbound_webhook.failed",
                                                 "monitor.finding.created"} else (
                1 if item.source_kind == "execution.failed" else 2)
            return severity, -ensure_utc(item.created_at).timestamp()

        for job in sorted(self.jobs.values(), key=priority):
            if ((job.status == "queued" and ensure_utc(job.available_at) <= now)
                    or (job.status == "running" and job.lease_until and ensure_utc(job.lease_until) <= now)):
                job.status = "running"
                job.attempts += 1
                job.lease_token = str(uuid4())
                job.lease_until = now + timedelta(seconds=lease_seconds)
                return job.model_copy(deep=True)
        return None

    async def finish(self, job, **patch):
        existing = self.jobs[job.id]
        if existing.status != "running" or existing.lease_token != job.lease_token:
            return False
        self.jobs[job.id] = existing.model_copy(update={**patch, "lease_token": None, "lease_until": None})
        return True
