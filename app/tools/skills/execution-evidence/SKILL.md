---
name: execution-evidence
description: Trace a saved workflow run or failure through its execution record and events.
---

For recent runs or failures without a known execution ID, use agency.execution.list to identify the run. For a known failure, use agency.execution.get for the recorded error and checkpoint and agency.execution.events for the earliest supporting failure event. Report the first actionable failure and its recorded source. Treat workflow and agent definitions as supporting context and use the saved run as execution evidence.
