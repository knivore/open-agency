"""Shared selected-window scope and short-lived, single-use element observations."""
import json
import secrets
import time


class BoundedApps:
    def __init__(self, max_elements=150, observation_ttl=30):
        self.allowed = set()
        self.observed = {}
        self.max_elements = min(300, max(1, int(max_elements)))
        self.observation_ttl = min(60, max(1, int(observation_ttl)))

    def select(self, windows):
        self.allowed = {self.identity(window) for window in windows}
        self.observed.clear()

    def windows(self):
        result = []
        for window in self.candidates():
            try:
                if self.identity(window) in self.allowed:
                    result.append({"window_id": window.handle, "title": window.window_text()[:300]})
            except Exception:
                continue
        return {"status": "ok", "windows": result}

    def read(self, window_id):
        window = self.window(window_id)
        self.observed = {key: value for key, value in self.observed.items()
                         if value[0] != window_id and value[2] > time.monotonic()}
        elements, remaining = [], 60000
        deadline, truncated = time.monotonic() + 3, False
        for element in self.elements(window):
            if time.monotonic() >= deadline:
                truncated = True
                break
            try:
                item = self.describe(element, window)
                if item is None:
                    continue
                token = secrets.token_urlsafe(18)
                item = {"element_id": token, **item}
                size = len(json.dumps(item))
                if size > remaining:
                    truncated = True
                    break
                remaining -= size
                self.observed[token] = (window_id, element, time.monotonic() + self.observation_ttl,
                                        self.identity(window), item["name"])
                elements.append(item)
            except Exception:
                continue  # Uninspectable controls never receive an actionable reference.
        return {"status": "ok", "window_id": window_id, "title": window.window_text()[:300],
                "elements": elements, "observation_ttl_seconds": self.observation_ttl,
                "truncated": truncated or len(elements) >= self.max_elements}

    def execute(self, command):
        if time.time() >= command["expires_at"]:
            raise ValueError("Command expired")
        action = command["action"]
        if action == "windows":
            return self.windows()
        window_id = command["window_id"]
        if action == "read":
            return self.read(window_id)
        window = self.window(window_id)
        record = self.observed.pop(command["element_id"], None)
        if (not record or record[0] != window_id or record[2] <= time.monotonic()
                or record[3] != self.identity(window)):
            raise ValueError("Element observation is stale. Read the window again.")
        item = self.describe(record[1], window)
        if item is None or not item["enabled"] or item["name"] != record[4]:
            raise ValueError("Element changed or requires manual input. Read again.")
        self.act(record[1], window, action, command.get("text", ""))
        self.observed.clear()
        return {"status": "dispatched", "message": "Action dispatched. Read the window to verify the effect."}
