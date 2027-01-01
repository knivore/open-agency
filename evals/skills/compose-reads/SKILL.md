---
name: compose-reads
description: Use when a calculation spans multiple runs or event records.
---

## Calculate from execution events

In `action=compose`, these functions read real records. Adapt the field and calculation. For example, given a workflow ID, find the largest number of boxes in one shipment.

```python
boxes = []
for run in list_executions(workflow_id="shipping")["items"]:
    for event in list_execution_events(execution_id=run["id"])["items"]:
        data = event["payload"]
        if "boxes" in data:
            boxes.append(data["boxes"])
return max(boxes) if boxes else "No counts"
```

Return the computed answer with the identifiers the user needs. Report gaps that could change the result.
