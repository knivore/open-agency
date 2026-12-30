# Platform Runbook

This runbook collects stable operator steps for the backend/runtime stack. Developer design details live in the focused
guides under `docs/`; curl-heavy Persona Factory examples live in `docs/persona-factory-cli.md`.

## Local Bring-Up

Start the local stack:

```bash
./agency start
```

Check service health and generated frontend environment:

```bash
./agency status
```

Stop the stack:

```bash
./agency stop
```

The launcher starts backend/runtime services, including the dedicated `browser-runtime`, and, when `../open-agency-fe`
exists, starts the frontend and writes `../open-agency-fe/.env.local`. Set `AGENCY_FRONTEND_ENABLED=false` for backend-only
startup. On first launch it generates `BROWSER_RUNTIME_SIGNING_SECRET` in `.env`; this is an internal capability-signing
key, not a credential an operator needs to obtain or rotate for routine local use.

For local development and the Codex-first chat path, this launcher is the preferred entrypoint. It starts the
FastAPI backend, Postgres, Redis, OneCLI, and Langfuse with Docker Compose. The backend entrypoint applies
Alembic migrations inside the container. Startup also runs the headless checks for the default main agent.
In this setup, `run_command` executes inside the Linux backend container. The
[native terminal acceptance test](testing.md#verify-the-main-agents-native-terminal-with-local-ollama) runs Agency and
its shell directly on Windows or macOS.

When the frontend is present, first-run local onboarding should normally happen in the browser at `/setup`: create the
local admin, connect a model profile, and finish the main-agent bootstrap there. Keep `scripts/setup.py` for
headless/operator recovery or provisioning flows rather than as the default user path.

If the frontend repo is absent and you are bringing up a backend-only local install, use:

```bash
python scripts/setup.py local-onboarding
```

That terminal command replicates the same first-run setup sequence without requiring `open-agency-fe`.

### Keep the local assistant available

Docker restarts a running backend, PostgreSQL, Redis, browser runtime, and containerized frontend when
its engine comes back. An explicit stop keeps those containers stopped. On a desktop host, Docker
and local Ollama also need to be running. A phone connection additionally needs its private HTTPS
listener. Use the health check above after a host restart. [Docker restart policy](https://docs.docker.com/engine/containers/start-containers-automatically/)

### Enable local voice in Assistant

1. Run `./agency start` with internet access. The Compose voice setup service downloads
   [Jarvis medium](https://huggingface.co/jgkawell/jarvis/tree/main/en/en_GB/jarvis/medium) for Piper
   (64 MB) and [Faster Whisper small.en](https://huggingface.co/Systran/faster-whisper-small.en)
   (486 MB). It checks file sizes and SHA-256 hashes before publishing each model in the
   `local_speech_models` volume. Later starts reuse verified files offline.
2. Complete main agent and language model setup. Open **Assistant** on localhost or the paired phone,
   enable voice and grant microphone access. Say “Hey” followed by the configured Main Agent name.
   Once **Listening** appears, ask “What is two plus three?” and listen for the reply.
3. If voice is unavailable, check `docker compose logs voice-setup`. A failed download leaves text chat
   available and system speech can cover missing Piper output. Retry with `./agency voice-setup` in Bash
   or `docker compose run --rm --no-deps voice-setup python /install/setup_local_speech.py /models`
   in PowerShell. Move aside any damaged model directory identified in the logs before retrying.
   Select **Retry recording** for a waiting recording.

For upgrades, set `AGENCY_INSTALL_LOCAL_SPEECH=true` and `AGENCY_INSTALL_LOCAL_PIPER=true` in `.env`
and rebuild with `docker compose up -d --build backend`. An existing custom
`AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR` or `AGENCY_LOCAL_PIPER_MODEL` skips that model's download.
Leave the paths blank for Compose defaults.

When local speech warms up, Agency prepares the fixed receipt, waiting, tool
and terminal approval phrases for PCM playback. The standby Piper process
remains available for the next answer. Only the four public phrases are
cached. Conversation replies and workflow details are rendered on demand.
If the microphone animates but you hear no reply, [check the voice request
from capture through playback](voice.md#local-assistant-and-companions).

If a name is hard to make out, say “Spell the name you just said.” The reply uses the spelling from the
conversation when available. Playback uses letter cues such as “D as in Delta.”

### Choose a local Piper reply voice

The Compose default for streaming audio and WAV is Jarvis medium at
`/app/data/local-speech/jarvis-medium/jarvis-medium.onnx`. The voice is independent of the wake name.
To switch voices, mount an ONNX model and its adjacent `.onnx.json` file and set
`AGENCY_LOCAL_PIPER_MODEL` to the model path inside the backend. To use system speech, set
`AGENCY_INSTALL_LOCAL_PIPER=false` and rebuild the backend. On native hosts, install Piper in a separate
virtual environment and set `AGENCY_LOCAL_PIPER_EXECUTABLE` to its executable and
`AGENCY_LOCAL_PIPER_MODEL` to the local model path.
[Piper CLI](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/CLI.md)

### Check Ollama concurrency for live voice

A single busy runner can keep a spoken correction waiting past Agency's
decision deadline. Test two parallel requests when the machine has GPU
memory to spare. This gives the same model room to interpret speech while
it continues generating. The setting belongs to the Ollama server and can
affect other applications that share it.

For a temporary test where the normal Ollama server is stopped, start
Ollama in its own terminal. Keep the usual network and model settings.

```bash
OLLAMA_NUM_PARALLEL=2 ollama serve
```

In a new PowerShell window on Windows use the following commands.

```powershell
$env:OLLAMA_NUM_PARALLEL = '2'
ollama serve
```

Use the [working voice trial](../evals/README.md#check-speech-during-a-reply)
and compare with the normal server. Confirm both requests use the intended
local profile, the original stream finishes once and the correction arrives
while that stream is active. On the tested laptop the 27B profile used
roughly 18 GB with two 12,288-token slots versus 16 GB with one. Check
placement with `ollama ps` and repeat under the actual camera or workflow
load before keeping the change. To undo this temporary test, stop the
test server, close its terminal and restart the usual Ollama application.

#### Keep a tested Windows setting

Check the current user value with
`[Environment]::GetEnvironmentVariable('OLLAMA_NUM_PARALLEL', 'User')` and record it before making
a change. Once the comparison passes, use PowerShell to persist the setting for that user.

```powershell
[Environment]::SetEnvironmentVariable('OLLAMA_NUM_PARALLEL', '2', 'User')
```

The setting takes effect when the desktop app next starts with the new environment. Wait for active
requests to finish before quitting and reopening it. After a model loads, check the Ollama server log
for `n_slots = 2` and the expected `n_ctx_slot`. To revert, restore the previous value using the same
command. If it was unset, use `$null` in place of `'2'` and restart when idle.

#### Test two slots without changing Windows Ollama

For a comparison using the installed Windows build, use a separate
PowerShell terminal with an unused loopback port. Let ongoing work finish.
Check `ollama ps` and free enough GPU memory for a second server before
loading the model. Close any other test server using port 11439.

```powershell
$env:OLLAMA_HOST = "127.0.0.1:11439"
$env:OLLAMA_NUM_PARALLEL = "2"
$env:OLLAMA_NO_CLOUD = "1"
ollama serve
```

Pass `--url http://host.docker.internal:11439` to the Docker Desktop
[overlap trials](../evals/README.md#check-speech-during-a-reply).
Check the server log for two slots with 12,288 context tokens each.
Use Ctrl+C and close this test terminal when finished. These environment
settings last only in that terminal. The desktop service on 11434 and
the saved Agency profile keep their original configuration.

On Docker Desktop with an NVIDIA GPU, the [separate Compose project](../docker/ollama-voice.compose.yml)
starts a local Ollama server on loopback port 11439. It reads installed
weights from disk and uses its own GPU memory. Let active work finish.
If the normal server has a large model resident, wait for it to unload
or stop the idle model first. Keep other GPU-heavy workloads closed for
the initial comparison. Run from the repository root in PowerShell.

```powershell
$env:AGENCY_OLLAMA_MODELS = "$HOME/.ollama/models"
$dc = @("compose", "-f", "docker/ollama-voice.compose.yml")
$env:AGENCY_VOICE_SLOTS = "2"
docker @dc up -d --wait
docker @dc exec -T ollama ollama list
```

Use the actual models directory if it differs. The mount is read-only.
Only the models directory is shared. Port 11439 accepts requests from
local clients without authentication. The service uses the image's own
Ollama version, which can differ from your Windows installation.

Run the [concurrency trial](../evals/README.md#check-speech-during-a-reply)
against `http://host.docker.internal:11439` from the Docker backend.
An Agency model profile must explicitly point at that URL to use the
service. Existing profiles keep their original server. To compare one
slot, wait for the trial to finish, set `$env:AGENCY_VOICE_SLOTS = "1"`,
repeat `docker @dc up -d --wait` and rerun the same trial. Check the
loaded model and release the test service when finished.

```powershell
docker @dc exec -T ollama ollama ps
docker @dc down
Remove-Item Env:AGENCY_VOICE_SLOTS, Env:AGENCY_OLLAMA_MODELS
```

The Windows application can reload its original model on the next request.

### Warm the local Ollama model before a voice session

Agency starts a best-effort load of the installed local Ollama model during authenticated voice capture or
transcription. It sends an empty chat request using the profile's runner settings. A matching voice turn can
share the load. When background inference is active in the same backend process, capture leaves that request
in place. The existing foreground priority applies once a voice turn is accepted. Ollama controls how long the
runner stays resident. Set `voice_preload` to `false` in a model profile's parameters to skip automatic preparation.

When hands-free capture opens in Assistant or the paired web companion, the browser requests preparation before
the first utterance.
Ollama evaluates one token from a fixed local prompt. The standby microphone remains on the device while the
runner prepares. Ollama gets up to three minutes for preparation, or the profile's request timeout if it is
longer. An accepted voice turn still has its configured reply deadline and backup policy.

The paired web companion also checks the local runner at an idle wake. The empty, authenticated
`POST /conversations/voice/prepare?conversation_id=…&standby=false` starts the same check as the first
audio frame. It can reload an expired model even if the speaker never follows the wake phrase with a
request. The wake alone sends no microphone samples and creates no conversation message. There is no
periodic refresh. Follow-ups and speech during playback skip the extra request. Restart the backend
with the matching web assets when upgrading so that it recognizes the capture flag.

To load a runner in advance, start Ollama on the host and send an empty chat request. Match the model name,
`num_gpu`, and `num_ctx` to the active profile. The example uses the Windows 9B CPU acceptance profile.
[Ollama local FAQ](https://docs.ollama.com/faq#how-can-i-preload-a-model-into-ollama-to-get-faster-response-times)

```bash
curl --fail --silent --show-error http://127.0.0.1:11434/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3.5:9b","messages":[],"stream":false,"options":{"num_gpu":0,"num_ctx":12288}}'
```

```powershell
$voiceWarmup = @{model='qwen3.5:9b'; messages=@(); stream=$false; options=@{num_gpu=0; num_ctx=12288}}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:11434/api/chat -ContentType application/json -Body ($voiceWarmup | ConvertTo-Json -Depth 4)
```

A successful preload returns `done_reason: "load"`. Run `ollama ps` to confirm that the model is resident.

An Ollama model profile can set `parameters.keep_alive` to a duration such as `"20m"`, a number of seconds,
or `0` to release the runner after inference. Agency sends the setting on chat requests with conversation
content. The empty speculative load uses the server's retention default. The `parameters.think` setting
accepts a boolean or a thinking level supported by the selected model. Ollama reports the supported levels
through its model inspection endpoint. [Ollama chat options](https://docs.ollama.com/api/chat) ·
[Runner retention](https://docs.ollama.com/faq#how-do-i-keep-a-model-loaded-in-memory-or-make-it-unload-immediately)

For a spoken request, `voice_primary_timeout_seconds` in the primary Ollama profile's parameters can set
an earlier deadline that includes any remaining wait for its shared preload. The deadline applies when the
configured chain retries timeouts and serves the backup models from the same local Ollama endpoint. After a
timeout, a preload with no attached turn is released. Each backup has its own request timeout.
While the primary is preparing, a configured backup already resident on the GPU can answer immediately.
A CPU backup stays available through the ordinary retry path. When a backup answers, the Assistant prefers
it for the rest of that voice turn, including after a tool approval. A new turn selects its model independently.
On the tested Windows workstation, the daily Qwen3.8 27B profile requests a 20-minute retention after inference.
Its Qwen3.5 9B backup uses Ollama's automatic placement and has `cpu_fallback_on_cuda_error` enabled. Set
`num_gpu: 0` on the backup to reproduce the CPU control. Confirm placement and context with `ollama ps`.
If the primary reports a CUDA error and the profile retries service failures, voice uses the configured backup
for up to 60 seconds for that model, endpoint, and runner placement. Successful inference on that primary GPU
clears the cooldown. Assistant records which backup responded and why it was selected. Tool review
still applies to the original turn. Native workflow steps inherit the voice deadline when their run originated
from a confirmed voice turn and they use a compatible local backup. Native workflow steps on the same profile
prefer the backup that most recently answered for that execution. An approval pause can restore the choice from
the execution's model response events. Each new execution selects independently.

For the next recorded request about a just-completed workflow, Faster Whisper can use the workflow name and
result field labels as transcription hints. Agency takes them from the saved run in the same conversation.
The pending Stop path uses the ordinary recognizer. [Faster Whisper transcription options](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py)

If a model becomes unavailable after an approved tool returns, the main agent tells you when the result is saved.
Say **Read the saved result** in the same conversation. The paired companion reads a short excerpt from the
original receipt using local speech. This command works during a model outage and leaves the original action
alone. Open the existing tool receipt in the conversation to inspect longer results or sensitive fields.

To try automatic GPU allocation on the Windows voice profile, use a copy of the local Ollama profile, keep
`num_ctx` at `12288`, and omit `num_gpu` from both the profile and its preload request. Confirm nonzero GPU
memory in `ollama ps` and run a reviewed voice task before selecting that profile for daily use. The Windows
RTX 5090 Laptop GPU trial verified `qwen3.5:9b` this way. The 35B candidate encountered CUDA errors during
actual inference after a successful preload. When a local CUDA failure recovers on CPU, Agency reuses that
runner while Ollama confirms the same model and context are still loaded on CPU.
[Windows GPU voice trials](main-agent-capability-trials.md#windows-gpu-voice-response-and-runner-recovery-2026-12-12)

If local requests fail after a period of inactivity, compare real responses
after an idle interval with back-to-back requests. Check the server log for
the actual CUDA library and any runner exit. On the tested Windows host,
Ollama 0.40.22 could load both `cuda_v12` and `cuda_v13`. CUDA 12 passed
the short 9B idle comparison where CUDA 13 failed twice. This is a
host-specific result. [Reproduce on an isolated port](../evals/README.md#compare-cold-idle-and-competing-voice-requests)
before changing the daily service.

The Main Agent and native workflow logs record provider timing on each completed Ollama chat call. In the
`llm.response.created` event, compare `latency_ms` with `provider_total_ms`, `provider_load_ms`,
`provider_prompt_eval_ms`, and `provider_eval_ms`. When all four phases are available and the difference is
nonnegative, `provider_unattributed_ms` records the time Ollama leaves unclassified. Use the utterance, approval,
and speech events to measure parts of a voice turn outside the model call.

### Announce a workflow result in the originating conversation

When a workflow should announce its result, give the final task a short user-facing text field in its
output schema. In the workflow definition, set `metadata.conversation_result_path` to the keys from the final
output to that field. For a final task that returns a `briefing` field, use `["briefing"]`. If the final node
delegates to a child workflow that returns the field, use `["output", "final_output", "briefing"]`.
Use the normal workflow proposal or editing path to review and save the definition.

Agency takes the value from the completed run and uses the workflow revision saved at launch. The result
appears with the completion in the original conversation and plays through its existing voice reply controls.
The selected value must be text of at most 480 characters. Missing fields, invalid text, and recognized
credentials leave the standard completion message. The structured execution result remains available for
downstream work and follow-up questions.

### Connect a phone to the companion over private HTTPS

Android users can also build the native voice companion and pair it through this listener.
[Android build and pairing instructions](../mobile/android/README.md)

Keep the Agency backend on loopback. Use a private HTTPS listener that forwards the companion page, pairing
exchange, microphone WebSocket, event stream, speech playback, and Stop. The [Caddy companion snippet](../docker/voice-companion.Caddyfile)
sets these routes on a dedicated origin. For standalone companion setup, the conversation owner can issue an
invitation through the authenticated `POST /conversations/{conversation_id}/voice/pairing` endpoint. Review
actions and revoke devices from the owner’s signed-in workspace.

The Docker launcher starts the companion relay at `http://127.0.0.1:8092`. It listens only on host loopback and
passes the companion routes to the backend. To start it on an existing Docker deployment, run
`docker compose up -d --no-deps voice-companion-relay` once the backend is healthy. Use
`AGENCY_VOICE_COMPANION_RELAY_PORT` to change the loopback port.
A GET of `/voice-companion` should return HTTP 200 and `/workflows` should return HTTP 404 from the relay.

For a backend running directly on the host, save the following Caddyfile at the repository root or adjust the import
path. Set the upstream to the host backend's actual address.

```caddyfile
{
    admin off
}

import docker/voice-companion.Caddyfile

http://127.0.0.1:8092 {
    bind 127.0.0.1
    import agency_voice_companion 127.0.0.1:8000
}
```

For that host setup, run `caddy run --config <path-to-Caddyfile>` from the directory containing the config.
In production, add the private DNS name to `AGENCY_ALLOWED_HOSTS`, keeping the existing names. The proxy must
pass the client-facing `Host` and `Origin` to Agency for browser microphone authentication. Caddy preserves those
headers when proxying to HTTP. [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#headers)

From the host’s authorized Tailscale account, check existing listeners with `tailscale serve status`. If port
8443 is available on the tailnet, run `tailscale serve --bg --https=8443 http://127.0.0.1:8092`.
On Windows, run Tailscale Serve in an Administrator terminal. On the phone,
open the resulting HTTPS URL with `/voice-companion` appended and enter an invitation from the conversation
owner. To remove this listener, run `tailscale serve --https=8443 off` from the same account. [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve)

### Enable hands-free voice on the paired companion

For custom Main Agent names, run `npm ci` and then
`npm run voice:assets -- ../open-agency/.agency/voice-wake` in the sibling `open-agency-fe` checkout.
If you set `AGENCY_VOICE_WAKE_ASSETS_DIR`, use that directory as the output instead. The paired browser
uses the name returned during pairing. Pair again after a rename. The model uses English pronunciation
and may approximate uncommon names.

For the legacy JARVIS wake detector and older pairings, run `python scripts/setup_local_wake.py` with Python 3.11 or later in Bash or
PowerShell. It downloads and verifies about 15 MB of wake model and browser runtime files once. The backend
serves them from `.agency/voice-wake` under its checkout, or from `AGENCY_VOICE_WAKE_ASSETS_DIR` if configured.
For Docker, the directory must be visible inside the backend container. The pretrained wake model comes with a
Creative Commons Attribution-NonCommercial-ShareAlike 4.0 license. [openWakeWord license](https://github.com/dscripka/openWakeWord#license)

Pair the companion from Assistant and open the companion page over HTTPS on the device. Select **Enable
hands-free** and grant microphone access. Say “Hey” followed by the displayed name, wait for **Listening for your request**, then speak.
After the reply finishes playing, ask a follow-up within ten seconds. During playback, a wake opens the microphone
window while speech continues. Say “Stop” to stop the originating turn, or ask your main agent to pause the explanation
to quiet playback while work continues. If you switch requests before starting to speak, wake your main agent again.
**Mute microphone** or leaving the page releases
the microphone. The browser disarms when the page goes into the background, so return to the page and re-enable
hands-free mode. [Companion voice API](frontend-api.md#companion-microphone-stream)

In the paired browser and Android app, a fast answer can play immediately. If the request is
still pending after 650 ms, the companion says “Request received.” After 12 more seconds of
silence following that receipt, it can say “I'm still waiting for an update” once. This means
the companion is waiting for the first result. Check the transcript or approval before repeating
the request. A reply, review, Stop or request change cancels the pending reminder.

If the transcript shows the wrong file while a terminal command awaits approval, wake the companion
and say “Stop and read the schedule instead.” Check the new command in Assistant. The original review
closes, and the new request needs its own review. Say “Stop” by itself to cancel without replacing it.

After a dropped connection, keep the companion open. If the browser reports it is offline, the companion
waits up to 12 seconds for connectivity before using its remaining retry. Muting hands-free input or hiding
the page during that wait cancels the automatic retry. Choose **Retry recording** to resend the same recording
and recover its saved result. Speaking the request again creates a new recording. **Discard recording** removes
the local copy. A request that reached the server can still be running, so check Assistant before repeating it.

If a short name sounds unclear, use **Spell reply** in Assistant's voice controls or on the companion.
The same saved reply plays letter by letter with phonetic cues. **Play reply** returns to normal speech.
For a longer answer, ask your main agent to spell the specific name.

Launcher shortcuts:

```bash
./agency doctor
./agency bootstrap
./agency start
./agency logs
./agency restart
./agency stop
./agency status
```

Useful startup overrides:

- `AGENCY_FRONTEND_ENABLED=false` to force backend-only startup even when `../open-agency-fe` exists
- `AGENCY_FE_DIR=/path/to/open-agency-fe` to use a frontend repo in a different location
- `./agency start` starts with the saved setup preference, or otherwise tries a public tunnel by default
- `./agency logs` streams the backend and launcher-managed frontend logs after background startup
- `./agency start -local` forces local-only startup with no public tunnel
- `./agency start -cloudflare` starts the same local stack plus a Cloudflare Tunnel
- `./agency start -ngrok` starts the same local stack plus an ngrok tunnel
- `./agency start -cloudflare --domain agency.example.com` uses a reserved provider hostname for that launch
- `AGENCY_PUBLIC_TUNNEL_PROVIDER=none|ngrok|cloudflare|auto` remains available for automation or shell aliases
- `./agency tunnel-reload` restarts only the selected public tunnel and re-records its URL, so a provider or domain
  change does not interrupt the running containers (`./run-windows.sh tunnel-reload` on Windows)

Cloudflare is usually the better fit when the laptop or network already runs through Cloudflare Zero Trust. Ngrok is
better when you want a quick public URL and outbound TLS interception is not in the way.

## Database And Snapshot Operations

Start only the local backend dependencies:

```bash
docker compose up -d postgres redis
```

Start the optional OneCLI credential gateway for local migration work:

```bash
docker compose --profile onecli up -d onecli
```

The OneCLI dashboard is available at `http://127.0.0.1:10254` and the gateway at `http://127.0.0.1:10255`. See
[`docs/onecli.md`](./onecli.md) before exposing either service beyond localhost.

Export the local app database into a local snapshot:

```bash
python scripts/db_snapshot.py export --database agency
```

If you need the snapshot on another machine, move it outside git and place it under `database_exports/` before
importing. On Windows, import it into the local Docker Postgres service after placing it there:

```powershell
docker compose up -d postgres
py scripts\db_snapshot.py import --database agency --yes
```

Do not commit raw database snapshots. They can include credentials, tokens, memory records, and local conversation data.
Use sanitized fixtures for repository-shared test data.

## Runtime Bring-Up Modes

Start the full local stack in containers:

```bash
docker compose up --build
```

The local backend container bind-mounts `app/`, `alembic/`, `scripts/`, `docs/`, `app.py`, and `alembic.ini`, then
starts Uvicorn with reload enabled. Rebuild the backend only when Docker image inputs change:

```bash
docker compose up --build --force-recreate backend
```

The browser runtime health endpoint is local-only at `http://127.0.0.1:8010/health`. Use the launcher at least once
before invoking Compose directly so `.env` contains the generated signing secret. Browser policy defaults and ceilings
remain editable in `.env`; per-open agent preferences are clamped to those limits.

To run the backend container without auto-reload:

```bash
BACKEND_RELOAD=false docker compose up --build backend
```

If you only need dependencies and will start the backend manually:

```bash
docker compose up -d postgres redis
make dev
```

On Windows, make sure Docker Desktop is running first, then start the same stack from Git Bash or WSL:

```bash
./run-windows.sh start
```

For a fresh Linux or WSL install, use the Linux installer entrypoint:

```bash
AGENCY_BACKEND_COMMIT=<full-backend-commit> \
AGENCY_FRONTEND_COMMIT=<full-frontend-commit> \
  bash install/install-linux.sh
```

The Linux installer can install missing Git, curl, Python, Node/npm, tar, and unzip packages on common
apt/dnf/yum/pacman distributions. Both repository revisions must be full immutable commit IDs; use `--backend-only` when
no frontend commit is needed. On WSL, Docker still needs to come from Docker Desktop for Windows with WSL integration
enabled.

The macOS and Windows installers enforce the same trusted full-commit pins. They verify the fetched commit object,
check out that revision detached, and reject dirty existing targets before changing them. Do not substitute branch
names, tags or abbreviated hashes. Set the two environment variables in the calling shell; backend-only mode omits
the frontend requirement. macOS no longer downloads and executes Homebrew's mutable bootstrap script: install
Homebrew using its official instructions before retrying. The existing-checkout launchers continue to use local code.

## Tunnels And Public Webhook URLs

The public tunnel exposes the Agency backend as a whole, so Discord, Telegram, WhatsApp, Slack, and other chat adapters
can all use the same public backend host with their own adapter routes.

Public tunnel behavior:

- `./agency start` or `./run-windows.sh start` first applies explicit CLI tunnel arguments, then the browser-saved
  preference, then tunnel-first auto detection.
- Without a saved preference or CLI override, auto detection chooses a configured Cloudflare installation, then ngrok,
  then Cloudflare quick tunnel.
- If the selected tunnel provider cannot run, startup continues local-only and prints the provider log path.
- `./agency start -local` or `./run-windows.sh start -local` forces local-only startup
- `./agency start -ngrok` or `./run-windows.sh start -ngrok` starts an ngrok tunnel
- `./agency start -cloudflare` or `./run-windows.sh start -cloudflare` starts a Cloudflare Tunnel
- `./agency start -cloudflare --domain agency.example.com` or
  `./run-windows.sh start -cloudflare --domain agency.example.com` uses a reserved provider hostname for that launch
- The authenticated `/setup` tunnel control saves provider and custom domain to `.agency/tunnel-preference.json`.
- A browser-saved preference is the normal default on later starts; explicit CLI tunnel arguments override it for the
  current launch.
- `AGENCY_IGNORE_SAVED_TUNNEL_PREFERENCE=true` temporarily bypasses the saved browser preference.
- `AGENCY_PUBLIC_TUNNEL_PROVIDER=none` forces local-only startup
- `AGENCY_PUBLIC_TUNNEL_PROVIDER=ngrok` starts an ngrok tunnel
- `AGENCY_PUBLIC_TUNNEL_PROVIDER=cloudflare` starts a Cloudflare Tunnel
- `AGENCY_PUBLIC_TUNNEL_PROVIDER=auto` performs tunnel-first host capability detection
- `AGENCY_TUNNEL_CUSTOM_DOMAIN=agency.example.com` replaces the provider-assigned public URL
- `AGENCY_NGROK_AUTHTOKEN` supplies the ngrok token non-interactively
- `AGENCY_CLOUDFLARE_TUNNEL_TOKEN` enables managed Cloudflare Tunnel mode
- `AGENCY_CLOUDFLARE_TUNNEL_PUBLIC_URL` remains available for managed tunnels without a browser-saved custom domain

For ngrok, a custom domain must already be reserved in the ngrok account and configured through DNS; ngrok documents
custom domains as a paid capability. For Cloudflare, a custom domain requires a managed tunnel token and a published
application route for that hostname. Agency stores the hostname preference, but provider tokens stay in the existing
provider configuration rather than the browser-readable preference file.

If you deploy Agency to a real public host later, disable local tunneling and point providers at the deployed backend
instead.

## Persona Factory Operations

Persona Factory converts selected memory records into governed, reviewable Persona packages. The backend remains usable
without `open-agency-fe`.

Use these default modes:

- `llm`: LLM distillers are the default main extraction path.
- `deterministic`: local deterministic extraction, available as a fallback and low-cost baseline.
- `hybrid`: deterministic and LLM extraction both run, then candidates are merged for review.

Key operational settings:

- `PERSONA_FACTORY_DEFAULT_DISTILLATION_MODE`, default `llm`
- `PERSONA_FACTORY_DEFAULT_LLM_MODEL_SOURCE`, default `main_agent`
- `PERSONA_FACTORY_LLM_DISTILLATION_ENABLED`, default `true`
- `PERSONA_FACTORY_HYBRID_DISTILLATION_ENABLED`, default `true`
- `PERSONA_FACTORY_MAX_DOCUMENTS_PER_RUN`, default `25`
- `PERSONA_FACTORY_MAX_SOURCE_MEMORIES_PER_RUN`, default `250`
- `PERSONA_FACTORY_MAX_SOURCE_CHARACTERS_PER_RUN`, default `300000`
- `PERSONA_FACTORY_LLM_MAX_SOURCE_MEMORIES_PER_RUN`, default `100`
- `PERSONA_FACTORY_LLM_MAX_SOURCE_CHARACTERS_PER_RUN`, default `120000`
- `PERSONA_FACTORY_LLM_MAX_SOURCE_TOKENS_PER_RUN`, default `30000`
- `PERSONA_FACTORY_LLM_MAX_CALLS_PER_RUN`, default `100`
- `PERSONA_FACTORY_LLM_TIMEOUT_SECONDS`, default `15`
- `PERSONA_FACTORY_LLM_RETRY_ATTEMPTS`, default `0`

LLM-backed distillation requires a resolvable structured-output model. With `llm_model_source="main_agent"`, configure
an enabled main-agent profile with a default model profile. With `llm_model_source="model_profile"`, pass
`model_profile_id`. Existing clients that send `distillation_mode="llm"` and only `model_profile_id` continue to map to
`model_profile` source. With `llm_model_source="model"`, pass both `llm_model_provider` and `llm_model`.

When LLM-backed distillation fails:

- `llm` mode marks the run failed and emits a Persona Factory failure projection event.
- `hybrid` mode records warnings and keeps deterministic candidates when possible.
- Retry attempts are opt-in through `PERSONA_FACTORY_LLM_RETRY_ATTEMPTS`; every attempted model call counts toward
  `PERSONA_FACTORY_LLM_MAX_CALLS_PER_RUN`.

Run the local Persona Factory smoke check:

```bash
API=http://localhost:8000 bash scripts/persona_factory_smoke.sh
```

Use `CLEANUP=1` when the smoke persona should be archived and generated memory records removed after the check.

## Persona Graph Projection

Neo4j is a rebuildable projection for inspection and runtime graph context. Persona source of truth remains Postgres and
memory records.

If Persona graph context is empty after publishing:

1. Confirm `GRAPH_PROJECTION_ENABLED=true`.
2. Check pending projection events in the backend logs or graph projector worker.
3. Re-run the graph read endpoint after projection catches up:

```bash
curl -sS "$API/persona/$PERSONA_ID/graph-context?preset=persona_lineage"
```

Graph context should not block Persona distillation, review, publishing, or runtime invocation. Approved package content
and approved persona-scoped memory outrank graph context when they conflict.

## Verification

Focused backend checks for Persona Factory work:

```bash
python -m unittest tests.test_persona_domain_repositories
python -m unittest tests.test_persona_factory_api
python -m unittest tests.test_persona_llm_distillation_schema
python -m unittest tests.test_eval_runner
python -m unittest tests.test_documentation_consistency
```

Run CI-safe extraction and runtime eval fixtures:

```bash
python scripts/run_evals.py --no-write --json
```

For manual LLM-backed Persona validation, run focused live cases against a local backend before broad live benchmarking:

```bash
python scripts/run_evals.py --suite persona_distillation --case-id persona_messy_meeting_notes --live-persona-distillation --base-url http://localhost:8000 --live-llm-model-source main_agent --timeout-seconds 900 --no-write --json
python scripts/run_evals.py --suite persona_distillation --case-id persona_sop_policy --live-persona-distillation --base-url http://localhost:8000 --live-llm-model-source main_agent --timeout-seconds 900 --no-write --json
python scripts/run_evals.py --suite persona_distillation --case-id persona_tool_process --live-persona-distillation --base-url http://localhost:8000 --live-llm-model-source main_agent --timeout-seconds 900 --no-write --json
```
