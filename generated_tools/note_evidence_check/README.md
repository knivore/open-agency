# Note Evidence Check

`note_evidence_check` is a small, pure generated-tool package for checking whether a supplied note has a non-empty
source reference. It is intended to be published later as a reusable Agency tool that can be granted to workflow agents
or used by the main agent after the normal approval flow.

## Usage

```python
from generated_tools.note_evidence_check.tools import check_note_evidence

result = check_note_evidence(
    note="Demo project Maple: prepare an outline.",
    source_reference="[V1]",
)

assert result == {
    "has_note": True,
    "has_source_reference": True,
    "ready_for_review": True,
}
```

Blank or whitespace-only values are treated as missing. Non-string inputs raise `TypeError` with a clear message naming
the invalid field.

## Rationale

Second-brain review workflows should not treat uncited notes as ready for human review. This package provides a minimal
deterministic presence check that can be reused before a note becomes a review candidate.

## Limits

This checks presence only, not factual accuracy. It does not inspect external sources, score evidence quality, write
Memory, publish Persona content, use credentials, access personal files, or call the network.

## Package Contract

- Package id: `note_evidence_check`
- Module root: `generated_tools.note_evidence_check`
- Callable: `check_note_evidence`
- Inputs: `note: str`, `source_reference: str`
- Output: booleans `has_note`, `has_source_reference`, and `ready_for_review`

## Publish Flow

1. Run the standard-library test suite.
2. Publish a ToolDefinition through `agency.tool.workspace.publish`.
3. Assign the published tool to specific agents or workflows through the normal approval-mediated update path.
