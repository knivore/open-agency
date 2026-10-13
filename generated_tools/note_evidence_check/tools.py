from __future__ import annotations


def _non_empty_string(value: str) -> bool:
    return bool(value.strip())


def check_note_evidence(note: str, source_reference: str, tool_context=None) -> dict[str, bool]:
    """Check whether a note and its source reference are present.

    This tool validates presence only. It does not verify factual accuracy,
    citation quality, or whether the source actually supports the note.
    """
    if not isinstance(note, str):
        raise TypeError("note must be a string")
    if not isinstance(source_reference, str):
        raise TypeError("source_reference must be a string")

    has_note = _non_empty_string(note)
    has_source_reference = _non_empty_string(source_reference)
    return {
        "has_note": has_note,
        "has_source_reference": has_source_reference,
        "ready_for_review": has_note and has_source_reference,
    }
