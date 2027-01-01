# Open Agency backend guides

Open the [documentation website](http://localhost:3000/docs) when the frontend is running.
This index also works directly in the backend checkout. It groups the implementation guides by the
task at hand. Reports and proposals are listed separately from operating instructions.

## Start using your main agent

1. Follow the [installation guide](../README.md#quick-start) or [start an existing checkout](../README.md#existing-checkout).
   For a local session without a public tunnel, run `./agency start --local` on macOS or Linux, or
   `.\run-windows.cmd start --local` in Windows PowerShell.
2. Check [backend health](http://localhost:8000/health), then open [Setup](http://localhost:3000/setup).
   Create the first local administrator, connect a model and finish main-agent setup. To script this or diagnose
   a "not ready" install, see [Setup and onboarding endpoints](setup.md).
3. In [Assistant](http://localhost:3000/assistant), try a short text question first. For a tool request,
   compare the answer against the tool result. For a workflow, inspect the [run](http://localhost:3000/runs).

| I want to… | Guide |
| --- | --- |
| Choose a model or understand the agent that receives a message | [Model connections and profiles](model-profiles.md) · [Main Agent](main-agent.md) |
| Speak to your main agent or pair a second device | [Voice and companion controls](voice.md) · [Android companion](../mobile/android/README.md) |
| Give your main agent a specific read tool | [Module Manager](module-manager.md) |
| Connect my browser or a desktop app | [Local access and workflow improvement](local-access-and-improvement.md) |
| Work on a codebase | [Coding agent](coding-agent.md) |
| Reuse an agent definition, procedure or persona | [Import Markdown](agents-md-import.md) · [Persona Factory](persona-factory.md) |
| Understand what persists across conversations | [Memory layers](memory.md) · [Compact context packs](compact-tool.md) |

## Operate a deployment

Start with the [platform runbook](runbook.md) for service health, voice setup, database snapshots
and recovery. Keep the same Compose overrides when recreating a service. In older examples, substitute
your actual checkout directories and configured ports for machine-specific paths.

| Task | Guides |
| --- | --- |
| Manage data and migrations | [Database](database.md) · [Local development snapshots](../database_exports/README.md) |
| Review credentials, permissions and trust boundaries | [Access and API tokens](access.md) · [OneCLI setup](onecli-agency-setup.md) · [Credentials and connector health](credentials.md) · [Credential gateway operations](onecli.md) · [Security policy](../SECURITY.md) |
| Connect channels and test access from another device | [Multichannel operations](multichannel-operations.md) · [Tailscale development access](tailscale.md) |
| Configure recorded audio and transcription | [Speech services](speech.md) |
| Inspect workflow execution and supervision | [Schedules](schedules.md) · [Workflow governance](workflow-governance.md) · [Goals](goals.md) · [Operators](operators.md) · [Workflow marketplace](marketplace.md) · [Runtime](runtime.md) · [Run results and browser sessions](execution-results.md) · [Agent harness, approvals and recovery](agent-harness.md) |
| Investigate a run or monitor a deployment | [Runs](http://localhost:3000/runs) · [Diagnostics](http://localhost:3000/operations/diagnostics) · [Langfuse deployment notes](../docker/langfuse/README.md) |

## Understand the design

The [architecture overview](architecture.md) maps the backend packages. For a concrete design review,
follow a request from the browser through authorization, tool selection, execution and persisted evidence.

- **Browser and backend.** [Frontend API boundaries](frontend-api.md) describe which requests need
  session adaptation. In development the backend exposes [Swagger UI](http://localhost:8000/docs),
  [OpenAPI JSON](http://localhost:8000/openapi.json) and [ReDoc](http://localhost:8000/redoc).
  Production disables these API schema endpoints. The user documentation lives on the frontend.
- **Agent and runtime.** [Runtime adapters](runtime-adapters.md) translate workflow definitions.
  [Sub-agent callbacks](runtime/subagent-callbacks.md) report progress internally.
  [Outbound webhooks](runtime/outbound-webhooks.md) notify external systems.
- **Capabilities and policy.** [Tools](tools.md) covers registration and execution.
  [Tool contracts](tool-contracts.md) define schemas. [Unified browser](unified-browser.md)
  and [computer use](computer-use.md) describe distinct access mechanisms.
- **Long-lived context.** [Agency Graph](agency-graph-model.md) covers relationships and consumers; [Graph projection](graph-projection.md) covers outbox status and replay.
  The [embedding agent](embedding-agent.md) documents the model profile used for durable memory.

## Build and extend

| Goal | Guides |
| --- | --- |
| Prepare a local development environment | [Development](development.md) · [Contributing](../CONTRIBUTING.md) |
| Choose an extension mechanism | [Portable module contract](module-manager.md#package-contract) · [Trusted Python packs](../app/modules/README.md) · [Generated tools](generated-tools.md) |
| Connect an external tool server or another agent | [MCP integration](mcp-integration.md) · [A2A integration](a2a-integration.md) |
| Add a messaging provider | [Channel adapter guide](multichannel-channel-guide.md) |
| Automate persona creation and review | [Persona Factory CLI and API](persona-factory-cli.md) |
| Validate a change and compare behavior | [Testing](testing.md) · [Evaluation agent](evaluation-agent.md) · [Evaluation suites](../evals/README.md) |

## Read evidence and plans

These documents distinguish observed behavior from proposed improvements. A successful replay on one
machine does not establish compatibility with a different camera, microphone, model or host.

- [Main Agent acceptance checklist](ollama-voice-assistant-uat.md) and [capability trials](main-agent-capability-trials.md)
- [Implementation order](ollama-voice-assistant-uat.md#implementation-order-across-both-products), [shared release checklist](ollama-voice-assistant-uat.md#shared-release-checklist) and [four-repository checkpoint](main-agent-capability-trials.md#four-repository-checkpoint)
- [Owner voice checks](ollama-voice-assistant-uat.md#owner-session-in-assistant) and [next evidence comparison](ollama-voice-assistant-uat.md#verify-answers-against-evidence)
- [Voice and camera setup](voice.md) and the optional local trial notes in `docs/live-camera-trial.md` when present
- [Learning and context management](jarvis-learning.md) and [personal connection readiness](personal-second-brain.md)
