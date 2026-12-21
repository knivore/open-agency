"""Per-admin package state shared by backend processes on the same installation."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from packaging.specifiers import SpecifierSet

from .packages import Installed, PackageError, Release


def sources() -> dict[str, str]:
    try:
        value = json.loads(os.getenv("AGENCY_MODULE_SOURCES") or "{}")
    except ValueError:
        return {}
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if isinstance(v, str) and v.startswith(("http://", "https://"))}


def dependencies(package: Release, installed: list[Installed]) -> list[str]:
    active = {p.repository: p.manifest.version for p in installed if p.enabled}
    return [f"{repo} {spec}" for repo, spec in package.manifest.requires.items()
            if repo not in active or active[repo] not in SpecifierSet(spec)]


def _validate(entries: dict[str, Installed]) -> None:
    by_repo = {p.repository: p for p in entries.values()}
    if len(by_repo) != len(entries):
        raise PackageError("A repository cannot change its module ID during an update.")
    if len(entries) > 64:
        raise PackageError("At most 64 modules can be installed.")
    visited = set()

    def visit(repo: str, path: set[str]):
        if repo in path:
            raise PackageError(f"Circular dependency involving {repo}.")
        if repo in visited:
            return
        package = by_repo[repo]
        missing = dependencies(package, list(entries.values()))
        if missing:
            raise PackageError(f"{package.manifest.name} requires enabled modules {', '.join(missing)}.")
        for child in package.manifest.requires:
            visit(child, path | {repo})
        visited.add(repo)

    for item in entries.values():
        if item.enabled:
            visit(item.repository, set())


class Manager:
    def __init__(self, owner: str):
        self.owner = owner
        self.path = Path(os.environ.get("AGENCY_MODULE_DB", ".data/modules.sqlite3"))

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        db.execute("CREATE TABLE IF NOT EXISTS packages (owner TEXT, id TEXT, record TEXT NOT NULL, "
                   "artifact BLOB NOT NULL, PRIMARY KEY(owner, id))")
        return db

    def _entries(self, db) -> dict[str, Installed]:
        rows = db.execute("SELECT id,record FROM packages WHERE owner=? ORDER BY id", (self.owner,))
        return {key: Installed.model_validate_json(record) for key, record in rows}

    def list(self) -> list[Installed]:
        if not self.path.exists():
            return []
        with closing(self._connect()) as db:
            return list(self._entries(db).values())

    def change(self, key: str, revision: str | None, *, package: Release | None = None, data: bytes = b"",
               grants: list[str] | None = None, enabled: bool = True) -> None:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            entries = self._entries(db)
            previous = entries.get(key)
            if (previous.revision if previous else None) != revision:
                raise PackageError("The installed version changed. Refresh and review again.")
            if previous is None and package is None:
                raise PackageError("Module is not installed.")
            if package and previous and package.repository != previous.repository:
                raise PackageError("This module ID belongs to a different repository.")
            if grants is None:
                del entries[key]
                _validate(entries)
                db.execute("DELETE FROM packages WHERE owner=? AND id=?", (self.owner, key))
                return
            entry = package or previous
            if entry is None or entry.manifest.id != key:
                raise PackageError("The package ID must match the module being configured.")
            if not set(grants) <= {op.name for op in entry.manifest.tools}:
                raise PackageError("Unknown tool permission.")
            missing = {op.source for op in entry.manifest.tools if op.name in grants and op.source} - sources().keys()
            if enabled and missing:
                raise PackageError(f"Configure these data sources before granting access — {', '.join(sorted(missing))}.")
            current = Installed(repository=entry.repository, commit=entry.commit, digest=entry.digest,
                                installation_id=(previous.installation_id if previous else None) or uuid4().hex,
                                manifest=entry.manifest, enabled=enabled, grants=sorted(set(grants)), revision=uuid4().hex)
            entries[key] = current
            _validate(entries)
            if package:
                db.execute("INSERT OR REPLACE INTO packages VALUES (?,?,?,?)",
                           (self.owner, key, current.model_dump_json(), data))
            else:
                db.execute("UPDATE packages SET record=? WHERE owner=? AND id=?",
                           (current.model_dump_json(), self.owner, key))

    def load(self, key: str, revision: str) -> tuple[Installed, bytes]:
        with closing(self._connect()) as db:
            row = db.execute("SELECT record,artifact FROM packages WHERE owner=? AND id=?", (self.owner, key)).fetchone()
            if row:
                package = Installed.model_validate_json(row[0])
                if package.enabled and package.revision == revision:
                    return package, row[1]
        raise PackageError("Module permission expired. Rediscover this tool.")
