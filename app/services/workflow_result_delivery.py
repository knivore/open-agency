from typing import Any

from app.observability.redaction import Redactor, key_looks_secret


RESULT_PATH_KEY = "conversation_result_path"


def conversation_result_path(metadata: dict[str, Any]) -> list[str] | None:
    if RESULT_PATH_KEY not in metadata:
        return None
    path = metadata[RESULT_PATH_KEY]
    if not isinstance(path, list) or not 1 <= len(path) <= 8 or any(
        not isinstance(key, str) or not 1 <= len(key) <= 64 or not key.strip()
        or key.startswith("_") or key_looks_secret(key) for key in path
    ):
        raise ValueError("Select a result with one to eight nonempty public field names.")
    return path


def workflow_conversation_result(snapshot: Any, output: Any) -> str | None:
    metadata = snapshot.get("metadata") if isinstance(snapshot, dict) else None
    if not isinstance(metadata, dict):
        return None
    try:
        path = conversation_result_path(metadata)
    except ValueError:
        # Older or imported runs may have an unvalidated workflow snapshot.
        return None
    if path is None:
        return None

    result = output.get("final_output", output) if isinstance(output, dict) else output
    for key in path:
        if not isinstance(result, dict):
            return None
        result = result.get(key)
    if not isinstance(result, str) or not 1 <= len(result.strip()) <= 480:
        return None
    text, matched_secrets = Redactor().redact_text(result.strip())
    return " ".join(text.split()) if not matched_secrets else None
