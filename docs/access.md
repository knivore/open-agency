# Access: sign-in, sessions, API tokens and your profile

How people and programs prove who they are to the Open Agency backend, and how to manage that. Routes are in `app/api/routes/auth.py`, `api_tokens.py` and `users.py`; session rules in `app/services/local_auth.py`; the shared checks in `app/api/identity.py`. For connector secrets see [Credentials and connector health](credentials.md); for reaching the backend from another device see [Tailscale development access](tailscale.md).

## What is protected

Outside `APP_ENV=test`, one middleware requires an authenticated user on every request. Only these are open: `POST /auth/bootstrap`, `POST /auth/login`, `GET /setup/status`, `/health`, the API docs (not in production), CORS preflight, and ingress routes that verify their own token or signature (workflow and channel webhooks, voice and desktop pairing). A request is authenticated by either:

1. **A bearer token**: `Authorization: Bearer agt_...`. This is a local sign-in session or an API token. It must exist, not be revoked and not be expired (401 "Invalid or revoked API token" otherwise).
2. **Trusted identity headers** (`x-agency-user-id` or `x-agency-user-email`) sent by the Open Agency frontend server, accepted only together with the shared secret in `x-agency-internal-api-key` matching `AGENCY_INTERNAL_API_KEY`. Without that secret the headers are refused with 403 (tests excepted), and production refuses to start without the key. Never expose this key to browsers or put it in client code.

Disabled users are rejected on either path. Route-level scopes (for example `goals:write`) are enforced for bearer tokens; the trusted-header path acts as the signed-in user and is recorded as a management-console action.

## First run and sign-in

- `POST /auth/bootstrap` with `email`, `password` (at least 8 characters) and optional `display_name` creates the first local admin. It works once: when any admin already exists it returns 409. Run it from the Setup page rather than by hand.
- `POST /auth/login` with `email` and `password` returns `access_token`, `token_type: bearer` and the user. The session lasts 24 hours and carries every scope. After 5 failed attempts for an email within 60 seconds you get 429 with `Retry-After: 60`; the counter is in memory and resets when the backend restarts. Wrong credentials give 401 "Invalid email or password".
- `GET /auth/me` returns the user for the bearer token (401 without one).
- `PATCH /auth/me/credentials` changes your sign-in email and/or password. It needs the real bearer session (identity headers alone are not enough) plus `current_password`, and at least one of a different `email` or a `new_password` (8+ characters). A taken email returns 409. All your local sessions are revoked: the response has `reauthentication_required: true` and the number revoked, so sign in again. Accounts without a local password (for example federated sign-in) get 409.

## API tokens

Use an API token for scripts and integrations instead of your session. They are managed by their owner only: another user's token reads as 404.

| Task | Route |
| --- | --- |
| See assignable scopes | `GET /api-tokens/scopes` |
| Create | `POST /api-tokens` with `name`, `scopes`, optional `expires_at` and `metadata` |
| List yours | `GET /api-tokens` |
| Read one | `GET /api-tokens/{id}` |
| Revoke | `POST /api-tokens/{id}/revoke` |
| Recent use | `GET /observability/api-tokens/activity` (`limit` 1-100, default 20; optional `token_id`) |

- The full token (prefix `agt_`) is returned **once**, in the `token` field of the create response. Only a hash is stored, so lose it and you must create a new one. Listings show a prefix and last four characters.
- Scopes come in read/write pairs for agents, conversations, workflows (plus `workflows:run`), executions, operators, goals, integrations, models, tools, memory, personas and schedules, and `webhooks:manage`. Unknown scopes return 422 listing the allowed ones. Grant the least you need.
- A token created with an API token can only carry scopes that calling token already has, so a leaked token cannot mint a broader one.
- Revoking takes effect on the next request. Set `expires_at` for anything temporary.
- Creation and revocation are recorded in runtime operations without the secret.

## Your profile

- `GET /me` returns your user record without secrets.
- `PATCH /me/profile` with `display_name` (1-120 characters) and `timezone` (a valid IANA name such as `UTC` or `Asia/Singapore`) updates what the UI shows and the timezone it uses. Nothing else can be changed through it.
- `PUT /me` and `POST /users/sync` are for the frontend identity bridge. They need the trusted-identity secret, may refresh profile fields, and never grant roles or reactivate a disabled user.

## Administrators

- `GET /users` (optionally `?email=`) and `GET /users/{id}` look users up.
- `DELETE /users/{id}` disables a user. It needs the `admin` role and the `integrations:write` scope, and also disables that user's active OneCLI identity mappings so their agents lose injected credentials.
