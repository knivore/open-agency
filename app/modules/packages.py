"""Pinned GitHub packages. Never import a repository into the Agency process."""

from __future__ import annotations

import hashlib
import re
from typing import Annotated, Literal
from urllib.parse import quote

import httpx
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


class PackageError(ValueError):
    pass


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


Key = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,22}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Repo = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]{0,38}/[a-z0-9_-][a-z0-9_.-]{0,99}$")]


class Operation(Contract):
    name: Key
    description: str = Field(min_length=1, max_length=240)
    arguments: dict[Key, Literal["string", "integer", "number", "boolean"]] = Field(default_factory=dict, max_length=16)
    source: Key | None = None


class Manifest(Contract):
    schema_version: Literal[1]
    id: Key
    name: str = Field(min_length=1, max_length=64)
    version: str = Field(pattern=r"^(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})$")
    requires: dict[Repo, Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=dict, max_length=16)
    wasm_sha256: Digest | None = None
    local_pack: bool = False
    tools: list[Operation] = Field(min_length=1, max_length=24)

    @model_validator(mode="after")
    def validate_package(self):
        if len({op.name for op in self.tools}) != len(self.tools):
            raise ValueError("Tool names must be unique.")
        if self.local_pack:
            if self.wasm_sha256 or any(op.source for op in self.tools):
                raise ValueError("A local pack cannot mix execution providers.")
        elif not self.wasm_sha256 and any(not op.source or op.arguments for op in self.tools):
            raise ValueError("A tool without module.wasm must read a named source and take no arguments.")
        try:
            for requirement in self.requires.values():
                SpecifierSet(requirement)
        except InvalidSpecifier as exc:
            raise ValueError("Invalid dependency version constraint.") from exc
        return self


class Release(Contract):
    repository: Repo | Annotated[str, Field(pattern=r"^@local/[a-z][a-z0-9_]{0,22}$")]
    commit: str | None = Field(pattern=r"^[a-f0-9]{40}$")
    digest: Digest
    manifest: Manifest


class Installed(Release):
    installation_id: str | None = None
    enabled: bool
    grants: list[Key]
    revision: str


def repository_name(url: str) -> str:
    match = re.fullmatch(r"https://github\.com/([a-z0-9][a-z0-9-]{0,38}/[a-z0-9_-][a-z0-9_.-]{0,99})/?",
                         url.strip().lower())
    if not match:
        raise PackageError("Enter a public https://github.com/owner/repository URL.")
    return match[1].removesuffix(".git")


async def _fetch(url: str, limit: int, *, accept: str = "application/octet-stream") -> bytes:
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", url, headers={"Accept": accept, "Accept-Encoding": "identity"}) as response:
                if response.status_code != 200:
                    raise PackageError(f"GitHub returned {response.status_code} for {url.split('/')[-1]}. "
                                       "Check the public repository, revision, files and API rate limit.")
                data = bytearray()
                async for chunk in response.aiter_raw():
                    data.extend(chunk)
                    if len(data) > limit:
                        raise PackageError("Module file exceeds the size limit.")
                return bytes(data)
    except httpx.HTTPError as exc:
        raise PackageError("Unable to reach GitHub.") from exc


async def release(repository: str, ref: str) -> Release:
    ref = ref or "HEAD"
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_./-]{0,127}", ref) or ".." in ref:
        raise PackageError("Invalid GitHub revision.")
    commit = ref
    if not re.fullmatch("[0-9a-f]{40}", ref):
        raw = await _fetch(f"https://api.github.com/repos/{repository}/commits/{quote(ref, safe='')}",
                           128, accept="application/vnd.github.sha")
        commit = raw.decode("ascii", "replace").strip()
        if not re.fullmatch("[0-9a-f]{40}", commit):
            raise PackageError("GitHub did not return a commit SHA.")
    data = await _fetch(f"https://raw.githubusercontent.com/{repository}/{commit}/agency-module.json", 65536)
    try:
        manifest = Manifest.model_validate_json(data)
        if manifest.local_pack:
            raise PackageError("GitHub manifests cannot select local Python handlers.")
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        field = ".".join(map(str, error["loc"]))
        raise PackageError(f"Invalid agency-module.json {field} — {error['msg']}") from exc
    return Release(repository=repository, commit=commit, manifest=manifest, digest=hashlib.sha256(data).hexdigest())


async def artifact(package: Release) -> bytes:
    if not package.manifest.wasm_sha256:
        return b""
    url = f"https://raw.githubusercontent.com/{package.repository}/{package.commit}/module.wasm"
    data = await _fetch(url, 2 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != package.manifest.wasm_sha256:
        raise PackageError("module.wasm does not match the reviewed SHA-256.")
    return data
