"""Explicit local window selection and action review shared by Windows and macOS."""
import json
import sys
import time
import tkinter as tk
from pathlib import Path
from queue import Queue, Empty
from tkinter import ttk

from desktop_companion.client import Client, CompanionHTTPError
from desktop_companion.connect_bridge import start_connect_bridge


def create_apps(platform=None):
    platform = platform or sys.platform
    if platform == "win32":
        from desktop_companion.windows import WindowsApps
        return WindowsApps()
    if platform == "darwin":
        from desktop_companion.macos import MacApps
        return MacApps()
    raise RuntimeError("The desktop companion currently supports Windows and macOS.")


class Companion:
    def __init__(self, root):
        self.root = root
        self.apps = create_apps()
        self.client = Client(platform=self.apps.platform)
        self.pending = None
        self.candidates = []
        self.connect_offers = Queue(maxsize=1)
        self.connect_offer = None
        try:
            self.connect_server = start_connect_bridge(self.connect_offers)
        except OSError:
            from tkinter import messagebox
            messagebox.showinfo("Agency companion",
                                "A companion is already running or its local setup port is occupied. Return to Agency and try Connect apps; if unavailable, check the existing companion.")
            root.destroy()
            raise SystemExit(0)
        root.title("Agency Desktop Companion")
        root.geometry("680x660")
        ttk.Label(root, text="Choose exactly which open app windows Agency may use.", wraplength=630).pack(pady=12)
        self.list = tk.Listbox(root, selectmode=tk.MULTIPLE, exportselection=False, height=10)
        self.list.pack(fill="x", padx=18)
        if self.apps.platform == "macos":
            ttk.Label(root,
                      text="macOS requires Accessibility approval for the companion/Python process in System Settings → Privacy & Security. Refresh after approval.",
                      wraplength=630).pack()
            ttk.Button(root, text="Request Accessibility permission", command=self.request_accessibility).pack(pady=5)
        ttk.Button(root, text="Refresh open apps", command=self.refresh).pack(pady=5)
        ttk.Label(root, text="One-time code from Main Agent → desktop_apps → pair").pack()
        self.code = ttk.Entry(root, show="•", width=50);
        self.code.pack(pady=5)
        self.connect_button = ttk.Button(root, text="Connect selected apps", command=self.pair)
        self.connect_button.pack(pady=5)
        self.status = tk.StringVar(value="Stopped. Select apps and pair to start.")
        ttk.Label(root, textvariable=self.status, wraplength=630).pack(pady=8)
        tk.Button(root, text="STOP / Take over", bg="#a02020", fg="white", command=self.stop).pack(fill="x", padx=18,
                                                                                                   pady=8)
        ttk.Label(root,
                  text="Clicks and text changes require your approval below. Password fields are excluded.").pack()
        self.preview = tk.Text(root, height=9, state="disabled");
        self.preview.pack(fill="both", expand=True, padx=18)
        row = ttk.Frame(root);
        row.pack(pady=8)
        ttk.Button(row, text="Allow this action", command=self.approve).pack(side="left", padx=8)
        ttk.Button(row, text="Reject", command=self.reject).pack(side="left", padx=8)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        root.after(1000, self.tick)

    def refresh(self):
        if self.client.token:
            self.status.set("Stop before changing the allowed apps.");
            return
        try:
            self.candidates = self.apps.candidates()
        except PermissionError as exc:
            self.candidates = []
            self.list.delete(0, tk.END)
            self.status.set(str(exc))
            return
        self.list.delete(0, tk.END)
        for window in self.candidates:
            try:
                identity = self.apps.identity(window)
                self.list.insert(tk.END, f"{window.window_text()[:90]} — {Path(identity[0]).name}")
            except Exception:
                self.list.insert(tk.END, "Unavailable app (do not select)")

    def request_accessibility(self):
        if self.client.token:
            self.status.set("Stop before changing Accessibility permission.")
            return
        self.apps.request_accessibility()
        self.refresh()

    def pair(self):
        # A second click must never stop a healthy session and submit its cleared
        # one-use code. Incomplete selections also keep the pending offer intact.
        if self.client.token:
            self.status.set("Already connected. Use Stop before changing allowed windows or reconnecting.")
            return
        if self.connect_offer and self.connect_offer["expires"] <= time.monotonic():
            self.stop()
            self.status.set("Connection request expired. Click Connect apps in Agency again.")
            return
        selected = [self.candidates[i] for i in self.list.curselection()]
        if not selected:
            self.status.set("Select at least one open app window, then click Connect selected apps.")
            return
        code = self.code.get().strip()
        try:
            Client.validate_pairing_code(code)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        try:
            self.stop()
            self.apps.select(selected)
            self.client.pair(code)
            self.code.delete(0, tk.END)
            self.connect_button.configure(state="disabled")
            self.status.set("Connected. Only selected app windows are allowed.")
        except Exception as exc:
            self.stop();
            self.status.set(str(exc))

    def stop(self):
        if getattr(self, "connect_button", None) is not None:
            self.connect_button.configure(state="normal")
        self.pending = None
        self.connect_offer = None
        self.code.delete(0, tk.END)
        while True:
            try:
                self.connect_offers.get_nowait()
            except Empty:
                break
        self.apps.select([])
        try:
            self.client.stop()
        except Exception:
            pass
        self.show_preview("")
        self.status.set("Stopped. Request a fresh code to reconnect.")

    def show_preview(self, value):
        self.preview.configure(state="normal");
        self.preview.delete("1.0", tk.END)
        self.preview.insert(tk.END, value);
        self.preview.configure(state="disabled")

    def complete(self, command, reject=False):
        return self.client.perform_command(command, self.apps.execute, reject=reject)

    def approve(self):
        command, self.pending = self.pending, None
        self.show_preview("")
        if command and self.client.token:
            try:
                self.complete(command)
            except Exception:
                self.stop()

    def reject(self):
        command, self.pending = self.pending, None
        self.show_preview("")
        if command and self.client.token:
            try:
                self.complete(command, reject=True)
            except Exception:
                self.stop()

    def tick(self):
        try:
            # The bridge thread only queues setup requests. All window selection,
            # Tk operations and final pairing remain on this local human UI thread.
            if self.connect_offer is None:
                try:
                    offer = self.connect_offers.get_nowait()
                except Empty:
                    offer = None
                if offer and offer["expires"] > time.monotonic():
                    if self.client.token:
                        self.status.set(
                            "A new connection was requested. Stop the current connection, then click Connect apps in Agency again.")
                    else:
                        self.connect_offer = offer
                        self.refresh()
                        self.list.selection_clear(0, tk.END)
                        self.code.delete(0, tk.END);
                        self.code.insert(0, offer["code"])
                        self.status.set(
                            "Agency requested a connection. Select the windows you allow, then click Connect selected apps. Nothing is connected yet.")
                        self.root.deiconify();
                        self.root.lift()
            if self.connect_offer and self.connect_offer["expires"] <= time.monotonic():
                self.stop();
                self.status.set("Connection request expired. Click Connect apps in Agency again.")
            if self.pending and self.pending["expires_at"] <= time.time():
                self.pending = None;
                self.show_preview("Action expired. Agency must read again before retrying.")
            if self.client.token:
                response = self.client.post("/poll")
                if response["status"] == "stopped": self.stop()
                command = response.get("command")
                if command and command["action"] in {"invoke", "set_value"}:
                    # Check selected window now; execution checks it and the element again.
                    window = self.apps.window(command["window_id"])
                    self.pending = command
                    self.show_preview(json.dumps({**command, "window_title": window.window_text()[:300]}, indent=2))
                elif command:
                    self.complete(command)
        except Exception as exc:
            self.stop()
            self.status.set(str(exc) if isinstance(exc,
                                                   CompanionHTTPError) else "Connection lost or command blocked. Stopped; pair again.")
        finally:
            self.root.after(1000, self.tick)

    def close(self):
        self.stop();
        self.connect_server.shutdown();
        self.connect_server.server_close();
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk();
    Companion(root);
    root.mainloop()
