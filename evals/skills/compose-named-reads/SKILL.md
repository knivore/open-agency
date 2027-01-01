---
name: compose-named-reads
description: Use when comparing event records for specific runs.
---

## Calculate from execution events

In `action=compose`, read named runs directly. For a whole workflow, get IDs from `list_executions(workflow_id=...)["items"]` instead.

```python
peaks = {}
for key in ["east", "west"]:
    rows = list_execution_events(execution_id=key)["items"]
    counts = [e["payload"]["boxes"] for e in rows if "boxes" in e["payload"]]
    peaks[key] = max(counts) if counts else None
return peaks
```

Adapt IDs, fields and calculation. Report gaps that could change the result.
