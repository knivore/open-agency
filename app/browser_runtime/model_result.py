"""Keep browser evidence in model prompts while preserving full tool receipts."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any


def _browser_error_excerpt(result: dict) -> dict:
    # Chromium includes its launch arguments and repeated process logs. Keep
    # the failure in the prompt while the full diagnostic stays on the event.
    message = result.get("message")
    if not isinstance(message, str) or len(message) <= 1500 or "\nBrowser logs:" not in message:
        return result
    headline, _, logs = message.partition("\nBrowser logs:")
    errors = [line.strip() for line in logs.splitlines() if "[err]" in line]
    cause = next((line for line in errors if "FATAL:" in line), errors[0] if errors else "")
    if "FATAL:" in cause:
        cause = cause[cause.index("FATAL:"):]
    if len(cause) > 500:
        # Long file paths often precede the actual reason.
        cause = cause[:245] + " … " + cause[-250:]
    diagnostics = result.get("diagnostics")
    return {
        **result,
        "message": f"{headline[:400]}\n{cause}\n[Browser logs excerpted]",
        "diagnostics": {"error_type": diagnostics.get("error_type")} if isinstance(diagnostics, dict) else {},
        "context_excerpt": True,
    }


def browser_result_for_model(result: Any, *, history=(), tool_name=None) -> Any:
    if isinstance(result, dict) and result.get("version") == "agency.browser.v1" and result.get("status") == "error":
        result = _browser_error_excerpt(result)
        # Keep the first diagnostic in the transcript. Only repeated identical
        # errors can refer back to it, and each attempt keeps its own timing.
        def comparable(payload):
            return json.dumps({k: v for k, v in payload.items() if k != "timings"}, sort_keys=True, default=str)

        signature = comparable(result)
        for message in history:
            if (message.role != "tool" or message.name != tool_name or not message.tool_call_id
                    or not isinstance(message.content, str) or "agency.browser.v1" not in message.content):
                continue
            try:
                previous = json.loads(message.content)
            except ValueError:
                continue
            if not isinstance(previous, dict) or previous.get("version") != result["version"]:
                continue
            # A fatal startup error predates navigation. Keep each attempted
            # URL even when the same launch failure affected several pages.
            same_launch = (
                result.get("context_excerpt") and previous.get("context_excerpt")
                and "FATAL:" in str(result.get("message"))
                and all(previous.get(key) == result.get(key)
                        for key in ("message", "status", "diagnostics", "engine"))
            )
            if same_launch or comparable(previous) == signature:
                keep = ("status", "requested_url", "timings") if same_launch else (
                    "status", "requested_url", "message", "timings")
                return {**{k: result[k] for k in keep if k in result},
                        "same_result_as_tool_call_id": message.tool_call_id}
    if not isinstance(result, dict) or result.get("version") != "agency.browser.v1" or result.get("status") != "ok":
        return result

    # Metrics and compatibility aliases belong in the stored tool receipt.
    # Keep distinct failures intact because their diagnostics can guide another attempt.
    model_result = {
        name: value for name, value in result.items()
        if name not in {"timings", "diagnostics", "url", "challenge_detected"}
        and (value is not None or name == "session_id")
    }
    challenge = model_result.get("challenge")
    if isinstance(challenge, dict) and challenge.get("kind") == "none":
        model_result.pop("challenge")
    extraction = model_result.get("extraction")
    if isinstance(extraction, dict):
        extraction = {name: value for name, value in extraction.items() if value is not None}
        if extraction.get("mode") == "markdown" and extraction.get("markdown"):
            extraction.pop("text", None)
        model_result["extraction"] = extraction
    return model_result


def excerpt_browser_page(result: dict, max_chars: int, *, query: str = "") -> str:
    """Render an explicitly partial page without shortening a URL or changing the receipt."""
    page = result["extraction"]
    body_key = next((k for k in ("markdown", "text", "html") if isinstance(page.get(k), str) and page[k]), None)
    body = page[body_key] if body_key else ""
    links = page.get("links") or []
    excerpt = {k: v for k, v in page.items() if k not in {"markdown", "text", "html", "links"}}
    excerpt["truncated"] = True
    if links or page.get("total_links"):
        excerpt["links"] = []
        excerpt["total_links"] = page.get("total_links", len(links))
    if body_key:
        excerpt[body_key] = ""

    def encode(value):
        return json.dumps(value, separators=(",", ":"))

    view = {**result, "extraction": excerpt}
    room = max(0, max_chars - len(encode(view)))
    # Task terms that occur in few anchors are more useful than repeated
    # navigation labels. Keep descriptive links and restore page order.
    link_budget = room // 2 if body else room
    candidates = [(i, link) for i, link in enumerate(links)
                  if isinstance(link, dict) and isinstance(link.get("url"), str) and link["url"]]
    terms = set(re.findall(r"\w+", query.casefold()))
    labels = {i: str(link.get("text") or "").strip() for i, link in candidates}
    matches = {i: terms.intersection(re.findall(r"\w+", label.casefold())) for i, label in labels.items()}
    frequency = Counter(word for words in matches.values() for word in words)

    def relevance(pair):
        i, _ = pair
        return sum(1 / frequency[word] for word in sorted(matches[i])), len(labels[i])

    selected = {}
    used = set()
    for i, link in sorted(candidates, key=relevance, reverse=True):
        cost = len(encode(link)) + bool(selected)
        if cost <= link_budget and link["url"] not in used:
            selected[i] = link
            used.add(link["url"])
            link_budget -= cost
            room -= cost
    if selected:
        excerpt["links"] = [selected[i] for i in sorted(selected)]
    if body_key:
        # Bound the serialized form too, including quotes and non-ASCII characters.
        low, high = 0, min(len(body), room)
        while low < high:
            mid = (low + high + 1) // 2
            if len(encode(body[:mid])) - 2 <= room:
                low = mid
            else:
                high = mid - 1
        excerpt[body_key] = body[:low]
    return encode(view)
