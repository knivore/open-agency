from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import ConversationMessageORM, ConversationORM
from app.db.repositories.domain_sql import SQLConversationMessageRepository, SQLConversationRepository
from app.domain import Conversation, ConversationMessage, ConversationMessageType, ConversationRole
from app.domain.conversations import VOICE_DISPATCH_STATUS
from app.services.conversations.voice_submission import queue_voice_dispatch


class VoiceDispatchRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_sql_claim_prevents_recovery_or_upload_retry_from_starting_twice(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "voice.sqlite3"
            engine = create_async_engine(f"sqlite+aiosqlite:///{database.as_posix()}")
            try:
                async with engine.begin() as connection:
                    tables = [ConversationORM.__table__, ConversationMessageORM.__table__]
                    await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=tables))
                sessions = async_sessionmaker(engine, expire_on_commit=False)
                conversation = await SQLConversationRepository(sessions).create(Conversation())
                messages = SQLConversationMessageRepository(sessions)
                recovery = SQLConversationMessageRepository(sessions)
                origin = queue_voice_dispatch(ConversationMessage(
                    id="voice-input:fixture", conversation_id=conversation.id, role=ConversationRole.USER,
                    message_type=ConversationMessageType.USER_TEXT, plain_text="Read the report.",
                ))
                await messages.create_once(origin)
                await messages.create_once(queue_voice_dispatch(origin.model_copy(update={"id": "unrelated"})))
                self.assertEqual([row.id for row in await recovery.list_queued_voice_dispatches()], [origin.id])

                claims = await asyncio.gather(
                    messages.claim_queued_voice_dispatch(origin),
                    recovery.claim_queued_voice_dispatch(origin),
                )
                self.assertCountEqual(claims, [True, False])
                self.assertEqual((await recovery.get(origin.id)).metadata[VOICE_DISPATCH_STATUS], "started")
                self.assertEqual(await messages.list_queued_voice_dispatches(), [])
                self.assertFalse(await messages.claim_queued_voice_dispatch(origin))
            finally:
                await engine.dispose()
