# Credentials and connector health

Operator guide to the credential records Open Agency keeps for connectors and tools: how to register one, look it up, rotate or revoke it, and check that it still works. Routes live in `app/api/routes/credentials.py` and `app/api/routes/connectors.py`; the rules live in `app/services/credentials.py` and `app/services/connectors.py`.

Installing a connector through its guided setup (setup sessions, installations, Telegram link, WhatsApp setup) is covered in [Credential gateway operations](onecli.md). This page covers the credential records themselves.

## Core idea: store a reference, never the secret

A credential record holds a `secret_ref`, a pointer into a secret store. Keep raw values in the secret store. Treat database exports as sensitive even when credentials use references.

- Requests that carry raw secret fields (`access_token`, `api_key`, `apikey`, `authorization`, `client_secret`, `password`, `raw_secret`, `refresh_token`, `secret`, `token`, `value`) are rejected with "Raw secret material must be stored in the secret store and referenced by secret_ref".
- Allowed `secret_ref` schemes are `env://`, `env:`, `onecli://` and `secret://`. The identifier must be non-empty, contain no whitespace and no `..`.
- `onecli://` refs must sit under `onecli://users/<your user id>/`, so one owner cannot point at another owner's vault entries.
- `env` refs must be named in `AGENCY_CREDENTIAL_ENV_ALLOWLIST`. This comma-separated list defaults to empty. Avoid `*`, which allows every variable. The check is skipped when `APP_ENV=test`.
- `secret://agency/installations/...` refs must belong to one of your own connector installations.
- Responses omit `secret_ref` and return `secret_ref_configured` (bool) and `secret_ref_scheme` instead. Metadata and rotation policy are redacted before they are returned.

## Credential lifecycle

Credentials are owner-isolated: another user's credential, or a missing one, returns 404 "Credential not found". Reading needs the `integrations:read` scope; everything that changes state needs `integrations:write`.

| Task | Route |
| --- | --- |
| Create a generic credential | `POST /credentials` |
| List your credentials | `GET /credentials` |
| Read or update one | `GET /credentials/{id}`, `PUT /credentials/{id}` |
| Update connector-specific fields | `PUT /credentials/{id}/connector` |
| Revoke | `POST /credentials/{id}/revoke` |
| Rotate | `POST /credentials/{id}/rotate` |
| Delete (soft delete) | `DELETE /credentials/{id}` returns `{"deleted": true, "id": ...}` |

A credential has a `status`: `active`, `revoked`, `disabled` or `rotation_required`. It also records `last_rotated_at`, `expires_at`, `revoked_at`, `secret_version`, a `rotation_policy` object and free-form `metadata`.

- **Revoke** sets the status to `revoked` and stamps `revoked_at`. For `onecli://` refs it also disables your active OneCLI identity mappings (reason `credential_revoked`), so agents stop receiving injected access immediately. Delete does the same with reason `credential_deleted`.
- **Rotate** sets the status back to `active`, stamps `last_rotated_at`, clears `revoked_at` and increments `secret_version`. The optional JSON body can replace `secret_ref`, merge `metadata` and replace `rotation_policy`. Rotate after you have put the new secret in the store; Open Agency never sees the value.

## Connector credentials

Connector routes validate provider-specific fields and ensure the right shape of metadata.

| Task | Route |
| --- | --- |
| Read the field schema for a provider | `GET /credentials/connectors/{provider_key}/schema` |
| Dry-run validation without saving | `POST /credentials/connectors/{provider_key}/validate` |
| Create a credential for a provider | `POST /credentials/connectors/{provider_key}` |
| Find the credential for a provider | `POST /credentials/connectors/resolve` |

Run `schema` first to see what the provider needs, `validate` until it passes, then create.

`resolve` takes `provider`, optional `filters` (matched against credential metadata, for example an account or instance identity) and `status` (default `active`). The result `status` is one of:

- `matched`: exactly one credential; returned as a summary (id, name, status, identity summary, rotation timestamps, `secret_version`, redacted metadata).
- `ambiguous`: several match; add identity filters or pick a credential id.
- `not_found`: none match.

The route answers 404 when nothing matches. Resolve returns summaries only and never the secret.

## Health checks

| Task | Route | Scope |
| --- | --- | --- |
| Check a credential now | `POST /integrations/connectors/{credential_id}/test` | `integrations:write` |
| Same check by GET | `GET /integrations/connectors/{credential_id}/health` | `integrations:read` |

Both run a connector health check and record an audit execution (`audit_execution_id` in the response). The result has `ok`, `provider`, `credential_name` and an `error` when it failed. Providers without a health check report `ok: false` with "Credential provider is not supported by connector health checks yet." A missing credential returns 404.

## History and retention

Every test is kept as history so you can see when a connector started failing.

| Task | Route |
| --- | --- |
| List history across credentials | `GET /integrations/connectors/history` |
| List history for one credential | `GET /integrations/connectors/{credential_id}/history` |
| Prune across credentials | `DELETE /integrations/connectors/history` |
| Prune one credential | `DELETE /integrations/connectors/{credential_id}/history` |

List filters: `limit` (1-100, default 20), `offset`, `status`, `started_after`, `started_before`, and `provider` on the cross-credential route. Prune accepts `status`, `started_before`, `keep_latest` (0-1000) and, on the cross-credential route, `provider`. Use `keep_latest` to trim old rows while preserving the newest few.

Automatic pruning is off by default. Enable it with:

| Setting | Default |
| --- | --- |
| `CONNECTOR_HEALTH_HISTORY_RETENTION_ENABLED` | `false` |
| `CONNECTOR_HEALTH_HISTORY_RETENTION_INTERVAL_SECONDS` | `3600` |
| `CONNECTOR_HEALTH_HISTORY_RETENTION_DAYS` | `30` |
| `CONNECTOR_HEALTH_HISTORY_RETENTION_MAX_PER_CREDENTIAL` | `20` |
