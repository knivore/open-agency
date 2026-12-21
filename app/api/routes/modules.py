"""Static management console and authenticated, per-admin package lifecycle."""

import asyncio
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user
from app.modules import local_packs, packages
from app.modules.manager import Manager, dependencies, sources
from app.modules.packages import Contract, Digest, Key, PackageError
from app.modules.runtime import wasm

WEB = Path(__file__).resolve().parents[2] / "web" / "modules"
ASSETS = {"/module-manager": "index.html", "/module-manager/style.css": "style.css",
          "/module-manager/main.js": "main.js"}


class Preview(Contract):
    url: str = Field(max_length=200)
    ref: str = Field(default="", max_length=128)


class Install(Contract):
    url: str = Field(max_length=200)
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    digest: Digest
    revision: str | None = None
    grants: list[Key] = Field(max_length=24)


class Edit(Contract):
    revision: str
    enabled: bool
    grants: list[Key] = Field(max_length=24)


class LocalInstall(Contract):
    digest: Digest
    revision: str | None = None
    grants: list[Key] = Field(max_length=24)


async def _download_url(url: str, ref: str, digest: str | None = None):
    try:
        async with asyncio.timeout(35):
            package = await packages.release(packages.repository_name(url), ref)
            if digest and digest != package.digest:
                raise PackageError("Manifest changed. Review this package again.")
            data = await packages.artifact(package) if digest else b""
            if data:
                await asyncio.to_thread(wasm, package.manifest, data)
            return package, data
    except PackageError as exc:
        raise HTTPException(422, str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(504, "GitHub download timed out.") from exc


def create_modules_router(context: ApiContext | None = None):
    router = APIRouter(tags=["Module Manager"])

    async def page(request: Request):
        return FileResponse(WEB / ASSETS[request.url.path.rstrip("/")], headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                                       "object-src 'none'; form-action 'self'",
        })

    for path in ASSETS:
        router.add_api_route(path, page, methods=["GET"], include_in_schema=False)

    async def manager(request: Request):
        user = await resolve_current_user(request, context or get_default_api_context(),
                                          required_scopes=["integrations:write"])
        if (user.status.value != "active" or "admin" not in user.roles
                or not getattr(request.state, "authenticated_api_token", None)):
            raise HTTPException(403, "An administrator bearer token with integrations:write is required.")
        return Manager(user.id)

    async def change(store, key, action, **kwargs):
        try:
            await asyncio.to_thread(store.change, key, **kwargs)
        except PackageError as exc:
            raise HTTPException(409, str(exc)) from exc
        (context or get_default_api_context()).runtime_operations.record_action(
            f"module.{action}", owner_user_id=store.owner, module_id=key,
            grants=kwargs.get("grants"), enabled=kwargs.get("enabled"), commit=getattr(kwargs.get("package"), "commit", None))
        return {"ok": True}

    @router.get("/modules")
    async def catalog(store: Manager = Depends(manager)):
        releases, setup = local_packs.catalog(store.owner)
        return {"modules": await asyncio.to_thread(store.list), "sources": sorted(sources()),
                "local": list(releases.values()), "setup": setup}

    @router.post("/modules/local/{key}")
    async def install_local(key: Key, body: LocalInstall, store: Manager = Depends(manager)):
        releases, _ = local_packs.catalog(store.owner)
        package = releases.get(key)
        if not package or package.digest != body.digest:
            raise HTTPException(409, "The deployed pack changed or is unavailable. Refresh and review again.")
        return await change(store, key, "install", package=package, revision=body.revision,
                            grants=body.grants, enabled=True)

    @router.post("/modules/preview")
    async def preview(body: Preview, store: Manager = Depends(manager)):
        package, _ = await _download_url(body.url, body.ref)
        installed = await asyncio.to_thread(store.list)
        previous = next((p for p in installed if p.manifest.id == package.manifest.id), None)
        return {**package.model_dump(), "revision": previous.revision if previous else None,
                "missing": dependencies(package, installed)}

    @router.post("/modules")
    async def install(body: Install, store: Manager = Depends(manager)):
        package, data = await _download_url(body.url, body.commit, body.digest)
        return await change(store, package.manifest.id, "install", package=package, data=data,
                            revision=body.revision, grants=body.grants, enabled=True)

    @router.patch("/modules/{key}")
    async def edit(key: Key, body: Edit, store: Manager = Depends(manager)):
        return await change(store, key, "configure", **body.model_dump())

    @router.delete("/modules/{key}")
    async def remove(key: Key, revision: str, store: Manager = Depends(manager)):
        return await change(store, key, "remove", revision=revision)

    return router
