---
name: compose-checked-reads
description: Calculate over execution events and preserve missing measurements.
---

## Calculate from execution events

In `action=compose`, adapt the field and calculation. For shipment events, find the largest box count. Check for missing data before computing a result.

```python
boxes = []
for run in list_executions(workflow_id="shipping")["items"]:
    for event in list_execution_events(execution_id=run["id"])["items"]:
        data = event["payload"]
        if data.get("boxes") is None:
            return ["missing", run["id"], event["sequence"]]
        boxes.append(data["boxes"])
return max(boxes) if boxes else "No counts"
```

Zero is a count. Return the requested IDs and values or identify the gap.
