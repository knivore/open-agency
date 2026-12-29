# Workflow ownership, publishing and governance review

Operator guide to who may change a workflow, how a version is published, and how to work through the governance review queue. Routes are in `app/api/routes/workflows.py`; the rules live in `app/services/workflows.py`. Sharing workflows with other users is covered in [Workflow marketplace](marketplace.md).

Reading needs `workflows:read`; everything that changes state needs `workflows:write`.

## Ownership

A workflow keeps its owners in `metadata.owner_ids`. Owners and admins can edit, delete, publish, clone and govern it; anyone else gets 403 "Workflow owner access is required". A workflow with no recorded owner is not claimed by the first reader: outside tests, an administrator must assign owners.

| Task | Route |
| --- | --- |
| List owners (owner or admin only) | `GET /workflows/{id}/owners` |
| Add owners | `POST /workflows/{id}/owners` with `{"owner_ids": ["user-id", ...]}` or a bare list |
| Remove an owner | `DELETE /workflows/{id}/owners` with `{"user_id": "..."}` (or `owner_id`) |

Adding keeps existing owners and removes duplicates; at least one id is required (400 otherwise). Removing does not check that an owner remains, so keep at least one.

## Publish, unpublish and clone

- `POST /workflows/{id}/publish` marks the workflow published and creates a new revision. The optional body can set `version` (default: keep the current one) and `published_at`; `restart_active_executions: true` asks the platform to replace runs that are currently active with the new revision. Without it, active runs are left alone.
- `POST /workflows/{id}/unpublish` does the opposite, with optional `version` and `unpublished_at`, and also creates a new revision.
- `POST /workflows/{id}/clone` copies a workflow you own or administer as `Copy of <name>`, with a new id, you as the only owner, `marketplace_status: draft`, and unpublished. Use it to try a change without touching the original. Cloning someone else's published workflow goes through the [marketplace](marketplace.md).

Past revisions stay readable through `GET /workflows/{id}/versions` and `GET /workflows/{id}/versions/{revision}`.

## Governance review queue

Governance tracks two kinds of record on a workflow: `improvement_proposal` (a change the monitoring or main agent suggested) and `steering_approval` (an operator approval about how a run should be steered). Any other record kind is rejected with 400.

`GET /workflows/{id}/governance/review-queue` (optional `limit` 1-100, default 20) returns what needs attention:

- `summary` counts: proposals, steering approvals, actionable items, orphaned approvals and remediation candidates.
- `items`: open records, most urgent first. Resolved records appear only if they can be reopened. Each has a `priority`, its audit result, linked evidence and the `next_actions` allowed now.
- `proposals`, `steering_approvals` and `orphaned_approvals` (approvals whose record is gone), `recommendations`, and a `remediation_preview` that is a dry run and changes nothing.

Work an item with these owner-or-admin routes, all POST routes under `/workflows/{id}/governance/`:

| Action | Route | Effect |
| --- | --- | --- |
| Attach evidence | `action/{record_kind}/{record_id}/attach-evidence` with `document_id` (optional `label`, `summary`, `metadata`) | Links a document to the record as evidence. |
| Request approval | `action/{record_kind}/{record_id}/request-approval` | Opens an approval request for the record. |
| Resolve | `action/{record_kind}/{record_id}/resolve` | Marks it done. |
| Dismiss | `action/{record_kind}/{record_id}/dismiss` | Closes it without acting. |
| Reopen | `action/{record_kind}/{record_id}/reopen` | Brings a closed record back. |

Resolve, dismiss and reopen are refused (400) while an approval request is linked to the record: settle the approval, or repair the link, first.

To find evidence, `GET /workflows/{id}/governance/document-suggest?record_kind=&record_id=` (optional `limit` 1-20) suggests documents for a record.

To do the common sequence in one call, `POST /workflows/{id}/governance/bundle/{record_kind}/{record_id}` attaches the top suggested document and requests approval. Both steps are on by default; body fields `attach_top_suggestion`, `request_approval`, `document_limit`, `evidence_label`, `evidence_summary`, `metadata` and `dry_run` adjust it. Run it with `dry_run: true` first to see `planned_steps`; a real run returns `applied_steps`.

Runtime controls and monitoring settings for the same workflow are described in [Frontend API](frontend-api.md).
