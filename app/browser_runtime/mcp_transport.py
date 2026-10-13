"""Persistent owner-session MCP transport with concurrent route validation.

The reader services route callbacks while tools are running; a sequential
request/response loop would deadlock during navigation.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable


class BrowserMCPError(RuntimeError):
    pass


class BrowserMCPTransport:
    def __init__(self, process: asyncio.subprocess.Process, validator: Callable[[str], None]):
        self.process = process
        self.validator = validator
        self.pending: dict[int, asyncio.Future] = {}
        self.sequence = 0
        self.write_lock = asyncio.Lock()
        self.callbacks: set[asyncio.Task] = set()
        self.reader = asyncio.create_task(self._read())
        # Drain stderr without retaining potentially sensitive page/config data.
        self.stderr = asyncio.create_task(self._drain_stderr())

    async def _write(self, payload: dict[str, Any]) -> None:
        async with self.write_lock:
            self.process.stdin.write((json.dumps(payload) + "\n").encode())
            await self.process.stdin.drain()

    async def request(self, method: str, params: dict | None = None, *, timeout: float = 60) -> Any:
        self.sequence += 1
        identity = self.sequence
        future = asyncio.get_running_loop().create_future()
        self.pending[identity] = future
        try:
            await self._write({"jsonrpc": "2.0", "id": identity, "method": method, "params": params or {}})
            return await asyncio.wait_for(future, timeout)
        finally:
            self.pending.pop(identity, None)

    async def initialize(self) -> None:
        await self.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                          "clientInfo": {"name": "agency-browser", "version": "1"}})
        await self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    async def tool(self, name: str, arguments: dict, *, timeout: float = 60) -> dict:
        result = await self.request("tools/call", {"name": name, "arguments": arguments}, timeout=timeout)
        if result.get("isError"):
            raise BrowserMCPError(f"Browser MCP tool '{name}' failed")
        return result

    async def _read(self) -> None:
        try:
            while line := await self.process.stdout.readline():
                message = json.loads(line)
                if "method" in message and "id" in message:
                    task = asyncio.create_task(self._callback(message))
                    self.callbacks.add(task)
                    task.add_done_callback(self.callbacks.discard)
                elif "id" in message and (future := self.pending.get(message["id"])) is not None:
                    if future.done():
                        continue
                    if "error" in message:
                        future.set_exception(BrowserMCPError("Browser MCP request failed"))
                    else:
                        future.set_result(message.get("result", {}))
        except (ValueError, OSError):
            pass
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(BrowserMCPError("Browser MCP connection closed"))

    async def _callback(self, message: dict) -> None:
        response = {"jsonrpc": "2.0", "id": message["id"]}
        if message["method"] != "agency/validate-url":
            response["error"] = {"code": -32601, "message": "Unsupported browser callback"}
        else:
            try:
                await asyncio.to_thread(self.validator, str(message.get("params", {}).get("url", "")))
                response["result"] = {"allowed": True}
            except Exception:
                response["result"] = {"allowed": False}
        try:
            await self._write(response)
        except (BrokenPipeError, ConnectionError):
            pass

    async def _drain_stderr(self) -> None:
        while await self.process.stderr.read(65536):
            pass

    async def close(self) -> None:
        if self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        tasks = [self.reader, self.stderr, *self.callbacks]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
