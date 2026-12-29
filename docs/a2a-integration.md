# A2A Integration

## Overview

The backend includes an additive Agent2Agent layer under `app/protocols/a2a`. A2A is mapped onto the canonical
backend model instead of introducing a separate execution system.

## Canonical Mapping

- `AgentDefinition` -> A2A Agent Card
- `Execution` -> A2A Task
- `ExecutionEvent` -> A2A Message
- `ExecutionArtifact` -> A2A Artifact

This keeps A2A as a protocol adapter over the existing execution and event store.

## Components

- `agent_card.py`: converts `AgentDefinition` into an A2A-compatible agent card.
- `tasks.py`: maps canonical `Execution` objects to A2A tasks.
- `messages.py`: maps `ExecutionEvent` records to A2A messages.
- `artifacts.py`: maps `ExecutionArtifact` records to A2A artifacts.
- `adapter.py`: shared helpers for task/message/artifact mapping and remote-agent calls.
- `routes.py`: exposes A2A routes.
- `app/tools/executors/a2a_remote_agent.py`: tool executor that dispatches `a2a_remote_agent` tools through the adapter.

## Routes

- `GET /.well-known/agent-card.json`
- `POST /a2a/tasks`
- `GET /a2a/tasks/{id}`
- `POST /a2a/tasks/{id}/messages`
- `GET /a2a/tasks/{id}/artifacts`

## Task Lifecycle

`POST /a2a/tasks` creates a canonical `Execution` through `ExecutionService`. The body must carry `workflowId` or
`agentId` (an agent id is resolved to the first workflow that defines it); otherwise the call returns 400. If a message
is included, it is recorded as an `agent.message.created` event against that execution.

`POST /a2a/tasks/{id}/messages` appends an `ExecutionEvent` and can optionally attach an `ExecutionArtifact` through the
body's `artifact` field.

`GET /a2a/tasks/{id}` and `GET /a2a/tasks/{id}/artifacts` read from the existing execution and artifact store.

## Agent Card

`GET /.well-known/agent-card.json` describes the first stored agent (falling back to the first agent of the first
workflow). Capabilities are derived from the agent: `tool-use` when it has tools, `handoff` when it has handoff agents,
and `memory` when memory is enabled. Tool ids are published as `skills`. With no agents at all, a minimal `agency` card
is returned. The card uses the public `description` and includes only `role` in metadata.
`system_prompt`, `instructions` and `backstory` are never included.

## Access Control

Outside `APP_ENV=test` (or when a request carries identity), A2A routes resolve the current user. Creating a task needs
the `workflows:run` scope, reading needs `executions:read`, and posting messages needs `executions:write`. Non-admin
users can only touch tasks they created; others get 404 so task ids do not leak. Creating a task for a workflow with
explicit owners additionally requires ownership (403 otherwise).

## Remote A2A Agent Tool

`ToolDefinition.tool_type = "a2a_remote_agent"` is now supported.

Behavior:

- tool arguments map to an outbound A2A task request (`input`, plus a message built from `role`, `content`, and
  `metadata`), POSTed to `<implementation.target>/tasks`
- the JSON response from the remote agent is returned as the tool output
- `implementation.config.timeout` sets the request timeout (default 30 seconds)

Security expectations:

- tool validation requires `security.allowlisted_domains` and an `http(s)` target (unless `stub_response` is set)
- the target host must also pass the global `TOOL_HTTP_ALLOWED_HOSTS` policy and the outbound URL checks
- redirects are not followed and proxy environment variables are ignored
- test and development flows can use `implementation.config.stub_response`, which skips the network call

This keeps remote-agent calls visible to the normal tool execution and audit event pipeline.
