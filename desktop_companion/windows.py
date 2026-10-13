"""Bounded Windows UI Automation. No shell, global keyboard or arbitrary launch."""
from pathlib import Path

from desktop_companion.access import BoundedApps


class WindowsApps(BoundedApps):
    platform = "windows"

    def __init__(self, desktop=None, process=None, max_elements=150, observation_ttl=30):
        if desktop is None:
            from pywinauto import Desktop
            desktop = Desktop(backend="uia")
        if process is None:
            from psutil import Process
            process = Process
        self.desktop, self.process = desktop, process
        super().__init__(max_elements, observation_ttl)

    def identity(self, window):
        process = self.process(window.process_id())
        return (str(Path(process.exe()).resolve()).casefold(), process.pid, process.create_time(), window.handle)

    def candidates(self):
        return [w for w in self.desktop.windows() if w.is_visible() and w.window_text()]

    def window(self, window_id):
        w = self.desktop.window(handle=window_id).wrapper_object()
        if self.identity(w) not in self.allowed or not w.is_visible():
            raise ValueError("Window was not selected locally, closed, or replaced. Select it again in the companion.")
        return w

    @staticmethod
    def protected(element):
        # Failure to inspect a control's password flag is a denial, not a guess.
        return bool(element.element_info.element.CurrentIsPassword)

    def elements(self, window):
        return window.descendants()[:self.max_elements]

    def describe(self, element, window):
        if not element.is_visible() or self.protected(element):
            return None
        info = element.element_info
        item = {"name": element.window_text()[:1000], "control_type": info.control_type,
                "automation_id": info.automation_id, "enabled": element.is_enabled()}
        if info.control_type == "Edit":
            try:
                item["value"] = str(element.iface_value.CurrentValue)[:2000]
            except Exception:
                pass
        return item

    def act(self, element, window, action, text):
        if action == "invoke":
            element.iface_invoke.Invoke()
        elif action == "set_value":
            if element.element_info.control_type != "Edit" or element.iface_value.CurrentIsReadOnly:
                raise ValueError("Target is not an editable text control")
            # Plain UIA Value pattern never interprets text as keyboard shortcuts.
            element.iface_value.SetValue(text)
        else:
            raise ValueError("Unsupported desktop action")
