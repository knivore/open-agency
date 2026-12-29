# Operators

An Operator is a standing responsibility the main agent watches over: a purpose, versioned standing instructions, bound resources, triggers and linked goals. Each time a trigger fires, a model evaluates the signal and records a decision; only a reviewed, bounded plan may start a workflow. Routes are in `app/api/routes/operators.py` and the rules in `app/services/operators.py`. Background on trials and the dry-run harness is in [Agent harness, approvals and recovery](agent-harness.md); goal behaviour is in [Goals](goals.md).

Reading needs the `operators:read` scope; changes need `operators:write`. Operators are private to their creator and scoped to a workspace: every route except create and propose takes a `workspace_id` query parameter, and another user's operator (or a wrong workspace) returns 404 "Operator not found". Revision conflicts return 409; invalid input 422.

## Status

`draft`, `active`, `sleeping`, `waiting_for_input`, `waiting_for_approval`, `paused`, `degraded`, `stopped`, `archived`. Status, identity and timestamps are server-owned: sending `id`, `status`, `created_by_actor_id`, `standing_order_version_id` or similar on create is rejected.

## Set up a draft

1. **Optional proposal.** `POST /operators/proposals/from-responsibility` with `workspace_id`, `name`, `responsibility` and optional `description`, `supervisor_agent_id`, `default_persona_version_id`, `default_model_profile_id`, `resource_bindings`. It returns a template proposal for review (shadow autonomy, approval required for `external_write`, `destructive_action`, `spend` and `permission_change`, tight budgets). It saves nothing and is marked as needing human review; fill in success and attention conditions yourself.
2. **Create.** `POST /operators` (201) with `workspace_id`, `name`, `purpose` and any of `description`, `default_model_profile_id`, the policy objects (`autonomy_policy`, `approval_policy`, `budget_policy`, `memory_policy`, `delivery_policy`, `health_policy`, `concurrency_policy`, `execution_placement_policy`, `model_route_policy`), plus nested `standing_order` (`instructions` required; optional `success_conditions`, `attention_conditions`, `prohibited_actions`, `default_actions`), `resource_bindings`, `goal_ids` (your own goals) and `triggers`. Unknown fields are rejected. Everything is validated first and nothing is saved on failure.
3. **Edit.** `PATCH /operators/{id}?workspace_id=` with `{"patch": {...}}`. Drafts only. Only descriptive, model, runtime and policy fields are editable; identity and lifecycle fields are refused.
4. **Standing orders.** `POST /operators/{id}/standing-orders` adds a new version and makes it current (drafts only).
5. **Bind resources.** `POST /operators/{id}/resource-bindings` with `resource_type`, `resource_id`, `role` (optional `policy`, `metadata`). Allowed while the operator is `draft` or `paused`. You must have access to the resource. Repeating an identical active binding changes nothing; changing its policy requires revoking it first. Types include `agent`, `persona_version`, `workflow`, `tool`, `connector_installation`, `model_profile`, `runtime_adapter` and `isolation_provider`; see `OperatorResourceBinding` in `app/domain/operators.py` for the full list. `DELETE /operators/{id}/resource-bindings/{binding_id}` revokes one. `GET /operators/{id}/capabilities` reports the health of bound resources.
6. **Link goals.** `POST /operators/{id}/goals` with `goal_id`. Only goals you own; refused while the operator is paused, stopped or archived. Linked goals are what Pause and Stop act on.
7. **Triggers.** `GET`/`POST /operators/{id}/triggers`. Allowed while the operator is `draft` or `paused`. Types: `heartbeat` (`interval_seconds`), `cron` (`schedule`, `timezone`), `at` (timezone-aware future `at`), `event`, `message`, `lifecycle`, `manual`. Identical triggers are not duplicated.

## Check readiness, then activate

`GET /operators/{id}/readiness` runs the real activation checks without saving or calling a model, for `event` and `timed` modes, and reports a `ready` flag and `blocker` for each. It is a snapshot; activation repeats the checks.

Activation needs: saved standing instructions, a default model profile, at least one active `workflow` binding, accessible resources, and linked goals that are still runnable.

- `POST /operators/{id}/activate-event`: only enabled `event` triggers, each with `metadata.event_type`.
- `POST /operators/{id}/activate-timed`: only enabled `heartbeat`, `cron` or `at` triggers, each with `metadata.payload_summary` and a future fire time. Requires `WORKFLOW_SCHEDULER_ENABLED`. Active hours and debounce, coalesce, cooldown and jitter options are rejected because they are not implemented.

Evaluation-only is the default: the model records what it would do and nothing runs. To let it start a workflow automatically, set `autonomy_policy.auto_dispatch_workflow: true` and `autonomy_policy.workflow_dispatch` to `{workflow_id, goal_id, input, max_runs}` (1 to 1000). The workflow must be an active bound resource and the goal must be linked, so Stop can reach it. At activation or resume you must send the exact same plan as `workflow_dispatch` in the request body; a mismatch is refused. The approved plan is stored as the dispatch grant, and model output cannot change the input.

## Run it

- `POST /operators/{id}/events` with exactly `event_type`, `request_id` and `payload_summary` retains a model decision for the event, then honours the dispatch grant if there is one. The response says whether a workflow was dispatched.
- `POST /operators/{id}/simulate` with `payload_summary` (1 to 16000 characters) previews a model decision without retaining it.
- `POST /operators/{id}/evaluations` with exactly `request_id` and `payload_summary` records a manual evaluation; `GET` lists them. Reusing a `request_id` for the same signal returns the existing evaluation; for a different signal it is refused. Only one evaluation may run at a time, and none starts while paused or stopped.

An evaluation's decision is one of `no_action`, `advisory`, `defer`, `notify`, `create_goal`, `continue_goal`, `run_workflow`, `request_input`, `request_approval`. Its `dispatch_status` is `not_requested`, `preparing`, `queued`, `failed` or `cancelled`.

## Pause, stop, resume

- `POST /operators/{id}/pause` and `POST /operators/{id}/stop` (body `{"reason": ...}`, may be empty object) save the new status first, cancel running evaluations, clear the next evaluation time and ask each linked goal you own to pause or cancel. Result is in `metadata.control_report` (requested, failed and skipped goals). Requests are cooperative; already-submitted actions are not undone. A stopped operator cannot be paused; archived ones cannot be controlled.
- `POST /operators/{id}/resume` with `{"mode": "event" | "timed", "workflow_dispatch": ...}` and nothing else. Only paused operators that were activated before. It does not resume goals or runs and does not replay missed ticks (`metadata.resume_report` says so); a timed schedule restarts from now, and an expired one-shot is refused. Resume goals and runs yourself.

## Overview

`GET /operators?workspace_id=` lists your operators; `GET /operators/summary?workspace_id=` returns counts per status plus `active`, `waiting`, `attention` (degraded) and the earliest `next_evaluation_at` of active operators.
