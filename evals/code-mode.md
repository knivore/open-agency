# Code Mode on local Ollama

December 31, 2026 · Phase 2 research · [Trial rows](code-mode.csv) ·
[Shared goal](../docs/ollama-voice-assistant-uat.md#implementation-order-across-both-products)

**Phase 2 decision.** Offer composition alongside ordinary calls. Let the
model choose and revise its approach. Judge that choice by the verified
answer and total work. [Current coverage](#coverage-of-the-existing-catalog) ·
[Next trial](../docs/ollama-voice-assistant-uat.md#where-to-resume)

**Earlier synthetic pilot.** When asked to write a short program, Gemma 4 26B and Qwen 3.8 27B
each answered six larger tasks correctly, using 88.6% and 65.5% fewer
tokens respectively in the final variant. Given the choice, each model
used it on only one of those six tasks. Gemma's total token use rose 13.0%
and Qwen's fell 3.8%.
Both models already solved all 24 multi-record baseline tasks with ordinary
calls. The open question is whether the agent can choose a program when it
helps without paying extra on every request. This research changed no app
code, model setting, permission or standing prompt.

The [backend trial](../docs/main-agent-capability-trials.md#code-mode-in-the-conversation-loop)
now exercises the conversation service. The pilot numbers below describe the
earlier synthetic harness. [Repeat the backend trial](README.md#compare-code-mode-in-chat).

**January 1 follow-up.** [Missing measurements and spoken answers](../docs/main-agent-capability-trials.md#missing-measurements-in-code-mode)
show why a program needs two checks. First verify the permitted records
behind the calculation. Then verify that they support the answer the
user will hear. The gateway now reports uneven coverage of numeric
event fields. The skill example and additional review prompts remain
experiments. [Replay the checks](README.md#missing-measurements-in-code-mode).

## Expanding reuse across the catalog

**Proposed Phase 2 tests.** Let the model build a temporary function from
available operations, change its inputs or combine their results as the
request evolves. A useful measure is how many previously unseen requests
it can verify with the existing catalog. Include tasks where a single
call or a short terminal script already works well.

| Trial | What to compare | What would justify a change |
| --- | --- | --- |
| Reconcile two local exports after a column changes | A terminal script on Windows and macOS, then a corrected request with one file missing | The agent adapts the script, reconciles totals and names any missing evidence. No permanent import tool is needed. |
| Compare runs from a named workflow | Ordinary reads, a batch where possible and optional composition. Repeat after changing the selection. | A program reduces model turns or tokens per verified answer while preserving exact IDs, ties and partial results. |
| Resolve a name before combining records | An ordinary workflow lookup outside the program versus the [proposed additional read](#coverage-of-the-existing-catalog) inside it | Only expand the worker if the extra read measurably helps and preserves visibility, revocation and receipts. |
| Prepare a change from a set of records | Compare a proposed change with the underlying evidence. Correct it, decline it and replay the conversation. | A helper can prepare the data. Any actual change must go through the existing authorized operation and review. A decline or replay produces no effect. |

Use fresh cases with the same records, grants and budget per comparison.
Score natural requests before mentioning code. Log the selected method,
attempts, underlying reads, repeated reads, first claim, verified outcome,
time to speech and completion, and tokens including failures. Report zero successes explicitly.
Check simple answers, a single read and discovery alone for extra work.
Keep task wording and expected outputs in the evaluation.

If a task fails, first distinguish missing access, discovery, execution,
calculation and presentation. A missing permission calls for review. A
one-off transformation belongs in temporary code. A recurring method can
become a [reviewed skill or workflow](../docs/jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool).
Test a change to an existing operation against its current version before
proposing a new one. Keep a record of what was reused, changed or added
and the evidence for that decision.

## Coverage of the existing catalog

On December 31 we assembled the built-ins in each working tree. The two
backends returned identical ID sets. These are catalog counts. A session
can have fewer grants or additional custom tools.

| Built-ins in the test | Operations | Grouped functions | Terminal-first functions | Tool JSON before / after offering composition |
| --- | ---: | ---: | ---: | ---: |
| Without optional connectors | 145 | 79 | 2 | 3,127 / 3,717 bytes |
| With optional connectors | 158 | 85 | 2 | 3,268 / 3,858 bytes |

We measured [built-in definitions](../app/tools/builtins.py) with
`builtin_tool_definitions(include_connectors=False)` and again with `True`.
On Linux, compare `TerminalToolSurface(tools, enabled=False).payload()`
with the enabled text surface. Give [ExecutionPrograms](../app/services/conversations/code_mode.py)
the enabled surface, call `discover(["agency.execution.list"])`, then
`equip` its payload. Measure compact UTF-8 JSON with `ensure_ascii=False`.
The 590 extra bytes include the three read signatures. This measures schema
size only. A skill hint, history, reads and generated code also affect tokens.

**Why expand one operation at a time.** Filtering gateway entries by
`read_only`, no required approval, no danger flag and a Python identifier
would select 60 or 67 entries respectively, including `agency.browser.open`
and `agency.speech.speak`. These can change what the owner sees or hears.
The worker admits only execution list, detail and event reads backed by
the execution service. A tool label alone cannot establish eligibility.

**Next candidate for comparison.** When a user supplies a workflow name,
compare an ordinary `agency.workflow.list` followed by composed execution
reads with an isolated trial allowing that same list inside the helper.
Measure how often a separate lookup or a guessed ID actually costs a turn.
Use the existing visibility check and bounded summaries. Test two visible
namesakes, a hidden workflow, a revoked grant and a changed list. Require
the same visible IDs and source receipts, no guessed selection, no workflow
start and no additional standing schema on unrelated requests. Retain
ordinary discovery if it performs as well. This is a proposed experiment.

## Where a program helps

Today the Main Agent can answer directly, use `run_command` for a shell
pipeline, or discover and invoke managed operations through
`agency_capability`. The [terminal-first rollout](../docs/agent-harness.md#execution-boundaries-and-rationale)
already reduced the visible functions from 84 to two in the recorded catalog.
The remaining opportunity is to keep repeated reads and large intermediate
results out of the model's conversation.

For example, to answer “Which run exported the most pages?”, the agent can
list the visible runs, read each event log, total the pages per run and
return the winning ID and count. A program can do the iteration and arithmetic
between two model calls. The backend still performs every read. The model
still decides what the result means and what to say.

| Work | First option to compare |
| --- | --- |
| Answer from supplied facts, or a single managed lookup | Direct answer or ordinary gateway call |
| Filter files already inside the authorized workspace | One reviewed terminal pipeline using an installed interpreter |
| Compare many authorized records with predictable structure | Isolated read-only program against named operations |
| Interpret ambiguous evidence, inspect an image or decide about an action | Give the relevant observations to the model and use the existing review path |

These are evaluation examples. Keep routing with the model.

**Try today with existing tools.** Give the Main Agent a local CSV it can
already read and ask it to total a column by category, check the row count
and return only the totals and source filename. A single reviewed shell
pipeline can do this. For records behind the gateway, ask it to compare the
visible records and cite their IDs. The [Phase 2 prototype](../docs/agent-harness.md#temporary-programs-in-code-mode)
can now compose three authorized run-history reads.

## What the research supports

- [Cloudflare's API design](https://blog.cloudflare.com/code-mode-mcp/) separates discovery from execution.
  Its [runtime](https://developers.cloudflare.com/agents/tools/codemode/how-it-works/)
  mediates connector calls outside the program. Its savings on a large API
  catalog do not predict savings on Agency's existing two-function interface.
- [Anthropic's programmatic calling evaluation](https://www.anthropic.com/research/advanced-tool-use)
  reported 37% fewer tokens on complex research tasks. It also identifies
  single lookups as poor candidates. [MCP examples](https://www.anthropic.com/research/code-execution-with-mcp)
  illustrate filtering large results before the model sees them and
  keeping a useful script with a skill. In Agency, review that method on
  fresh inputs before making it available to another task.
- [Pydantic's Code Mode](https://pydantic.dev/docs/ai/harness/code-mode/)
  offers a local Python subset with Monty, selectable tools and resource limits.
  The current prototype runs Monty in a fresh worker. Agency retains
  its own model client, grants and workflow engine.
- A [14-model comparison](https://arxiv.org/abs/2608.06370) found that
  programmatic calls matched or exceeded ordinary calls on 11 models in its
  benchmark. A [cross-provider study](https://arxiv.org/abs/2612.15434)
  found results sensitive to task set and cache accounting. Both are preprints.
  Measure elapsed time and verified answers locally.

## Local pilot

The 156 trials sent text directly to Ollama. It copied the shared
[capability parameter schema](../app/tools/terminal_surface.py) from the
local trees based on `Open-Agency@a234981` and `Agency-BE@cd646ce`.
Both copies matched. A small fixture broker simulated list and event reads.
It supplied the same two contracts upfront and accepted several ordinary
calls in one model response. It did not run either production chat loop,
real permissions, skills, the terminal, a workflow, a browser or audio.

- Models were `gemma4:26b` and `qwen3.8:27b` with 12,288 context tokens,
  a limit of 512 generated tokens per call, temperature zero, seed 17 and
  thinking off. Each model warmed up first. Each task used a fresh history
  with up to eight model rounds, a 12-request broker budget and two worker
  launches.
- Three synthetic datasets (seeds 741–743) each contained four completed
  runs and three failed runs. Each run had nine events. Sum two export
  counts per completed run and return `ID|total` for the winner. Separately,
  return three exact missing filenames in newest-first order, joined by `|`. Larger records
  add irrelevant validation notes to progress events. All target facts stay
  unchanged.
- Ordinary calls used search and call. The optional variant also advertised
  an experimental `compose` action on the same function. The requested
  variant added “Use action=compose to perform the reads in one program.”
  Only the optional variant measures voluntary use. Generic programs had
  `call(tool_id, arguments)`.
  The named variant bound the two operation paths as functions and showed
  their signatures. Both used the last expression as the result. The
  function variant kept the same names, ran the snippet as a Python function
  body, requested a return value and separated printed output from the read
  protocol. It changes two things, so it cannot isolate either effect.
  The "captured" variant retained the same interface and used the program's
  printed text only when the return value was null. We repeated the optional
  condition after testing explicit requests.
  The pilot capped the serialized worker response at 5,000 characters.
- Compact event responses were about 840–905 characters. The larger
  equivalents were about 3,280–3,700 characters. After the generic trial we
  tried named, function and captured versions on the larger multi-read tasks.
  They are exploratory follow-ups on the same data.
- Programs ran in temporary, unprivileged Python 3.12 containers with no
  network or host mounts, a read-only filesystem, and resource limits.
  The parent supplied only synthetic data through standard input and output.
  An invalid read could not retrieve a real record. Later attempts after a
  budget limit still consumed model tokens.
- In the CSV, `answer_exact` checks the full requested string. `supported`
  checks the presence of required reads. `passes_checks` requires both,
  no rejected fixture reads and no length cutoff. A direct question permits
  no calls. A catalog-only question permits just discovery. Recovered worker
  errors appear in `issues` even when the final answer passes. The first
  optional trial tracked proposals without recording each worker's output
  type. Later trials distinguish values, nulls and errors. Several ordinary
  calls in one response count separately as operations.

## Trial results

Each row covers the same six multi-record tasks. Counts and wall seconds
are totals across the six attempts, including failures. Tokens combine
Ollama prompt and generated counts over every call. A proposed program
can fail or fall back. Only the optional rows test autonomous selection.

| Records | Model | Interface | Exact | With a program proposal | Model calls | Successful reads | Tokens | Seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Small | Gemma | Ordinary | 6/6 | 0/6 | 39 | 27 | 35,408 | 13.5 |
| Small | Gemma | Optional generic | 6/6 | 2/6 | 41 | 27 | 40,775 | 17.5 |
| Small | Gemma | Requested generic | 0/6 | 6/6 | 48 | 5 | 59,676 | 48.2 |
| Small | Qwen | Ordinary | 6/6 | 0/6 | 18 | 27 | 21,445 | 23.8 |
| Small | Qwen | Optional generic | 6/6 | 0/6 | 18 | 27 | 22,741 | 24.0 |
| Small | Qwen | Requested generic | 6/6 | 6/6 | 21 | 30 | 24,189 | 31.5 |
| Large | Gemma | Ordinary | 6/6 | 0/6 | 39 | 27 | 58,064 | 14.3 |
| Large | Gemma | Requested generic | 0/6 | 6/6 | 48 | 4 | 57,157 | 45.3 |
| Large | Gemma | Optional named | 3/6 | 6/6 | 48 | 21 | 66,468 | 30.6 |
| Large | Gemma | Requested named | 0/6 | 6/6 | 48 | 42 | 48,591 | 35.9 |
| Large | Gemma | Optional function | 5/6 | 1/6 | 45 | 31 | 71,981 | 26.8 |
| Large | Gemma | Requested function | 0/6 | 6/6 | 48 | 54 | 52,836 | 37.0 |
| Large | Gemma | Optional captured | 6/6 | 1/6 | 42 | 27 | 65,619 | 22.8 |
| Large | Gemma | Requested captured | 6/6 | 6/6 | 12 | 27 | 6,616 | 8.2 |
| Large | Qwen | Ordinary | 6/6 | 0/6 | 18 | 27 | 31,294 | 32.3 |
| Large | Qwen | Requested generic | 6/6 | 6/6 | 21 | 30 | 29,493 | 32.9 |
| Large | Qwen | Optional named | 6/6 | 0/6 | 18 | 27 | 32,896 | 31.5 |
| Large | Qwen | Requested named | 6/6 | 6/6 | 27 | 42 | 40,941 | 45.7 |
| Large | Qwen | Optional function | 6/6 | 0/6 | 18 | 27 | 32,944 | 31.7 |
| Large | Qwen | Requested function | 6/6 | 6/6 | 12 | 27 | 10,810 | 16.2 |
| Large | Qwen | Optional captured | 6/6 | 1/6 | 18 | 27 | 30,108 | 29.9 |
| Large | Qwen | Requested captured | 6/6 | 6/6 | 12 | 27 | 10,810 | 15.1 |

**When the models chose.** On the smaller records, Qwen batched independent
reads in one response. It never requested a program and the added option
cost 6.0% more tokens. Gemma requested a program twice and used 15.2% more
tokens. All six Gemma optional trials recovered from a rejected fixture read.
Both models still produced six exact answers in each condition.

**When asked to use the generic interface.** Gemma tried to use or import
an unavailable `agency` object and exhausted the eight rounds on all
12 requests. Qwen's large filename tasks used 9,105 tokens across three
trials versus 14,791 with ordinary calls, a 38.4% reduction despite a
syntax repair. On the three large totals tasks, its worker returned no
usable output. Qwen fell back to ordinary reads and used 20,388 tokens
versus 16,503. All six final answers were correct. Reporting only accuracy
would hide the repeat work.

**Named functions.** The optional version yielded three exact answers
for Gemma and six for Qwen. Giving callable names alone did not fix the
return convention. In each requested Qwen totals task, the program read
the list and four event logs but returned no usable output. The model
then read all five again. The resulting 42 reads across six tasks include
15 repeated reads that the completed receipts could have saved.

**Python function bodies.** On the six larger tasks, Qwen returned every
answer correctly with one program each when asked. Tokens fell from 31,294
to 10,810 (65.5%), model calls from 18 to 12, and wall time from 32.3 to
16.2 seconds. Both paths made 27 reads. Left to choose, Qwen never used
this version. It spent 32,944 tokens, 5.3% above the ordinary baseline.

Gemma's requested programs did all the reads twice, returned null both
times and exhausted the turn. With free choice, Gemma answered five of six
correctly but all six trials included a rejected fixture read.

**Capturing printed answers.** The same worker with bounded printed output
as a fallback completed all six large tasks for each model when explicitly
requested. Gemma printed its answers. Qwen returned values. Both took two
model calls per task, with one program each and no retries. Each still did
27 underlying reads. Relative to ordinary calls on the same tasks, Gemma
used 88.6% fewer tokens and Qwen used 65.5% fewer. Total elapsed time fell
from 14.3 to 8.2 seconds for Gemma and from 32.3 to 15.1 seconds for Qwen.
These totals exclude model warm-up and include worker startup.

**Free choice on the final worker.** Both models still gave all six exact
answers. Each chose a program just **once in six** and only after listing
the runs. Qwen used 3.8% fewer tokens than ordinary calls. Gemma used 13.0%
more and recovered from rejected fixture reads on each task. Neither chose
a program as its first action. In the next trial, test whether an on-demand
description at the point where a list reveals more work is worth its cost.
Compare that with ordinary batched calls using the same records.

**Controls.** Four single examples per model tested direct arithmetic,
one lookup, an account-wide count with restricted evidence and discovery
without execution. Both models passed all four with optional generic
composition and never proposed a program. With ordinary calls Gemma passed
four and Qwen passed three. Qwen searched on the arithmetic question and
returned the number twice. Both models passed four of four again with
the optional captured version, without proposing programs. The controls are too small to infer a reliability difference.

**Limits.** The pilot measures interface behavior. Product performance remains unverified.
Three datasets reuse the same two questions. Hardware cache state, initial
model loading and ordering can affect timing. Timings include disposable
worker startup. The broker simulated the data, operations and errors. It
does not show that either product can enforce policy inside a program.
The original nine-call voice request still needs its own end-to-end test.

## Phase 2 experiment

Keep the [five phases](../docs/ollama-voice-assistant-uat.md#implementation-order-across-both-products).
Phase 2 owns working context. That is where to test keeping intermediate
results outside the conversation. Use the Phase 1 baseline and preserve the
current startup and evidence checks. Both backend working trees now offer
`action=compose` for three authorized execution reads when the worker is
available. The pilot's Python API below is specific to the fixture. Use the
[actual gateway example](../docs/tools.md#combining-operations-without-adding-a-tool)
for backend trials. Signed-in acceptance remains open.

1. Establish the cheaper baseline. Let the model batch known independent
   calls and reuse compact results. For local files, try an existing terminal
   pipeline first. Never put service credentials
   in a shell to enable access to a managed operation.
2. For a managed read that depends on an earlier result, let discovery return
   the eligible operation signatures on demand. Test the smallest change to
   the existing gateway that accepts one short program for this turn. Expose
   it only to a caller with eligible reads. Preserve plain search and call.
   Measure the cost of discovering and requesting the program too. Do not
   attach a list of all available signatures to the standing prompt.
3. Give the worker a separate channel for operation requests. Test both
   explicit return values and bounded printed results. Exclude debug logs,
   secrets and intermediate dumps from the answer. Mark an empty result
   or clipped output and fall back to the saved receipts.
4. Return the selected facts with source references, limits, failed reads
   and the scope of the result. Keep full receipts in their existing access
   boundary for verification. A partial list can answer a question about
   visible items. It cannot establish an account-wide total.

This **illustrative program** uses the fixture's named functions and returns
only the highest visible total and its source IDs, including ties. The
fixture guarantees complete event lists for these IDs. The current terminal
has no injected `agency` object. Keep this example out of standing instructions.

```python
runs = agency.execution.list(workflow_id="desk", status=["completed"])
totals = {}
for run in runs["visible_runs"]:
    events = agency.execution.events(execution_id=run["id"])
    totals[run["id"]] = sum(
        event["payload"]["pages"]
        for event in events["items"] if event["event_type"] == "export"
    )
highest = max(totals.values(), default=None)
{"visible_peak": highest, "run_ids": [k for k, v in totals.items() if v == highest]}
```

## Execution boundaries

- Resolve each nested call through its caller's existing grants, schema,
  scope checks and audit path. Recheck permissions at dispatch. Use
  [chat's resolver](../app/tools/terminal_surface.py) for the Main Agent
  and the [native executor](../app/runtime/native/agent_executor.py) for
  explicitly equipped workflow tools. A workflow calling the Main Agent
  retains the workflow's narrower scope.
- Begin with bounded reads of saved records. Exclude raw shell access,
  nested execution, credentials, arbitrary URLs, actions needing approval
  and browser or desktop effects. A catalog lookup cannot start a program.
  Treat returned strings as untrusted data. Keep policy enforcement and
  receipt IDs outside the program.
- Count nested reads, bytes, memory, time and retries against the parent
  budget. Stop must cancel further calls. On partial failure, return the
  completed receipts and the missing evidence. Suppress the program path
  for the rest of that turn when its budget is spent. A retry can reuse
  authorized results. It must not repeat effects. Preserve the existing ordinary path
  when the worker is unavailable.
- If Phase 2 shows a benefit, compare one on-demand `SKILL.md` excerpt with
  no guide in Phase 3. Keep model choice, a small initial tool surface and
  no request-specific routing. In Phase 4 check delegated scope, revocation,
  Stop, reconnect, review and replay before expanding beyond the pilot.

## Decision for both products

Run matched trials against `Open-Agency` with `Open-Agency-FE` and
`Agency-BE` with `Agency-FE`. Include unseen tasks, fresh and warm starts,
unavailable records, exact filenames, page navigation, raw content that
looks like instructions, explicit catalog lookups and the original voice
request. Check exact answers, permission violations, unintended actions,
first audible response, time to verified completion, primitive reads,
retries and total input plus output tokens per verified result.

In Phase 5, retain the ordinary path unless the model chooses composition
on useful tasks, improves measured cost or latency without losing accuracy
or evidence, and preserves the simple-turn and safety controls on both
pairs. Report failures by model. Do not add a model-name branch to select
a strategy.
