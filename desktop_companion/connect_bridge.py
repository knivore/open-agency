"""Setup-only loopback bridge; consent and app selection stay in the GUI.

Never serves desktop commands, session credentials, files or app observations.
Exact Host/Origin checks, JSON preflight and one-use challenges prevent cross-site
forms and DNS rebinding from preparing a connection. Requests still grant no access.
"""
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Full

ORIGINS = frozenset({"http://localhost:3000", "http://127.0.0.1:3000"})
PORT = 18765


def start_connect_bridge(offers, *, port=PORT):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass  # Never log setup bodies or codes.

        def allowed(self):
            return (self.headers.get("Origin") in ORIGINS
                    and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}")

        def respond(self, status, payload):
            raw = json.dumps(payload).encode()
            self.send_response(status)
            if self.allowed():
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_OPTIONS(self):
            if not self.allowed() or self.path not in {"/status", "/connect"}:
                return self.respond(403, {"error": "Untrusted setup origin"})
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def do_GET(self):
            if not self.allowed():
                return self.respond(403, {"error": "Untrusted setup origin"})
            if self.path != "/status":
                return self.respond(404, {"error": "Unknown setup action"})
            with self.server.offer_lock:
                self.server.challenge = secrets.token_urlsafe(24)
                self.server.challenge_expires = time.monotonic() + 30
                challenge = self.server.challenge
            return self.respond(200, {"status": "available", "version": 1, "challenge": challenge})

        def do_POST(self):
            if not self.allowed():
                return self.respond(403, {"error": "Untrusted setup origin"})
            if self.path != "/connect":
                return self.respond(404, {"error": "Unknown setup action"})
            try:
                if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                    raise ValueError()
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 2048 or self.headers.get("Transfer-Encoding"):
                    raise ValueError()
                self.connection.settimeout(3)
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict) or set(payload) != {"code", "challenge"}:
                    raise ValueError()
                code, challenge = payload["code"], payload["challenge"]
                if not isinstance(code, str) or not 20 <= len(code) <= 100 or not all(
                        c.isascii() and (c.isalnum() or c in "_-") for c in code):
                    raise ValueError()
                with self.server.offer_lock:
                    if not isinstance(challenge, str) or not secrets.compare_digest(challenge,
                                                                                    self.server.challenge) or time.monotonic() >= self.server.challenge_expires:
                        raise ValueError()
                    offers.put_nowait(
                        {"code": code, "origin": self.headers["Origin"], "expires": time.monotonic() + 300})
                    self.server.challenge = ""
                    self.server.challenge_expires = 0
            except Full:
                return self.respond(409, {"error": "Review the pending request in the companion first"})
            except (ValueError, TypeError, OSError):
                return self.respond(400, {"error": "Invalid or expired setup request"})
            return self.respond(202, {"status": "awaiting_window_approval"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.challenge = ""
    server.challenge_expires = 0
    server.offer_lock = threading.Lock()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
