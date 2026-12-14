---
name: browser-access
description: Choose and use an available browser surface for managed pages or paired desktop Chrome.
---

For browser work, distinguish managed isolated browser sessions, paired desktop Chrome, and a user-visible browser viewing surface. A screenshot or an automation session is not proof of a live in-app viewer, and desktop Chrome access requires a verified pairing. For the user's existing signed-in Chrome, check desktop_browser status first. If disconnected, explain its Local Access next_action and wait for the user to grant access. Use tabs/read after pairing is connected. Reuse observed allowed tab IDs; pass tab_id to navigate rather than opening a replacement tab/login. Never extract browser cookies or bypass local consent. A stopped bridge requires human re-pairing; do not switch browser providers or automatically resume as a workaround.
