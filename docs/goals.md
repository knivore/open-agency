# Goals lifecycle

A goal is a durable objective that outlives a single run: it has success criteria, a versioned plan, linked executions, evidence and an evaluation. Use one when the work needs several attempts or review before it counts as done. Routes are in `app/api/routes/goals.py`; the rules live in `app/services/goals.py`. The workspace projections used by the UI are described in [Frontend API](frontend-api.md); schedules that feed a goal are in [Schedules](schedules.md).

Reading needs the `goals:read` scope; changes need `goals:write`.

## Statuses

`created`, `planning`, `active`, `waiting_for_input`, `waiting_for_approval`, `paused`, then the terminal states `completed`, `failed`, `cancelled` and `abandoned`. Pause, cancel, plan and replan are refused on a terminal goal with 409.

## Create and find goals

`POST /goals` (201) takes `objective` (required), `priority` (default `normal`), `success_criteria` (list of objects), `constraints`, `deadline_at`, `parent_goal_id`, `metadata` and an optional starting `status` (default `created`). `owner_actor` defaults to the caller. camelCase aliases such as `successCriteria` are accepted.

`GET /goals` lists newest first and accepts `status`, `parent_goal_id` and `active_only` (everything not terminal, including paused). An unknown status returns 422. `GET /goals/{id}` reads one; `PATCH /goals/{id}` edits fields directly. Prefer the purpose-built routes below, since they enforce transition rules that a raw PATCH does not. Setting `status` to `paused` or `cancelled` through PATCH still sends the pause or cancel request to the goal's runs.

Write success criteria so evidence can match them: each needs an `id` (or `criterion_id`, `key`, `name`) and/or a `kind`.

## Plan and replan

- `POST /goals/{id}/plan` (`plan` optional, `reason` default `initial_plan`) creates plan version 1 and moves a `created` goal to `planning`. It needs at least one success criterion or an explicit completion condition, otherwise 422.
- `POST /goals/{id}/replan` (`reason` required, `plan` optional) writes the next plan version and sets the goal `active`.

When you omit `plan`, a default is built: a `start_workflow` step if `constraints.workflow_id` is set (with `constraints.workflow_input`), then an `evaluate_evidence` step. Custom plans need a non-empty `steps` list; each step's `action` must be one of `start_workflow`, `inspect_execution`, `retrieve_memory`, `ask_for_input`, `request_approval`, `evaluate_evidence`. `start_workflow` steps require `workflow_id`. Step ids and `status: pending` are filled in.

## Attach evidence and evaluate

- `POST /goals/{id}/evidence` appends records (at least one) to the goal.
- `POST /goals/{id}/evaluate` checks the criteria without completing the goal. Pass extra `evidence` and `persist` (default true) to save the result on the goal.

An evidence record satisfies a criterion when it references the criterion id, or, if it references no criterion, when its `kind`/`type` equals the criterion's `kind`. A record that names criterion ids only counts for those. The result has `status` (`sufficient` or `missing_evidence`), per-criterion results and a `missing_evidence` list with the reason for each gap. At least one evidence record is always required.

## Complete

`POST /goals/{id}/complete` accepts final `evidence` and an optional reviewer `evaluation`. It re-evaluates; if anything is missing it stores the evaluation, then returns 409 "Goal completion requires sufficient evidence". Fix it by attaching the evidence named in `missing_evidence` and retrying.

High-risk goals need one more thing: independent review or final approval. A goal counts as high risk when its `priority`, `constraints.risk` or `constraints.risk_level` is `high`, `critical` or `unsafe`; when a success criterion is marked high risk; when `constraints.approval_required_actions` includes `delete`, `destructive_action`, `external_write`, `physical_world_action`, `purchase` or `shell_side_effect` (plus any others in the list in `app/services/goals.py`); or when `constraints.final_approval_required` is true. The review must come from someone other than the agents that produced the evidence, for example an evidence record of kind `final_approval` or `human_approval` with an approved status, or a record with `reviewer_role` of `human`, `operator`, `main_agent`, `evaluation_agent`, `supervisor` or `reviewer`. Without it you get 409 "High-risk goal completion requires independent review or final approval" and the evaluation status becomes `completion_review_required`.

## Pause, resume, cancel

- `POST /goals/{id}/pause` and `/cancel` (optional `reason`, kept as `cancellation_reason`) stop the goal first so its supervisor schedules nothing new, then ask each of the goal's active executions that were started by the goal owner to pause or cancel. Executions owned by someone else are skipped.
- `POST /goals/{id}/resume` works only from `paused` (409 otherwise). It does not resume the paused executions; resume those yourself.

The outcome is recorded under `metadata.execution_control` (requested ids, failed ids, skipped count, `status` of `requested` or `partial_failure`). Requests are cooperative: a side effect already submitted is not undone, so check the execution states after cancelling.

## Operator workspace

- `GET /goals/operator-view` (same filters as the list) and `GET /goals/{id}/operator-detail` feed the goals page: status, plan, active executions, next supervisor action, blockers and stale/failing/missing-evidence flags, plus timeline and approvals for the detail view.
- `POST /goals/{id}/operator-actions` is a single entry point: `action` is `pause`, `resume`, `cancel`, `adjust_autonomy` (`autonomy` of `off`, `advisory`, `guarded` or `high_autonomy`, saved as `constraints.autonomy`), `update_success_criteria` (non-empty list of objects) or `reassign` (`owner_actor` required). Each action is recorded with the acting user. Unknown actions and missing fields return 422; transition problems 409.

## Supervisor decisions and memory

The main-agent supervisor watches active goals and writes findings to the goal.

- `GET /goals/{id}/supervisor-findings` returns findings, decisions, actions and approval requests with counts.
- `POST /goals/{id}/supervisor-decisions` records a decision object (for example one a human made on a finding). Useful keys: `action` (or `recommended_action`), `rationale`, `risk` (default `low`), `requires_approval`, `approval_request_id`, `finding_id`. The latest 50 are kept.
- `POST /goals/{id}/memory-summary` (`reason` default `goal_summary`) stores a summary of the goal in memory so later conversations can recall it.

Run behaviour of the supervisor itself (when it wakes, what it may do automatically) is in [Agent harness, approvals and recovery](agent-harness.md).
