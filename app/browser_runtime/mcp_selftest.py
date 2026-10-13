"""Opt-in real MCP browser checks against isolated local fixtures.

Run inside the browser image: python -m app.browser_runtime.mcp_selftest.
Temporary exact-origin grants are restored; no runtime policy is bypassed.
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import tempfile
from pathlib import Path

from .adapters.playwright_mcp import PlaywrightMCPAdapter
from .contracts import ActionRequest, BrowserOptions, OpenRequest, OwnerClaims
from .selftest import _FixtureServer
from .service import BrowserRuntimeService
from .session_registry import SessionAccessError


class Fixtures(_FixtureServer):
    async def _handle(self, reader, writer):
        line = (await reader.readline()).decode()
        path = line.split(" ")[1]
        self.requests.append(path)
        headers = {}
        while (line := await reader.readline()) not in {b"\r\n", b"\n", b""}:
            key, value = line.decode().split(":", 1);
            headers[key.lower()] = value.strip()
        self.last_headers = headers
        if path == "/blocked":
            await self._respond(writer, b"", status="302 Found", headers={"Location": "http://127.0.0.1:1/private"})
        elif path == "/popup":
            await self._respond(writer, b'<a href="/second" target="_blank">Open second</a>')
        elif path == "/second":
            await self._respond(writer, b'<title>Second</title><main>Second page</main>')
        elif path == "/api":
            await self._respond(writer, b'{"ok":true}')
        elif path == "/auth" and headers.get("authorization") != "Basic dXNlcjpzZWNyZXQ=":
            await self._respond(writer, b'Auth required', status="401 Unauthorized",
                                headers={"WWW-Authenticate": 'Basic realm="fixture"'})
        else:
            html = '<html><head><meta name="viewport" content="width=device-width, initial-scale=1"><title>Local Browser Fixture</title></head><body>\n<main><label>Name<input id="name" data-element-id="1"></label>\n<label>Choice<select data-element-id="2"><option>First</option><option>Second</option></select></label>\n<button data-element-id="3" onclick="document.querySelector(\'#result\').textContent=\'Saved \'+document.querySelector(\'#name\').value">Save</button>\n<p id="result">Ready</p><a href="/popup">Popup</a></main>\n<script>console.log(\'fixture console\');fetch(\'/api\');setTimeout(()=>document.body.dataset.ready=\'yes\',40);</script>\n</body></html>'
            await self._respond(writer, html.encode())


async def run_selftest():
    previous = os.environ.get("BROWSER_LOCAL_ALLOWED_ORIGINS")
    results = {}

    def passed(name):
        results[name] = "ok"; print("[mcp-browser-selftest] " + name + ": ok", flush=True)

    try:
        async with Fixtures() as fixtures:
            os.environ["BROWSER_LOCAL_ALLOWED_ORIGINS"] = fixtures.base_url
            with tempfile.TemporaryDirectory() as root:
                adapter = PlaywrightMCPAdapter(runtime_root=Path(root) / "engines")
                runtime = BrowserRuntimeService(primary=adapter, runtime_root=Path(root) / "runtime")
                owner = OwnerClaims(execution_id="mcp-selftest", user_id="fixture-owner")
                options = BrowserOptions(mobile=True, locale="fr-FR", timezone_id="Asia/Singapore",
                                         device_scale_factor=2,
                                         user_agent="Agency Mobile Fixture", extra_http_headers={"X-Test": "fixture"},
                                         http_credentials={"username": "user", "password": "secret"}, record_video=True,
                                         trace_mode="on",
                                         storage_state={"cookies": [
                                             {"name": "fixture", "value": "cookie-value", "domain": "127.0.0.1",
                                              "path": "/"}],
                                                        "origins": [{"origin": fixtures.base_url, "localStorage": [
                                                            {"name": "fixture", "value": "state-value"}]}]})
                response = await runtime.open(
                    OpenRequest(url=fixtures.base_url + '/auth', keep_open=True, allowed_hosts=['127.0.0.1'],
                                options=options), owner=owner)
                assert response.status == 'ok' and response.engine == 'playwright-mcp', response
                session_id = response.session_id
                session = (await runtime.registry.resolve(owner=owner, session_id=session_id)).handle
                try:
                    assert session.last_status == 200
                    assert fixtures.last_headers.get('x-test') == 'fixture'
                    passed('local_app_and_http_auth')
                    fingerprint = await adapter._run(session,
                                                     "return await page.evaluate(()=>({width:innerWidth,height:innerHeight,scale:devicePixelRatio,locale:navigator.language,zone:Intl.DateTimeFormat().resolvedOptions().timeZone,ua:navigator.userAgent,state:localStorage.getItem('fixture'),cookie:document.cookie}));")
                    assert fingerprint['width'] == 390 and fingerprint['height'] == 844 and fingerprint[
                        'scale'] == 2, fingerprint
                    assert fingerprint['locale'] == 'fr-FR' and fingerprint['zone'] == 'Asia/Singapore'
                    assert fingerprint['ua'] == 'Agency Mobile Fixture' and fingerprint[
                        'state'] == 'state-value' and 'cookie-value' in fingerprint['cookie']
                    passed('mobile_locale_timezone_user_agent_storage')
                    await runtime.action(session_id,
                                         ActionRequest(action='type', sequence_number=1, value='MCP setting test'),
                                         owner=owner)
                    await runtime.action(session_id, ActionRequest(action='select', sequence_number=2, value='Second'),
                                         owner=owner)
                    await runtime.action(session_id, ActionRequest(action='click', sequence_number=3), owner=owner)
                    assert (await runtime.action(session_id,
                                                 ActionRequest(action='verify', instruction='Saved MCP setting test'),
                                                 owner=owner))['score'] == 100
                    passed('same_session_type_select_click_verify')
                    snapshot = (await runtime.action(session_id, ActionRequest(action='snapshot'), owner=owner))[
                        'content']
                    refs = {kind: re.search(kind + r'.*\[ref=([^\]]+)\]', snapshot).group(1) for kind in
                            ['textbox', 'combobox', 'button']}
                    await runtime.action(session_id,
                                         ActionRequest(action='type', target=refs['textbox'], value='Native MCP'),
                                         owner=owner)
                    await runtime.action(session_id,
                                         ActionRequest(action='select', target=refs['combobox'], value='First'),
                                         owner=owner)
                    await runtime.action(session_id, ActionRequest(action='click', target=refs['button']), owner=owner)
                    assert (await runtime.action(session_id,
                                                 ActionRequest(action='verify', instruction='Saved Native MCP'),
                                                 owner=owner))['score'] == 100
                    passed('native_snapshot_target_controls')
                    for mode, expected in [('snapshot', 'Save'), ('console', 'fixture console'), ('network', '/api')]:
                        diagnostic = await runtime.action(session_id, ActionRequest(action=mode), owner=owner)
                        assert expected in diagnostic['content'], diagnostic
                        passed(mode + '_evidence')
                    shot = await runtime.action(session_id, ActionRequest(action='screenshot'), owner=owner)
                    assert base64.b64decode(shot['screenshot_base64']).startswith(b'\x89PNG')
                    passed('screenshot')
                    try:
                        await runtime.action(session_id, ActionRequest(action='snapshot'),
                                             owner=OwnerClaims(user_id='other', execution_id='other'))
                        raise AssertionError('other owner accessed session')
                    except SessionAccessError:
                        passed('owner_isolation')
                    await adapter.navigate(session, fixtures.base_url + '/popup', timeout_ms=10000)
                    await runtime.action(session_id, ActionRequest(action='click', instruction='Open second'),
                                         owner=owner)
                    assert (await runtime.action(session_id, ActionRequest(action='verify', instruction='Second page'),
                                                 owner=owner))['score'] == 100
                    passed('popup_adoption')
                    try:
                        await adapter.navigate(session, fixtures.base_url + '/blocked', timeout_ms=5000)
                        raise AssertionError('redirect to ungranted local port succeeded')
                    except Exception as exc:
                        if isinstance(exc, AssertionError): raise
                        passed('ungranted_redirect_blocked')
                finally:
                    result = await runtime.close(session_id, owner=owner)
                    assert result['closed'] and not session.runtime_dir.exists()
                    assert result['artifacts'], result
                    media = [runtime.artifacts.get(identity, owner=owner).media_type for identity in
                             result['artifacts'].values()]
                    assert 'application/zip' in media and 'video/webm' in media, media
                    passed('trace_video_and_cleanup')
                    await runtime.shutdown()
                # A clean retain-on-failure run must not persist a trace.
                clean = await adapter.start(options=BrowserOptions(trace_mode='retain-on-failure'), proxy=None,
                                            allowed_hosts=['127.0.0.1'])
                captures = {};
                clean.artifact_sink = captures.update
                await adapter.navigate(clean, fixtures.base_url + '/auth', timeout_ms=10000)
                await clean.close()
                assert not any(name.endswith('.zip') for name in captures)
                passed('clean_trace_not_retained')
                failed = await adapter.start(options=BrowserOptions(trace_mode='retain-on-failure'), proxy=None,
                                             allowed_hosts=['127.0.0.1'])
                captures = {};
                failed.artifact_sink = captures.update
                try:
                    await adapter.navigate(failed, fixtures.base_url + '/blocked', timeout_ms=5000)
                    raise AssertionError('ungranted redirect succeeded')
                except Exception as exc:
                    if isinstance(exc, AssertionError): raise
                finally:
                    await failed.close()
                assert any(name.endswith('.zip') for name in captures)
                passed('failed_trace_retained')
    finally:
        if previous is None:
            os.environ.pop('BROWSER_LOCAL_ALLOWED_ORIGINS', None)
        else:
            os.environ['BROWSER_LOCAL_ALLOWED_ORIGINS'] = previous
    return results


if __name__ == '__main__':
    import json

    print(json.dumps(asyncio.run(run_selftest()), sort_keys=True))
