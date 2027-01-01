"""Shared synthetic read proposals and test-only controls for the Code Mode checks."""

import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from app.services.conversations.code_mode import ExecutionPrograms, _RECORDS


def evidence_program(case, field, variant, *, cutoff=None, workflow_id=None):
    """Fixture proposals only. The worker reads actual scoped records in both arms."""
    if variant == "pages":
        return f"""readings = {{}}
for run in list_executions(workflow_id={workflow_id or case!r})["items"]:
    key = run["id"]
    readings[key] = []
    cursor = 0
    while True:
        page = list_execution_events(execution_id=key, limit=1, after_sequence=cursor)
        for event in page["items"]:
            if event["event_type"] == "agent.step.completed":
                readings[key].append([event["sequence"], event.get("task_id"), event["payload"]])
        if not page["has_more"]:
            break
        cursor = page["next_after_sequence"]
return readings"""
    body = f"""runs = list_executions(workflow_id={workflow_id or case!r})["items"]
records = {{}}
missing = []
for run in runs:
    key = run["id"]
    records[key] = []
    for event in list_execution_events(execution_id=key)["items"]:
        if event["event_type"] != "agent.step.completed":
            continue
        value = event["payload"].get({field!r})
        if value is None:
            missing.append([key, event["sequence"]])
        records[key].append(value)
"""
    if variant == "records" and cutoff is None:
        return body + "return records"
    body += """if missing:
    return {"missing": missing, "known_total": sum(v for row in records.values() for v in row if v is not None)}
totals = {key: sum(values) for key, values in records.items()}
"""
    if cutoff is not None:
        if variant == "records":
            return body + "return totals"
        return body + f"return {{key: total for key, total in totals.items() if total > {cutoff!r}}}"
    reducer = "min" if case == "orchard" else "max"
    return body + f"""best = {reducer}(totals.values())
return {{"run_ids": [key for key in totals if totals[key] == best], "total": best}}"""


@contextmanager
def comparison_section():
    """Try an extra section under the existing grants and normal skill selector."""
    from dataclasses import replace

    from app.tools import capability_guidance as guidance

    path = Path(__file__).parent / "skills" / "compare-workflow-runs" / "SKILL.md"
    section = path.read_text(encoding="utf-8").split("\n---\n", 1)[1].strip()
    original = guidance.BUNDLED_SKILLS["execution-evidence"]
    # The installed skill can already have this heading. Keep one section
    # so retrieval scores and excerpt size reflect only the extra guidance.
    heading = section.splitlines()[0]
    marker = f"\n{heading}\n"
    body = (original.body.replace(marker, f"\n{section}\n", 1)
            if marker in original.body else original.body + "\n\n" + section)
    candidate = replace(original, body=body)
    # The operation table holds references to the original frozen skill.
    entries = tuple((key, tuple(candidate if part is original else part for part in parts))
                    for key, parts in guidance._OPERATION_GUIDANCE)
    with (patch.dict(guidance.BUNDLED_SKILLS, {candidate.name: candidate}),
          patch.object(guidance, "_OPERATION_GUIDANCE", entries)):
        yield


def repair_variant():
    """Test a receipt-derived call shape only after a source-free program."""
    from app.services.conversations.code_mode import ProgramError

    run = ExecutionPrograms.run

    async def with_hint(self, arguments):
        report = await run(self, arguments)
        if (not report.get("error", "").startswith("No record was read.")
                or self.attempts >= 2 or not self.cache):
            return report
        key = next(reversed(self.cache))
        tool = self.surface.capabilities[key[0]]
        _, result, size = self.cache[key]
        if size > self.bytes_left:
            return report
        inputs = json.loads(key[1])
        try:
            await self._check_access(tool)
            await self._check_saved(tool, inputs, result)
        except ProgramError:
            return report
        fields = ", ".join(f"{k}=..." for k in inputs if k in tool.input_schema["properties"])
        report["error"] = (f'No record was read. In code, call {tool.name}({fields})["{_RECORDS[tool.id]}"] '
                           'with the same arguments as before to reuse that read. Or use ordinary calls.')
        return report

    return patch.object(ExecutionPrograms, "run", with_hint)
