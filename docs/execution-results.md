# Finding running work, results and browser sessions

How to see what is running now, collect a finished run's outcome from a script, and inspect or close the browser a run is using. Routes are in `app/api/routes/executions.py`. Lifecycle, control actions and worker behaviour are in [Runtime](runtime.md); approvals and recovery are in [Agent harness, approvals and recovery](agent-harness.md). All three routes need the `executions:read` scope (`executions:write` to close a browser session).

## See what is running now

`GET /executions/active` returns `{"items": [...]}` with every run that has not finished. A run counts as active while it is created, queued, running, waiting for input, approval or an event, sleeping, paused or cancelling. Use it to check for stuck or forgotten runs before a restart, or to see what a schedule started. Non-admin users see only runs they created; admins see all.

## Collect a result from a script

Starting a workflow answers 202 with `execution_id`, a `status_url` and a `result_url` of `/executions/{id}/result`. Poll that URL:

- While the run is still going, `GET /executions/{execution_id}/result` returns **202** with `execution_id`, `status` and the same `result_url`. Keep polling.
- Once the status is `completed`, `failed` or `cancelled`, it returns **200** with `execution_id`, `workflow_id`, `workflow_version_id`, `status`, `output` (the run's output payload), `error` and `completed_at`.

Treat `failed` and `cancelled` as final and read `error` rather than retrying blindly. Access is limited to the run's creator, an admin, or an owner of the workflow; anyone else gets 404, the same as for a missing run.

## Check related runs

The run detail API and the Main Agent check each linked record with the
caller's existing execution permissions. A person who created one run may
see fewer records than the workflow owner. A missing linked record can mean
that it is outside the caller's access. Compare visible trigger and replacement
details before deciding whether to retry. Reading a record does not launch work.

When the assistant lists runs, its limit applies to runs the caller can read
that match all requested filters. The count describes the returned page.
An empty result leaves other launches unverified. The [run evidence guide](agent-harness.md)
explains how the same results reach the assistant on replay.

## Inspect and close a run's browser

When a run drives a browser, the page may be signed in to private sites. For that reason these routes are stricter than other run routes: only the run's creator or an admin may use them (404 otherwise), and workflow collaborators do not inherit access. Responses are not cached.

| Task | Route |
| --- | --- |
| List the run's browser sessions | `GET /executions/{execution_id}/browser-sessions` |
| View a session's current page as a PNG | `GET /executions/{execution_id}/browser-sessions/{session_id}/screenshot` |
| Close a session | `DELETE /executions/{execution_id}/browser-sessions/{session_id}` |

The list is whatever the browser runtime reports for that run. The screenshot is a viewport capture, not the full page. If the runtime is down or the session has ended, you get 503 "Browser session is unavailable or has ended"; the message deliberately hides internal addresses. Close a session you no longer need, especially one holding a signed-in page. Browser tool behaviour and limits are in [Runtime](runtime.md) under Computer Use Operations.
