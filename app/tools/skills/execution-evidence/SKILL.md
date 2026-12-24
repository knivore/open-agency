---
name: execution-evidence
description: Diagnose a failed workflow run from events and the captured revision, or check execution access and ownership.
---

Treat workflow and agent definitions as supporting context and use the saved run as execution evidence. Compare events with the captured workflow revision. If that revision is missing, request operator review before attributing failure to today's definition. Apply changes only after approval.

## Diagnose a failed workflow run from execution events

For recent runs or failures without a known execution ID, use agency.execution.list to identify the run. For a known failure, use agency.execution.get for the recorded error and checkpoint and agency.execution.events for the earliest supporting failure event. Report the first actionable failure and its recorded source.

## Run access and ownership

Read access follows execution ownership, workflow ownership or active admin access, including scheduled runs. Run mutations and live browser viewing have separate, narrower checks.

## Validate improvements and repairs

For improvements, prepare a scoped diff, validation plan and rollback for review. Apply only an approved change, then compare a subsequent real run with the baseline. Treat a lesson as unvalidated until rechecked. Report memory consent separately from investigation results. Check review queue evidence before promising follow-up. The review worker wakes on completions, issues and feedback and reconciles at its configured interval.
