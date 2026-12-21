"""Dynamic, owner-specific main agent grants. No global tool records or host imports."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import threading
from pathlib import Path

import httpx
from jsonschema import validate

from app.domain import ToolDefinition, ToolType
from app.domain.tools import SecuritySettings, ToolImplementationReference
from .manager import Manager, sources
from .local_packs import current
from .registry import optional_module_service_ref
from .packages import Installed, Manifest, PackageError

TARGET = "agency.system.managed_module"
_workers = threading.BoundedSemaphore(4)
logger = logging.getLogger(__name__)


def wasm(manifest: Manifest, data: bytes, tool: str | None = None, payload=None):
    if hashlib.sha256(data).hexdigest() != manifest.wasm_sha256:
        raise PackageError("Module artifact integrity check failed.")
    node = shutil.which("node")
    if not node:
        raise PackageError("Install Node.js to use WebAssembly modules.")
    request = {"binary": base64.b64encode(data).decode("ascii"),
               "names": [op.name for op in manifest.tools], "tool": tool, "input": payload}
    if not _workers.acquire(blocking=False):
        raise PackageError("Module workers are busy. Try again.")
    try:
        result = subprocess.run(
            [node, "--max-old-space-size=64", "--wasm-max-mem-pages=128", "--wasm-max-table-size=4096",
             "--wasm-num-compilation-tasks=1", str(Path(__file__).with_name("worker.cjs").resolve())],
            env={key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ},
            input=json.dumps(request, allow_nan=False).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=4, check=True,
        )
        if tool:
            return _object(result.stdout)
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        raise PackageError("WebAssembly module failed. Check exports, buffer size, execution time and JSON.") from exc
    finally:
        _workers.release()


def _object(data: bytes):
    try:
        obj = json.loads(data)
        if isinstance(obj, dict):
            json.dumps(obj, allow_nan=False)
            return obj
    except (ValueError, RecursionError):
        pass
    raise PackageError("Module data must be a JSON object.")


async def _snapshot(name: str):
    # Only the operator defines an exact URL. Neither package nor model supplies
    # paths, headers, redirects or arguments to this request.
    url = sources().get(name)
    if not url:
        raise PackageError("Data source unavailable.")
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            async with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                buf = bytearray()
                async for chunk in response.aiter_raw():
                    buf.extend(chunk)
                    if len(buf) > 65536:
                        raise PackageError("Data source response exceeded 64 KiB.")
                return _object(buf)
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError):
        raise PackageError("Cannot read the configured data source.") from None


def definitions(package: Installed, owner: str) -> list[ToolDefinition]:
    manifest = package.manifest
    if manifest.local_pack and not current(package, owner):
        return []
    return [ToolDefinition(
        id=f"module.{manifest.id}.{op.name}", name=f"module_{len(manifest.id)}_{manifest.id}_{op.name}",
        display_name=f"{manifest.name} · {op.name}", description=op.description,
        tool_type=ToolType.WORKFLOW_TOOL,
        input_schema={"type": "object", "properties": {k: {"type": v} for k, v in op.arguments.items()},
                      "required": list(op.arguments), "additionalProperties": False},
        implementation=ToolImplementationReference(implementation_type="workflow_tool", target=TARGET,
                                                    config={"revision": package.revision}),
        security=SecuritySettings(read_only=True, redaction_enabled=True), tags=["managed-module"],
    ) for op in manifest.tools if package.enabled and op.name in package.grants and
        (not op.source or op.source in sources())]


async def discover(owner: str | None) -> list[ToolDefinition]:
    if not owner:
        return []
    try:
        packages = await asyncio.to_thread(Manager(owner).list)
        return [tool for package in packages for tool in definitions(package, owner)]
    except (sqlite3.Error, OSError, ValueError):
        logger.exception("Module catalog unavailable")
        return []


async def execute(tool: ToolDefinition, arguments: dict, owner: str):
    prefix, key, name = tool.id.split(".")
    package, data = await asyncio.to_thread(Manager(owner).load, key, tool.implementation.config.get("revision"))
    if prefix != "module" or tool not in definitions(package, owner):
        raise PackageError("Tool is not granted.")
    validate(arguments, tool.input_schema)
    op = next(op for op in package.manifest.tools if op.name == name)
    payload = {"arguments": arguments}
    if len(json.dumps(payload, allow_nan=False).encode()) > 65536:
        raise PackageError("Tool arguments exceed 64 KiB.")
    if op.source:
        payload["source"] = await _snapshot(op.source)
    if package.manifest.local_pack:
        handler = optional_module_service_ref(key, "managed_read")
        if not handler:
            raise PackageError("Local module unavailable.")
        result = await handler(owner, package.installation_id, name, arguments)
    elif package.manifest.wasm_sha256:
        result = await asyncio.to_thread(wasm, package.manifest, data, name, payload)
    else:
        result = payload["source"]
    # Do not release a result if access changed while the operation was running.
    await asyncio.to_thread(Manager(owner).load, key, package.revision)
    return {"status": "ok", "result": result}
