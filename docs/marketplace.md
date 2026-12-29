# Workflow marketplace

The marketplace shares workflows between users on one Open Agency instance and imports workflow definitions from outside. Imported workflows always arrive as untrusted drafts. Routes are in `app/api/routes/marketplace.py`, under `/marketplace/workflows`. Everything that changes state needs the `workflows:write` scope.

## Find and reuse

- `GET /marketplace/workflows` lists workflows that are visible: approved by an admin, or published through normal workflow versioning. `GET /marketplace/workflows/{id}` reads one; anything not visible is 404.
- `POST /marketplace/workflows/{id}/clone` copies a visible workflow into your own workspace as `[CLONE] <name>`: new id, you as owner, `marketplace_status: draft`, version `1.0.0` and unpublished. Review and test the clone before running it.

## Share your workflow

1. `POST /marketplace/workflows/{id}/submit` (workflow owner or admin) marks it `pending`.
2. An admin calls `POST .../approve` (becomes visible to everyone) or `POST .../reject`. Both require the `admin` role and record the reviewer and time. Non-admins get 403.

Publishing a workflow through normal versioning also makes it visible without this review.

## Import from a file or URL

1. **Preview.** `POST /marketplace/workflows/preview` with either an inline `workflow` object or a `source_url`. It returns the workflow, `validation_errors` and `validation_warnings`, `risk_labels`, `high_risk`, and `requires_import_approval`, plus source id, version and SHA-256 when fetched. Nothing is saved.
2. **Import.** `POST /marketplace/workflows/import` takes the same body plus `approve_high_risk`. Validation errors return 400. If the workflow uses high-risk capabilities (`shell`, `filesystem`, `browser`, `network`, `mcp`, `credentials`, `dangerous`, `local_privileged_execution`), import returns 409 with the preview until you resend with `approve_high_risk: true`. Read the labels before approving.

Remote fetch rules: HTTPS only; `localhost`, `.local` names and private, loopback, link-local or multicast IPs are refused; redirects are not followed; 10 second timeout; 1,000,000 byte limit (413). Pass `expected_sha256` (64 hex characters) to pin the content; a mismatch is refused. Optional `source_id` and `source_version` are recorded, or read from the remote payload. The payload may be a bare workflow, `{"workflow": ...}` or `{"data": {"workflow": ...}}`.

The imported workflow gets a new id, you as owner, `marketplace_status: draft`, unpublished revision 1, and provenance metadata (`marketplace_source_url`, `_source_id`, `_source_version`, `_source_sha256`, imported time and user) with `marketplace_untrusted_until_reviewed: true`. Review its tools and prompts, then publish or submit it like any workflow.
