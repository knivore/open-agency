"""Owner-bound native-app broker. Windows/macOS execution stays on the paired host."""
from app.services.desktop_browser import DesktopBrowserBroker


class DesktopAppsBroker(DesktopBrowserBroker):
    connection_guidance = {
        "not_paired": "Open the Agency Desktop Companion and choose Connect apps in Agency Local Access. Select only the windows needed for this task, then choose Connect selected apps. On macOS, grant Accessibility permission if prompted.",
        "offline": "Open the Agency Desktop Companion on the paired computer and check status again. If it stays offline, use Connect apps in Local Access and select the windows again.",
        "stopped": "Local app control is stopped. Only the human can reconnect it from Connect apps in Local Access and select the windows again.",
        "connected": "Use action windows to list allowed windows, then action read with the numeric window_id from that result. Changes require a fresh observed element and approval in the companion.",
    }

    def begin_pairing(self, owner):
        result = super().begin_pairing(owner)
        result[
            "next_action"] = "Open Agency Desktop Companion on Windows or macOS, select allowed applications and enter this one-time code. No passwords or account tokens belong here."
        return result

    def pair(self, code, platform="windows"):
        if platform not in {"windows", "macos"}:
            raise ValueError("Unsupported companion platform")
        result = super().pair(code)
        self.sessions[self.authenticate(result["token"])]["platform"] = platform
        return result

    def status(self, owner):
        result = super().status(owner)
        platform = self.sessions.get(owner, {}).get("platform")
        result.update(browser=None, platform=platform,
                      provider={"windows": "windows_uia", "macos": "macos_accessibility"}.get(platform),
                      requires_extension=False, requires_companion=True)
        return result

    async def command(self, owner, arguments):
        action = arguments.get("action", "status")
        if action == "status": return self.status(owner)
        if action == "pair": return self.begin_pairing(owner)
        if action == "stop": return self.stop(owner)
        if action not in {"windows", "read", "invoke", "set_value"}:
            raise ValueError("Unsupported desktop action")
        if set(arguments) - {"action", "window_id", "element_id", "text"}:
            raise ValueError("Unexpected desktop arguments")
        if action != "windows" and (type(arguments.get("window_id")) is not int or arguments["window_id"] <= 0):
            raise ValueError("An observed window_id is required")
        if action in {"invoke", "set_value"} and not isinstance(arguments.get("element_id"), str):
            raise ValueError("A fresh observed element_id is required")
        if not isinstance(arguments.get("text", ""), str) or len(arguments.get("text", "")) > 10000:
            raise ValueError("Desktop text must be bounded plain text")
        if len(arguments.get("element_id", "")) > 100:
            raise ValueError("Invalid element id")
        return await self._dispatch(owner, dict(arguments, action=action))


broker = DesktopAppsBroker()
