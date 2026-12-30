"""Identify OneCLI channel sends consistently in task receipts and model context."""

import re


def is_discord_post(arguments: dict) -> bool:
    return (arguments.get("credential_mode") == "onecli"
            and str(arguments.get("method")).upper() == "POST"
            and re.fullmatch(r"https://discord\.com/api/v\d+/channels/(?:\d+|\{channel_id\})/messages/?",
                             str(arguments.get("url"))) is not None)
