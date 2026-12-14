from __future__ import annotations

from datetime import datetime, timezone

from app.core.time import ensure_utc
from app.domain import ApiTokenDefinition
from .catalog import InMemoryCatalogRepository


class InMemoryApiTokenRepository(InMemoryCatalogRepository[ApiTokenDefinition]):
    def __init__(self):
        super().__init__(ApiTokenDefinition)

    async def list_by_owner(self, owner_user_id: str) -> list[ApiTokenDefinition]:
        return [token for token in await self.list() if token.owner_user_id == owner_user_id]

    async def find_by_hash(self, token_hash: str) -> ApiTokenDefinition | None:
        for token in await self.list(include_deleted=True):
            if token.token_hash == token_hash:
                return token
        return None

    async def rotate_unexpired_token(
            self, replacement: ApiTokenDefinition, *, expected_hash: str, now: datetime,
    ) -> bool:
        payload = self._items.get(replacement.id)
        if not payload:
            return False
        current = self._deserialize(payload)
        if (current.token_hash != expected_hash or current.revoked_at is not None
                or current.expires_at is None or ensure_utc(current.expires_at) <= now):
            return False
        fields = {"token_hash", "prefix", "last4", "expires_at", "scopes"}
        payload.update(replacement.model_dump(mode="json", include=fields))
        return True

    async def soft_delete(self, item_id: str) -> bool:
        current = await self.get(item_id)
        if current is None:
            return False
        await self.update(item_id, {"revoked_at": datetime.now(timezone.utc).isoformat()})
        return True
