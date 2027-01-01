---
name: execution-evidence
description: Inspect workflow run history, event payload fields and events for each run. Compare execution records, diagnose failed runs, duplicate launches and check ownership or the captured revision.
metadata:
  read-hint: >-
    agency.workflow.list(name) -> id. agency.execution.list(workflow_id) -> items[].id.
    agency.execution.events(execution_id) -> items[].payload.
  page-surfaces: [runs.detail]
  page-tools: [agency.execution.get, agency.execution.events, agency.execution.list]
  page-hint: >-
    For run diagnosis call agency.execution.get and agency.execution.events with execution_id from runId.
    Check failed attempts. Compare agency.execution.list (workflow_id from workflowId) by schedule_id, scheduled_fire_at and replacement_of_execution_id.
    Briefly report recorded facts and what remains unknown.
---

Use the saved run and captured workflow revision as evidence. Definitions give context. If the revision is missing, request operator review before attributing a failure to the current definition. Changes require approval.

## Diagnose a failed workflow run from execution events

Find recent runs with agency.execution.list. For a known run, read the error and checkpoint with agency.execution.get and the earliest supporting failure event with agency.execution.events. Cite the first actionable failure and its source.

## Compare workflow runs

Resolve the workflow name to its ID. Use that ID to list runs. Read each run's events by run ID. Across runs, events can have different payload fields. Verify units and missing values before comparing results.

## Compare launches

Compare each run's trigger and replacement link. Different schedule IDs can explain simultaneous launches. A timestamp alone cannot prove a retry. Count only recorded attempts. An attempt number gives position. Distinguish timeouts from their causes.

## Run access and ownership

Execution owners, workflow owners and active admins can read runs, including scheduled runs. Mutations and live browser viewing have separate, narrower checks.

## Validate improvements and repairs

Prepare a scoped diff, tests and rollback for review. Apply approved changes only. Compare a later run with the baseline before trusting a lesson. Report memory consent separately. Verify review queue evidence before promising follow-up. The review worker wakes on completions, issues and feedback and reconciles at its configured interval.
