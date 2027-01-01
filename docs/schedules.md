# Schedules

A schedule runs a workflow without a person starting it: on a cron expression, at a fixed interval, when a matching event arrives, or only when you trigger it. Routes are in `app/api/routes/schedules.py`; ownership rules in `app/services/schedules.py`; firing logic in `app/scheduler/`.

Reading needs the `schedules:read` scope; every change needs `schedules:write`.

## Turn the scheduler on

Due schedules fire only while the background scheduler runs:

| Setting | Default |
| --- | --- |
| `WORKFLOW_SCHEDULER_ENABLED` | `true` |
| `WORKFLOW_SCHEDULER_INTERVAL_SECONDS` | `30` |

With the scheduler off you can still create schedules and use trigger-now or event dispatch; nothing fires on time. Cron and interval schedules are therefore checked at the poll interval, not to the second.

## When timers overlap

For a workflow with `concurrency_limit` set to 1, equivalent cron schedules
due at the same UTC instant share a run. The scheduler checks the workflow,
input template and runtime override. Two different verified owners always
remain separate. An older timer with no recorded owner can match an owned
timer. Timers bound to goals or physical actions keep separate runs.

Only the winning timer records the execution ID and last fire time. Its
duplicate advances to its next due time. A distinct job stays due while another
scheduled run occupies the slot. A paused goal releases the claim without
starting a continuation. Manual and event triggers retain their own checks.

## Create a schedule

`POST /schedules` with a JSON body:

| Field | Meaning |
| --- | --- |
| `name`, `workflow_id` | Required. A missing workflow is only detected when the schedule fires. |
| `trigger_type` | `manual` (default), `cron`, `interval` or `event_match`. Other enum values (`webhook`, `file_created`, `email_received`, `database_poll`) are accepted but this scheduler never fires them on its own. |
| `trigger_config` | Per type, see below. |
| `input_template` | Input passed to every run of the workflow. |
| `runtime_adapter_override` | Run on a specific runtime adapter instead of the workflow default. |
| `max_concurrent_executions` | Default `1`, minimum `1`. |
| `timezone` | Default `UTC`; used to evaluate cron expressions. |
| `enabled` | Default `true`. |
| `metadata` | Free-form; also holds the optional `goal` block. |

Short forms are accepted and folded into the canonical fields: `schedule_type`, top-level `cron` and `interval_seconds`, `input_payload`, `runtime_adapter_id`, `next_run_at`.

Trigger configuration:

- `cron`: `trigger_config.cron` is required (422 without it).
- `interval`: `trigger_config.interval_seconds` is required. The first run is due immediately, then every interval after the last fire.
- `event_match`: optional `event_types` (list) or `event_type` (string) to restrict which events match, and `payload_matches`, an object of dotted-path to expected value (`{"order.status": "paid"}`) that must all equal the event payload. With neither set, every dispatched event matches.
- `manual`: never fires by itself.

Validation failures return 422 with the field errors.

## Change, pause and remove

| Task | Route |
| --- | --- |
| List or read | `GET /schedules`, `GET /schedules/{id}` |
| Edit fields | `PATCH /schedules/{id}` (`PUT` behaves the same) |
| Pause | `POST /schedules/{id}/disable` |
| Resume | `POST /schedules/{id}/enable` |
| Delete (soft) | `DELETE /schedules/{id}` |

Edits are merged into the current record. Changing `enabled`, the trigger type or config, or `timezone` recomputes `next_fire_at`; disabling clears it. Disable instead of delete when you may want the schedule back.

## Run it now

`POST /schedules/{id}/trigger-now` starts one run immediately, whatever the trigger type. The response has the updated `schedule`, the `execution_id`, `triggered_at` and `metadata` (`source`, `goal_id`). If the schedule is already at `max_concurrent_executions` active runs, you get 409 and nothing starts. Use this to test a new schedule before waiting for its first fire.

If the workflow no longer exists, the run fails and the schedule is disabled automatically so it does not retry forever; re-point it with a PATCH to a valid `workflow_id` and enable it again.

## Fire event schedules

`POST /schedules/events/dispatch` with `event_type` (or `type`), an optional `payload` object and optional `source` triggers every enabled `event_match` schedule you own whose filters match. The response is `{"items": [...], "count": n}`. A schedule that fails during dispatch is logged and skipped; it does not stop the others. A missing `event_type` returns 400.

## Schedules that drive a goal

Put a `goal` object in `metadata` to tie runs to a goal:

- `{"mode": "create", "objective": "...", ...}` creates a new active goal on each fire (objective defaults to the schedule name; default success criterion is that the scheduled workflow produces completion evidence). Optional keys: `success_criteria`, `priority`, `constraints`, `deadline_at`, `parent_goal_id`, `metadata`.
- `{"mode": "continue", "goal_id": "..."}` runs against an existing goal. If `goal_id` is omitted the last goal created by the schedule is used.

A run is refused when the goal to continue is missing, paused or in a terminal state, so stopping a goal also stops its schedule from restarting it.

## Ownership

The creator is recorded from the authenticated caller, not from the request body. You can see, edit, trigger and delete only your own schedules; another owner's schedule returns 403 on write routes and is hidden from list and get (404). A schedule can only continue a goal you own, and cannot create a goal for another owner. Schedules without a verified owner remain runnable by the internal scheduler but cannot be seen or claimed by any user.
