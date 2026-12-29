# Development

## Overview

For reusable harness capabilities, execution boundaries and the current verification status,
see [Shared agent harness and capability growth](agent-harness.md).

New backend work should be added under `app/`. Avoid introducing new root-level architecture folders or new imports from
archived legacy paths.

For day-to-day local development, prefer the launcher:

```bash
./agency start
```

`./agency` is a thin wrapper around `./run.sh`, so `./run.sh start` and `make start` are equivalent. The launcher
creates `.env` from `.env.example`, creates `.venv`, installs backend dependencies, generates internal browser-runtime
identity when needed, builds the dedicated browser image, starts Docker services, applies migrations, runs headless
bootstrap checks for the default main agent, and starts the FastAPI backend. When a sibling
`../open-agency-fe` repo exists, it also writes the frontend `.env.local`, installs frontend dependencies, and starts
Next.js on `0.0.0.0`.

The launcher now also queries `GET /setup/status` after backend startup so local-first onboarding can stay beginner
friendly without replacing the existing developer stack. When onboarding is incomplete and `open-agency-fe` is present,
the recommended startup URL is `/setup` instead of dropping directly into the main product surfaces.

For normal first run, the intended path is the browser onboarding flow:

1. Open `/setup`.
2. Create the first local admin.
3. Configure one model profile.
4. Finish main-agent bootstrap.

The old `scripts/setup.py` flow still matters for headless bootstrap, CI-style provisioning, debugging, or operator
recovery, but it is not the preferred local onboarding path anymore.

When `open-agency-fe` is not present, the terminal fallback is:

```bash
python scripts/setup.py local-onboarding
make setup-local-onboarding
```

That command mirrors the `/setup` flow by creating the first local admin, configuring a model profile, and finishing
main-agent setup directly in the terminal. It now also offers a quick-setup path for the recommended Coder, Embedding,
and Evaluation agents so routine local setup no longer depends on a separate aggregate setup command.

When running checks in the Docker backend, select the mounted checkout explicitly:

```bash
docker exec -w /workspace/open-agency -e APP_ENV=test -e AGENCY_INTERNAL_API_KEY= open-agency-backend python -m unittest tests.test_documentation_consistency tests.test_repo_hygiene
```

The image's default `/app` directory can contain older tests even when application source is mounted there. Running from
the mounted checkout ensures that discovery, documentation paths and assertions describe the current repository. Use the
configured workspace mount if it differs from this default. Test-process overrides do not change the running server's
settings.

Recommended validation commands:

- `make test`
- `make lint`
- `make check-architecture`
-

`./.venv/bin/python -m unittest tests.test_documentation_consistency tests.test_legacy_import_check tests.test_architecture_validation`

Common launcher commands:

- `./agency doctor` to check prerequisites and ports
- `./agency bootstrap` to install backend/frontend dependencies without starting services
- `./agency start` to start everything available locally in the background
- `./agency logs` to stream backend and launcher-managed frontend logs
- `./agency restart` to stop, then start
- `./agency stop` to stop frontend, backend, and Docker services
- `./agency status` to inspect service health and generated frontend env
- `make secret-scan` to scan tracked files plus local `.env` files for high-signal secrets

Launcher file layout:

- `agency`, `run.sh`, and `run-windows.sh` are stable root wrappers for users, docs, Make targets, and installers.
- `scripts/launcher/run-unix.sh` contains the macOS/Linux launcher implementation.
- `scripts/launcher/run-windows.sh` contains the Git Bash/Windows launcher implementation.
- `scripts/launcher/common.sh` contains shared tunnel, setup-status, startup URL, and onboarding-sync helpers.
- `install/` stays limited to first-install/bootstrap scripts; runtime start/stop/log behavior belongs under
  `scripts/launcher/`.

Remote install entrypoints:

- `bash install/install-mac.sh`
- `bash install/install-linux.sh`
- `powershell -ExecutionPolicy Bypass -File .\install\install-windows.ps1`
- Add `--ngrok` or `--cloudflare` on macOS/Linux, or `-TunnelProvider ngrok|cloudflare` on Windows, when the first
  launch should expose a public webhook URL immediately.

The installers clone into `~/OpenAgency` by default and then hand off to the existing launcher so setup still converges
on the same browser or terminal onboarding paths. The macOS installer attempts to start Docker Desktop when it is
installed but not running. The Linux installer can install missing distro packages on apt/dnf/yum/pacman hosts, detects
WSL, and prints Docker Desktop WSL-integration guidance when Docker is not reachable. The Windows installer does the
same preflight in PowerShell before handing off to `.\run-windows.cmd start`. All installers run `./agency doctor` after
bootstrap and preserve the requested tunnel mode for first start.

On Windows, `run-windows.cmd` shows launcher output while retaining `%TEMP%\agency-run-windows.log`. When the sibling
`open-agency-fe` checkout is read-only (for example, outside a restricted Codex workspace root), startup automatically
uses the Compose `frontend` profile. The source bind is read-only and generated `.next` plus Linux `node_modules` state
live in named Docker volumes, so startup does not request elevation or modify directory ACLs.

Prerequisites:

- Docker Desktop
- Python 3.12 or newer
- Node.js 20.9 or newer and npm for the native frontend (always on macOS/Linux; on Windows only when `AGENCY_FRONTEND_RUNTIME=native`, since
  automatic/container mode supplies Node.js through Docker)

When `open-agency-fe` is present locally and setup has already been completed, the default dev login is:

```text
Email: dev@example.com
Password: change-me
```

Useful startup overrides:

```bash
AGENCY_FRONTEND_ENABLED=false ./agency start
AGENCY_FE_DIR=/path/to/open-agency-fe ./agency start
AGENCY_OPEN_BROWSER=false ./agency start
AGENCY_PUBLIC_TUNNEL_PROVIDER=ngrok ./agency start
AGENCY_PUBLIC_TUNNEL_PROVIDER=cloudflare ./agency start
```

If `AGENCY_PUBLIC_TUNNEL_PROVIDER` is unset or `auto`, the launcher applies the browser-saved preference, then detects
an installed provider and otherwise tries a Cloudflare quick tunnel; pass `--local` to stay local-only. The only tunnel
prompt is for a missing ngrok token. Use tunnels only for local development. If you later deploy Open Agency to a real public host, disable local
tunneling and point providers at the deployed backend instead.

## Manual Local Setup

Use these steps when you need to debug the environment outside the launcher.

Create a local environment on macOS/Linux:

```bash
pyenv install 3.12.13
pyenv local 3.12.13
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
./agency start
```

Create a local environment on Windows with PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
.\run-windows.cmd start
```

If PowerShell blocks virtual environment activation, allow local scripts for the current user, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\.venv\Scripts\Activate.ps1
```

If the `py -3.12` launcher cannot find Python 3.12, install Python 3.12 from
[python.org](https://www.python.org/downloads/windows/) or with `winget`:

```powershell
winget install Python.Python.3.12
```

The requirements file skips Unix-only or unused native packages on Windows, including `uvloop`, `chromadb`,
`chroma-hnswlib`, and `xattr`.

Patchright, Scrapling, and Chromium live only in the `browser-runtime` image; they are not installed into `.venv`. Use
`make check-browser-runtime` to validate the image contract. If an organization intercepts TLS, install its CA in that
image rather than disabling verification globally.

## Recommended Local Environment

Recommended minimum `.env` values:

```env
APP_ENV=development
AGENCY_ALLOWED_ORIGINS=
AGENCY_CORS_ALLOW_CREDENTIALS=true
AGENCY_INTERNAL_API_KEY=
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/agency
DATABASE_ECHO=false
DATABASE_POOL_SIZE=5
DATABASE_MAX_OVERFLOW=10
INTEGRATIONS_RUNTIME_ENABLED=false
EXECUTION_ISOLATION_ENABLED=false
WORKFLOW_SCHEDULER_ENABLED=true
WORKFLOW_SCHEDULER_INTERVAL_SECONDS=30
WORKFLOW_RESTART_ACTIVE_EXECUTIONS_ON_REVISION_CHANGE=false
GRAPH_PROJECTION_ENABLED=true
GRAPH_ENTITY_EXTRACTION_ENABLED=false
GRAPH_ENTITY_EXTRACTION_MIN_CONFIDENCE=0.7
GRAPH_DOCUMENT_PROJECTION_MAX_CHUNKS=500
AGENCY_GRAPH_CONTEXT_TOOLS_ENABLED=true
AGENCY_GRAPH_CONTEXT_QUERY_TIMEOUT_SECONDS=5
AGENCY_GRAPH_CONTEXT_RATE_LIMIT_WINDOW_SECONDS=60
AGENCY_GRAPH_CONTEXT_RATE_LIMIT_MAX_UNITS=5000
GRAPH_CONTEXT_AUTO_RETRIEVAL_ENABLED=false
GRAPH_CONTEXT_SUBAGENT_STEERING_ENABLED=false
GRAPH_CONTEXT_CODING_AGENT_RESUME_ENABLED=false
NEO4J_ENABLED=true
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=agency-neo4j-password
NEO4J_DATABASE=
RUNTIME_RECONCILER_ENABLED=false
RUNTIME_RECONCILER_INTERVAL_SECONDS=30
RUNTIME_IMAGE_RETENTION_COUNT=10
RUNTIME_CONTAINER_TTL_SECONDS=86400
REDIS_HOST=localhost
REDIS_PORT=6379
ENVIRONMENT=local
LOCAL_STORAGE_PATH=local_storage
```

`AGENCY_ALLOWED_ORIGINS` is a comma-separated CORS allowlist for browser clients such as `open-agency-fe`. Local
development automatically allows localhost frontend origins. For LAN, Tailscale, staging, or production, add the exact
frontend origin, for example `AGENCY_ALLOWED_ORIGINS=https://open-agency-fe.example.com`. Do not use `*` while
credentials are enabled.

`AGENCY_INTERNAL_API_KEY` is the scoped shared identity key used by explicit `open-agency-fe` BFF routes to delegate the
authenticated frontend user to `open-agency`. Set the same value in `open-agency-fe` as `AGENCY_FE_BFF_IDENTITY_KEY`.
This is not a general operator token for direct `agency` exposure.

Some compatibility flows still use additional environment variables for Redis, object storage, CrewAI, and
provider-specific credentials. Those are optional unless you are exercising those integrations.

## Local Services And Graph Stack

Start the default local backend stack:

```bash
docker compose up -d
```

Optional local services:

```bash
docker compose --profile onecli up -d onecli
```

Neo4j and the graph projector start with the default Compose stack. Project the local Neo4j schema manually when you
need an immediate one-shot rebuild outside the projector loop:

```bash
NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection project-neo4j --ensure-schema
```

To inspect or rebuild the Neo4j projection from the durable outbox:

```bash
./.venv/bin/python -m app.cli graph-projection rebuild-neo4j --dry-run
NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection rebuild-neo4j --clear --confirm-clear
NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection parity --json
```

`--clear` deletes only projected Agency graph labels before replaying and requires `--confirm-clear`.

When `NEO4J_ENABLED=true`, the backend exposes read-only graph DTO endpoints for visualization clients:

- `GET /graph/read/status`
- `GET /graph/read/nodes/{node_id}`
- `GET /graph/read/nodes/{node_id}/neighborhood`
- `GET /graph/read/search?q=...`
- `GET /graph/read/workflows/{workflow_id}/lineage`

`GRAPH_DOCUMENT_PROJECTION_MAX_CHUNKS` caps the number of chunk-memory nodes linked from each projected `Document`
node. Set it to `0` to project all chunks.

`AGENCY_GRAPH_CONTEXT_TOOLS_ENABLED` controls whether read-only Agency Graph tools are included in built-in discovery
and seed data. The graph tool family includes `agency.graph.context`, `agency.graph.search`, `agency.graph.expand`,
`agency.graph.neighbors`, `agency.graph.path`, `agency.graph.summarize-subgraph`, and graph working-set tools for
collecting, summarizing, clearing, and persisting selected subgraphs as context packs.

`agency.graph.context` returns bounded, provenance-carrying context for anchors such as workflows, runs, agents, tasks,
memories, documents, or natural-language graph searches. It is intended for resume, debug, plan, audit, handoff,
steering, and root-cause workflows. If Neo4j is disabled, unavailable, timed out, or over budget, the tool returns a
structured fallback response instead of raw graph errors.

## Adding A New Agent

1. Add or update the canonical domain model in `app/domain/agents.py` if the shape changes.
2. Add or update the ORM model and repository behavior in `app/db/models/agents.py` and `app/db/repositories/agents.py`.
3. Add API schemas in `app/api/schemas/` if the request or response contract differs from the domain model.
4. Add or update route handlers in `app/api/routes/agents.py`.
5. Add tests for repository, API, and serialization behavior.

## Adding A New Tool

1. Define or extend the tool contract in `app/domain/tools.py`.
2. Choose stable identity fields before implementation: `id` for persistence/routing, callable-safe `name` for agents
   and runtimes, and readable `display_name` for frontend surfaces.
3. Register the tool through the builtin registry entrypoint in `app/tools/builtins.py`.
4. Update `app/tools/config/agency_tools.yaml` for human-owned builtin registry metadata. That now includes app-tool
   catalog entries as well as system-family gating metadata.
5. `app/tools/registry_config.py` is the shared YAML-backed registry config loader, so keep registry metadata in YAML
   rather than reintroducing duplicated catalog data in Python.
6. If the tool is a backend control-plane tool, keep the human-owned metadata in `app/tools/config/agency_tools.yaml`.
   `app/tools/system_catalog.py` wires family gating, `app/tools/system_specs.py` exposes YAML-backed declarative
   families such as workflow, management, connector, command, or execution tools, `app/tools/system_runtime_helpers.py`
   holds shared helper schemas, and `app/tools/system_runtime_families.py` holds runtime-heavy memory or graph
   declarations. Keep `app/services/agent_tools.py` focused on ids, policy gates, and shared schema annotation.
7. Add implementation code under `app/tools/implementations/`.
8. Add or update an executor under `app/tools/executors/` if the tool type is new.
9. Declare security metadata, approval requirements, validation rules, and parameter descriptions detailed enough for
   agents to select and call the tool without guessing.
10. Add tests for importability, validation, and execution behavior.

Builtin registry verification shortcuts:

- `make check-tool-registry`
- `python -m app.cli tool registry --json`

## Agency Graph Development

Agency Graph work spans durable Neo4j projection, graph read DTOs, agent tool contracts, and native-runtime
auto-retrieval. Keep these layers separate:

- `app/graph/*` owns projection, graph read helpers, presets, backfill, rebuild, and parity checks.
- `app/services/agency_graph_context.py` turns graph DTOs into bounded agent context.
- `app/tools/config/agency_tools.yaml` owns the graph tool metadata, and `app/tools/system_runtime_families.py` turns
  that metadata plus Python schema builders into runtime graph tool definitions.
- `app/services/agent_tools.py` applies system-tool ownership metadata and family gating.
- `app/tools/runtime/executor.py` dispatches graph tools and emits audit/observability events.
- `app/runtime/native/graph_context.py` owns opt-in runtime retrieval triggers.

Useful local graph commands:

```bash
./.venv/bin/python -m app.cli graph-projection backfill --json
./.venv/bin/python -m app.cli graph-projection backfill --domain source_intelligence_graph_hints --json
NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection project-neo4j --ensure-schema
./.venv/bin/python -m app.cli graph-projection rebuild-neo4j --dry-run
NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection parity --json
```

Focused validation for graph-agent changes:

```bash
./.venv/bin/python -m unittest tests.test_agency_graph_context_service
./.venv/bin/python -m unittest tests.test_graph_read_api tests.test_graph_projection tests.test_graph_parity
./.venv/bin/python -m unittest tests.test_tool_contract_runtime tests.test_main_agent_workflow_monitor
./.venv/bin/python -m unittest tests.test_coder_agent_setup tests.test_evaluation_agent_setup tests.test_embedding_agent_setup
```

Do not expose arbitrary Cypher to agents. Graph context tools must stay read-only, bounded, redacted, and policy
filtered. If a graph node references a durable memory record, agent output must respect memory visibility, sensitivity,
and workflow/agent/task/conversation exclusions.

Agency Graph deferred work and backlog:

- Run `NEO4J_ENABLED=true ./.venv/bin/python -m app.cli graph-projection rebuild-neo4j --clear --confirm-clear` only
  when it is acceptable to destructively clear and replay the live projected graph labels. Prefer non-destructive
  `rebuild-neo4j --batch-size ... --json` plus `parity --json` for routine validation.
- Keep backend work aligned with remaining frontend Agency Graph phases: backend projection pipeline, rich graph
  experience, query/search intelligence, governance/privacy/safety, performance/reliability, testing/release, and final
  rename/cleanup/docs removal.
- Add local seed fixtures that cover a successful workflow run, failed workflow run, stalled or repeated-progress
  sub-agent run, workflow-linked memories, uploaded documents with chunks/entities, context packs with decisions and
  next actions, tool failures, and approval requests.
- Keep tests independent from live local data. Live Neo4j parity checks are useful for development, but unit and
  integration tests should use deterministic repositories, seeded fixtures, and fake graph drivers.
- Extend graph read tests with canonical Agency Graph model cases across operational, memory, lineage, health, cost,
  governance, and security modes.
- Project future graph domains as they become structured in source data: first-class context packs when distinct from
  `Memory`, direct document-level entity mentions beyond chunk mentions, decisions, constraints, findings, open
  questions, next actions, and future governance records.
- Maintain idempotent upserts for every new graph record and keep graph-stream deltas consistent with durable Neo4j
  projection for direct document-entity and governance domains.
- Add OpenTelemetry spans for runtime graph tool events when an existing runtime-event exporter bridge supports them.
- Decide longer-term graph context behavior before expanding the tool surface: whether to consume frontend event-derived
  fallback graphs, whether to include full memory content or summaries by default, whether to persist graph-derived
  context packs automatically, where working sets should live, whether deterministic synthesis remains default if
  optional LLM summarization is added, how graph traversal permissions should be represented, how file
  paths/artifacts/code changes should be projected for coding-agent resume flows, whether execution event sequences need
  richer root-cause projection, whether graph search should combine Neo4j text search with pgvector memory search, which
  agents should receive graph context tools by default, and what UI affordance should send selected graph nodes or
  subgraphs to the main agent.

## Adding A New Workflow

1. Extend the canonical workflow model in `app/domain/workflows.py` if needed.
2. Persist workflow and version changes through `app/db/models/workflows.py` and repositories.
3. Expose API changes through `app/api/routes/workflows.py`.
4. Ensure runtimes can consume the resulting workflow definition.
5. Add tests for CRUD, versioning, and runtime execution.

Validation note:

- `POST /workflows/validate` expects a `WorkflowDefinition`, not the full operator-facing payload returned by
  `GET /workflows/{workflow_id}`.
- Strip response-only sections such as `monitoring` and `runtime_governance` before round-tripping a stored workflow
  definition back into the validator.

## Adding A New Runtime Adapter

1. Create the adapter under `app/runtime/adapters/`.
2. Map canonical domain models into adapter-specific execution objects there.
3. Emit canonical execution events rather than adapter-native event shapes.
4. Register or expose adapter availability through runtime adapter records.
5. Add tests for adapter selection, availability, and execution behavior.

Do not import framework-specific types into `app/domain` or route handlers.

## Adding A New Model Provider

1. Add provider and profile support in `app/llm/`.
2. Persist provider and profile records via `app/db/models/` and repositories.
3. Expose provider configuration through `app/api/routes/models.py`.
4. Mock provider behavior in tests. Do not call live cloud APIs from the test suite.

## Documentation Expectations

Every behavior change or improvement must update its relevant documentation in the same change. Explain the user-visible
behavior, the reason for the design, how it was verified, and any remaining limitations. Separate implemented behavior
from unit-tested behavior, live verification, and work blocked by external setup.

Use code comments for non-obvious invariants, permission boundaries, cancellation semantics, and deliberate tradeoffs;
explain why rather than restating the code. Keep longer design explanations in the README or a linked guide. Reusable
tools must document their input/output contract, assignment to agents and workflows, permissions, failure behavior, and
cancellation limits where applicable. Keep examples aligned with the actual schemas.

Harness rationale belongs in [the harness guide](agent-harness.md), and live trial evidence and unresolved gaps belong
in [the capability trial log](main-agent-capability-trials.md). Do not describe a successful draft or simulation as a
running automation.

When the architecture changes:

- update [README.md](../README.md)
- update the relevant file in `docs/`
- add or revise an ADR in `docs/adr/`, for example `docs/adr/0001-hybrid-tool-registry.md`, if the change is
  architectural
- remove or rewrite outdated docs rather than leaving conflicting guidance in place

## Computer Use Development

Computer Use support in this repo is MCP-backed and host-aware.

Current built-in server ids:

- `computer-use-macos`
- `computer-use-windows`

Current default external commands:

- macOS: `uvx macos-mcp`
- Windows: `uvx windows-mcp`

Development workflow:

1. Install or otherwise make the target external MCP command available on the host.
2. Override the default command or args with:
    - `COMPUTER_USE_MACOS_MCP_COMMAND`
    - `COMPUTER_USE_MACOS_MCP_ARGS`
    - `COMPUTER_USE_WINDOWS_MCP_COMMAND`
    - `COMPUTER_USE_WINDOWS_MCP_ARGS`
3. Start the backend.
4. Let startup seed the built-in `MCPServerDefinition` rows.
5. Sync discovery through startup auto-sync or `POST /mcp-servers/discover`.
6. Verify the normalized `mcp:computer-use-...:*` tools exist in the tool catalog.

Important boundaries:

- the main agent should depend on Agency-normalized Computer Use tool names, not raw upstream names
- read-only desktop inspection should stay separate from mutating tools that require approval
- Computer Use is not a replacement for the browser tool family

Use browser tools when the task is clearly webpage-centric and DOM/browser semantics matter. Use Computer Use when the
task is desktop-native, cross-application, OS-dialog-driven, or otherwise not well represented as a browser session.

### Windows protected-folder preflight

The Windows launcher runs `scripts/launcher/windows-write-preflight.ps1` before
`start` and before stopping services for `restart`. Both `run-windows.cmd` and the Git Bash entry point use it. It
probes PowerShell and Git Bash file operations in the repository using temporary files, then removes only its own probe
paths.

If writes fail, the helper checks recent Defender Controlled Folder Access block events for this repository and matches
them against known launcher executables. It shows the exact matched paths and offers a default-no repair prompt.
Approval opens Windows UAC and adds only those paths with
`Add-MpPreference -ControlledFolderAccessAllowedApplications`. Existing exceptions are preserved, and Defender
protection is not disabled. These app exceptions apply to protected folders generally, not just Agency. Codex's bundled
shell is not part of the launcher allowlist.

After repair, fresh probe processes verify access and the launcher restarts its shell before startup continues. The
helper makes at most three attempts. Declining, cancelling UAC, policy denial, or an unrelated permissions error stops
setup with instructions. Company-managed policies may require IT assistance. A successful preflight does not guarantee
that all later tools or frontend folders are writable; their errors still need review. Non-interactive input or
`AGENCY_NO_PAUSE_ON_ERROR=true` disables repair prompts.
`status`, `logs`, and `stop` do not invoke the repair flow.

Run the isolated tests without changing Windows security settings:

```powershell
powershell.exe -NoProfile -File tests/test_windows_write_preflight.ps1
```

To diagnose the current machine without making changes:

```powershell
powershell.exe -NoProfile -File scripts/launcher/windows-write-preflight.ps1 -RepositoryPath $PWD.Path -GitBashPath 'C:\Program Files\Git\bin\bash.exe' -NonInteractive
```

### Bounded Docker backend reloads

The Docker backend entrypoint sets Uvicorn's `--timeout-graceful-shutdown` to
`BACKEND_GRACEFUL_SHUTDOWN_SECONDS` (default 30; integer 1–300). Both reload and normal modes use this deadline.
Persistent chat/browser streams otherwise keep Uvicorn waiting for connections indefinitely when source changes request
a reload. After the deadline Uvicorn cancels remaining request tasks; clients must reconnect. This does not bound ASGI
lifespan cleanup or guarantee that a cancelled external operation has stopped. Durable execution state still requires
normal recovery and must not be replayed merely because a connection closed.

The entrypoint validates the value before dependency checks or migrations. Restart the backend to pick up a changed
timeout; an already draining worker retains its old configuration. Check active executions and the worker's actual
shutdown state before recovering such a worker. A health timeout alone is not proof that a run is safe to interrupt.

### Application-only development reloads

The reload launcher excludes every existing top-level directory in `/app` except
`/app/app`, plus existing top-level Python files except `/app/app.py`. This includes helper scripts, tests, generated
packages, migrations, integration packages and runtime data. WatchFiles adds the working directory even when
--reload-dir points at the application directory, so the explicit exclusions are necessary. The cwd, import paths and
resource paths remain unchanged. Application package edits and app.py still trigger reloads; integration
packages/generated tools use their own registration/loading lifecycle and do not restart the backend merely when
authored. New files inside excluded trees remain excluded; a new top-level tree created after startup needs a launcher
restart to be included in the exclusion inventory.

Restart an idle backend once to load this startup policy. Check active work and actual worker/process state first; an
observation timeout alone is not a restart reason. The five launcher tests include an actual isolated reloader: editing
a helper script retains the worker PID, and editing application source changes it. This prevents irrelevant reloads, not
interruption by real application edits or physical termination/automatic replay of already executing external actions.

### Cleanup and regression checks

Run backend unit/API tests with process-local test configuration. A running container inherits development credentials;
fixture identity headers must not be sent under that configuration. This command changes only the test process:

```powershell
docker exec -e APP_ENV=test -e AGENCY_INTERNAL_API_KEY= -w /workspace/open-agency open-agency-backend python -m unittest tests.test_desktop_apps tests.test_desktop_browser tests.test_execution_read_access tests.test_connector_installations_api -q
```

Do not change the running server's internal key or relax API authentication to make tests pass. Tests that exercise
configured internal authentication set their own synthetic key explicitly. From the frontend checkout run
`npm run check:unused`,
`npm run lint` and `npm test`. Use `--incremental false` when running TypeScript checks against a read-only Docker
checkout; `check:unused` already includes it. On Windows/Docker file mounts the Observatory inventory test has a local
15-second timeout because it checks hundreds of actual asset paths. Other test timeouts are unchanged.
See [local connection and review maintenance](local-access-and-improvement.md)
for the read-only supervision diagnostic and current pairing/repair limitations.

### MCP runner configuration

Outside test processes, stdio MCP launch requires an explicit
`MCP_SERVER_ALLOWED_COMMANDS` list and each server's matching command declaration.
`npx` and `uvx` arguments must select one exact package version. The default operator allowlists are empty;
`.env.example` shows `npx,uvx` for the built-in research providers. `MCP_SERVER_ALLOWED_ENV_VARS` must explicitly
include both the source and target environment key; environment references must use the same name. The research-provider
example grants only `FIRECRAWL_API_KEY,CONTEXT7_API_KEY`.

The default Firecrawl and Context7 packages are pinned to `3.22.3` and `3.2.3`. Existing environment overrides take
precedence, so update any unversioned
`FIRECRAWL_MCP_ARGS` or `CONTEXT7_MCP_ARGS` deliberately before discovery. The Windows computer-use template remains
disabled; choose an exact supported package version before enabling it. Allowlisting a runner does not pair a browser,
grant native app access, or approve remote tool execution.

### Harness quality review (2026-10-07)

At the time of this review, feature expansion was paused. This pass removed unused private helpers and constant-only
connector wrappers, retains ORM registration through the model exports, corrects a contradictory child-wait instruction
in the agent prompt, and consolidates copied documentation into the shared harness reference. The original Chrome tab
was inspected without opening another session; it is at sign-in. Private browser/session behavior is not live-verified
by this review.

The static scan exposed a duplicate `SQLPublicEndpointRepository.soft_delete`
method which queried connector installations. It could delete an unrelated connector with the same identifier while
leaving the endpoint untouched. The duplicate is removed: endpoint retirement uses `deactivate_active` and retains
history. An isolated SQLite regression retains a connector and endpoint with the same ID and verifies the retirement
behavior.

The managed browser panel now synchronizes its private image element directly with the captured blob, avoiding redundant
React state and releasing each object URL on refresh, session change, error or unmount. A component regression exercises
refresh, session switching and unmount. Private blobs deliberately bypass Next's public image optimizer/cache. Browser
CLI fixtures declare their exact test host instead of depending on a development machine's allowlist. Older API fixtures
now verify saved background approval replies, use owned schedule records, distinguish greeting shortcuts from
model-driven replies, and check the legacy start route as registered but hidden from OpenAPI. Documentation checks
recognize portable Compose mount paths without treating prose containing
"workspace" as a developer-path leak. Windows Explorer metadata stays local.

Complexity assessment: shared tool handlers and revision/evidence checks support the requested reuse across chat and
workflow agents. Child launch receipts, wait ledgers, continuation intents and worker leases each protect a distinct
recovery boundary; their race regressions justify retaining them. They do not establish complete crash recovery or fence
all stale workers. Removing those controls as
"duplication" would change behavior and needs a separate design review.

The chat orchestration module remains oversized (its direct model-call method spans roughly 700 lines). Future cleanup
should extract cohesive response-loop and instruction-building responsibilities behind existing behavioral tests, one
boundary at a time. Avoid another parallel harness or a generic feature framework. This pass does not claim a complete
architecture audit or absence of all dead code; route decorators, registry targets, Pydantic validators and import side
effects make unused-code reports candidates for inspection rather than deletion lists.

Validation commands: use `make lint`, `make check-tool-registry` and the relevant
`python -m unittest` modules with the test-process configuration above. In the frontend use `npm run check:unused`,
`npm run lint` and `npm test`. Run Chrome extension/WhatsApp protocol tests with `node --test`, and the isolated Windows
preflight script above. Static inspection tools used for this pass were installed in a temporary container directory,
not added to application dependencies.

Production startup also requires the existing TrustedHost middleware's setting contract. `AGENCY_ALLOWED_HOSTS` is a
comma-separated list of backend hostnames without schemes or ports, defaulting to `localhost,127.0.0.1`. Add the
deployed backend hostname explicitly; an empty list accepts no hosts. This is independent of `AGENCY_ALLOWED_ORIGINS`,
which controls browser CORS. The quality review found that the middleware referenced a missing Settings property and
crashed production app construction. The setting and parser now exist; existing production CORS, trusted-host and
disabled-docs regressions exercise this path.

Completed checks in this review: frontend 173 files / 969 tests, TypeScript unused checks and ESLint; backend
documentation/architecture/hygiene/migration checks (45), tool registry/CLI checks (50), connector/API/runtime contracts
(131), and isolated persistence regressions (19, including PostgreSQL lease contention). Chrome extension and WhatsApp
protocol checks pass (17), as does the mocked Windows preflight suite. Python compilation and Pyflakes also pass. These
groups overlap; their counts must not be added as a unique suite total.

The broad backend run exercised 2,224 tests (12 skips) and initially reported 15 failures and 12 errors. It loaded
modules before several fixes in this pass. All reported failures were subsequently triaged: the fresh recheck runs 28
tests successfully, with three explicit skips for the absent optional physical-devices pack. Two obsolete core-Settings
tests were removed because physical policy settings moved out of core; module integration remains unverified here. The
entire 2,224-test suite was not rerun after the final fixes, so this is not a claim of a fresh fully green backend run.

Final triage also corrected a developer-specific Alembic path and stale schema, provider discovery and greeting
fixtures. Two recent migrations used column alterations unsupported by SQLite. They now use Alembic batch operations,
while PostgreSQL retains normal ALTER behavior. The upgrade regression verifies that standalone execution workflow
references can be null, an existing agent survives with conservative graph settings, and its temporary backfill default
is removed. The graph migration adds/backfills its column before removing that default so existing rows remain valid
during SQLite table recreation.

### Quality review refresh (2026-10-13)

Feature expansion and the larger harness goal are paused at the user's request. This review preserves the existing
feature work and checks the mounted source, not the backend image's older bundled tests. The default image directory
produced stale-fixture and missing-path failures; those results are not current-source verification. The explicit
workspace command above is the supported check path.

An identical duplicate method in the repository-inspection tests was removed. Python had silently replaced the earlier
definition. Repository hygiene now checks for duplicate test method names so this loss of coverage is reported. The
README now links to one harness status and operational-guide section instead of repeating dated implementation notes.
The Windows manual-setup example now uses the current-directory launcher path. Pyflakes reports no unused imports or
locals across application, scripts, desktop companion and tests. The high-confidence unused-function scan found no
removable production functions. The companion's redirect callback retains urllib's required signature; route decorators,
lazy exports and validators remain registered APIs, not dead code merely because a static scanner cannot see their
callers.

Profiling also found redundant tool-schema construction: `_input_schema_for`
eagerly generated all 21 model schemas for each of 26 catalog tools (546 schema generations per catalog build). It now
selects the model first and generates only its schema (21 generations total). A complete before/after comparison
retained all 26 serialized tool definitions exactly, including schemas, policy and metadata. The regression counts work
rather than elapsed time and fails against the prior eager behavior. No shared mutable cache or invalidation mechanism
was added. A single profiled test-context construction fell from 3.829 to 1.448 seconds in this environment; those
timings are observations, not a production benchmark.

Complexity remains concentrated in the roughly 705-line direct chat response loop and the roughly 432-line native agent
task executor. Router factory lengths include multiple registered endpoints and do not alone justify splitting them.
Shared tool handlers and lease supervision reduce duplicated execution paths. Wait ledgers, launch receipts,
continuation claims and review fingerprints enforce different state/recovery boundaries; retain their behavior and
tests. Prioritize extracting the chat instruction builder and response loop separately in a future refactor, without
creating another dispatch framework. No new harness feature or dependency was introduced in this review.

Current validation: 103 runtime/lease/reconciliation/documentation/hygiene checks pass, including isolated PostgreSQL
lease contention and takeover. Frontend unused checks and lint pass, with all 969 tests across 173 files passing. A
separate 72-check architecture/registry/repository group passes, as do optional-module persistence validation and the
mocked Windows launcher preflight. Chrome extension and WhatsApp protocol tests pass (17). These groups overlap with
broader checks; counts are not a unique total. Authenticated main agent/Chrome behavior and personal imports remain
unverified. Atomic fencing of stale worker writes remains an open correctness limitation, documented in the harness
guide; cleanup does not resolve it.

### Connect setup regression checks

The primary setup flow uses a page-to-extension bridge and a setup-only loopback companion listener. Run `node --test extensions/agency-chrome/background.test.cjs
extensions/agency-chrome/connect.test.cjs` for sender, consent, expiry and Stop coverage.
`tests.test_companion_connect_bridge` exercises a real loopback setup server, replay/origin fencing and consent methods
with fake widgets; it does not claim real GUI/Windows control. The backend image has no Tk shared libraries, so those
method tests supply only the Tk constants they use. Host Python checks also pass with actual Tk import available.

Frontend regression files are `LocalAccessSetup.test.tsx`,
`LocalAccessInstall.test.tsx`, `LocalAccessSummary.test.tsx`,
`lib/integrations/localConnect.test.ts` and the local-access proxy route test. The installation command is private to
`LocalAccessInstall`; its tests exercise visible command text and clipboard denial through the owning screen. Installer
QA should parse the downloaded PowerShell file without executing it and compare its embedded fixed archive to the source
inventory. Installation/registry changes and real site/window permission grants are separate human test steps.

Broad backend review result: 2,355 tests ran with five errors and 17 skips. This run began before the final schema
optimization and test-discovery cleanup; it is not a fully green current-tree result. A fresh 145-check
catalog/CLI/runtime-contract/ lease/documentation group passes after the schema change. The redaction and array
normalization mock store now implements the saved-execution read required by the review guard; both original assertions
pass without changing production policy.

The broad-run findings below are historical; the launcher follow-up resolves the identity bootstrap gap. Installer
findings remain unresolved, not waived:

- `tests/test_launcher_identity_boundary.py` expects a generated internal delegation key before public-tunnel startup
  and propagation to native frontend settings. The launchers generate the separate browser signing secret, but do not
  implement that delegation-key bootstrap. This is an implementation gap, not a helper that moved elsewhere. Until it is
  implemented, configure the shared identity key explicitly as described above. Existing installations were not
  modified.
- `tests/test_installer_supply_chain.py` requires immutable backend/frontend commit selection. At this review checkpoint,
  all three installers cloned/updated mutable branches, and the macOS installer could execute the Homebrew bootstrap from mutable
  `HEAD`. Resolving these checks requires an installer/release-contract change; this cleanup does not silently change
  supported installation inputs or skip them.
- Installer checks were pytest-only functions, so the standard unittest runner could not collect them even if pytest was
  installed. They now use unittest subtests with the same assertions and no extra application/test dependency. The
  initial explicit pytest trial had four passes and four failures. The final eight-test launcher/installer/redaction
  triage has four failing installer subcases and two launcher errors; the two redaction checks and the installer
  syntax/tunnel checks pass. Failing assertions remain visible to the standard runner.

At that checkpoint the repository did not have a green full-suite or release-readiness sign-off. Focused verification and
launcher fixes have resumed. Broad feature expansion remains deferred while prioritizing setup/release requirements,
stale-worker write fencing and the chat-loop maintainability work. No complete security audit or live authenticated
workflow verification is claimed.

### Launcher identity bootstrap follow-up (2026-10-13)

Both shell launchers now load configured values, preserve a nonempty
`AGENCY_INTERNAL_API_KEY`, or generate and persist a 48-byte random URL-safe key before public tunnel startup. Failure
to generate or persist the key stops startup. The browser runtime signing secret remains a separate credential. This
prevents fresh frontend/backend installs from starting without a shared delegation identity.

Native frontend setup synchronizes both `AGENCY_FE_BFF_IDENTITY_KEY` and its
`AGENCY_BACKEND_INTERNAL_API_KEY` fallback so an old canonical value cannot override the synchronized key. Windows also
puts these values in its managed frontend env file for the existing read-only-workspace fallback. Keys remain
server-side env settings, never `NEXT_PUBLIC_*` settings. The env writers escape sed replacement characters to preserve
configured tokens literally.

Six identity-boundary tests and ten tunnel-preference tests pass. Temporary-file fixtures exercise generation,
persistence, reuse, quoted configured keys, literal frontend replacement and startup failure when Python or persistence
is unavailable. These checks do not restart the live installation, rotate its keys, pair Chrome, or prove account
authorization. Subsequent installer repairs and fresh full-suite results are recorded in the long-chat verification
follow-up below.

### Execution completion review follow-up (2026-10-13)

The native engine now commits ordinary successful completion through
`complete_execution_if_running`. This is a conditional result-field update in SQL and Mongo, and an event-loop-atomic
update in memory. The persisted run must still be `running` with the worker ID captured when this engine call began. A
saved Stop, cancelling state, pause, durable wait or different worker rejects the commit. The engine then returns
current persisted state without emitting
`execution.completed` or invoking completion follow-ups. Metadata, lease fields, input and provenance are not replaced
by this final result write.

This closes the final-success-write race only. Other checkpoint, start and failure writes remain outside this fence;
they can still race with control or ownership changes. Worker IDs are not execution epochs and cannot distinguish
same-ID release/reacquisition. Stop does not undo completed tool effects. These limitations still prevent claiming full
stale-worker write isolation.

Tests interleave saved cancellation, pause and worker takeover immediately before engine completion and verify preserved
checkpoints, absent success events and absent completion follow-ups. Store tests exercise stopped/waiting state
rejection, worker mismatch, preservation of lease/control fields and a single winning result through independently
constructed SQL stores. Mongo uses the equivalent conditional update but has no live Mongo validation in this pass.

### Repository excerpts and invocation evidence (2026-10-13)

Live main agent verification found that `agency.repo.inspect` could locate a symbol but returned only each file's header.
Query inspections now center each excerpt three lines before its first match. An optional `excerpt_start_line` provides
bounded 1-based follow-up reads for later matches. Explicitly focused files stay first; otherwise matching files are no
longer displaced by unrelated preview files. Results retain line ranges, add total line counts and indicate whether more
lines remain. The six-file and per-file line budgets remain in place. This is the existing shared registry tool,
available to equipped workflow agents, not a separate main-agent inspection implementation.

The expanded graph-context assertion also exposed an actual evidence defect:
ToolExecutor emitted its start event with one ID and then generated a second ID for execution and completion. It now
retains the supplied call ID, or creates one UUID when absent, for the entire invocation. The saved invocation row keeps
a separate unique ID and references its start event, avoiding collisions when model call IDs recur. The regression
checks the graph runtime scope against both start and completion events. This restores trace correlation; it does not
change tool permissions or approval requirements.

Validation for these follow-ups: 184 selected execution/control/repository/catalog/ documentation checks passed,
including isolated PostgreSQL trials. A final 76-check native-engine/repository/documentation/hygiene run passed after
separating saved invocation record IDs from correlation IDs. The main agent then verified the changed engine and SQL completion
implementation through its own repository tool. These checks overlap; they do not replace the full-suite result or
resolve the installer requirements recorded above.

Guided device setup regressions also cover
`components/integrations-app/LocalAccessSummary.test.tsx`. Run it with
`LocalAccessSetup.test.tsx` and `lib/integrations/localConnect.test.ts` to check connection status, recovery without
pairing, owner-API failures, and version rejection. `extensions/agency-chrome/connect.test.cjs` checks the bridge across
in-app navigation and rejects messages after leaving the exact setup path. Production distribution and remaining release
work are documented in
[local access](local-access-and-improvement.md#guided-setup-and-release-distribution).

### Pre-check-in cleanup checks (2026-10-13)

The obsolete workflow builder/runner tree has been removed; the current graph editor and
`lib/workflows/useWorkflowRunLauncher.ts` own editing and launch flows. Shared primitives, framework hooks, catalog
registration and tested extension contracts are not dead merely because they lack direct production imports.

Run frontend `npm run check:unused`, `npm test`, scoped ESLint, and `git diff --check`. For backend unit tests inside
the development container, explicitly isolate the test process with `docker exec -e APP_ENV=test -e AGENCY_INTERNAL_API_KEY= -w
/workspace/open-agency open-agency-backend python -m unittest ...`. Otherwise the development identity requirements can
produce misleading authorization failures. These flags affect that test process only; do not change the running
service's authentication settings. The backend reload watcher clears in-memory local pairings when application files
change; reconnect through the normal setup flow.

### macOS companion validation

`tests/test_macos_companion.py` injects Accessibility fixtures for selected-window scope, secure-field exclusion,
bounded traversal, process/window replacement, permission revocation, reference expiry, readonly controls, literal text
and single-use actions. `tests/test_desktop_apps.py` also checks Mac platform metadata, owner isolation and the
generated installer's exact source inventory. Parse the shell template with
`bash -n desktop_companion/install-template-macos.command`; its embedded Python is parsed by the inventory test without
executing installation. The shared Windows, bridge, client-error and authorization tests must still pass.

A Mac acceptance trial must separately verify Python/Tk and native dependencies, Finder launch, the actual TCC
permission owner, denial/revocation, selected-window read/press/plain-text changes, secure fields, Stop, and
restart/upgrade behavior. Signing/notarization and a bundled Python runtime remain release requirements.

### Long-chat verification and installer repair (2026-10-13)

The later pass resolved the installer failures above: all three platforms require trusted full commit hashes, verify the
selected commit object and refuse dirty targets. macOS uses manual Homebrew setup rather than executing its mutable
bootstrap. Tests exercise older pinned commits, invalid pins and dirty-file preservation; the PowerShell checkout
fixture also passed natively on Windows.

Conversation replay/display is now in the small pure transcript module, with no compatibility wrappers. Existing
governance code owns request budgeting and shared model estimates; duplicate model estimator/window/status helpers
were removed. CLI input preparation measures the complete request and tool catalog, retains protected content and
uses explicit excerpts without rewriting stored history. The CLI's immediate contract binds the latest user request and
active runtime turn after the catalog. Corrections remain inside eight full-agent tool rounds (explicit router limits
still win); freshness corrections require distinct successful safe read progress before renewal. Stale/fabricated
receipt claims cannot substitute for the current request's actual results. Stop remains a runtime fence.

Live verification used the original long main agent conversation through Agency's own chat/tools. A reviewed partial
evidence attachment continued to its own get_goal readback without follow-up. A separate request made four fresh reads
and completed its comparison from one user message; a scoped record check matched all final receipts to current calls.
The subsequent Stop trial saved cancellation with zero tool calls. Goal planning status and incomplete broader scope
were preserved. The frontend full suite passed 1,034 tests in 180 files. Detailed failed trials, fixes, command context
and final backend validation are in [the capability trial log](main-agent-capability-trials.md#long-chat-request-budgeting-and-full-suite-repair-2026-10-13).

This was a bounded refactor and cleanup, not a claim that every runtime extension is dead-code-free or every Agency
feature is autonomous. The earlier cleanup retained dynamically registered/public extension surfaces and removed only
confirmed unused internal helpers. Scoped Pyflakes and whitespace checks pass; no new orchestration service or generic
retry framework was introduced. Release distribution, Mac acceptance and broader private-source workflows retain their
separately documented limits.

Final validation for this follow-up: backend 2,458 tests, OK with 21 environment/platform skips; frontend 184 files /
1,054 tests passed on a refreshed fixed source copy (44.50s); the latest chat/profile focus also passed 59 tests. The Windows-only checkout fixture passed natively. Nine final
documentation/hygiene checks, scoped Pyflakes and whitespace checks passed. No non-document backend source drift was
found against its full-suite snapshot. These results supersede the earlier failing installer checkpoint; they do not
constitute the separately scoped release-readiness or security-audit sign-off.
