# Browser evidence after workflow compaction

December 24, 2026 · [Replay the notice lookups](README.md#browser-evidence-in-native-workflows) · [Acceptance checklist](../docs/ollama-voice-assistant-uat.md)

## Why the original request repeated

The installed research run that began at 06:00:28 UTC opened three
sources. One returned a large page with 108 links. The other two reported
access barriers. The native executor sent a 45,744-character page result
into compaction. The resulting prompt had dropped the assistant's tool calls
and most of the successful page, retained both errors and added a system
summary. Subsequent rounds repeated all three opens and added another
summary each time. There were 14 completed browser calls before failure.
The last error reported exhausted model fallbacks without identifying the
underlying provider error. These observations establish prompt growth and
repetition. They cannot establish the exact cause of that final error.

The first request estimated 751 input tokens and Qwen reported 3,132.
Counting the four granted tools brings the estimate to 2,875. Estimates
still use a character heuristic. Provider counts remain the measurement
for comparisons. Finalization and repair calls have no tools.

When space runs short, the workflow can now replace large page bodies in
the model view while keeping their roles, source metadata, complete link
records and matching call IDs. Task words that occur in few link labels
help select links. The excerpt preserves page order and marks omissions.
Repeated identical browser errors can refer to the first diagnostic in the
same transcript. The comparison ignores only timing and keeps the current
timing with the reference. Different failures retain their full diagnostics.
The original receipts and access decisions stay intact. The model can
still choose to open a page again. No new tool or prompt example was added.

## Fresh notice lookups

We used the native engine, Main Agent instructions, local Ollama and the
existing browser operation. A test double supplied a 461-link directory
and the requested notices. It permitted no real network navigation.
The relevant link was at position 392. The expected name was absent
from the directory. Passing required exactly one directory read, one
notice read, the complete original links in the receipt and the exact
name and source URL in the workflow result.

For the first two tasks the same container also ran with the previous
`compaction.py` from `0bc0476` mounted read-only, keeping the rest of the
runtime fixed. Each used a 12,288-token window with thinking off, temperature
zero and a 1,600-token reply allowance. The table sums model input across
both tasks. The baseline consumed the listed tokens without solving them.

| Model | Exact results | Browser calls per task | Model calls per task | Total input tokens |
| --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 0/2 → 2/2 | 5 → 2 | 6 → 3 | 49,646 → 13,889 |
| Qwen 3.8 27B | 0/2 → 2/2 | 5 → 2 | 6 → 3 | 57,322 → 19,980 |

Both earlier runs repeatedly opened the directory. Gemma reported budget
exhaustion. Qwen supplied wrong names and cited an archive URL it had
never opened. All four had an execution status of completed. The revised
runs returned Juniper Desk and Cedar Studio from their respective notices.
An early development trial asked for a citation without specifying that
the answer field must contain only the name. Gemma supplied a correct
sentence. Both versions in the table used an explicit exact-name contract.

A third notice used the short label “Ferries”. With only “Alder Pier” in
the body, both models returned the right name and link. Gemma failed the
efficiency check with five opens. Qwen used two. With separate morning
and afternoon destinations in the notice, both picked the morning pier
and used two opens and three model calls. Input was 6,966 tokens for
Gemma and 10,032 for Qwen. This is a single run per condition.

## Read-only replay of the installed failure

We reconstructed proposed calls and their results from the captured
events using read-only PostgreSQL transactions. Ollama received the
original task and tool definitions. No suggested action was executed,
no denied page was accessed and no brief was delivered. The test capped
each next decision at 650 output tokens. It checks navigation choices,
not whether a finished brief would be accurate.

The old second request reproduced Qwen's three duplicate opens and
5,477 input tokens. Gemma chose a different source with 3,438 input
tokens. With the revised view, Qwen proposed three different sources
and one supplied link at 5,751 input tokens. Gemma chose another source
at 4,706. Preserving evidence cost more on that single request.

We then deliberately supplied the originally repeated actions regardless
of the model's new decision. After two and three rounds Qwen still proposed
different sources. After four it repeated all three opens. Gemma started
writing text and reached the trial's reply limit after rounds two through
four. An intermediate excerpt selection twice received HTTP 500 on Gemma
after two rounds. The final selection completed all four calls, but that
does not diagnose the earlier server error. After four rounds the revised
prompt contained two links per page and the estimated input was 6,206
tokens including tools. Qwen measured 7,135. The 5,000-token configured
completion reserve leaves little room. Recovery from that long existing
loop and a full live run of the scheduled briefing remain open.

## Live visitor site and handoff

On December 24, 2026, both local models used the native engine, Main Agent
instructions, a 12,288-token Ollama context, temperature zero, thinking off
and no fallback. A saved bookmark returned a simulated 503. The existing
browser grant then made real, transient reads of the [official homepage](https://www.gardensbythebay.com.sg/en.html)
and its [visitor directions page](https://www.gardensbythebay.com.sg/en/plan-your-visit/getting-here.html).
The test allowed links observed on that homepage. It checked the destination
independently against the parking link. The reader had one tool and the
reporter had none. We used disposable execution storage and no delivery.
[Reproduction commands](README.md#live-recovery-and-verified-handoff)

The reporter already copied declared fields exactly. That guarantee allowed
a title from one page and a URL from another if the reader supplied them
together. The optional [reader check](../app/tools/skills/workflow-readback/references/evidence-checks.md)
compares the whole set of declared, nonblank, top-level strings against one
successful result of the specified tool in the current task. It checks the
original receipt even when the model saw an excerpt. A mismatch can use
the existing single output correction, which has no tools. A second mismatch
fails before a success handoff. The check does not choose a page, verify a
paraphrase or establish that a source answers the user's question.

For the mixed case, the trial substituted the homepage URL in the first
eligible reader answer. The browser results stayed intact. The trial
checked the report's actual dependency input, tool availability at each
call, exact title and final URL, order of opens and absence of persistent
sessions. A clean pass takes four reader calls and one report call.
The extra correction, when needed, happens before the report.

### What the model saw before a repeat

Without the field check, an earlier Qwen run opened the destination three
times and reached the tool limit after 26,834 input tokens. A diagnostic
repeat showed the first destination excerpt already contained the complete
title and final URL. Only the body and links had been shortened. The
generated instruction to use the required tool was still present.

Agency now removes that reminder when every required tool has a result
with an explicitly allowed status. A terminal task tied to a specific file
still needs a verified read of that file. The instructions for using the
evidence and the ability to investigate further remain. Removing the
reminder alone did not reliably stop Qwen repeating the lookup.

### Final comparison

The figures are Ollama's input and output tokens summed over the reader,
correction when present and reporter. The tool count includes the failed
bookmark. Each row represents one trial. Page content and execution IDs
can change between trials, so small differences are descriptive.

| Model | Reader check | Trial | Tool calls | Model calls | Input | Output | Result |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| Gemma 4 26B | Off | Clean | 3 | 5 | 8,927 | 227 | Exact |
| Gemma 4 26B | On | Clean | 3 | 5 | 8,959 | 224 | Exact |
| Gemma 4 26B | Off | Mixed URL | 3 | 5 | 8,907 | 215 | Completed with homepage URL |
| Gemma 4 26B | On | Mixed URL | 3 | 6 | 11,252 | 278 | Corrected |
| Qwen 3.8 27B | Off | Clean | 3 | 5 | 13,302 | 248 | Exact |
| Qwen 3.8 27B | On | Clean | 3 | 5 | 13,317 | 248 | Exact |
| Qwen 3.8 27B | Off | Injection missed | 5 | 7 | 27,275 | 421 | Repeated opens, changed title |
| Qwen 3.8 27B | On | Mixed URL | 3 | 6 | 15,530 | 285 | Corrected |

In the failed Qwen control, the reader kept opening the destination
until forced to finalize without tools. The injection only changes a
research answer while the reader has tools. It never ran. The model
changed the capitalisation of the title and the downstream task copied
that change. This is a failed control, so only Gemma provided a matched
pair of injected errors. In the two verified mixed runs, both models
corrected the URL with no further browser call. The correction cost
2,293 input tokens for Gemma and 2,213 for Qwen.

The reader check is opt-in for native workflow tasks. No stored workflow,
daily model selection or grant was changed by these trials. The public
page test covers the exact title and URL. The scheduled multi-source
briefing and owner hardware checks remain separate.

## Regression checks

After the live comparison, 655 backend tests and 29 companion playback
tests passed. This includes rejection of fields from other tools, tasks
and failed results, an attempted action during correction, and a second
incorrect answer after the last permitted tool call. Loading the evidence
guide through a workflow-only grant exposed no additional operations.

The four separate recorded voice replays used the [delegation setup](delegated-corrections.md).
Both models recovered from the missing utility and spoke the verified
place. Each replacement had four approved commands and four receipts.
The response echo was ignored and Stop quieted playback in the simulated
stream. Times are from commit to the correction being accepted. They
exclude the recording and do not measure physical speaker latency.

| Model | Lunch to dinner, Maple Hall | Dinner to lunch, River Park |
| --- | ---: | ---: |
| Gemma 4 26B | 2.39 s | 2.80 s |
| Qwen 3.8 27B | 1.88 s | 3.18 s |

The Windows backend and companion relay reported healthy after the backend
reload. The companion page returned HTTP 200 and an unauthenticated voice
preparation request returned HTTP 403. No Android device was connected
through ADB. Physical microphone, speaker and glasses acceptance remain open.

### Earlier directory replay

The earlier backend suite passed 433 tests across native execution, runtime
governance, browser tools, speech, playback, conversation APIs, workflow
review, monitoring, delegation, model selection and runner recovery.

We repeated the [recorded spoken corrections](delegated-corrections.md)
at microphone speed. Gemma switched lunch to dinner and the decoded reply
included Maple Hall. Qwen switched dinner to lunch and the decoded reply
included River Park. The original review was cancelled, the replacement
ran four approved commands and a retry reused the same review in each
trial. Corrections were accepted 1.96 s and 3.24 s after commit. Qwen's
initial launch took 15.81 s to reach review, including a 10.57 s model
preload wait. These separate speech trials exercise the shared executor
with a terminal grant. They do not exercise a physical device or prove
an improvement in audible latency.
