# Graph projection status and replay

Execution and memory changes are written to a durable outbox first and projected into the graph (Neo4j) afterwards. Runs can continue while the graph catches up. Use these routes to see whether the graph has caught up and to re-project events after a fix. Routes are in `app/api/routes/graph_projection.py`. The graph vocabulary is in [Open Agency graph model](agency-graph-model.md); the CLI rebuild and parity commands are in [Development](development.md).

`GRAPH_PROJECTION_ENABLED` (default `true`) controls the projector. The status route reports it as `enabled`.

## Check whether the graph is current

`GET /graph/projection/status` needs `executions:read` and returns:

| Field | Meaning |
| --- | --- |
| `health_status` | `degraded` when any event failed, `lagging` when events are pending, `empty` when nothing has been projected yet, otherwise `healthy`. Failures take priority over lag. |
| `total_count`, `pending_count`, `failed_count`, `projected_count` | Outbox event counts by state. |
| `projection_lag_seconds` | How far the graph is behind. |
| `oldest_pending_at`, `oldest_pending_age_seconds` | The oldest unprojected event; a large age means the projector is stuck or stopped. |
| `latest_event_at`, `last_projected_at` and their `*_age_seconds` | Newest event recorded and newest projection. |
| `last_projected_execution_event_at`, `last_projected_memory_event_at` and ages | Freshness per source, so you can tell whether runs or memory are behind. |
| `last_error`, `recent_failures` | Up to five latest failed events with `event_id`, `event_type`, `aggregate_type`, `aggregate_id`, `attempts`, `last_error`, `updated_at`. |

If the outbox repository is unavailable the route returns 503. When `health_status` is `degraded`, read `recent_failures` first: a Neo4j that is down or rejecting writes shows up there. Fix the cause, then replay.

## Replay events

`POST /graph/projection/replay` needs `executions:write`. Body:

- `event_ids` (optional list): replay only these events. **Leave it out and every event in the outbox is reset to pending**, which re-projects the whole history. Prefer ids taken from `recent_failures` when only some failed.
- `run` (default `false`): when false, events are only reset to pending and picked up by the projector in its normal loop. When true, one projection pass runs immediately and the response reports its outcome.

The response has `reset: true`, `processed`, `failed`, `checkpoint_event_id` and `errors`. Replay clears each event's projected time and last error and sets it to pending; it does not delete anything from the graph. To clear and rebuild the graph itself, use the CLI `rebuild-neo4j` flow in [Development](development.md), and check agreement with its `parity` command.

After a replay, call the status route again: `pending_count` should fall to zero and `health_status` return to `healthy`. If the same events fail again, the error has not been fixed.
