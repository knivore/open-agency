# Setup and onboarding endpoints

The browser **Setup** page and scripted installs use the same backend endpoints under `/setup`. Use this guide to
automate first-run configuration, check why a fresh install is not ready, or manage the optional OpenVoice voice and
the saved public-tunnel preference. For the click-through flow, see the [documentation website](http://localhost:3000/docs).

## Check whether an install is ready

`GET /setup/status` is one of three public API paths (with `POST /auth/bootstrap` and `POST /auth/login`), because a new
install has no user to sign in as. It returns `ready`, a `next_path` (`/assistant` when ready, otherwise `/setup`) and a
`blockers` list. Each blocker names the next thing to fix:

| Blocker | Meaning | Fix |
| --- | --- | --- |
| `database_not_configured` / `database_unreachable` | No database URL, or it cannot be reached. | Check `DATABASE_URL` and the database service in the [runbook](runbook.md). |
| `no_users` / `no_admin_user` | No account, or no account with the `admin` role. | Create the first local administrator through Setup (`POST /auth/bootstrap`). |
| `no_model_profiles` | No usable model profile. | Create one, see below. |
| `main_agent_not_configured` | No active Main Agent. | Create it, see below. |

The response also reports user counts, whether a bootstrap model is configured, and a summary of OpenVoice. The public
summary omits local filesystem paths on purpose; the authenticated OpenVoice endpoint returns the detail.

## Create the first model and Main Agent

The user chooses the display name in **Agent name** during [setup](http://localhost:3000/setup). For a scripted
install, pass the same choice as `agent_name` when creating the main agent. Omitting it uses `Main Agent`.
Once an active main agent exists, repeating this call preserves its name even if you change the model.

Both calls need the `models:write` scope and are safe to repeat: they write fixed record ids, so a repeat updates the
existing profile or Main Agent instead of creating a second one.

1. `POST /setup/model-profile` with `provider`, `model` and, depending on the provider, `api_key` or `base_url`. Only
   two providers are supported here: `openai` (requires an API key; base URL defaults to the OpenAI API) and `ollama`
   (base URL defaults to `http://localhost:11434`). Any other value returns 422. Use the
   [model profiles](model-profiles.md) pages for other providers.
2. `POST /setup/main-agent` with the returned `model_profile_id` and an optional `agent_name` (default `Main Agent`). If an
   active Main Agent exists, its default model profile is switched to the one you pass; otherwise a new one is created.

Optionally, `POST /setup/recommended-agents` (scope `agents:write`) creates the supporting agents. The flags
`include_coder`, `include_embedding` and `include_evaluation` all default to `true`. The response returns the created
agent ids, plus the embedding model profile id. It reuses the same provisioning as `make sync-recommended-agents`, so
the two stay aligned (see [Main Agent](main-agent.md)).

## Choose a public tunnel

Webhooks and remote access need a public URL. The launcher decides the provider at startup; Setup lets you save a
preference for later starts (the launcher precedence and flags are in the [runbook](runbook.md)).

- `GET /setup/tunnel-preference` returns the saved preference, the current public webhook URL, what the chosen provider
  needs for a custom domain, and the state of any pending reload.
- `PUT /setup/tunnel-preference` needs the `integrations:write` scope. Send `provider` (`auto`, `none`, `ngrok` or
  `cloudflare`), an optional `custom_domain` and `apply_now`.
  - A custom domain must be a bare HTTPS hostname (no path, port, query or credentials) and needs an explicit `ngrok` or
    `cloudflare` provider; `auto` and `none` reject it with 422.
  - The preference is stored in `.agency/tunnel-preference.json` with owner-only permissions. Provider tokens never go
    in that file.
  - Without `apply_now`, the change takes effect at the next launcher start (`restart_required` is always `true`).
  - With `apply_now`, the API only records a reload request. The host launcher performs it, so the request stays
    `requested` until a launcher supervisor picks it up. Check `runtime_control.state` (`idle`, `requested`, `applying`,
    `ready` or `failed`) and `runtime_control.supervisor_available`, which is `true` only when the launcher reported in
    within the last 10 seconds. If it stays `false`, restart with `./agency restart`.

## Optional OpenVoice voice

OpenVoice is an optional local text-to-speech provider (see [Tools](tools.md) for how the voice tool selects it).
All four endpoints need the `tools:read` (status) or `tools:write` scope.

- `GET /setup/openvoice` reports `ready` (runtime installed and the base English checkpoints present),
  `supports_cloning` (all checkpoints present), missing files and the selected voice.
- `PUT /setup/openvoice` sets `default_voice` to one of `friendly` (default), `default`, `cheerful`, `excited`,
  `whispering`, `shouting`, `sad`, `angry` or `terrified`. Anything else returns 422.
- `POST /setup/openvoice/install` downloads or repairs the checkpoints. It skips files that already match their expected
  checksum unless you send `force: true`. It fails with 422 if the OpenVoice runtime is not in the backend image (rebuild
  the image first) and with 502 if a download fails.
- `POST /setup/openvoice/test` synthesizes a sample (`text` up to 500 characters) with the selected voice and returns it
  as base64 WAV. It returns 409 until the install is ready. Each test writes a new file under `voice/diagnostics`, so
  clear that prefix occasionally. Generated voice output must carry an AI disclosure, and the test sets it.
