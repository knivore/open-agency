"""Ephemeral, owner-bound command broker for a locally paired Chrome extension.

Single backend process only. Restart revokes pairings and outstanding commands.
The extension enforces its own site permissions and a local stop latch.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import time
from urllib.parse import urlsplit


class DesktopBrowserBroker:
    setup_path = "/integrations/local-access"
    connection_guidance = {
        "not_paired": "Open Local Access in Agency, choose Connect Chrome, and approve only the site origins needed for this task. Open Chrome first and install the Agency extension if needed.",
        "offline": "Open the paired Chrome profile and its Agency extension, then check status again. If the connection stays offline, reconnect through Connect Chrome in Local Access.",
        "stopped": "Chrome control is stopped. Only the human can reconnect it. Open Local Access, choose Connect Chrome, and approve the allowed site origins again.",
        "connected": "Use action tabs to list allowed tabs, then action read with the numeric tab_id from that result. Reuse that ID for permitted navigation. Request local review if a screenshot or change is needed.",
    }

    def __init__(self):
        self.sessions = {}
        self.codes = {}

    def _prune(self):
        now = time.monotonic()
        self.codes = {k: v for k, v in self.codes.items() if v[1] > now}
        for owner, session in list(self.sessions.items()):
            if session.get("snapshot", {}).get("expires", float("inf")) <= now:
                session.pop("snapshot", None)
            if session["expires"] <= now:
                self.stop(owner)
                del self.sessions[owner]

    def begin_pairing(self, owner):
        self._prune()
        self.codes = {k: v for k, v in self.codes.items() if v[0] != owner}
        code = secrets.token_urlsafe(24)
        self.codes[hashlib.sha256(code.encode()).hexdigest()] = (owner, time.monotonic() + 300)
        return {"status": "pairing_required", "pairing_code": code, "expires_in_seconds": 300,
                "next_action": "Open the Agency Chrome extension, enter this one-time code, choose allowed site origins and pair. Pairing replaces any previous browser connection. Never paste account credentials here."}

    def pair(self, code):
        self._prune()
        record = self.codes.pop(hashlib.sha256(code.encode()).hexdigest(), None)
        if not record:
            raise ValueError("Pairing code is invalid or expired.")
        owner, _ = record
        self.stop(owner)
        token = secrets.token_urlsafe(32)
        self.sessions[owner] = {"digest": hashlib.sha256(token.encode()).hexdigest(),
                                "expires": time.monotonic() + 28800, "seen": 0, "stopped": False,
                                "command": None, "future": None, "delivered": False}
        return {"token": token, "expires_in_seconds": 28800}

    def authenticate(self, token):
        self._prune()
        digest = hashlib.sha256(token.encode()).hexdigest()
        for owner, session in self.sessions.items():
            if secrets.compare_digest(digest, session["digest"]):
                return owner
        raise ValueError("Browser pairing expired or was revoked. Pair again.")

    def status(self, owner):
        self._prune()
        s = self.sessions.get(owner)
        state = ("not_paired" if not s else "stopped" if s["stopped"]
                 else "connected" if time.monotonic() - s["seen"] < 10 else "offline")
        return {"status": state, "browser": "desktop_chrome", "requires_extension": True,
                "pending_action": s["command"]["action"] if s and s["command"] else None,
                "setup_path": self.setup_path, "next_action": self.connection_guidance[state]}

    def stop(self, owner):
        # Stop also revokes unused pairing codes so they cannot reconnect later.
        self.codes = {k: v for k, v in self.codes.items() if v[0] != owner}
        s = self.sessions.get(owner)
        if s:
            s["stopped"] = True
            if s["future"] and not s["future"].done():
                s["future"].set_result({"status": "stopped", "message": "User stopped browser control."})
            s["command"] = None
            s.pop("snapshot", None)
        return {"status": "stopped"}

    def poll(self, owner):
        s = self.sessions[owner]
        s["seen"] = time.monotonic()
        if s["stopped"]:
            return {"status": "stopped"}
        command = s["command"]
        if command and not s["delivered"]:
            s["delivered"] = True
            return {"status": "connected", "command": command}
        return {"status": "connected"}

    def authorize_command(self, owner, command_id):
        """Fresh permission check before a paired client performs a local action.

        Poll delivery is not an execution grant that survives server-side Stop.
        This check does not replay, consume, or renew the pending command.
        """
        self._prune()
        s = self.sessions.get(owner)
        if (not s or s["stopped"] or not s["command"] or not s["delivered"]
                or s["command"]["id"] != command_id or s["future"].done()
                or time.time() >= s["command"]["expires_at"]):
            raise ValueError("Command expired, completed or stopped. Inspect before retrying.")
        return {"status": "authorized"}

    def finish(self, owner, command_id, result):
        s = self.sessions[owner]
        if s["stopped"] or not s["command"] or s["command"]["id"] != command_id:
            raise ValueError("Command expired or stopped.")
        if s["future"].done():
            raise ValueError("Command already completed.")
        if s["command"]["action"] == "screenshot" and result.get("status") == "ok":
            encoded = result.get("screenshot_base64")
            if not isinstance(encoded, str) or len(encoded) > 2800000 or result.get("tab_id") != s["command"]["tab_id"]:
                raise ValueError("Invalid browser snapshot.")
            try:
                data = base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise ValueError("Invalid browser snapshot.") from exc
            if not data.startswith(b"\xff\xd8\xff"):
                raise ValueError("Invalid browser snapshot.")
            snapshot_id = secrets.token_urlsafe(20)
            metadata = {"status": "ok", "snapshot_id": snapshot_id, "tab_id": result["tab_id"],
                        "url": str(result.get("url", ""))[:4000], "title": str(result.get("title", ""))[:300],
                        "snapshot_path": "/api/local-access/chrome-snapshots/" + snapshot_id,
                        "expires_in_seconds": 120, "captured_at": time.time(),
                        "image_supplied_to_model": False}
            # Pixels stay out of tool results/history; only the current pairing
            # owner can fetch the latest short-lived image through an auth route.
            s["snapshot"] = {"id": snapshot_id, "data": data, "metadata": metadata, "expires": time.monotonic() + 120}
            asyncio.get_running_loop().call_later(120, self._expire_snapshot, owner, snapshot_id)
            result = metadata
        s["future"].set_result(result)
        return {"status": "received"}

    def _expire_snapshot(self, owner, snapshot_id):
        s = self.sessions.get(owner)
        image = s.get("snapshot") if s else None
        if image and image["id"] == snapshot_id and image["expires"] <= time.monotonic():
            s.pop("snapshot", None)

    def snapshot(self, owner, snapshot_id):
        self._prune()
        s = self.sessions.get(owner)
        image = s.get("snapshot") if s and not s["stopped"] else None
        if not image or image["id"] != snapshot_id or image["expires"] <= time.monotonic():
            if s and image and image["expires"] <= time.monotonic():
                s.pop("snapshot", None)
            raise LookupError("Browser snapshot unavailable.")
        return image["data"]

    def snapshot_info(self, owner, snapshot_id):
        self.snapshot(owner, snapshot_id)  # Same owner/expiry/Stop gate as pixels.
        return dict(self.sessions[owner]["snapshot"]["metadata"])

    async def command(self, owner, arguments):
        action = arguments.get("action", "status")
        if action == "status":
            return self.status(owner)
        if action == "pair":
            return self.begin_pairing(owner)
        if action == "stop":
            return self.stop(owner)
        if action not in {"tabs", "read", "navigate", "click", "type", "screenshot"}:
            raise ValueError("Unsupported browser action.")
        if set(arguments) - {"action", "tab_id", "url", "selector", "text"}:
            raise ValueError("Unexpected browser arguments.")
        if action in {"read", "click", "type", "screenshot"} and (
                not isinstance(arguments.get("tab_id"), int) or isinstance(arguments.get("tab_id"), bool)):
            raise ValueError("An observed tab_id is required.")
        if action == "navigate":
            url = urlsplit(arguments.get("url", ""))
            if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
                raise ValueError("An HTTP(S) URL without credentials is required.")
        if action in {"click", "type"} and not arguments.get("selector"):
            raise ValueError("An observed element selector is required.")
        if len(arguments.get("text", "")) > 10000 or len(arguments.get("selector", "")) > 500:
            raise ValueError("Browser input is too long.")
        return await self._dispatch(owner, arguments)

    async def _dispatch(self, owner, arguments):
        connection = self.status(owner)
        if connection["status"] != "connected":
            return {"status": "blocked", "connection_status": connection["status"],
                    "setup_path": connection["setup_path"], "message": connection["next_action"]}
        s = self.sessions[owner]
        if s["command"]:
            return {"status": "busy", "message": "A browser command is already pending."}
        command = dict(arguments, id=secrets.token_urlsafe(16), expires_at=time.time() + 60)
        future = asyncio.get_running_loop().create_future()
        s.update(command=command, future=future, delivered=False)
        try:
            return await asyncio.wait_for(future, timeout=60)
        except asyncio.TimeoutError:
            return {"status": "timeout",
                    "message": "No browser result received. Inspect the tab before retrying; an action may already have occurred."}
        finally:
            if s["command"] is command:
                s.update(command=None, future=None, delivered=False)


broker = DesktopBrowserBroker()
