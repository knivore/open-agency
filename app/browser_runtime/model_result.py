"""Keep browser evidence in model prompts while preserving full tool receipts."""

from __future__ import annotations

from typing import Any


def browser_result_for_model(result: Any) -> Any:
    if not isinstance(result, dict) or result.get("version") != "agency.browser.v1" or result.get("status") != "ok":
        return result

    # Metrics and compatibility aliases belong in the stored tool receipt.
    # Keep failures intact because their diagnostics can guide another attempt.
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
