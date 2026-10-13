"""Microsoft Playwright MCP behind the stable Agency browser/session boundary.

Only fixed Agency code templates reach the internal run-code tool. Raw MCP code,
file tools and connection configuration are never granted to model callers.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from .base import EngineUnavailableError, EngineNavigationError
from .patchright import _safe_headers
from ..challenges import classify_challenge
from ..contracts import ActionRequest, BrowserOptions
from ..extraction import extract_document
from ..mcp_transport import BrowserMCPTransport, BrowserMCPError
from ..security import validate_browser_url


def context_settings(options: BrowserOptions, *, runtime_dir: Path, proxy=None) -> dict:
    """Map every existing context setting; orchestration limits stay in Agency."""
    context = {
        "locale": options.locale or "en-US", "timezoneId": options.timezone_id or "UTC",
        "viewport": {"width": options.viewport_width, "height": options.viewport_height},
        "deviceScaleFactor": options.device_scale_factor, "isMobile": options.mobile,
        "hasTouch": options.mobile, "extraHTTPHeaders": _safe_headers(options.extra_http_headers),
        "acceptDownloads": False, "serviceWorkers": "block",
        "ignoreHTTPSErrors": os.getenv("BROWSER_IGNORE_HTTPS_ERRORS", "false").lower() in {"true", "1", "yes"},
    }
    for key, value in (("userAgent", options.user_agent), ("storageState", options.storage_state),
                       ("httpCredentials", options.http_credentials)):
        if value is not None:
            context[key] = value
    if options.record_video:
        context["recordVideo"] = {"dir": str(runtime_dir / "video")}
    launch = {"headless": options.headless, "args": ["--disable-dev-shm-usage", "--disable-background-networking"]}
    if proxy:
        launch["proxy"] = proxy.playwright_options()
    return {"launch": launch, "context": context, "traceMode": options.trace_mode,
            "tracePath": str(runtime_dir / "trace.zip"), "outputDir": str(runtime_dir / "mcp-output")}


@dataclass
class PlaywrightMCPSession:
    transport: BrowserMCPTransport
    runtime_dir: Path
    engine: str = "playwright-mcp"
    page: Any = field(default_factory=lambda: SimpleNamespace(url="about:blank"))
    closed: bool = False
    crashed: bool = False
    failed: bool = False
    trace_mode: str = "off"
    last_status: int | None = None
    last_headers: dict = field(default_factory=dict)
    artifact_sink: Callable | None = None
    on_close: Callable | None = None
    secrets: list[str] = field(default_factory=list, repr=False)

    async def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            await self.transport.request("agency/close", {"failed": self.failed}, timeout=5)
        except Exception:
            pass
        finally:
            await self.transport.close()
            try:
                artifacts = {}
                for path in self.runtime_dir.rglob("*"):
                    if path.suffix == ".zip" and self.trace_mode == "retain-on-failure" and not self.failed:
                        continue
                    if path.is_file() and path.suffix in {".zip", ".webm"} and path.stat().st_size <= 10 * 1024 * 1024:
                        artifacts[path.name] = path.read_bytes()
                if artifacts and self.artifact_sink:
                    self.artifact_sink(artifacts)
            finally:
                shutil.rmtree(self.runtime_dir, ignore_errors=True)
                if self.on_close:
                    self.on_close()


class PlaywrightMCPAdapter:
    name = "playwright-mcp"
    interactive = True

    def __init__(self, *, runtime_root=None):
        self.runtime_root = Path(runtime_root or "/tmp/agency-browser-runtime/engines")
        self.bridge = Path(os.getenv("BROWSER_PLAYWRIGHT_MCP_BRIDGE", "/opt/agency-browser-mcp/bridge.mjs"))
        self.active: dict[int, PlaywrightMCPSession] = {}

    async def start(self, *, options, proxy, allowed_hosts):
        if not self.bridge.is_file():
            raise EngineUnavailableError("Playwright MCP bridge is not installed; rebuild the browser runtime image")
        self.runtime_root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.runtime_root).free < int(
                os.getenv("BROWSER_RUNTIME_MIN_FREE_BYTES", str(256 * 1024 * 1024))):
            raise EngineUnavailableError("Browser runtime has insufficient free disk space")
        directory = Path(tempfile.mkdtemp(prefix="playwright-mcp-", dir=self.runtime_root))
        config = directory / "context.json"
        # This transient owner-session file contains authentication state. Never
        # emit it as an artifact or forward ambient Agency credentials to Node.
        config.write_text(json.dumps(context_settings(options, runtime_dir=directory, proxy=proxy)), encoding="utf-8")
        config.chmod(0o600)
        process = None
        transport = None
        try:
            env = {key: value for key, value in os.environ.items() if key in {
                "PATH", "HOME", "TEMP", "TMP", "SYSTEMROOT", "SystemRoot", "PLAYWRIGHT_BROWSERS_PATH", "DISPLAY"}}
            process = await asyncio.create_subprocess_exec(os.getenv("BROWSER_PLAYWRIGHT_MCP_NODE", "node"),
                                                           str(self.bridge), str(config), stdin=asyncio.subprocess.PIPE,
                                                           stdout=asyncio.subprocess.PIPE,
                                                           stderr=asyncio.subprocess.PIPE, env=env,
                                                           limit=8 * 1024 * 1024, cwd=directory)
            transport = BrowserMCPTransport(process, lambda url: validate_browser_url(url, allowed_hosts))
            await transport.initialize()
            secret_values = []
            state = options.storage_state or {}
            secret_values.extend(str(item.get("value", "")) for item in state.get("cookies", []))
            for origin in state.get("origins", []):
                secret_values.extend(str(item.get("value", "")) for item in origin.get("localStorage", []))
            secret_values.extend((options.http_credentials or {}).values())
            secret_values.extend(value for key, value in options.extra_http_headers.items()
                                 if re.search(r"(?i)auth|cookie|token|secret|key", key))
            if proxy:
                secret_values.extend(value for value in (proxy.username, proxy.password) if value)
            session = PlaywrightMCPSession(transport, directory, trace_mode=options.trace_mode,
                                           secrets=[value for value in secret_values if len(value) >= 3])
            transport.reader.add_done_callback(lambda _: setattr(session, "crashed", not session.closed))
            self.active[id(session)] = session
            session.on_close = lambda: self.active.pop(id(session), None)
            return session
        except Exception:
            if transport:
                await transport.close()
            elif process and process.returncode is None:
                process.kill()
                await process.wait()
            shutil.rmtree(directory, ignore_errors=True)
            raise

    async def _run(self, session, body, data=None, *, timeout=60):
        # JSON-as-data prevents quoted text/selectors/URLs becoming executable
        # JavaScript. `body` is supplied only by fixed internal implementations.
        code = "async (page) => { const data = JSON.parse(" + json.dumps(json.dumps(data or {})) + "); " + body + " }"
        try:
            result = await session.transport.tool("browser_run_code_unsafe", {"code": code}, timeout=timeout)
            for item in result.get("content", []):
                if item.get("type") == "text" and "### Result\n" in item.get("text", ""):
                    text = item["text"].split("### Result\n", 1)[1].lstrip()
                    return json.JSONDecoder().raw_decode(text)[0]
            raise BrowserMCPError("Browser MCP returned no structured operation result")
        except Exception:
            session.failed = True
            raise

    async def _inspect(self, session):
        result = await self._run(session,
                                 "return {html: await page.content(), body: await page.locator('body').innerText(), title: await page.title(), final_url: page.url()};")
        session.page.url = result["final_url"]
        state = await session.transport.request("agency/state")
        session.last_status = state.get("lastStatus")
        session.last_headers = state.get("lastHeaders") or {}
        return result

    async def navigate(self, session, url, *, timeout_ms):
        try:
            await self._run(session,
                            "const response = await page.goto(data.url, {waitUntil:'domcontentloaded',timeout:data.timeout}); return {status:response?.status()};",
                            {"url": url, "timeout": timeout_ms}, timeout=timeout_ms / 1000 + 5)
            data = await self._inspect(session)
            return {"requested_url": url, "final_url": data["final_url"], "title": data["title"],
                    "http_status": session.last_status}
        except Exception as exc:
            session.failed = True
            raise EngineNavigationError("Playwright MCP navigation failed",
                                        diagnostics={"error_type": type(exc).__name__,
                                                     "final_url": session.page.url}) from exc

    async def extract(self, session, *, mode, max_chars):
        data = await self._inspect(session)
        return extract_document(data["html"], final_url=data["final_url"], mode=mode, max_chars=max_chars)

    async def challenge(self, session, *, http_status=None):
        data = await self._inspect(session)
        return classify_challenge(title=data["title"], body_text=data["body"], html=data["html"],
                                  final_url=data["final_url"], http_status=http_status or session.last_status,
                                  engine=self.name, response_headers=session.last_headers)

    async def recover_challenge(self, session, *, budget_ms=8000):
        return await self._run(session,
                               "for (const frame of page.frames()) { const box=frame.getByRole('checkbox').first(); if(await box.count() && await box.isVisible()){await box.click({timeout:2000}); return true;} } return false;")

    async def storage_state(self, session):
        return await self._run(session, "return await page.context().storageState();")

    async def action(self, session, request: ActionRequest):
        try:
            return await self._action(session, request)
        except Exception:
            session.failed = True
            raise

    async def _action(self, session, request: ActionRequest):
        if request.action in {"snapshot", "console", "network"}:
            tool, args = \
            {"snapshot": ("browser_snapshot", {}), "console": ("browser_console_messages", {"level": "info"}),
             "network": ("browser_network_requests", {"static": False})}[request.action]
            result = await session.transport.tool(tool, args)
            text = "\n".join(item.get("text", "") for item in result.get("content", []) if item.get("type") == "text")
            # Avoid leaking raw diagnostic headers/bodies through this tool.
            from ..events import redact
            for secret in session.secrets:
                text = text.replace(secret, "[REDACTED]")
            if request.action == "network":
                text = re.sub(r"(https?://[^\s?]+)\?[^\s]+", r"\1?[REDACTED]", text)
            return {"diagnostic": request.action, "content": redact(text[:100000]), "final_url": session.page.url}
        if request.target and request.action in {"click", "type", "select"}:
            # Snapshot references use Microsoft's native locator resolver; the
            # legacy description/sequence paths below remain backward compatible.
            args = {"target": request.target, "element": request.instruction or request.target}
            if request.action == "type":
                args.update(text=request.value if request.value is not None else request.instruction or "",
                            submit=False)
                tool = "browser_type"
            elif request.action == "select":
                args["values"] = [request.value or request.instruction or ""]
                tool = "browser_select_option"
            else:
                tool = "browser_click"
            before = await self._run(session, "return page.context().pages().length;")
            await session.transport.tool(tool, args)
            after = await self._run(session, "return page.context().pages().length;")
            if after > before:
                await session.transport.tool("browser_tabs", {"action": "select", "index": after - 1})
                await self._run(session,
                                "for(const other of page.context().pages()) if(other!==page) await other.close(); return true;")
            current = await self._inspect(session)
            return {"message": "Browser action completed.", "final_url": current["final_url"]}
        data = request.model_dump()
        hint = re.findall(r"['\"]([^'\"]+)['\"]", request.instruction or "")
        data["hint"] = hint[-1] if hint else (request.instruction or "").strip()
        body = r"""
if(data.action === 'screenshot') return {screenshot_base64:(await page.screenshot({type:'png',fullPage:data.full_page})).toString('base64'),final_url:page.url()};
if(data.action === 'verify') { const text=await page.locator('body').innerText(); const found=text.toLowerCase().includes((data.instruction || data.value || '').toLowerCase()); return {found,score:found?100:0,final_url:page.url()}; }
if(data.action === 'key_press') { await page.keyboard.press(data.key); return {message:'Key pressed.', final_url:page.url()}; }
if(data.action === 'mouse_click') { await page.mouse.click(data.x,data.y); return {message:'Coordinates clicked.',final_url:page.url()}; }
if(data.action === 'scroll') { const m=(data.scroll_direction||'down 1').match(/(up|down)\s*(\d+)?/i); const steps=Math.min(20,Number(m?.[2]||1)); await page.mouse.wheel(0,(m?.[1]?.toLowerCase()==='up'?-800:800)*steps); return {message:'Scrolled.',final_url:page.url()}; }
const name = new RegExp(data.hint.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'i');
let locator;
if(data.sequence_number !== null) locator=page.locator('[data-element-id="'+data.sequence_number+'"]');
else if(data.action==='select') locator=page.getByLabel(name).or(page.locator('select'));
else if(data.action==='type') locator=page.getByLabel(name).or(page.locator('input,textarea,[contenteditable=true]'));
else locator=page.getByRole('button',{name}).or(page.getByRole('link',{name})).or(page.getByText(name));
locator=locator.first(); await locator.scrollIntoViewIfNeeded();
if(data.action==='click') {
  const popupExpected=(await locator.getAttribute('target'))==='_blank' || (await locator.getAttribute('onclick')||'').includes('window.open');
  const popup=popupExpected?page.waitForEvent('popup',{timeout:2000}).catch(()=>null):null;
  await locator.click({timeout:5000});
  if(popup) { const opened=await popup; if(opened) return {message:'Popup opened.',popup_index:page.context().pages().indexOf(opened),final_url:opened.url()}; }
}
else if(data.action==='type') await locator.fill(data.value ?? data.hint);
else if(data.action==='select') await locator.selectOption({label:data.value ?? data.hint});
else throw new Error('Unsupported browser action');
return {message:'Browser action completed.',final_url:page.url()};
"""
        result = await self._run(session, body, data)
        if "popup_index" in result:
            await session.transport.tool("browser_tabs", {"action": "select", "index": result.pop("popup_index")})
            # Keep one current page after transferring the MCP selected tab.
            await self._run(session,
                            "for(const other of page.context().pages()) if(other!==page) await other.close(); return true;")
            current = await self._inspect(session)
            result["final_url"] = current["final_url"]
        session.page.url = result.get("final_url", session.page.url)
        return result

    async def health(self):
        reason = None
        chromium = False
        try:
            if not self.bridge.is_file() or not shutil.which(os.getenv("BROWSER_PLAYWRIGHT_MCP_NODE", "node")):
                raise RuntimeError("Playwright MCP bridge or Node runtime is missing")
            modules = self.bridge.parent / "node_modules"
            for package, expected in (("@playwright/mcp", "0.0.83"), ("@modelcontextprotocol/sdk", "1.32.0")):
                installed = json.loads((modules / package / "package.json").read_text(encoding="utf-8"))
                if installed.get("version") != expected:
                    raise RuntimeError("Playwright MCP dependency version does not match the pinned runtime")
            manifest = json.loads((modules / "playwright-core" / "browsers.json").read_text(encoding="utf-8"))
            revision = next(
                item["revision"] for item in manifest["browsers"] if item["name"] == "chromium-headless-shell")
            root = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")))
            chromium = any(path.is_file() and os.access(path, os.X_OK)
                           for path in (root / f"chromium_headless_shell-{revision}").rglob("chrome-headless-shell*"))
            if not chromium:
                raise RuntimeError("Playwright MCP Chromium executable is missing")
        except (OSError, ValueError, RuntimeError, StopIteration) as exc:
            reason = str(exc)
        return {"available": reason is None, "enabled": True, "version": "0.0.83", "sdk_version": "1.32.0",
                "chromium_executable": chromium, "active": len(self.active), "reason": reason}

    async def shutdown(self):
        await asyncio.gather(*(session.close() for session in list(self.active.values())), return_exceptions=True)
