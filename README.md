# Open Agency

Open Agency is a self-hosted assistant for everyday work. Choose a name for your main agent in the **Agent name**
field during [setup](http://localhost:3000/setup). Ask it to handle a task and keep the conversation going while it works.
Workflows, memory, tools, approvals and observability support the assistant.

[Quick start](#quick-start) · [Documentation website](http://localhost:3000/docs) ·
[Backend guides by audience](docs/index.md) · [Module Manager](docs/module-manager.md)

The documentation website runs on the companion frontend. The backend guides are available directly
in this repository before installation.

## How the main agent works

The Main Agent uses local Ollama to choose how to carry out a request. It uses `run_command` for terminal work and
`agency_capability` to discover and call authorized browser, desktop, media, MCP, and workflow operations. A workflow
can also hand the Main Agent a scoped assignment and use its result. Agency handles approvals, Stop, and execution
receipts across both paths.

The model can answer, write, reason, and code directly. For unfamiliar tasks it can choose a shell, write a
script, and combine the commands and managed operations available to it. The capability entry point can browse
every granted operation, including custom and MCP tools, when the model needs access such as a paired Chrome
session or a saved workflow. The runtime governs access and actions. The model chooses the method and can finish
work that needs no tools directly in the conversation. Agency compares prompt and tool changes with direct Ollama
on the same tasks and local models, measuring task results, tool calls, input tokens, and latency.
[Microsoft FreeHand](https://microsoft.github.io/FreeHand/) · [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/)

On first start, `./agency start` downloads and verifies [Jarvis medium](https://huggingface.co/jgkawell/jarvis)
for Piper replies and Faster Whisper small.en for transcription. Allow about 550 MB for these two models.
Open **Assistant**, enable voice and grant microphone access. Say “Hey” and your Main Agent's name, wait
for **Listening**, then ask a question. [First start and voice settings](docs/runbook.md#enable-local-voice-in-assistant)

Assistant accepts recorded voice and live browser microphone input. Paired companions can stream microphone audio to
the self-hosted backend, receive local transcription previews, and stream reply audio using the same conversation and
Stop controls. The paired browser detects “Hey” followed by the Main Agent name locally. The page must stay
visible, and the native Android app listens for “Hey JARVIS” (its device wake phrase) with a foreground microphone notification. Follow-up
turns can start without the wake phrase for a short time after a reply. The Android emulator trials cover screen-off
requests, spoken interruption, reconnection, and asking about one attached photo with a local vision model.
If you miss a name, ask “Could you spell that for me?” The paired web and Android
companions also offer **Spell reply** for short answers or a button such as
**Spell Garden Room** when the answer ends in a single supported name. Tapping
it uses the saved answer without another model call or task run.
The acceptance checklist tracks physical phones and glasses.
Codex helps develop the harness, create evaluations, and review proposed improvements. Open Agency runs the
assistant on the user's host with its own models and permissions.

[Set up local voice and hands-free mode](docs/runbook.md#enable-hands-free-voice-on-the-paired-companion) ·
[Android voice companion](mobile/android/README.md)

The Main Agent can write a local script in the terminal. With the
[Phase 2 Code Mode prototype](docs/agent-harness.md#temporary-programs-in-code-mode)
it can also write and revise short Python helpers over permitted workflow runs and events.
The existing gateway handles each read. The helper ends with the task.
Keep a useful method in a reviewed skill or workflow. Improve the existing operation
when its contract is the problem. Add a tool only for a demonstrated gap.
[Choosing what to keep](docs/jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool)
[Main Agent goal and acceptance checklist](docs/ollama-voice-assistant-uat.md) ·
[Five outcome milestones](docs/ollama-voice-assistant-uat.md#five-outcome-milestones) ·
[Local Ollama comparison](evals/README.md#local-ollama-harness-comparison)

The [implementation plan](docs/ollama-voice-assistant-uat.md#implementation-order-across-both-products)
pairs every shared backend and frontend change with a check in the receiving product.
See the [four-repository checkpoint](docs/main-agent-capability-trials.md#four-repository-checkpoint)
and [owner voice checks](docs/ollama-voice-assistant-uat.md#owner-session-in-assistant).
[Earlier Gemma and Qwen results](evals/guide-accuracy.md) include the remaining accuracy and reply-budget failures.

The assistant opens in **Basic** mode with voice and typing. **Intermediate** adds
quick links to Workflows, Activity, and Approvals. **Advanced** opens the full Open Agency workspace.
Switch modes from the interface menu. The same conversation can continue across modes.
**Approval receipts** shows what the Main Agent approved, its reason, and the linked run when available.
Open it from the Basic or Intermediate Assistant or from the Main-agent Monitor. The **Approvals** shortcut
opens that monitor's human review queue.

Terminal-first capability discovery, layered memory, daily learning, workflow schedules and monitoring,
and scoped delegated approvals are enabled by default. Browser, terminal, and headless setup give the
Main Agent the same starting capabilities, including workflow creation and editing through review.
Local inference and speech use the model and speech assets you configure. Live capture uses the device's
microphone permission, and connected apps use the credentials and grants you provide.

The main agent can use a correction in the current task and recall a saved preference in a later session. The local
daily review reads bounded conversation evidence and stages suggestions the owner can inspect. In Memory Ops, the owner can
also grant that reviewer access to future runs of a workflow they own. A workspace can review its goal-monitor observations
before anyone opens an Assistant conversation there. A reviewed skill can change how the main agent handles
a recurring request in a fresh session. The learning design tracks how to evaluate real tool use and retire task-specific
code when the local model can handle the work.
[Main agent learning design](docs/jarvis-learning.md)

## Opening Hook

Most agent projects start with a model call and a few tools. Then the real work begins: execution state, retries,
memory, approvals, audit history, chat channels, model routing, credentials, and safe side effects.

That glue code becomes the product. Frameworks help you build demos quickly, but they usually stop before the
operational layer: who can run what, what happened, what changed, what needs approval, and how the system recovers.

Open Agency exists for that gap. It is the backend for agents that need to behave like production software: inspectable,
governable, durable, and usable from a browser, API, CLI, or chat channel.

## Visual Architecture

```text
                     Browser UI / CLI / API / Chat Channels
                                Discord / Telegram / Slack
                                      |
                                      v
+--------------------------------------------------------------------------------+
|                                 Open Agency                                    |
|                                                                                |
|  +-------------------+    +-------------------+    +------------------------+  |
|  | Setup + Admin     |    | Conversations     |    | Workflows + Runtime    |  |
|  | Local onboarding  |--->| Main agent entry  |--->| Events / approvals     |  |
|  +-------------------+    +-------------------+    +------------------------+  |
|            |                        |                           |              |
|            v                        v                           v              |
|  +-------------------+    +-------------------+    +------------------------+  |
|  | Model Profiles    |    | Memory + Docs     |    | Tools / MCP / A2A      |  |
|  | Local + cloud LLM |    | Personas + graph  |    | Safe side effects      |  |
|  +-------------------+    +-------------------+    +------------------------+  |
|                                                                                |
+--------------------------------------+-----------------------------------------+
                                       |
                                       v
             Postgres · Redis · Docker Workers · LLM Providers · Integrations
```

## What It Does

### Launch a usable agent backend quickly

- Start the stack with one launcher command.
- Open first-run users into `/setup` instead of developer internals.
- Create a local admin, connect an LLM, and finish main-agent setup through a guided flow.

### Run agents with operational control

- Start, observe, approve, cancel, and inspect workflow executions.
- Persist runtime events, artifacts, status, approvals, and failure state.
- Keep schedules and recurring work inside the same control plane.
- Check Operator activation readiness through an equipable inspection tool, activate owner-scoped event or timer
  evaluations, retain their decisions, and pause or stop them through linked goals. Previously activated paused
  Operators can resume after fresh preflight and approval. An optional approved fixed plan can continue decisions into
  workflow runs with a lifetime run limit. See [the shared harness guide](docs/agent-harness.md) for setup and current
  automation limits.

### Give agents durable context

- Store memory records, documents, summaries, personas, and shared workflow recall.
- Preserve context beyond a single prompt or chat turn.
- Project graph-backed context for debugging, lineage, and agent handoff.

### Keep tools and side effects governed

- Recover saved, unstarted setup follow-ups after a backend restart. Atomic claims prevent duplicate continuation;
  completed actions and uncertain running work are not automatically replayed.
- Equipped workflow agents can propose agent improvements in their execution owner's Agency chat. The owner reviews the
  changes before they apply; registered tool checks and stale-definition protection preserve existing capabilities.
- Equipped workflow agents can also propose workflow creation and updates in an existing owner approval chat. Drafting
  applies no changes; source Stop and goal pause are rechecked before review can apply the workflow.
- Chat and workflow shell commands run asynchronously, with owned process cleanup on Stop or timeout; execution and goal
  controls are checked while commands run.
- Goal inspection can report linked execution records, Operator dispatch grants and missing automation setup; saved
  plans and running status are not treated as proof of live work.
- Operator setup can prepare instructions, resources, goal links and triggers in one reviewed inactive draft; readiness
  and activation remain separate.
- Inspect generated package documentation through shared tools; publication checks authored function declarations
  without importing their code, execution verifies the registered package source version, and an approved case-testing
  tool retains owned goal-linked runtime evidence.
- Register tools with identities, schemas, permissions, and approval policies.
- Support Open Agency-native tools plus MCP and A2A integration boundaries.
- Retrieve content or operate the same retained, owner-scoped browser session through the unified browser tool family.
  The managed Playwright MCP provider adds page snapshots, console/network diagnostics and exact operator-approved local
  app access while preserving existing browser settings; see [Unified Browser](./docs/unified-browser.md).
- Use Docker-backed runtime isolation where stronger execution boundaries are needed.

### Parse documents with OCR

`agency.document.ocr` is a provider-neutral OCR tool. Its first adapter uses Baidu Unlimited-OCR (`baidu/Unlimited-OCR`)
and returns parsed Markdown plus time-limited structured-result links. Configure the hosted adapter server-side in
`.env`:

```dotenv
BAIDU_OCR_API_KEY=your-baidu-api-key
BAIDU_OCR_SECRET_KEY=your-baidu-secret-key
```

Provide one source per call: a backend file path, base64 document bytes, or a public URL (the latter two need a
filename). The service receives the document, so Agency requires approval before execution. The provider/model fields
are explicit so future OCR adapters can use the same tool contract.

### Reach users through multiple surfaces

- Power browser, API, and CLI flows from the same backend.
- Reuse the same conversation/runtime engine across chat adapters.
- Keep Discord, Telegram, WhatsApp, Slack, and Teams as adapters rather than separate products.

## Why It Exists

**The hard part of agent systems is not text generation. It is operations.**

Open Agency is built around a few design principles:

- The backend is the product boundary. Agents, tools, workflows, memory, models, and schedules should be governed
  through stable APIs.
- Runtime behavior must be inspectable. Every execution should have events, artifacts, status, and audit history.
- Tools need contracts. Side effects should be typed, discoverable, permission, and approval-aware.
- Memory should survive the prompt. Durable recall cannot live only in transient context windows.
- Integrations should stay open. Local models, cloud models, MCP servers, A2A agents, and custom tools should fit the
  same system.

## Quick Start

This repository is the Open Agency backend. Its companion frontend is
[`open-agency-fe`](https://github.com/knivore/open-agency-fe), expected as a sibling checkout by the local launchers.
The `AGENCY_*` environment variables, `x-agency-*` headers, and `./agency`
CLI name are retained as stable protocol and command identifiers.

### Mac

```bash
git clone https://github.com/knivore/open-agency.git
cd open-agency
export AGENCY_BACKEND_COMMIT="<full backend commit hash from a trusted release>"
export AGENCY_FRONTEND_COMMIT="<full frontend commit hash from a trusted release>"
bash install/install-mac.sh
```

Then follow the browser setup flow:

```text
/setup -> create local admin -> connect model -> finish main agent
```

### Windows

Run from PowerShell:

```powershell
git clone https://github.com/knivore/open-agency.git
cd open-agency
$env:AGENCY_BACKEND_COMMIT="<full backend commit hash from a trusted release>"
$env:AGENCY_FRONTEND_COMMIT="<full frontend commit hash from a trusted release>"
powershell -ExecutionPolicy Bypass -File .\install\install-windows.ps1
```

Then follow the browser setup flow:

```text
/setup -> create local admin -> connect model -> finish main agent
```

### Linux / WSL

```bash
git clone https://github.com/knivore/open-agency.git
cd open-agency
export AGENCY_BACKEND_COMMIT="<full backend commit hash from a trusted release>"
export AGENCY_FRONTEND_COMMIT="<full frontend commit hash from a trusted release>"
bash install/install-linux.sh
```

For WSL, install Docker Desktop for Windows first and enable WSL integration for your Linux distro.

The initial clone supplies the installer script. It checks out the pinned commits under
`OpenAgency/open-agency` and `OpenAgency/open-agency-fe` in your home directory.
Use `AGENCY_INSTALL_DIR` or `--install-dir` to choose another installation root.

Installers require complete 40- or 64-character commit hashes from a trusted release source. They fetch and verify those
exact commits, use detached checkouts, and refuse to overwrite local changes. Branches, tags and abbreviated hashes are
not accepted. Backend-only installation does not require a frontend hash. On macOS, install Homebrew from its official
instructions first if it is missing. Existing-checkout launchers below use your working tree and do not require these pins.

### Existing Checkout

For a first run from existing sibling checkouts, start without a public tunnel.
On macOS or Linux, run the following from the backend directory.

```bash
./agency start --local
```

On Windows, run this from the backend directory in PowerShell.

```powershell
.\run-windows.cmd start --local
```

Check [backend health](http://localhost:8000/health), then open [Setup](http://localhost:3000/setup)
to create the first administrator and connect a model. The [documentation website](http://localhost:3000/docs)
is available before sign-in. These links use the default local ports.

The Windows launcher streams startup progress and automatically chooses how to run the sibling frontend. It uses the
native Node.js checkout when writable; in restricted workspaces it mounts the frontend source read-only in Docker and
keeps `node_modules` and `.next` in managed volumes. No ACL change or elevation is required. Set
`AGENCY_FRONTEND_RUNTIME=native` or `container` only when you need to override the default `auto` selection.

After [pairing the Android Workspace app](../open-agency-fe/mobile/README.md) over USB, the Windows launcher
starts the local Wi-Fi gateway alongside the frontend on port 3000. The launcher reports its address with
`status` and closes it with `stop`. Set `AGENCY_WORKSPACE_WIFI_AUTO_START=false` to skip automatic startup.

For service checks and troubleshooting on macOS and Linux, use these commands.

```bash
./agency doctor
./agency bootstrap
./agency start --local
./agency logs
./agency stop
./agency status
```

On Windows use `.\run-windows.cmd` with `start`, `status`, `logs`, `restart` or `stop`.
The `doctor` and `bootstrap` commands are for the Unix launcher.

The local stack uses the following prerequisites.

- Docker Desktop or Docker Engine
- Python 3.12+
- Git for Windows with Git Bash when using the Windows launcher
- Node.js 20.9+ and npm for the native frontend on macOS, Linux or Windows. The Windows container runtime includes Node.js.

Installer options:

```bash
bash install/install-mac.sh --no-start
bash install/install-linux.sh --backend-only
bash install/install-mac.sh --ngrok
bash install/install-linux.sh --cloudflare
```

```powershell
powershell -ExecutionPolicy Bypass -File .\install\install-windows.ps1 -NoStart
powershell -ExecutionPolicy Bypass -File .\install\install-windows.ps1 -BackendOnly
powershell -ExecutionPolicy Bypass -File .\install\install-windows.ps1 -TunnelProvider ngrok
```

Tunnel behavior:

- First launch tries a public tunnel by default.
- Use `-local` when you want local-only startup.
- Use `--domain agency.example.com` with `-ngrok` or `-cloudflare` when you already own a reserved provider hostname.
- The setup UI can save local-only, ngrok, Cloudflare, or automatic mode.
- A browser-saved tunnel preference becomes the default on later launches.
- Custom domains can be stored for ngrok or Cloudflare-managed tunnel setups.
- Selecting ngrok or Cloudflare in Setup saves the preference; Profile also lets you apply a provider switch
  immediately. The launcher restarts only the public tunnel process, so the Agency containers remain online. Fresh
  starts and selected provider changes automatically install a missing provider through WinGet on Windows or Homebrew on
  macOS. For ngrok, set `AGENCY_NGROK_AUTHTOKEN` when required (interactive startup can prompt once). Cloudflare quick
  tunnels need no token; managed/custom Cloudflare tunnels require `AGENCY_CLOUDFLARE_TUNNEL_TOKEN` and a public URL. If
  an executable is not on `PATH`, set `AGENCY_NGROK_BIN` or `AGENCY_CLOUDFLARE_TUNNEL_BIN` to its verified path. Set
  `AGENCY_TUNNEL_AUTO_INSTALL=false` to disable automatic installation.

## Example Usage

Start Open Agency:

```bash
./agency start
```

Complete onboarding in the browser. On first run, the launcher points you to `/setup`; after setup, it points you to the
main product surface.

Inspect the backend directly:

```bash
curl http://localhost:8000/health
curl http://localhost:8000/conversations/main-agent-profile | jq
curl http://localhost:8000/tools | jq
```

At that point you have:

- a database-backed main agent
- durable memory infrastructure
- governed tool access
- runtime execution APIs
- setup-managed model configuration
- a backend reusable from an app, CLI, or chat adapter

## Key Features

### Simple Installer

Get from a clean machine to a running local system without hand-wiring the stack.

The Mac, Windows, and Linux installers clone the project, check prerequisites, bootstrap dependencies, run health
checks, and hand off to the same launcher/onboarding flow.

### Browser Onboarding

Turn first-run setup into a guided product flow.

The `/setup` surface handles local admin creation, model profile setup, main-agent bootstrap, recommended supporting
agents, and tunnel preference management.

### Native Runtime

Run agents and workflows with lifecycle control.

Open Agency records events, artifacts, approvals, failures, and status so operators can see what happened instead of
guessing from logs.

### Durable Memory

Give agents context that survives a prompt.

Memory records, document ingestion, summaries, graph context, and workflow shared memory let agents build continuity
over time.

### Governed Tools

Make side effects safe enough to operate.

Tools have stable identities, schemas, permissions, labels, and approval policies, with support for generated tools and
runtime execution boundaries.

Generated tool packages can be tested against explicit cases and inspected through
`agency.tool.workspace.verify`. This read-only tool is equippable by the main agent and workflow agents; it checks retained
batch evidence against the current source and contract without running the package. Testing, registration, inspection
and reviewed assignment are separate steps. New generated-tool grants in agent and workflow proposals require
`tool_test_goal_id` with current owned passing batch evidence, rechecked at approval. See
the [agent harness guide](docs/agent-harness.md)
for the verification limits and remaining automation work.

### Module Manager

Use [Module Manager](http://localhost:8000/module-manager) to review a compatible public GitHub module or
an operator-deployed local pack, grant tools to your own conversations with the main agent and manage dependencies.
The [setup guide](docs/module-manager.md) covers keys, permissions and troubleshooting.
Try the [Room Feed Demo](docs/module-manager.md#try-a-sensor) with a separate read-only JSON service.

### Multi-Channel Conversations

Use one agent backend across many user surfaces.

Chat adapters can connect to the same conversation, memory, approval, and runtime systems instead of creating separate
bot backends.

### Persona Factory

Turn source material into reusable agent expertise.

Personas package knowledge, style, guardrails, and provenance, then publish into runtime agents through a governed
review flow.

### Open Integration Boundaries

Connect Open Agency to the broader agent ecosystem.

MCP and A2A support let Open Agency expose and consume capabilities without giving up its own runtime controls.

## How It Works

Open Agency is organized into four layers:

1. API and catalog FastAPI routes manage agents, tools, workflows, schedules, model profiles, memory, and executions.

2. Runtime and orchestration The native runtime executes workflows, enforces policy, records events, manages approvals,
   and coordinates workers.

3. Knowledge and identity Memory, documents, graph projection, and personas provide durable context for agents and
   operators.

4. Integration boundary Model providers, channel adapters, MCP servers, A2A endpoints, optional modules, and generated
   tools connect to one backend.

Core backend areas:

- `app/api`
- `app/domain`
- `app/db`
- `app/services`
- `app/runtime`
- `app/tools`
- `app/protocols`
- `app/observability`

Related frontend:

- `open-agency-fe` is the sibling Next.js UI used for onboarding, workflows, conversations, integrations, and
  optional-module surfaces.

## Guided notification setup

Open **Integrations → Communications** to connect Telegram, WhatsApp Personal, or WhatsApp Cloud API. Telegram and
Business credentials use OneCLI; personal WhatsApp uses a managed QR bridge. Verify the account and confirmation test
before enabling alerts. WhatsApp approvals are reviewed in the Human Attention Inbox. Monitor currently supports one
primary external destination at a time.

The main agent can inspect setup state and advance supported actions through approved tools. Phone pairing, Meta
authorization, and provider template approval remain human steps.
See [multichannel operations](docs/multichannel-operations.md)
for setup and recovery,
and [main-agent integration setup](docs/main-agent.md#reusable-integration-setup-through-the-main-agent)
for agent capabilities and evidence requirements.

## Comparison

| Approach              | Good for            | Where it breaks                                                | Why Open Agency is different                            |
|-----------------------|---------------------|----------------------------------------------------------------|---------------------------------------------------------|
| Agent framework       | Fast prototypes     | Ops, memory, approvals, audit, and channels become custom glue | Open Agency starts at the backend layer the demo skips  |
| Internal glue stack   | Full control        | Expensive to standardize and hard to maintain                  | Open Agency gives the shared control plane upfront      |
| Bot-specific backend  | One chat surface    | Logic gets copied across every channel                         | Open Agency keeps channels as adapters over one runtime |
| Workflow automation   | Deterministic jobs  | Weak agent identity, memory, and planning semantics            | Open Agency is designed for agentic execution           |
| Hosted agent platform | Managed convenience | Less control over runtime, memory, tools, and local data       | Open Agency is open and local-first                     |

## Real Use Cases

- Build an internal main agent that can answer questions, use tools, request approvals, and remember project state.
- Run recurring agent workflows with durable history, artifacts, and operator visibility.
- Add a Discord or Telegram assistant backed by the same runtime your app uses.
- Give workflow agents shared project memory instead of forcing every run to start cold.
- Publish source-backed personas for support, research, operations, or domain-specific assistants.
- Expose Open Agency-managed capabilities through MCP or A2A for interoperability.
- Connect optional capability packs while keeping orchestration behind one backend contract.

## Roadmap

- Clean-machine installer validation across macOS, Windows, Linux, and WSL.
- Signed and versioned release distribution with update and rollback behavior.
- Richer setup UX for model routing, supporting agents, and optional integrations.
- Deeper graph-backed runtime context and debugging flows.
- Stronger generated-tool packaging and discovery.
- Expanded persona review, governance, and publishing loops.
- Continued hardening of multi-channel operations and observability.

## Agent harness status and operational guides

The main agent and equipped workflow agents share tools for feature setup, connector inspection, generated capabilities,
browser work and execution control. Generated tools retain reviewed source versions and passing case evidence. Native
child workflows use stable launch receipts and persisted result waits. Worker leases are claimed atomically; shared
supervision cancels cooperative work after observed lease loss. Normal completion also requires a still-running run
under the same worker. This does not fence every stale-worker write or make Stop a rollback of completed actions.

The autonomous harness and personal second brain remain incomplete. Feature expansion remains deferred while focused
verification and review fixes continue. Persona publication/chat use and bounded Operator dispatch have synthetic
integration coverage. One live reviewed event Operator also dispatched a fictional workflow to successful completion.
Agency's paired Chrome connection, tab discovery, reading and same-tab navigation are live-verified on localhost. Chat
Stop during pending screenshot approval also stopped the Chrome connection in a live trial. Personal imports, Chrome
viewing/vision and other interruption paths remain unverified. The launchers now bootstrap the internal identity key
before public-tunnel startup and synchronize native frontend settings. Installers now require verified full commit pins
and preserve dirty checkouts. See the development review and capability trial log for dated test results. Normal editor saves now preserve their source
revisions; other metadata writers and Mongo crash recovery remain open. Agency's shared workflow inspection tool now
accepts an exact saved revision, allowing the harness to inspect history directly under current and historical
visibility rules. The conversation loop can recover one recognized unattempted tool step after preliminary reads,
including grouped review tools, while preserving approval and Stop controls. Codex CLI requests now budget the complete
prompt and tool catalog, using explicit excerpts of completed assistant/tool history when needed. User requirements,
system instructions and unresolved actions stay intact; stored conversation history is preserved.
The existing long main agent conversation has now completed a reviewed evidence/readback journey and a separate four-step
fresh-read request without corrective follow-up. Fresh receipt claims are checked against the current request's actual
records; distinct successful read progress can renew a correction within the fixed round cap. Live Stop still cancels
the pending model turn. These are bounded synthetic trials, not completion of the broader second-brain goal.

Use these guides for setup, behavior and current verification limits:

- [Shared harness capabilities and recovery boundaries](docs/agent-harness.md#current-recovery-guarantees-and-open-boundaries)
- [Assistant Stop controls](docs/agent-harness.md#direct-assistant-turn-stop)
- [Local browser/app pairing and workflow improvement](docs/local-access-and-improvement.md)
- [Connector setup shared with workflow agents](docs/agent-harness.md#shared-connector-setup-and-inspection)
- [Personal Chrome snapshots](docs/agent-harness.md#personal-chrome-snapshot-viewer)
- [Personal second-brain plan](docs/personal-second-brain.md)
  and [historical capability trials](docs/main-agent-capability-trials.md)
- [Development checks and quality review](docs/development.md#long-chat-verification-and-installer-repair-2026-10-13)

Upgrade existing databases before running standalone tool trials or persisting agent graph settings: migrations
`20261003_0002_tool_executions` and
`20261003_0003_graph_context` add nullable workflow references for tool trials and conservative graph defaults for
existing agents. See [migration rationale and limits](docs/agent-harness.md). After local client updates, reload the
Agency Chrome extension and restart the Windows companion so fresh authorization checks apply.

## Contributing

Open Agency is a long-lived backend. Contributions should preserve clear module boundaries and avoid parallel systems.

Start here:

```bash
./agency bootstrap
make test
make check-architecture
make check-tool-registry
```

Guidelines:

- Keep route handlers thin and move behavior into services.
- Treat `app/domain` contracts as canonical.
- Keep add-on feature work behind optional module specs instead of hardcoding pack-specific routes, tools, or settings
  into core.
- Document non-obvious orchestration, approval, retry, adapter, or guardrail logic close to the code.
- Open an issue first for larger changes or feature proposals.

If you use Open Agency as a foundation for your own product, deployment, fork, or internal platform, please retain
attribution to the original project and consider opening pull requests for fixes, hardening work, documentation
improvements, or general-purpose features that could help the upstream project.

Contributor docs:

- [Contributing](./CONTRIBUTING.md)
- [Code of Conduct](./CODE_OF_CONDUCT.md)
- [Security Policy](./SECURITY.md)
- [Architecture](./docs/architecture.md)
- [Development](./docs/development.md)
- [Testing](./docs/testing.md)
- [Runtime](./docs/runtime.md)
- [Tools](./docs/tools.md)
- [Unified Browser](./docs/unified-browser.md)
- [Memory](./docs/memory.md)
- [Persona Factory](./docs/persona-factory.md)
- [Platform Runbook](./docs/runbook.md)

## Author and Attribution

Open Agency was created by Keh Chin Leong (KEH) and is maintained with contributions from the Open Agency community.

When redistributing or building on this repository, please credit the original Open Agency project and preserve
applicable copyright, license, and attribution notices.

## License

Licensed under the [Apache License 2.0](./LICENSE).

Copyright 2026 Open Agency contributors.
