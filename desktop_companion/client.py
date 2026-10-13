"""Loopback-only outgoing companion client, with in-memory pairing credentials."""
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class NoRedirect(HTTPRedirectHandler):
    # urllib supplies this complete callback signature; no redirect is accepted.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Companion redirects are forbidden")


class CompanionHTTPError(ValueError):
    """Safe operation/status diagnostics, without echoing response bodies or codes."""

    def __init__(self, status_code, operation):
        self.status_code = status_code
        self.operation = operation
        if operation == "/pair" and status_code in {401, 422}:
            recovery = "The connection request is missing, expired or already used. Click Connect apps in Agency for a fresh request, then select windows here."
        elif status_code == 401:
            recovery = "The connection expired or was stopped. Click Connect apps in Agency to reconnect."
        elif status_code == 409:
            recovery = "This action is no longer available. Agency must inspect again before retrying."
        else:
            recovery = "The local Agency backend rejected this request. Check Agency and request a fresh connection."
        super().__init__(f"HTTP {status_code} on {operation}. {recovery}")


class Client:
    def __init__(self, endpoint="http://127.0.0.1:8000", platform="windows"):
        u = urlsplit(endpoint)
        if u.scheme != "http" or u.hostname not in {"127.0.0.1", "localhost",
                                                    "::1"} or u.username or u.password or u.path not in {"",
                                                                                                         "/"} or u.query or u.fragment:
            raise ValueError("Use the local Agency backend HTTP origin")
        self.endpoint = endpoint.rstrip("/") + "/desktop-apps/companion"
        if platform not in {"windows", "macos"}:
            raise ValueError("Unsupported companion platform")
        self.platform = platform
        self.token = None
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def post(self, path, body=None):
        headers = {"Content-Type": "application/json"}
        if self.token: headers["Authorization"] = "Bearer " + self.token
        request = Request(self.endpoint + path, json.dumps(body or {}).encode(), headers, method="POST")
        try:
            with self.opener.open(request, timeout=5) as response:
                raw = response.read(100001)
        except HTTPError as exc:
            # Validation bodies can contain the submitted code. Never show them
            # in the GUI or logs; status and operation are enough for recovery.
            status_code = exc.code
            exc.close()
            raise CompanionHTTPError(status_code, path) from None
        if len(raw) > 100000: raise ValueError("Companion response too large")
        return json.loads(raw)

    def perform_command(self, command, execute, *, reject=False):
        if not reject:
            # Local approval cannot revive a command revoked since the last poll.
            permission = self.post("/authorize", {"command_id": command["id"]})
            if permission.get("status") != "authorized":
                raise ValueError("Command is no longer authorized. Inspect before retrying.")
        try:
            result = {"status": "rejected", "message": "User rejected the desktop action"} if reject else execute(
                command)
        except Exception as exc:
            result = {"status": "blocked", "message": str(exc)[:500]}
        self.post("/result", {"command_id": command["id"], "result": result})
        return result

    @staticmethod
    def validate_pairing_code(code):
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", code):
            raise ValueError(
                "Request a fresh connection with Connect apps in Agency, then select allowed windows here.")

    def pair(self, code):
        self.validate_pairing_code(code)
        self.token = self.post("/pair", {"code": code, "platform": self.platform})["token"]

    def stop(self):
        try:
            if self.token: self.post("/stop")
        finally:
            self.token = None
