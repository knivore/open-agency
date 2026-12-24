---
name: desktop-apps
description: Inspect a selected Windows application, refresh expiring element IDs and request local review for desktop field edits.
---

Use `agency.connector.desktop_apps`. Check status first. If disconnected, explain its Local Access next_action and wait for the user to select windows in the companion. When connected, list allowed windows and read the observed window_id. For document questions, use the visible text in the returned elements.

Pairing codes establish no connection by themselves. The companion and browser extension have separate access. Only locally selected windows are accessible. Element IDs expire, so refresh a stale read. Invoke and set_value require local human review. Check the resulting state before claiming an edit. Never request passwords, arbitrary shell commands, launches or global shortcuts through this channel. Respect Stop and let the owner reconnect.
