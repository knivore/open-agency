"""macOS Accessibility adapter. No AppleScript, shell input, or global keystrokes."""
import itertools
import os
import time
from dataclasses import dataclass
from pathlib import Path

from desktop_companion.access import BoundedApps

_MISSING = object()


class Accessibility:
    """Lazy imports keep the Mac dependency out of Windows and backend processes."""

    def __init__(self):
        import ApplicationServices as ax
        from AppKit import NSWorkspace
        from CoreFoundation import CFEqual
        self.ax, self.workspace, self.equal = ax, NSWorkspace.sharedWorkspace(), CFEqual

    def trusted(self, prompt=False):
        return bool(self.ax.AXIsProcessTrustedWithOptions({self.ax.kAXTrustedCheckOptionPrompt: prompt}))

    def attribute(self, element, name, default=_MISSING):
        self.ax.AXUIElementSetMessagingTimeout(element, 0.15)
        error, value = self.ax.AXUIElementCopyAttributeValue(element, name, None)
        if error == 0:
            return value
        if error == self.ax.kAXErrorAttributeUnsupported and default is not _MISSING:
            return default
        raise ValueError("Accessibility control is unavailable. Inspect the window again.")

    def children(self, element, limit):
        self.ax.AXUIElementSetMessagingTimeout(element, 0.15)
        error, values = self.ax.AXUIElementCopyAttributeValues(element, "AXChildren", 0, limit, None)
        if error == self.ax.kAXErrorAttributeUnsupported:
            return []
        if error != 0:
            raise ValueError("Accessibility children are unavailable")
        return list(values or [])[:limit]

    def list_windows(self):
        deadline = time.monotonic() + 2
        for app in list(self.workspace.runningApplications())[:200]:
            if time.monotonic() >= deadline:
                break
            pid = app.processIdentifier()
            if pid == os.getpid() or app.isTerminated() or app.activationPolicy() != 0:
                continue
            application = self.ax.AXUIElementCreateApplication(pid)
            self.ax.AXUIElementSetMessagingTimeout(application, 0.3)
            try:
                error, windows = self.ax.AXUIElementCopyAttributeValues(application, "AXWindows", 0, 100, None)
                if error == 0:
                    for window in list(windows or [])[:100]:
                        yield pid, window
            except Exception:
                continue

    def safe(self, element, window):
        # Check ancestors before reading values. Secure fields and their children
        # never receive references. Uninspectable password metadata fails closed.
        current = element
        deadline = time.monotonic() + 0.5
        for _ in range(64):
            if current is None or time.monotonic() >= deadline:
                return False
            if self.equal(current, window):
                return True
            role = self.attribute(current, "AXRole")
            subrole = (self.attribute(current, "AXSubrole") if role in {"AXTextField", "AXTextArea"}
                       else self.attribute(current, "AXSubrole", None))
            if role == "AXSecureTextField" or subrole == "AXSecureTextField":
                return False
            current = self.attribute(current, "AXParent")
        return False

    def press(self, element):
        self.ax.AXUIElementSetMessagingTimeout(element, 0.15)
        error, actions = self.ax.AXUIElementCopyActionNames(element, None)
        if error != 0 or "AXPress" not in (actions or []):
            raise ValueError("Control does not support an Accessibility press")
        if self.ax.AXUIElementPerformAction(element, "AXPress") != 0:
            raise ValueError("Accessibility press failed; inspect before retrying")

    def set_value(self, element, text):
        self.ax.AXUIElementSetMessagingTimeout(element, 0.15)
        error, settable = self.ax.AXUIElementIsAttributeSettable(element, "AXValue", None)
        if error != 0 or not settable:
            raise ValueError("Target is not an editable text control")
        if self.ax.AXUIElementSetAttributeValue(element, "AXValue", text) != 0:
            raise ValueError("Text change failed; inspect before retrying")


@dataclass
class MacWindow:
    handle: int
    pid: int
    element: object
    backend: Accessibility
    process_identity: tuple

    def window_text(self):
        return str(self.backend.attribute(self.element, "AXTitle", "") or "")

    def is_visible(self):
        return (self.backend.attribute(self.element, "AXRole") == "AXWindow"
                and not self.backend.attribute(self.element, "AXMinimized", False))


class MacApps(BoundedApps):
    platform = "macos"

    def __init__(self, backend=None, process=None, max_elements=150, observation_ttl=30):
        super().__init__(max_elements, observation_ttl)
        if process is None:
            from psutil import Process
            process = Process
        self.backend, self.process = backend or Accessibility(), process
        self._windows, self._ids = {}, itertools.count(1)

    def request_accessibility(self):
        return self.backend.trusted(prompt=True)

    def _require_permission(self):
        if not self.backend.trusted():
            self.select([])  # Restoring OS permission must not restore an old app scope.
            raise PermissionError(
                "Enable Accessibility for the companion/Python process in System Settings → Privacy & Security → Accessibility. Stop any existing connection, refresh open apps and connect again.")

    def _process_identity(self, pid):
        process = self.process(pid)
        return str(Path(process.exe()).resolve()), process.pid, process.create_time()

    def identity(self, window):
        identity = self._process_identity(window.pid)
        if identity != window.process_identity:
            raise ValueError("App process was replaced. Select its windows again.")
        return (*identity, window.handle)

    def candidates(self):
        self._require_permission()
        current = {}
        for pid, element in self.backend.list_windows():
            try:
                identity = self._process_identity(pid)
                existing = next((w for w in self._windows.values() if w.process_identity == identity
                                 and self.backend.equal(w.element, element)), None)
                window = existing or MacWindow(next(self._ids), pid, element, self.backend, identity)
                if window.is_visible() and window.window_text():
                    current[window.handle] = window
            except Exception:
                continue
        self._windows = current
        return list(current.values())

    def window(self, window_id):
        self.candidates()  # Revalidate live AX object, process instance, and permission.
        window = self._windows.get(window_id)
        if window is None or self.identity(window) not in self.allowed:
            raise ValueError("Window was not selected locally, closed, or replaced. Select it again in the companion.")
        return window

    def elements(self, window):
        pending = self.backend.children(window.element, self.max_elements)
        visited = []
        while pending and len(visited) < self.max_elements:
            element = pending.pop(0)
            if any(self.backend.equal(element, old) for old in visited):
                continue
            visited.append(element)
            try:
                if not self.backend.safe(element, window.element):
                    continue
                yield element
                remaining = self.max_elements - len(visited) - len(pending)
                if remaining > 0:
                    pending.extend(self.backend.children(element, remaining))
            except Exception:
                continue

    def describe(self, element, window):
        self._require_permission()
        if not self.backend.safe(element, window.element):
            return None
        role = self.backend.attribute(element, "AXRole")
        label = self.backend.attribute(element, "AXTitle", "") or self.backend.attribute(element, "AXDescription", "")
        item = {"name": str(label or "")[:1000], "control_type": str(role),
                "automation_id": str(self.backend.attribute(element, "AXIdentifier", "") or "")[:300],
                "enabled": bool(self.backend.attribute(element, "AXEnabled", True))}
        if role in {"AXTextField", "AXTextArea", "AXStaticText"}:
            value = self.backend.attribute(element, "AXValue", None)
            if isinstance(value, str):
                item["value"] = value[:2000]
        return item

    def act(self, element, window, action, text):
        self._require_permission()
        if not self.backend.safe(element, window.element):
            raise ValueError("Control left the allowed window or became protected")
        if action == "invoke":
            self.backend.press(element)
        elif action == "set_value" and self.backend.attribute(element, "AXRole") in {"AXTextField", "AXTextArea"}:
            self.backend.set_value(element, text)
        else:
            raise ValueError("Unsupported desktop action or non-editable control")
