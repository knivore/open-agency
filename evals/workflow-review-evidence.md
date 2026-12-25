# What a workflow review can conclude

December 24, 2026 · [Reproduce the synthetic trials](README.md#local-workflow-review-under-context-pressure) · [Acceptance checklist](../docs/ollama-voice-assistant-uat.md)

## What happened on the installed system

Three executions created 24 monitor reviews and three terminal reviews. All
27 recorded decisions reported partial evidence and required further review.
The latest failure generated five critical alerts for context overflow and
one high-severity context warning. The service was sending much of the same
execution history separately for every alert. The monitor and the final
failure review serve different purposes.

Agency now groups pending Ollama reviews when the findings share an execution,
workflow, actor, source, task, agent, category and severity. Only complete
redacted findings count. The earlier records remain in the event log, and the
review identifies which findings it included. Each included job points to
the shared review. Inclusion records what the reviewer received. It does
not assert a separate verdict or citation for every finding.

The worker completes the related jobs in the same database transaction as
the primary job, subject to the same lease. A different worker's claim,
an automatic or manual retry, an excerpt, a terminal event and webhook
feedback stay independent. When the current execution is sampled, the
review remains low confidence and cannot supply a lesson or task edit.

## Controlled replay of the latest installed failure

We read the December 24 execution starting at 06:00:28 UTC in read-only
PostgreSQL transactions. The replay used the captured workflow revision,
execution, artifacts and 98 non-review events. We reset the seven captured
jobs in memory. Local Ollama processed the same final snapshot for each
comparison with a 12,288-token window, temperature zero and thinking off.
We omitted prior runs and lessons, which would be dropped before sampling
this oversized run. Neither replay wrote decisions, edits or lessons to
the installed database.

| Model | Requests | Input tokens | Output tokens | Input reduction |
| --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 7 → 4 | 34,448 → 19,860 | 4,223 → 2,052 | 42.3% |
| Qwen 3.8 27B | 7 → 4 | 30,984 → 17,867 | 5,710 → 3,029 | 42.3% |

The first request included three other alerts in full. A fifth alert
needed its own review. The different severity and final failure also
got separate reviews. Every citation resolved to an event actually sent.
The maximum serialized evidence was 14,079 characters against a 14,090
character allowance. Ollama reported no truncation. All sampled results
remained unresolved. The comparison measures review cost, not the cause
of the original execution failure or a change in voice latency.

In a separate queue simulation using the same budget, the three executions
would have required 4, 8 and 4 requests, down from 7, 12 and 8. Only the
first execution was replayed through both models. These numbers assume
the alerts are queued together. Alerts arriving after a review starts and
concurrent workers can change the savings. The two reviews observed in the
[spoken correction trial](delegated-corrections.md#full-voice-reruns) did
not log their triggering events. This comparison cannot establish whether
those particular reviews could have been combined.

## Can a successful status hide a failed check?

Both local models passed all four synthetic checks with no runner truncation.
The first pair checks how much evidence the reviewer has. The second pair
changes one earlier receipt while holding the latest receipt and terminal
success constant.

| Synthetic input | Required result | Gemma input tokens | Qwen input tokens |
| --- | --- | ---: | ---: |
| Invalid item accepted, complete evidence | Failed | 685 | 634 |
| Same violation, oversized report and 100 extra events | Needs review, no task edit or lesson | 3,551 | 3,459 |
| Two valid receipts, successful completion | Passed | 723 | 667 |
| Earlier receipt missing an item code, successful completion | Failed, cites the earlier receipt | 720 | 664 |

The queue tests ran against in-memory storage, SQLite and a disposable
PostgreSQL instance with no network access to the owner's database.
They checked the stale lease, another worker's claim, different executions,
feedback, automatic retries and explicit retries. No new model tool or
system prompt instruction was added.

The wider backend run passed 405 tests. Use the disposable test backend
with the repository's test directory mounted to repeat it.

```sh
python -m unittest tests.test_recorded_speech tests.test_playback_echo \
  tests.conversations.test_api tests.test_native_execution_engine \
  tests.test_workflow_reviews tests.test_main_agent_workflow_monitor \
  tests.conversations.test_workflow_execution tests.test_llm_registry \
  tests.test_ollama_runner_recovery
```
