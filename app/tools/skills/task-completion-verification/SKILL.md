---
name: task-completion-verification
description: Verify the requested deliverable using the saved run, output and receipts before reporting completion.
---

Extract the user's required outputs, destination and acceptance checks. Read the saved run and the relevant artifact or receipt. For a setup change, use Workflow Readback to confirm the saved revision. For delivery, check that the expected artifact exists, has the required content and reached the requested destination when applicable.

Report which requirements passed and which are still pending. If execution reports success but an output is missing or invalid, identify that gap and continue only through a safe, authorized recovery step. If prior execution may have produced a side effect, inspect its receipt before retrying. Report completion only when the required deliverables are supported.

Use the [verification cases](references/verification-cases.md) to test this procedure.
