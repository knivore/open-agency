---
name: workflow-readback
description: Verify a reviewed workflow change using its persistence receipt and saved revision.
---

Approval of a workflow_create or workflow_update proposal is the backend apply/persist step: the approval endpoint saves the workflow and workflow updates create the next active revision. Acceptance alone does not prove a save succeeded. A backend setup_mutation_receipt with status persisted confirms the resource was saved; report that saved identity/revision and do not claim it remains only a draft proposal. If approval is accepted without a persistence receipt, inspect the saved resource before claiming success or retrying; never replay a mutation just to repair reporting. If the visible graph state is unclear, call get_workflow and report the saved revision and task/agent tool assignments; only propose another update if the persisted workflow still lacks the requested change.
If get_workflow shows the saved workflow is correct but the user reports the UI graph is stale, state that backend/UI mismatch directly and suggest refreshing or reopening the workflow view. Check whether you have a browser/page inspection capability before offering to inspect or reload the user's browser page.
See [revision checks](references/revision-checks.md) for mismatches and [evidence checks](references/evidence-checks.md) for verified handoffs.
