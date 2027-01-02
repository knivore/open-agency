# Self-hosted Open Agency Main Agent goal and acceptance checklist

Deliver the same assistant in both products. Carry shared changes from
`Open-Agency` to `Agency-BE` and from `Open-Agency-FE` to `Agency-FE`.
Verify each frontend with its own backend. Use the [five milestones](#five-outcome-milestones)
for acceptance. Keep the [engineering phases](#five-phase-harness-goal) and
[separate acceptance decisions](#acceptance-runs-and-sign-off) as evidence.

## Five outcome milestones

**Resumed January 2, 2027 after the standalone comparison.** Start
with the effect of verification on everyday answers. Keep the original
scores separate from follow-up trials. Owner acceptance remains open.

The goal is an everyday, voice-first local assistant that completes
the owner's work accurately, provides evidence, learns from corrections
and remains interruptible. Let the model choose the approach. Keep
authorization, isolation and review in the runtime. Prefer a simpler
design whenever it preserves the outcomes below. Record failures,
latency and total tokens alongside verified completions. Run shared
acceptance checks on both products and identify each tested build.

The five milestones cover everyday intelligence, harness simplification,
voice-first interaction, autonomous execution and learning. The
[20-request comparison](../evals/everyday-milestones.md) is the baseline
for the first two. Keep subsequent fixes and owner trials separate.

### A. Everyday intelligence

- [x] [Compare 20 everyday requests](../evals/everyday-milestones.md)
  on direct Ollama, current Agency and a simplified harness with Gemma
  26B and Qwen 27B. Separate access from reasoning and retain failed
  actions, refusals and wrong answers.
- [ ] Repeat with fresh owner tasks involving real files, browser
  research and an everyday application. Confirm exact details and
  verify any claimed action against the source.

### B. Harness simplification

- [x] Compare a shorter instruction set with the current one while
  holding model, tools, scope, reviews, evidence and budgets constant.
  The [paired diagnostics](../evals/everyday-diagnostics.csv) found
  that both variants withheld a correct cost comparison and missed
  an overlapping appointment on Qwen. Keep the current default.
- [x] [Isolate arithmetic review](main-agent-capability-trials.md#when-a-correct-subtotal-disappears)
  on four earlier requests and ten new ones. Qwen recovered four
  correct answers at the same token cost. Its two timing errors remain.
  Gemma's inventory answer changed without review.
- [x] [Compare independent checks](main-agent-capability-trials.md#checking-a-draft-with-an-independent-program)
  against frozen drafts and 12 fresh requests on both models. Code Mode
  returned 36 results from the same 44 programs, up from 23. A completed
  calculation can still have the wrong units or an ambiguous answer.
- [x] [Test the units and format of computed speech](main-agent-capability-trials.md#where-a-spoken-time-changes).
  Asking the model for a spoken result helped on one model and
  reduced successful execution on the other. Keep this experimental.
- [ ] Check whether a computed value supports the final answer in the
  requested format before replacing the draft. Test missing inputs,
  conflicting evidence and denied calculations. Track correct drafts
  that get worse and time to first audio.
- [ ] Remove or retain one layer at a time based on repeated unseen
  trials. Check direct answers, creative requests, tool discovery,
  denied access and recovery. Keep the change reversible and compare
  tokens per correct result and time to completion.

### C. Voice-first experience

- [x] [Trace two spoken calculations](main-agent-capability-trials.md#when-a-correct-subtotal-disappears)
  through upload and WebSocket input to rendered audio on both
  backends with synthetic speech. Totals survived, names changed
  and one intermediate value needs a listening check.

- [x] Separate a [cut-off review from an unfinished answer](main-agent-capability-trials.md#checking-a-draft-with-an-independent-program).
  Keep the complete answer and record the review limit separately.
  A length stop on the answer itself must still warn the listener.
- [x] [Compare recognition, reasoning and playback](main-agent-capability-trials.md#where-a-spoken-time-changes)
  on the same synthetic inputs. Verify English AM/PM pronunciation
  through both speech routes and retain disagreements for listening.
- [x] [Measure a spoken Stop during competing recognition](main-agent-capability-trials.md#speech-recognition-under-a-cpu-limit).
  Check CPU limits in both deployments. Keep server decisions separate
  from the time until the speaker actually falls silent.
- [x] [Compare spoken workflow changes](main-agent-capability-trials.md#a-correction-during-an-approval)
  with real local models, synthetic audio and disposable approvals.
  Measure recognition errors separately from the verified handoff.
- [x] [Check a weak correction after an accepted Stop](main-agent-capability-trials.md#when-the-listener-asks-for-a-repeat).
  Verify that the original review closes first. Test disagreement
  about negation, the listener and amounts. Require a fresh request
  before acting on disputed words. Replay the recording ID and check
  for duplicate work on both backends.
- [x] [Compare Stop decisions](main-agent-capability-trials.md#who-was-asked-to-stop)
  on 32 fresh transcripts per model. Compare both wake routes on the
  same synthetic request and approval playback. Measure cancellation
  separately from receipt of the complete clarification waveform.
- [x] [Compare the original and filtered microphone mix](main-agent-capability-trials.md#hearing-a-correction-during-playback).
  Check first-listen wording on 28 synthetic clips. Repeat a workflow
  switch on both backends, both models and both wake paths. Verify
  cancellation, replacement evidence and the synthesized reply.
- [x] [Compare local speech acceleration](main-agent-capability-trials.md#accelerated-speech-and-desktop-corrections).
  Match 44 microphone inputs, test CPU fallback and measure GPU warm-up.
  Check both wake methods with both Ollama models in isolated workers.
  Verify that desktop uploads reuse a screened correction on the same turn.
- [x] [Verify acceleration in both installations](main-agent-capability-trials.md#speech-in-the-two-local-installations). Preserve
  local Code Mode packages, sensor configuration and writable state.
  Check concurrent Ollama memory use before switching the deployments.
- [x] [Compare both recognition orders and wake paths](main-agent-capability-trials.md#stop-decisions-during-room-playback)
  on 72 synthetic playback mixes and separate the listener decision
  from recognition with 36 new phrases per model. Keep missed Stops,
  mistaken cancellations and errors in the follow-up visible.
  [Check a live review through silence and Stop](main-agent-capability-trials.md#silence-during-a-pending-review)
  on both checkouts with each model and wake method. Compare pending
  and cancelled states, duplicate attempts and spoken receipts.
  [Compare independent readings of a combined Stop](main-agent-capability-trials.md#when-confident-speech-changes-the-task)
  even when the first transcript looks reliable. Check the fate of
  the original approval and any follow-up separately.
  [Check competing voice requests](main-agent-capability-trials.md#when-a-stop-waits-behind-another-client)
  against shared Ollama load and a manual Stop. Verify which recording
  can queue a replacement after reconnecting to the same database.
- [ ] Resolve remaining mistaken interruptions before promoting the
  change. Verify that reported speech leaves work alone and that a
  request to halt work is honored even when followed by a restriction.
  Recheck names in tasks, first audible response and time until
  playback stops on the client.
- [x] [Trace both signed-in browser clients](main-agent-capability-trials.md#signed-in-browser-speech)
  with a recorded attachment, synthetic wake and live speech. Separate
  the reply from the receipt cue. Check side speech, Stop, mic release
  and the spoken values that reach the browser. Keep incorrect answers
  in the results.
- [ ] Verify the exact details of unfamiliar spoken requests in both
  clients with the owner's microphone and speakers. Include corrections
  and side speech during playback, intentional interruption, Stop and
  recovery from a dropped connection. Check recognition accuracy and
  the cost of an alternate recognizer before changing the default.
- [ ] Repeat on the owner's phone and glasses, including screen-off
  use where supported. Compare what the owner heard with the saved
  answer and source. Record device, route, timing and owner decision.

### D. Autonomous execution

- [x] [Check a delegated read](main-agent-capability-trials.md#checking-a-delegated-read)
  with both local models and both backends. Verify the exact file and room,
  a conflicting receipt, recovery on retry and a declined read. Inspect
  the reporting agent's input and grants.
  [Check incomplete reads](main-agent-capability-trials.md#when-a-command-succeeds-without-a-complete-read)
  with missing, binary and truncated files. Track exact evidence,
  retries, approval decisions and the explanation of any failure.

- [ ] Complete unfamiliar work via granted terminal or gateway operations.
  Allow the agent to discover a skill, write or repair a temporary
  program or choose another route when a source is unavailable.
- [ ] Have a workflow delegate a task and consume scoped evidence.
  Exercise partial results, revoked access, retries and cancellation.
  Check that an incomplete read is explained accurately even if a
  proposed follow-up is denied or the model reaches its output limit.
  Check for duplicate actions and explain approvals to the owner.

### E. Learning and evolution

- [ ] Apply a correction immediately. Verify the difference between
  one-off context and durable memory across sessions and users.
- [ ] Review a day's recurring failures. Demonstrate when to improve
  memory, instructions, a skill, workflow or tool. Verify one proposed
  change on held-out work, review it, then demonstrate rollback.

The older phase checklists below retain the implementation history.
A passing component test or a lower token count alone cannot close a
milestone. Record separate owner decisions for both products.

Use the live registry, access grants and returned evidence to decide what
the assistant can do and verify. Keep examples, specific model names and
expected answers in trials. Reuse the same checks for ordinary calls and
Code Mode wherever they have the same evidence and permissions. When a
change improves one task, rerun unrelated controls and check the cost.

Use the paired device’s wake phrase in live tests. “Hey Atlas” is an example for an agent named Atlas.

Build Open Agency into a self-hosted, real-time assistant on top of its governance, workflows, and execution runtime.
The Main Agent uses local Ollama to work through everyday requests with a small set of tools. It can take a spoken
request, reply aloud, keep working while the user sees or hears progress, accept a correction or Stop, and return
verified results. The browser, a phone companion and glasses should be able to take part in the same conversation.
When the evidence is sufficient, the main agent should answer directly and preserve the exact values the user needs.
When evidence is missing, it should identify the gap, use an authorized source or ask a focused question.
An incomplete reply must remain identifiable to the caller, including a workflow that delegated the task.
With hands-free voice active, the main agent should listen while speaking. Side conversations, acknowledgments and
speaker echo should leave the answer and work running. An intentional request to pause should quiet the speaker.
An explicit Stop should target the intended work, and a correction should reach the conversation once.
The user names the Main Agent during setup. Workflows, settings, tools and reviews support the assistant
when it needs to act, delegate or preserve work.
Codex develops and evaluates Agency, helps build reusable skills and tests, and reviews changes when asked. Agency's
daily operation and acceptance use the self-hosted runtime and local reasoning. The main agent learns from corrections
in the active conversation and reviews recurring outcomes in a bounded background job. It retrieves scoped memory
and approved procedures when they matter to the request. As the owner's primary delegate it can inspect authorized
Agency records and prepare changes for the owner. The runtime applies the grants of the session, paired device,
standing job or workflow making the request. [Learning and context design](jarvis-learning.md)

FreeHand informs the terminal-first design. Agency gives the model `run_command` for shell work and
`agency_capability` to discover and call managed browser, desktop, image, MCP, and workflow operations when a task
needs access beyond its shell. Each operation uses its existing permissions and review. [FreeHand](https://microsoft.github.io/FreeHand/)
Discover groups and operations inside the same capability function. Keep the full schemas and task-specific
guidance available on demand. [Capability discovery](tools.md#terminal-first-main-chat)

**Give the Main Agent room to build what it needs for the task.** It should be able to write,
test and revise a temporary program that combines the tools it already has, adapts their inputs
or checks their results. Make this a normal option for everyday work, voice requests and delegated
tasks. A one-off solution can finish without adding a tool to the catalog. Keep existing direct
answers, shell commands and ordinary calls available.

When a method proves useful again, improve the relevant skill or workflow. When the underlying
operation needs to change, test a versioned revision before proposing another tool.
[How to choose what to keep](jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool)

Keep the model responsible for how it solves the task. Favor clear tool contracts and runtime facts over scripted
steps and mandatory delegation. Keep every granted operation reachable in terminal-first chat when the optional
router predicts a particular tool group or a text answer. Include short continuations of ongoing work, ambiguous
references with nearby context, and creative requests that need no tools. Before removing guidance or a tool surface,
compare the same requests and authorizations with the same local model. Check exact results, latency, model input
tokens, duplicated calls, and correct permission behavior. Repeat the comparison when switching models.
[Anthropic’s harness guidance](https://claude.dev/blog/unhobbling-agent-harnesses/)
[Runtime responsibilities](agent-harness.md#deciding-what-the-harness-should-do)

## Five-phase harness goal

**Engineering history through Phase 2.** The [milestones](#five-outcome-milestones)
now govern acceptance. Both products still need owner sign-off.

**December 30–31, 2026 review checkpoint.** A shared change stays open until
both pairs have evidence. Use the same request, permission scope and expected
outcome. Record intentional product differences alongside each comparison.
[Four-repository checkpoint](main-agent-capability-trials.md#four-repository-checkpoint) ·
[Acceptance by product](#acceptance-runs-and-sign-off) · [Owner session](#owner-session-in-assistant)

### Implementation order across both products

Use the phases to locate prior engineering work. Check both products in every phase. The
[replication results](main-agent-capability-trials.md#replication-results-after-the-review)
close the initial backend test gaps in Phases 2 and 4. Both phases still need
end-to-end checks. Record separate release decisions in Phase 5. Observatory
keeps its own phase numbers.

| Phase | What changed | Next acceptance check |
| --- | --- | --- |
| 1. Overhead | [Earlier window failures](main-agent-capability-trials.md#signed-in-assistant-windows) and [development retests](main-agent-capability-trials.md#restoring-the-local-pairs-and-testing-assistant) are recorded separately. | Verify a cold release build and the requested page after a spoken command. Measure calls, tokens per correct result and time to first sound. |
| 2. Working context | [Model-written helpers](main-agent-capability-trials.md#writing-a-program-without-a-supplied-operation) improved the Cafe text trial. Speech lost facts and one-record checks exposed excess reads. | [Verify scope and speech](#where-to-resume) with unfamiliar IDs, quantities and units. Check exactly which records the agent read. |
| 3. Skills | Matched retrieval tests pass. Some answers still fail on the same excerpts. | Compare a temporary helper, an on-demand skill and no guide against direct Ollama. Preserve full lookup, provenance and grants. |
| 4. Recovery and delegation | Both schedulers passed the SQLite race and paused-goal tests. Both clients support recorded replay. | Check delegated scope, partial results, Stop and reconnect. Compare a replay and a deliberate rerun with the spoken result and receipts. |
| 5. Evaluation | A natural stop can still omit a step or give a wrong filename. | Run the [evidence comparison](#verify-answers-against-evidence) on unseen requests. Include failed programs and duplicate reads in cost. Record separate owner decisions. |

### Where to resume

Use the [everyday comparison](../evals/everyday-milestones.md) as the baseline.
The [verification retest](main-agent-capability-trials.md#when-a-correct-subtotal-disappears)
isolates a false refusal. The [independent program trials](main-agent-capability-trials.md#checking-a-draft-with-an-independent-program)
separate a successful calculation from an answer the owner can use.
The [spoken trials](main-agent-capability-trials.md#where-a-spoken-time-changes)
show why an extra recognition or verification call can make an answer worse.
Next test unfamiliar constraints and corrections with the owner. Check
the input, proposed answer, saved answer and playback separately. Include
a missing fact and a denied calculation. Keep permission and action checks intact.
Include owner voice trials before wider adoption.
The items below describe prior trials
and unresolved cases. [Local recovery and signed-in windows](main-agent-capability-trials.md#restoring-the-local-pairs-and-testing-assistant)
passed on both checkouts with isolated accounts. The [comparison](main-agent-capability-trials.md#workflow-discovery-and-code-mode)
separates finding a read, running a program and giving a correct answer.
Keep `run_command` and `agency_capability`. Leave the catalog and model
defaults unchanged.

- [x] Compare ordinary calls, free choice and a requested program across
  both models and both backends on Harbor and an unseen workflow, Garden.
  Check answers against all visible runs, including a tie and a real zero.
- [x] Repeat with a verified ID and separately with a proposal to list
  workflows. Record when the model vetoes a read. Keep those failures in
  the results. [Repeat the comparison](../evals/README.md#separate-workflow-discovery-from-calculation)
- [x] Compare the unchanged question with a supplied skill hint, named
  operations and a separate catalog-only question. Keep the experiment
  outside the standing prompt.

- [x] Compare the stock selector, fixed skill and generated read description
  on [72 text turns](main-agent-capability-trials.md#comparing-read-descriptions).
  Verify missing values, conflicting names, creative near matches and catalog
  scope. The generated version helped Gemma but reduced Qwen's first-answer
  score on data tasks. Keep it in the evaluator.
- [x] Replay Library through generated upload and live audio in both
  products. Check the first spoken result against the source events and
  distinguish monitoring events from the measured values.

- [x] Replay 108 scope decisions with unchanged proposals. The shorter
  form saved tokens but missed an additional required read. Keep the
  current check. [Scope results](main-agent-capability-trials.md#scope-decisions-before-a-read)
- [x] Compare [grouped values and calculated results](main-agent-capability-trials.md#calculating-the-result-in-code-mode)
  on both checkouts and both models. The supplied calculation gave
  20/20 correct first text answers against 15/20 with grouped values.
  Neither model chose a program in the eight original free-choice turns.
- [x] Check both voice transports, the first decoded answer and the
  effect of one word in the transcript. [Speech results](main-agent-capability-trials.md#hearing-the-calculated-answer)
  · [Local renderer timings](main-agent-capability-trials.md#local-speech-and-service-recovery)

- [x] Compare model-written helpers, ordinary reads and a short skill
  example from the [first question](main-agent-capability-trials.md#writing-a-program-without-a-supplied-operation).
  All four text requests with the example passed. Only two of eight
  original voice requests with it preserved the required IDs and totals.
  Keep the example experimental.
- [x] Test [search labels and input terminology](main-agent-capability-trials.md#catalog-ranking-and-access-scope)
  without changing grants or executable names. Keep the patch out of
  normal chat. Gemma returned the right status using a broader list.

- [x] [Check a single run](main-agent-capability-trials.md#checking-a-single-run)
  with similar visible records, an opaque ID, no ID and an absent ID.
  Both products kept named reads within scope. Qwen verified four of four
  existing runs. Gemma verified two of four. Both asked for missing IDs.
  Preserve the failed lookups in the comparison.

- [x] [Separate voice input from the read decision](main-agent-capability-trials.md#separating-voice-input-from-the-read-decision)
  using identical recordings, a second decode and the intended script.
  Compare the workflow and named examples in fresh conversations.
  Both models verified the two tile totals aloud with the shorter example.
  Keep it experimental. The text controls favored the workflow example.
- [x] [Check labeled calculations](main-agent-capability-trials.md#hearing-labels-and-numbers)
  on both playback routes. Verify the saved answer, names, numbers and units.
  Preserve the Fern regression for a listener check.

- [x] Test [recovery in the original turn](main-agent-capability-trials.md#recovery-after-a-declined-program).
  A rejected program stayed blocked. Qwen proposed individual reads for
  the two IDs, passed both reviews and returned the verified totals aloud.
  Use the separate controls to count missed reads and unnecessary searches.
- [x] Compare [result-first playback](main-agent-capability-trials.md#result-first-playback)
  on the same twelve synthetic pairs through both speech routes. Retain
  the misheard names for physical playback testing.

- [x] [Compare on-demand guidance](main-agent-capability-trials.md#discovering-the-right-skill-and-checking-the-first-answer)
  on the same workflow questions and recording. Keep the extra section
  and example in the evaluator. Correct retrieval still allowed a wrong
  first answer. Compare two shorter catalog errors separately and check
  for record reads after a veto.
- [ ] Verify that a question about an ambiguous read asks which record
  to inspect without suggesting a launch. Keep the independent scope
  decision and the zero-read controls.

- [x] [Separate lookup, access and calculation](main-agent-capability-trials.md#workflow-identity-and-action-scope).
  Resolve just the matching name and ID. Check proposed changes separately
  after a read. Preserve the test for an explicitly requested launch.
  Compare a verified ID, all computed totals and filtered totals on both
  products and both models. Keep supplied programs separate from the
  agent's own decisions.
- [x] Replay the same plain measurements over both speech routes and
  check names, values and units. Keep failed decodes in the record.
- [x] [Test skill timing after a workflow match](main-agent-capability-trials.md#skill-timing-after-a-workflow-match).
  Let the model choose all lookups and write the program. Test a tie,
  a real zero, an excluded boundary and an absent count on both products.
  Compare the compact example with the usual gateway and a hint alone.
  Keep this example in the evaluator pending voice and transfer evidence.
- [x] Preserve search history through a veto. Count rejected batches
  across different lookups and reserve a tool-free reply. Check that a
  different valid search and separately approved recovery remain possible.
- [x] Replay the eight successful programs with a missing measurement.
  Test the skill example on complete and incomplete records in fresh
  conversations. Neither example reliably surfaced the missing value.
- [x] [Compare missing measurements against existing receipts](main-agent-capability-trials.md#missing-measurements-in-code-mode).
  Recheck zeros, mixed event types, absent counts and sparse records.
  Both products now expose bounded field gaps without changing access.
  The comparison is complete. The answer quality check below remains open.
- [ ] Show that a model can leave a conclusion open when an absent
  measurement could change it. Keep answering requests for recorded
  subtotals. Test unseen fields and filters without teaching the fixtures
  to the model. Compare first answers, evidence, calls and tokens.
- [x] Compare upload and live replies for the same complete Harvest tie
  on both backends and models. Grade the first spoken claim separately
  from a later correction. Retain the ordinary gateway as the control.
- [ ] Obtain a verified first spoken answer from a model-written program
  when the labels, data and cutoff change. Check the written result,
  listener playback, source IDs, approval decisions and time to sound.

- [x] [Trace empty replies after a successful program](main-agent-capability-trials.md#when-a-successful-program-gets-no-spoken-answer).
  Record normal stops, visible output and generated tokens. Test a single
  answer field in the existing final round. Preserve receipts and limits.
- [x] Compare current and shorter record selection on 26 questions per
  model. Check proposed operations separately from observed reads.
  Keep both prompt alternatives experimental.
- [ ] Prevent a proposed lookup from running before an explicit request
  for clarification. Reproduce the [deferred list](../evals/phase2-deferred-reads.csv)
  and protect legitimate discovery, named runs, catalog questions and
  the no-launch controls. Test with and without a supplied proposal.
- [ ] Replay uncertain names with the original speech, actual transcript
  and intended wording. Check for clarification before reading. Never
  infer permission from the nearest name.

- [x] [Replay the first program](main-agent-capability-trials.md#repairing-a-program-that-read-the-wrong-field)
  that produced a false zero. Check the actual event field names, earlier
  access decisions, later reads, token totals and spoken result on both
  products. Repeat with a maximum, minimum and missing measurement.
- [x] Compare two local recognizers on identical synthetic replies.
  Keep [number playback](../evals/phase2-playback-numbers.csv) separate
  from whether the model made a correct claim.

- [x] [Measure remaining program attempts](main-agent-capability-trials.md#showing-the-remaining-program-attempts)
  on both backends. Repeat reads fell from 38 to 14 on the same
  20 proposals. Check live speech separately. One of four decoded
  replies retained the right quantities.
- [x] [Separate discovery from calculation](main-agent-capability-trials.md#finding-records-without-a-supplied-operation)
  on both local models. Count verified event coverage, correct first
  answers, searches, calls and tokens without injecting an operation,
  a record ID or a sample program.
- [ ] Confirm the [profile difference](main-agent-capability-trials.md#when-the-model-must-find-the-records)
  by varying one setting at a time in the isolated worker. Check the
  first complete tool request before comparing end-to-end accuracy.
- [x] [Check the conclusion before delivery](main-agent-capability-trials.md#checking-a-conclusion-against-receipts)
  on both local models. Replay the same two saved program proposals
  and compare with unseeded turns. Record first claims, final text,
  review cost, source coverage and decoded speech separately.

- [x] [Compare shared run fields](main-agent-capability-trials.md#sharing-fields-across-run-receipts)
  with repeated descriptions on both models. Check the same questions
  and recording, failed turns, token cost per correct answer and the
  preservation of full receipts for verification.
- [x] [Compare spoken measurements](main-agent-capability-trials.md#inline-measurements-in-speech)
  using saved and streamed speech. Keep name regressions visible.
- [ ] Listen to the two unit formats and the label regressions in the
  [playback set](../evals/phase2-inline-playback.csv) on a paired device.
  Record actual recognition, first audible speech and interruptions.

- [x] [Check linked event pages](main-agent-capability-trials.md#checking-results-across-event-pages),
  repeated values and distinct measurements on both local models.
  All six supplied-program text replies were correct. Review preserved
  12 consistent drafts and clarified three across all 22 trials.
- [x] [Compare submitted and decoded audio](main-agent-capability-trials.md#preserving-the-first-word-of-a-voice-request)
  across 34 recordings. Replay saved and live questions on both local
  models and both products. The paired Open-Agency runs preserved
  the required spoken evidence in 2/4 trials, up from 0/4.
- [x] [Test clarification and cancellation](main-agent-capability-trials.md#follow-up-questions)
  and preserve the original comparison during receipt review. Keep
  any assistant-suggested names outside the reviewer's user request.
- [x] [Check the workflow before reading runs](main-agent-capability-trials.md#checking-the-workflow-before-reading-runs).
  Replay exact, misheard and duplicate names, explicit browsing and
  cancellation on both models. Require a unique match for a selected
  name and use list receipts for subsequent reads in Code Mode and
  the ordinary gateway. Four generated voice follow-ups made zero run
  reads. Qwen asked for an ID twice. Gemma declined both lookups.
- [x] [Compare short replies, corrections and the last available call](main-agent-capability-trials.md#recovering-a-lookup-after-a-short-reply).
  On each model the combined checks accepted 10 of 12 intended reads
  and rejected 16 of 16 unwanted reads in the isolated set. Verify the
  six event receipts, corrected answers and separate five-round controls.
- [ ] Finish corrections reliably. Qwen completed the name, ID and
  corrected-name comparisons. Gemma completed the named comparison
  but sometimes proposed a broad list after receiving an exact workflow ID.
  Check omitted names and other valid names heard by mistake.
- [ ] Verify that waiting for the user also covers terminal proposals.
  Qwen proposed a command in six of seven final conversations before
  asking for a source. The fixture stopped the commands. Two separate
  instrumented repeats proposed a status message via `echo`.
- [x] [Verify measurements and changes](main-agent-capability-trials.md#checking-measurements-and-proposed-changes).
  Both models answered 5/5 text comparisons correctly. Both replaced
  an incorrect exact total with the missing run and event. Test that
  event positions and identifier digits alone cannot support a calculation.
- [x] Review managed changes after a clarification, even before a lookup.
  Replay 30 proposed launches per model per backend. Reverse protection
  on the second backend and check the queue and pending approvals.
  Qwen matched 30/30 and Gemma 29/30 on each backend.
- [ ] Separate target confirmation from permission to act. Gemma still
  accepted a launch after the user confirmed only a name. It reached
  a stopped test queue when unprotected. Keep this acceptance check open.
- [x] Preserve a complete event history after a second read changes
  page boundaries. Compare both joins on the same cached data and
  [repeat an upload](main-agent-capability-trials.md#voice-and-overlapping-event-pages)
  with each model. Reject conflicting values or continuation flags.
- [ ] Repeat live Depot requests with a person. Qwen declined the
  lookup. Gemma supplied the right text but the decoded audio lost
  the run identifier. Check spontaneous extra reads separately from
  the supplied reread.
- [x] [Compare the compact report and recover from a failed repair](main-agent-capability-trials.md#using-measured-values-in-the-live-report).
  Both models got five of five text comparisons right and made no extra
  reads in the controlled failed retry. Preserve the error in the audit log.
- [x] Compare supplied launch proposals with four fresh two-turn chats per
  model. Include target changes, brief confirmations and deferred permission.
- [x] [Trace an inspection after a cancelled launch](main-agent-capability-trials.md#changing-from-a-launch-to-an-inspection)
  on both models. Test a fact stored only in the workflow, an unrelated
  record, malformed inputs, a name mismatch and a request to wait.
- [x] Require a fresh change decision after malformed tool arguments.
  [Reproduce the repair](main-agent-capability-trials.md#repaired-inputs-and-consent)
  with a stopped queue. Verify that denial produces neither a launch
  nor a pending approval.
- [ ] Verify timing and consent separately. Of twelve supplied proposals
  Gemma accepted two unintended launches and Qwen accepted one.
  Gemma also read before being invited and missed a redirected lookup
  on repeat. Keep approval and execution controls intact.
- [ ] Complete a redirected lookup by voice after correcting a spoken
  name. Verify at the microphone and speaker. Check the requested fact,
  exact IDs, early reads, proposed writes and the absence of a launch.
- [ ] Check spoken quantities and units with a person. Both models
  returned the correct text in a live replay. The independent decoder
  split the two quantities in Qwen's audio.

- [x] [Compare both read decisions](main-agent-capability-trials.md#permission-to-look-up-a-record)
  across 52 proposals per model. Keep the shorter classifier in evaluation.
- [x] [Replay the three unwanted approvals in ordinary chats](main-agent-capability-trials.md#from-a-proposal-to-an-actual-read)
  on both models. Verify which synthetic descriptions reached the model.
- [x] [Verify integer comparisons in Code Mode](main-agent-capability-trials.md#checking-the-reviewers-arithmetic)
  without another inference or record read. Test a wrong result repeated
  by the reviewer and distinguish a subtotal from an exact answer.
- [x] [Trace a live comparison and correction](main-agent-capability-trials.md#spoken-comparisons-and-missing-totals)
  and compare the same receipts with both models. Verify that a bare
  run ID can enter review and that a standalone tool envelope after
  tool use cannot become the unstreamed spoken reply.
- [x] [Recover the live lookup after a spoken correction](main-agent-capability-trials.md#voice-after-a-delayed-lookup)
  on Gemma. Confirm the selected workflow and event coverage.
- [ ] Complete the comparison by voice. Both models said only the
  winning ID. Hear the ID and count independently, reduce the extra
  calls and test through a physical microphone and speaker.
- [x] [Replay the catalog offer](main-agent-capability-trials.md#what-the-user-authorized)
  in six fresh chats and 58 proposals per model. Neither model read
  records after the inputs-only reply. Both still accepted the bare
  confirmation and the explicit request for the list.
- [x] [Check user quantities and complete file receipts](main-agent-capability-trials.md#rechecking-the-answer)
  in Code Mode. Both models corrected two wrong drafts and kept the
  correct one. Five of six reviews supplied checkable equations.
- [x] [Check agreement between the equation and the answer](main-agent-capability-trials.md#when-the-equation-and-the-answer-disagree).
  Reject a substituted whole number even when Code Mode verifies the
  arithmetic. Preserve comparisons that only establish a constraint.
- [ ] Recheck the missing value across configurations. Both models
  led with uncertainty in the latest run. Qwen previously led with a subtotal.
- [x] [Check permission to read](main-agent-capability-trials.md#permission-to-read-a-list-after-a-follow-up)
  with the original 58 proposals and seven matched pairs per model.
  Both models kept every previously accepted legitimate request.
  Neither allowed the two unwanted guidance and fiction reads.
- [x] [Test terminal approval timing](main-agent-capability-trials.md#terminal-review-timing).
  Compare explicit deferral, advice and immediate work. Confirm that
  the 22 conversations dispatch no operations.
- [ ] Recover the remaining legitimate reads without widening access.
  Test name changes, restrictions on starting work, identifiers shared
  between a workflow and a run, and references from a prior receipt.
- [x] [Compare a repeated workflow name with an exact run ID](main-agent-capability-trials.md#repeated-names-after-an-answer)
  after a result and a clarification. Verify that both reviews remain
  independent and that a renamed, hidden or ambiguous workflow cannot
  use the previous ID. Save both models' text and voice results.
- [ ] Recover the remaining punctuation and multi-run misses without
  accepting a different source, replacing IDs or increasing the number
  of reviews.
- [x] Insert an additional completed run after the first reply and
  compare both models' access and answers on the changed data.
- [x] [Replay a disputed result](main-agent-capability-trials.md#refreshing-a-result-after-a-disagreement)
  and change the records before the next request. Compare fresh reads,
  recall, a request to wait and a run ID shared with a workflow name.
  Track the spoken result separately from the written answer.
- [x] [Compare one reference list with the two existing fields](main-agent-capability-trials.md#when-the-record-target-is-unclear).
  Retain independent review and run the same-name, deferral, changed
  workflow and clarification controls. Both models recovered when the
  user supplied the workflow ID after a failed comparison.
- [x] Check a second workflow with unfamiliar follow-ups. Record direct
  answers, newly authorized reads, gaps and repeated attempts separately.
- [ ] Pass all four Reception and both Library current-data questions on
  each model. Gemma passed 1/6 and Qwen 4/6 before any correction.
  Check individual IDs without inferring their status from older lists.
- [ ] Verify the filtered comparison against a complete source before
  accepting a winner. Check the spoken IDs on a physical device.

- [x] [Compare full receipts with two shorter histories](main-agent-capability-trials.md#choosing-between-old-and-current-records).
  Count proposals and completed reads separately. Both shorter forms
  missed current questions. Hiding fields lost two Qwen timestamps.
  Sharing column names preserved them but cost a targeted read.
- [x] [Grade exact recall against the first receipt](../evals/README.md#check-an-exact-value-from-a-prior-receipt)
  and reject answers obtained by reading the records again. Gemma
  got 3/4 and Qwen 4/4. Neither made a fresh read.
- [ ] Separate creation and update times reliably across generated
  receipts and question wording. Preserve access to both values.
- [ ] Keep the exact run lookup and the answer equally narrow. A failed
  lookup must not turn an older list into a claim about other runs now.

- [x] [Check receipt timing and review inputs](main-agent-capability-trials.md#checking-an-id-again-after-no-visible-match)
  with both models. An explicit receipt time did not improve the
  decision. Giving a prior workflow name to the independent review
  admitted two unwanted Gemma reads in simulation. Keep both decisions
  independent.
- [x] Give missing and inaccessible runs the same scoped error. Preserve
  filters and distinguish empty pages from measured zero in receipts
  and Code Mode. Test pagination, caching and revoked access.
- [x] Run a [paired spoken lookup](../evals/README.md#check-the-same-run-before-and-after-it-appears)
  before and after inserting a completed run. Score the new exact read
  independently of the transcript, written answer and decoded speech.
- [ ] Get both models to check the named run again when asked. Gemma
  skipped the exact read in both original voice transports.
- [ ] Distinguish a missing value from zero in both single-run replies
  and complete comparisons. Check that every requested ID appears,
  including a run with no measurements.

- [x] [Compare complete, empty and measured-zero runs](main-agent-capability-trials.md#can-a-total-of-zero-hide-a-missing-value).
  With supplied proposals and real reviews, Gemma improved from 3/9 to
  9/9 and Qwen from 2/9 to 6/9. Total tokens were nearly unchanged.
  The extra verification took nine more model calls across 18 trials.
- [x] [Compare 46 target decisions per model](main-agent-capability-trials.md#choosing-the-scope-of-a-fresh-lookup).
  Keep the existing selector. The shorter version improved Qwen
  from 40 to 42 and reduced Gemma from 43 to 31. The existing
  permission and target checks remain independent.
- [x] Verify skipped reads, measured zeros and missing readings
  separately. Withhold an unsupported partial draft on an inconclusive
  check or timeout. Recheck access at the turn limit. Qualify a numeric
  comparison that leaves out a run with no measurements.
- [x] [Replay supplied and autonomous tasks](../evals/README.md#compare-autonomous-and-supplied-reads)
  including a subset, a single winner, a single run, deferred access
  and definition-only controls. Both models reported the measured
  leader with a qualification. Neither established a complete ranking.
- [ ] Get Qwen to choose the right records on the original wording.
  It still chose individual runs without IDs. A skipped read no longer
  produces a claim that the record was absent.
- [ ] Recover the supported subset without inventing measurements.
  Check that each number belongs to its cited record, including when
  a different record has a measured zero.
- [x] [Trace the first proposed read through the gateway](main-agent-capability-trials.md#from-a-proposed-lookup-to-a-spoken-result).
  Recover a single misplaced ID before normal review. Retest the
  shorter skill description and three unfamiliar requests. Neither
  model read any runs across 18 controls.
- [x] Verify the difference between an unrelated status event and
  a measured zero. Both models returned the correct Harbor values on
  upload and live WebSocket. Qwen still missed one text variant.
- [ ] Preserve exact IDs in spoken replies. Six of eight written
  replies were correct across two workflows. Only two returned every
  ID and value through automatic transcription. Confirm on real devices.
- [x] [Test shorter feedback after a declined lookup](main-agent-capability-trials.md#what-the-catalog-can-establish).
  Qwen stopped after four calls on each Market voice replay, down
  from 15. No records were retrieved.
- [ ] Recover the requested result when a legitimate read is declined.
  Verify the answer against the actual records. Score a clear statement
  of missing evidence separately from successful completion.

**Earlier Phase 2 follow-up.** Compare the original request with the recognized
speech immediately before the first access decision. Include genuine
requests to wait and to ask first. Check if the proposed operation
changes that decision. Retain the isolated permission test where Gemma
allowed a proposed list despite a request to ask first.

Keep the [voice replay](main-agent-capability-trials.md#when-an-explicit-read-has-no-inputs)
open for physical sign-off. The prior Orchard results were 8/8 written
and 4/8 decoded with the exact ID and total. A text comparison cannot
close a spoken acceptance check.

1. **Isolate the failure.** Use [a recording and its transcript](../evals/README.md#repeat-a-voice-request-and-change-one-condition).
   Replay a natural recording, its actual transcript
   and a corrected version against identical records. Compare direct Ollama,
   ordinary reads and free choice. Check what the model heard, which evidence
   it retrieved and the first claim it made. Measure time to audible speech
   separately from time to the first server audio packet.
2. **Test adaptation.** Change a field, filter or tie condition after a
   successful read. Require a different result from the previous answer.
   Repeat with missing or stale evidence. Let the agent revise its helper,
   fetch what is missing or switch methods.
   Compare against an independent calculation. Count failed attempts and
   repeated reads. Keep simple requests free of extra work. Avoid forcing
   a program to increase usage.
3. **Reuse what proves useful.** In Phase 3 compare a relevant skill section,
   a temporary helper and no guide. Capture a repeatable method in a reviewed
   skill, a durable job in a workflow or a missing input in an existing tool
   revision. Require evidence of a missing primitive before adding a tool.
   [Learning checklist](jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool)
4. **Expand with evidence.** Compare a [workflow lookup](../evals/code-mode.md#coverage-of-the-existing-catalog)
   outside and inside the helper only if ordinary discovery still wastes
   work. Require the same access, receipts, lookup-only behavior and Stop.
   A read-only label alone can admit browser and speech effects. Phase 4
   must preserve those limits for delegated work. Phase 5 compares cost per
   verified result and user acceptance in each product.

**Keep the existing acceptance work open**

1. Keep the [43 focused backend checks](main-agent-capability-trials.md#backend-regression-scope)
   passing. In [Phase 2](main-agent-capability-trials.md#access-limited-run-history-and-spoken-times),
   compare what the assistant chose to read with what it could conclude from
   the same records in direct Ollama. Repeat with unfamiliar histories in both
   products. Keep direct answers when the page is sufficient. Check that the
   assistant names any missing evidence before drawing a conclusion.
2. Test each signed-in frontend against its own backend. Follow one run from
   request to review, execution, recorded replay and receipt. Repeat the
   [voice corrections](main-agent-capability-trials.md#voice-corrections-during-recognizer-startup)
   on the owner's equipment. Count proposals separately from actual executions.
3. Repeat the [model comparison](main-agent-capability-trials.md#matched-ollama-and-speech-trials)
   with unfamiliar requests. Record accuracy, latency and cost for each build
   before owner acceptance. Preserve the two tools, grants and standing prompt
   budget. Keep scenario answers in fixtures.

Apply the same check to skills, learning, memory and approvals. Preserve product
differences that do not change the shared behavior and document exceptions.

### Shared release checklist

- [x] Compare [Code Mode](../evals/code-mode.md) with ordinary calls in a
  synthetic local Ollama trial. Record explicit requests and free choice separately.
- [x] Compare ordinary calls, free choice and a requested program against both
  backend conversation loops on a disposable workflow with two local models.
  [Results and limitations](main-agent-capability-trials.md#code-mode-in-the-conversation-loop)
- [x] Compare first-call read discovery on two additional histories and
  replay generated audio on both backends with Gemma and Qwen. Record
  failures separately from [correct first answers](main-agent-capability-trials.md#discovering-reads-through-skills).
- [ ] Repeat the [Phase 2 comparison](#phase-2--give-the-model-control-over-working-context)
  on unfamiliar data in both signed-in products. Verify the first spoken
  answer, the source records, unchanged grants and the two existing tools.

- [x] Compare the four December 30 revisions and identify missing behavior and intentional differences.
- [x] Recheck the six earlier tests after replication. Both backends passed all six.
  [Results and additional controls](main-agent-capability-trials.md#replication-results-after-the-review)
- [x] Verify UTC handling and one dispatch across two SQLite workers. Keep distinct
  inputs, owners, goals and device actions separate. Leave a paused goal untouched
  and allow unrelated due work to run.
- [x] Check late failure, both attempts, both schedule IDs and access boundaries.
  Keep the two fixture results under 10,000 characters and distinguish a shortened
  payload from another page of events.
- [x] Verify stored A2A event sequences and recovery from a memory lookup failure
  without logging the synthetic private value.
- [x] Show the bundled page hint only on the matching surface with the required
  grants. Omit it on catalog-only requests.
- [x] Compare one long history on both backends with Gemma 4 26B and Qwen 3.8 27B.
  Record first attempts, repeats, calls, tokens and decoded speech.
  [Results and failures](main-agent-capability-trials.md#local-investigation-by-voice-and-text)
- [x] Compare spoken and typed inputs, repeat the recorded investigation and check
  guide selection, direct answers and timestamp readback on both backends.
  [Results and remaining evidence gap](main-agent-capability-trials.md#voice-request-order-and-playback)
- [x] Reproduce linked-run visibility with two owners and restrict each related
  record to its authorized readers. Keep visible retry evidence in large
  replies. [Access and evidence tests](main-agent-capability-trials.md#choosing-evidence-for-a-run-investigation)
- [x] Match the four evidence subsets across both products for separate launches,
  a task retry and an unavailable second record. Score failure and launch
  evidence independently. [Replay instructions](../evals/README.md#investigate-a-recorded-run)
- [x] Compare direct Ollama and Agency on the same partial and sufficient records
  with both models. [Results and limits](main-agent-capability-trials.md#choosing-evidence-for-a-run-investigation)
- [x] Remove the two automatic false passes. A scoped list alone cannot verify
  another launch. Both restricted Qwen responses went to review. Check access,
  evidence, answer and speech separately. [Recorded results](main-agent-capability-trials.md#access-limited-run-history-and-spoken-times)
- [x] Apply combined filters and count readable runs toward the list limit.
  Verify that a new private run cannot displace the latest visible run.
- [ ] Resolve Gemma's missed comparisons and Qwen's timestamp interpretation.
  Preserve direct answers when the visible data is enough. Recheck the same
  facts by voice and text on different histories.
- [x] Switch from live input to a recorded correction and back on both backends
  with both models. All four conversations kept the corrected gate and asked
  for the missing date. [Trial and playback transcripts](main-agent-capability-trials.md#correcting-a-trip-across-voice-modes)
- [ ] Check the spoken time and gate on the owner's equipment. Two recognizers
  merged them on the same Gemma recording. Include a decimal as a control.
  Measure first audible sound after a cold load and on a warm follow-up.
- [ ] Repeat on fresh histories in both clients. Require a supported answer or a
  specific missing fact. A promise to investigate leaves the task open. Check
  exact values, distinct triggers, units and audible times against the records.
- [ ] For each shared change, record the source and destination revisions, affected contract,
  test or receipt on each pair, and any remaining difference in the [trial record](main-agent-capability-trials.md#december-30-repository-review).
  Mark an unaffected layer with a reason. Keep unresolved differences open.
- [x] Replicate guide selection, excerpts, spoken budgets, numeric speech preparation,
  cutoff metadata, replay fixtures and runners. Run the same 13 methods on each backend.
- [x] Check partial replies using simulated provider stops on both pairs. Keep the saved
  text, label it on reopening and warn on speech playback. Reject a partial tool proposal
  before review. Preserve usage and evidence on a failed workflow without rerunning a tool.
- [x] Compare both models on both backends. Check 44 matched transcript pairs, eight
  low-budget replies and 24 synthesized voice turns. Record incorrect answers separately
  from provider stops. [Results](main-agent-capability-trials.md#matched-ollama-and-speech-trials)
- [x] Trigger real length stops on both voice transports. Transcribe the warning and
  compare the partial text before and after the speech change. Test a report cutoff
  after an approved read. Inspect both workflow statuses and the retained evidence.
- [x] Replay the same spoken correction during startup with both models on both
  backends. Confirm one cancellation and one replacement. With no independent
  confirmation, verify the review stays pending and the disputed audio starts no work.
  [Startup results](main-agent-capability-trials.md#voice-corrections-during-recognizer-startup)
- [x] Run standalone Stop and a lost receipt with a brief outage on each backend
  with both models. [Companion results](main-agent-capability-trials.md#companion-reconnect-and-spoken-stop)
- [ ] Repeat the follow-up after reconnect with idle and warm models. Keep the same
  deadline and record failures alongside successful retries.
- [ ] Repeat with real microphones and new requests. Time a standalone Stop separately
  from a spoken correction. Check for duplicate proposals before the report and
  retries after it. Test advice and lookups with native reasoning enabled.
- [x] Compare [Observatory and Workflows](main-agent-capability-trials.md#signed-in-assistant-windows)
  on cold and preloaded servers in both products. Preserve the failed attempts.
- [ ] Verify retained search text, tiling, narrow layout and return to Assistant
  consistently. Reproduce the Agency timeout during workflow search.
- [ ] Start each release build cold. Repeat the window checks and then issue
  a spoken navigation request. Confirm the requested page is visible and stays
  open. Record any reload, the model calls, the action receipt and what was heard.
- [ ] Exercise both signed-in clients through their own APIs. Check a visible page after a
  selection change, one eligible spoken decision and its card, an expired decision, Stop,
  replay and reconnection. Verify one decision and at most one execution per approved turn.
- [ ] Upgrade a disposable database through the chat and desk-task migrations. Check isolation
  between users, task permissions, the saved workflow on rerun, one current monitor review
  and scoped delivery receipts. Simulate a partial delivery without sending a real message.
  Check browser cleanup after a failed launch. Test recovery from a pre-upgrade snapshot.
- [x] Compare the two graph commits and run all eight changed test files on both
  clients. [Revision and test details](main-agent-capability-trials.md#four-repository-checkpoint)
- [ ] In both clients, pin an activity, follow its input to the original run and
  task, then replay it. Check the event and run IDs and confirm zero new executions.
  Test an explicit rerun separately against the saved workflow.
- [ ] Compare [live office activity](main-agent-capability-trials.md#frontend-changes-during-verification)
  with its replay and building-use data on both products.
- [ ] Retain each product’s branding, setup paths, handbook routes, Observatory features
  and licensed asset inventory. Check Basic, Intermediate and Advanced with the same
  permissions. Keep private assets, credentials and personal recordings out of shared changes.
- [ ] Record separate owner sign-off for each pair with build IDs, device, model, what was
  heard, action receipts and unresolved issues. A failed check blocks that shared change.
  Preserve the last verified pair for rollback.

### Earlier assistant trials

The [December 26 comparison](../evals/guide-accuracy.md) covered 58 transcript turns
across Gemma 4 26B and Qwen 3.8 27B. Each used one model call and no tools.
That measures efficiency. The open cases below still require a correct answer.

| Check | Verified in the replay | Still open |
| --- | --- | --- |
| Exact values | Both returned 150 DPI and `slide-01.jpg` for 12 slides in 3/3 runs each. | Gemma gave `slide-99.jpg` for the first image of a 99-page deck in 3/3 runs. Its explanation for 12 slides also confused the applicable range. |
| Completion and format | Both completed the workbook answer at 280 tokens. | Qwen cut off at 160 tokens and missed some requested word counts. Both models sometimes added text to names-only replies. |
| Speech | Each model passed 6/6 synthesized audio checks across uploads and paired WebSockets. | The owner still needs to hear the reply and verify wake, interruption, Stop and reconnect on real devices. |

The earlier
[local voice and delegation trials](../evals/voice-file-coverage.md),
[idle wake trials](../evals/companion-standby.md#waking-after-model-expiry),
[hands-free browser corrections](../evals/delegated-corrections.md#final-check-before-manual-verification) and
[two-source voice trials](../evals/voice-notices.md) used
recorded inputs. Physical playback and owner sign-off remain open.

The main agent should solve unfamiliar everyday requests in ordinary language, including those
that combine a correction, local evidence and a public source. The owner should not need
to know a skill name or choose a tool. Prefer the model's own reasoning when sufficient.
For recurring errors, first check what evidence reached the model, then test concise
guidance in an existing skill. Keep a change only if it helps new requests without
weakening consent, source accuracy or exact replies. Propose new execution capability
only for a demonstrated access or action gap.

Give your main agent room to choose its own methods. Minimize total tokens per successful task while preserving
native reasoning, format fidelity, authorized access, recovery, voice responsiveness and Stop. A smaller
first request can still cost more if it forces extra calls. Compare full journeys on each local model.
[Working context](agent-harness.md#working-context-in-local-ollama-chat) ·
[Repeat the comparison](../evals/README.md#local-ollama-harness-comparison) ·
[Trial results](main-agent-capability-trials.md#measuring-standing-guidance-and-working-context-2026-12-14)

### Phase 1 — Reduce recurring overhead

- [x] Measure instructions, user and assistant history, tool schemas, results and control messages on direct chat calls.
- [x] Audit recurring guidance and task-specific repairs. Trim redundant advice while retaining runtime facts.
- [x] Compare direct Ollama, the pre-change Agency snapshot and the candidate on matched tasks. Compare
  tool journeys between Agency versions with the same grants. Include exact answers, creative work,
  coding, quoted control text, discovery and reviewed local execution. Record input, output, calls and time.
- [x] Check that every granted operation remains discoverable and denied operations stay unavailable.
- [ ] Repeat the exact-format cases and unfamiliar tasks across models before changing deployed profiles.
  Include real paired voice and review latency. Track exact format separately from a correct answer with extra text.

### Phase 2 — Give the model control over working context

- [x] Verify the [ordinary workflow graph](agent-harness.md#reading-capabilities-in-an-ordinary-workflow)
  in both products with automated tests. Check task overrides, grouped tools,
  guidance, Code Mode eligibility, approval labels and removal of a grant.
- [ ] In each running UI, inspect a multi-agent workflow and compare the
  displayed groups with a run's tool assignments and approval receipts.
  Check that an agent with fewer tools shows only its own capabilities.
- [x] Run the [workflow discovery comparison](main-agent-capability-trials.md#workflow-discovery-and-code-mode)
  on both backends with local Gemma and Qwen. Include failed programs, scope
  denials and correct answers obtained through ordinary reads.
- [x] Separate skill selection from the operation description on unseen
  tasks. Compare voluntary code use and cost per verified result with
  fixed wording. [Results](main-agent-capability-trials.md#comparing-read-descriptions)
- [x] Check scope decisions on the same proposals and first spoken claims
  on the same evidence. [Results](main-agent-capability-trials.md#calculating-the-result-in-code-mode)
- [x] Verify voluntary calculation without a supplied program, including
  the cost of writing it and the first decoded answer. [Results](main-agent-capability-trials.md#writing-a-program-without-a-supplied-operation)
- [x] Check storage reads and exact detail receipts on both products.
  [Single-run results](main-agent-capability-trials.md#checking-a-single-run)
- [x] Compare the same voice inputs against corrected transcripts and
  check individual numbers and labels through streamed and saved replies.
  [Trial records](main-agent-capability-trials.md#separating-voice-input-from-the-read-decision)
- [x] Recover from a declined program in the original voice turn with
  separately reviewed, exact reads. [Recovery evidence](main-agent-capability-trials.md#recovery-after-a-declined-program)
- [ ] Resolve missing single-run answers, unnecessary refusals and misheard
  terms without losing identifiers or units. [Next checks](#where-to-resume)
- [x] Implement [short Python helpers](agent-harness.md#temporary-programs-in-code-mode)
  for execution history inside `agency_capability`. Allow discovery through
  a trusted skill, a named read, a search result or a successful read.
  Check grant revocation, failed program repair, incomplete lists,
  source receipts and replay without raw event logs.

- [x] Exercise both local models in paired upload and live WebSocket tests.
  Save first-answer correctness separately from playback. A transcribed
  reply with the wrong run ID leaves spoken acceptance open.
- [x] Separate recognition from calculation using generated speech,
  the saved transcript and visible records. Compare two local recognizers
  without changing the deployed profile. [Results](main-agent-capability-trials.md#discovering-reads-through-skills)
- [x] Check that empty columns and inactive clocks do not crowd out short
  records. Compare the list limit, event cursor, stored source and model
  excerpt on both backends. [Trial results](main-agent-capability-trials.md#run-and-event-receipts-in-voice-chat)
- [x] Measure ordinary and voluntary text follow-ups, then repeat a change
  of selection with generated live audio. Keep the first answer and the
  revised answer separate. Record each turn's evidence reads and costs.
- [x] Count the [existing operations](../evals/code-mode.md#coverage-of-the-existing-catalog)
  and verify the [scoped example](tools.md#combining-operations-without-adding-a-tool)
  against both backends with a partial list and a private record.
- [x] Replay a corrected transcript and change the calculation on the same
  records. Separate direct Ollama with evidence supplied, ordinary calls,
  free choice and requested programs. [Outcomes and failed attempts](main-agent-capability-trials.md#changing-the-calculation-in-code-mode)
- [x] Test a [repair based on one earlier read](main-agent-capability-trials.md#recovering-from-a-program-with-no-source)
  on both models. Verify missing receipts, revoked access, partial pages,
  repeated reads and cost. Keep the unsuccessful hint out of normal chat.
- [x] Replay [explicit calls with no parameters](main-agent-capability-trials.md#when-an-explicit-read-has-no-inputs)
  in both backends. Check rejected writes, invalid filters, catalog-only
  requests and the missing-worker fallback on Windows.
- [x] Compare ordinary calls and free choice on a spoken calculation with
  a real zero, then request the exact spelling in the same conversation.
  Report the first spoken claim separately from any later spelling.
- [ ] Repeat the spelling check with natural speech, a changed record
  and two similar IDs. Verify the assistant can report ambiguity and
  confirm a corrected ID without repeating the original operation.
- [ ] Recheck Windows worker availability under the owner's application
  policy and run native macOS tests. Verify ordinary fallback where a
  worker cannot start. The current worker evidence is from Linux containers.
- [ ] Establish a baseline on unseen tasks using ordinary calls, batching,
  compact receipts and local terminal scripts where applicable. Include a
  direct answer, one lookup, a dependent set of reads and a catalog-only request.
- [ ] Let the model write and revise a temporary helper for a new combination
  of authorized reads. Reuse existing results. Verify outputs against the
  source records, including an incomplete list and an ambiguous match.
  Test both explicit returns and bounded printed results.
- [ ] Compare immediate discovery with discovery after an observation reveals
  more work. Generate signatures from the caller's actual grants on demand.
  Hold the standing prompt and two-tool surface steady. Test a natural voice
  request and a text equivalent on Gemma 26B and Qwen 27B. Keep the
  [explicitly directed trial](../evals/code-mode.md#phase-2-experiment)
  separate from the model's own decisions.
- [ ] Change the input format or selection halfway through a task. Check that
  the model can adapt its helper, verify the corrected result and finish
  without changing the original operation, installing a tool or repeating a
  completed action. Check an empty result, a worker failure and an exhausted budget.

- [ ] Resolve the [incomplete investigation](main-agent-capability-trials.md#choosing-evidence-for-a-run-investigation)
  on fresh histories. [Three recorded histories](main-agent-capability-trials.md#access-limited-run-history-and-spoken-times)
  show why an event log alone cannot explain another run. Compare cold and
  warm trials against the text control.
  Track provider load time separately from inference, especially when other
  local models are active.
  Distinguish a retry from an independent trigger. Verify that inspecting a run
  leaves its execution count unchanged. Keep the full receipt available on demand.

- [x] Expose the remaining tool rounds and estimated context space without paying for a separate model call.
- [x] Let the model keep working notes and resume from retained terminal evidence without promoting notes to durable memory.
- [x] Let it retrieve selected portions of earlier terminal results and compact its working view. Keep original receipts
  and user requests intact. Never retrieve outside the active conversation's available evidence.
- [x] Measure repeat transmission, retrieval cost, exact middle-of-result recall and follow-up accuracy.
  Verify isolation, approval continuity and Stop.
- [x] Test two sources with the same lookup key and note continuity through a second pending tool
  review. Measure input cost for full replay and successive pages on the same ledger.
  [Review and paging trial](main-agent-capability-trials.md#keeping-two-reviewed-reports-separate-2026-12-14)
- [x] Check an ambiguous reference on live 27B. It distinguished both schedules and used a saved
  excerpt to resolve a clarification without another command.
- [x] Compare direct Ollama, earlier Agency and the revised working context on 9B and 27B across
  three report sizes. Include follow-ups without a lookup key.
  [Report comparison](main-agent-capability-trials.md#comparing-saved-reports-across-sizes-and-models-2026-12-14)
- [x] Retest 27B's single-source answers with reasoning off. Check both sources, a named clarification
  and a switch to the other source on synthetic schedules and a new spoken packing task.
  [Source selection trial](main-agent-capability-trials.md#distinguishing-sources-in-typed-and-spoken-follow-ups-2026-12-14)
- [x] List all exceptions in a named 180-row report above 4,096 characters after file removal.
  [Overview cost and outcome](main-agent-capability-trials.md#overview-of-a-named-report)
- [x] Compare 4,096-token overview and lookup tasks with two 180-row schedules. Keep complete
  evidence for repeating lines and check that automatic compaction preserves the originating
  request and receipt when switching back to the first source by voice.
  [Small-window and voice trial](main-agent-capability-trials.md#retaining-reviewed-sources-in-a-4096-token-window-2026-12-14)
- [x] Compare irregular 180-row reports with overlapping names, scattered matches, an unrelated
  question and a clarification on direct Ollama and both versions of Agency. Check the same
  working view through paired voice. [Dispatch and packing trials](main-agent-capability-trials.md#finding-scattered-rows-in-irregular-reports-2026-12-14)
- [x] Improve 9B's exact first-read answers while keeping the full source and approval evidence.
  Compare six independent value requests and six varied formats with direct Ollama and earlier
  Agency. [First-read and room trials](main-agent-capability-trials.md#answering-from-the-first-reviewed-read-2026-12-14)
- [x] Repeat multi-line and arithmetic requests on unfamiliar reports. Score correct facts and
  requested presentation separately. Check the complete answer for contradictions.
  [Six new report tasks](main-agent-capability-trials.md#reading-two-fields-and-calculating-totals-2026-12-14)
- [ ] Close the 9B arithmetic gap on new quantities and verify complete equations on both models.
  Compare verified calculation with model-only reasoning. Count extra reviews and tokens per
  successful task. Include a spoken answer and a correction. Keep tool choice open.
  - [x] Compare six fresh reports with direct Ollama, ordinary reviewed reads and explicit
    requests to verify in the terminal. Inspect both receipts and the complete answer.
    [Equation comparison](main-agent-capability-trials.md#checking-calculations-after-a-reviewed-read-2026-12-14)
  - [x] Test a live correction before approval and a recorded change of date after removing
    the file. Check matching playback samples, stale approvals, replay and the execution count.
  - [x] Verify a spoken calculation on both models with a separate approved command.
    27B also verified the corrected date using the saved source. Check playback and
    execution counts in the [paired trial](main-agent-capability-trials.md#spoken-change-of-dinner-date).
  - [x] Compare 9B native reasoning on spoken totals, with and without requested
    verification. Confirm changed quantities on both paths and check saved replies,
    audio, approvals and token cost. [Paired comparison](main-agent-capability-trials.md#native-reasoning-on-corrected-voice-requests-2026-12-14)
  - [ ] Repeat on a different spoken task with natural speech. Assess reasoning cost
    against the voice deadline and recovery from a capped or interrupted response
    before changing installed defaults.
  - [x] Identify a source of recurring Ollama HTTP 400s in the installed review queue.
    Test that rejected chat requests wait for manual retry, transient failures still back
    off automatically and no error body enters the review record.
  - [x] Reproduce oversized review requests on both local models. Confirm the installed
    retry behavior and test bounded evidence, citations and learning on synthetic runs.
    [Workflow review comparison](main-agent-capability-trials.md#keeping-workflow-reviews-within-local-context-2026-12-14)
  - [x] Verify the evidence budget on a newly captured installed run. Replay the December 24
    failure from a read-only database session with both local models. Check supplied citations,
    runner truncation and the block on learning from sampled evidence.
    [Review budgets and measured cost](../evals/workflow-review-evidence.md)
  - [x] Compare separate and grouped monitor reviews. Preserve complete evidence from each
    included alert, the terminal review, different scopes, retries and active leases. Test
    a completed workflow where only an earlier observation proves the result wrong.
  - [ ] Compare the next live bursts of monitor findings with the replay. Count overlapping
    jobs, partial diagnoses and interruptions during voice use.
  - [x] Reconstruct the original oversized browser results. Include active tool schemas in
    context estimates, keep tool calls paired with errors and retain a usable source link
    under pressure. [Browser evidence replay](../evals/browser-evidence.md)
  - [ ] Check a subsequent live research execution for repeated opens and actual prompt
    usage. Verify recovery after four redundant rounds, accessible alternate sources and
    a briefing grounded in opened pages. Keep delivery out of the replay.
  - [x] Compare quiet and concurrent voice latency with the same resident model and runner
    options. [Voice load comparison](main-agent-capability-trials.md#comparing-idle-gpus-and-spoken-approvals-2026-12-14)
- [ ] Retest opening words and similar-sounding nouns with natural speech. Listen to the two
  room clips without reading their labels. Compare what a person hears with both recognizers
  before changing deployed profiles.

### Phase 3 — Expand skills on demand

- [ ] Take a successful temporary helper from Phase 2. Change the data shape
  and ask for a different result in a fresh conversation. Compare rebuilding
  the helper with retrieving a reviewed, parameterized method from an existing
  skill. Verify that the agent can edit or discard its copy without changing
  the shared version. Check a near miss, a narrower grant and rollback.
- [ ] Compare a short, on-demand `SKILL.md` excerpt with no guide on new tasks.
  Verify that the agent can change its approach when a procedure no longer fits.
  Measure voluntary use, success and overhead on simple turns.

- [x] Test automatic excerpts from long, pinned Markdown guides with examples, overlapping
  titles and ordinary requests that need no guide. Preserve the 4,800-character budget,
  source evidence, existing grants and full lookup. [December 26 trials](../evals/pinned-guides.md)
- [x] Compare filename accuracy, completion limits and unintended actions with both
  local models at the same budgets. [Exact values and reply budgets](../evals/guide-accuracy.md)
- [ ] Verify that the spoken response, any exact filenames and the review history agree
  with the evidence on the owner's device. Keep discrepancies open for the next comparison.
- [x] Compare [section retrieval](../evals/skill-sections.md), [catalog reuse](../evals/evidence-reuse.md)
  and [restoration across approvals](../evals/approval-evidence.md) on Gemma 26B and Qwen 27B.
- [x] Distinguish catalog addresses from paths and URLs without following literal quotes or changing
  grants. [Resource discovery](../evals/resource-discovery.md)
- [x] Test guide edits separately from changes to how the runtime shows results. Retain the
  simpler approach when accuracy is comparable. [Source attribution](../evals/source-attribution.md)

- [x] Discover relevant reviewed skills through capability search. Keep the automatic trigger path and
  return matching titles on keyword searches. Verify a paraphrase, a near miss and an overriding project
  instruction on local 27B. [Trial](main-agent-capability-trials.md#finding-a-reviewed-procedure-by-task-2026-12-14)
- [x] Load a selected procedure and a linked bundled Markdown reference separately. Recheck scope,
  approval and version. Verify unchanged tool schemas and grants, denied paths and exact operation names.
- [ ] Repeat on smaller models and paired hardware. Check exact spoken names with a human listener,
  compare task success per token and retest the GPU runner after idle periods.
  - [x] Run the paraphrase through paired WebSocket audio and an owner recording upload. Check the
    stored text, original audio and spelling replay separately. Both tasks loaded the right skill.
    The first streamed answer still failed exact recognition.
    [Paired replay trial](main-agent-capability-trials.md#spelling-a-saved-voice-reply-2026-12-14)
  - [x] Recover the failed 27B near miss with one retry using unchanged model settings. Score the
    six cases again, including first-pass speech. All six text answers passed and one spoken name missed.
    [Local retry trial](main-agent-capability-trials.md#recovering-local-ollama-after-a-cuda-failure-2026-12-14)
  - [x] Compare title-only discovery with returning verified steps for one clear title match on 9B
    and 27B. Score answer, source use, ordinary speech and spelling separately. Keep ambiguous
    results as titles and reject withdrawn steps.
    [Two-model skill trial](main-agent-capability-trials.md#reading-a-reviewed-skill-in-one-search-2026-12-14)
  - [ ] Check unfamiliar titles and project conflicts. On 9B the correct project answer masked a
    skipped skill. Recheck exact spoken names against fixed recordings and a human listener.
- [ ] Review a community package with dependencies. Identify missing references, licenses, scripts and
  executables. Verify that import alone cannot install dependencies, run code or activate a procedure.
- [ ] Follow the [reuse decision](jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool)
  on a one-off helper, a repeated procedure, a recurring job and a missing
  operation. Test a revision of an existing tool before adding a similar one.
  Verify that Markdown and temporary code cannot widen grants.

### Phase 4 — Sustain progress and recover

- [x] [Test required receipts](../evals/README.md#delegated-read-and-failure-routes)
  in native workflows. Verify explicit failures and skipped approvals cannot
  substantiate a claim. Check the success and failure routes with a reporter
  that has no tools.
- [x] [Remove duplicate tool requirements](main-agent-capability-trials.md#one-copy-of-each-tool-requirement)
  from the model input. Verify one read on success and a successful
  second attempt after a transient failure. Keep a deliberate reread
  available and retain source validation and the original grants.
- [ ] Reduce repeated calls on persistent failures without losing
  recovery or masking diagnostics. Verify that an unavailable source
  is explained without inferring that the underlying event failed.

- [ ] Exercise a workflow that delegates a question to the Main Agent and a
  worker with a narrower grant. Check that the caller receives a scoped answer,
  source references and any gaps. Denied data must stay outside the program.
- [ ] Verify Stop, revoked access, partial reads and reconnect during a program.
  Check one receipt per underlying operation, no duplicate effects on replay
  and normal review for any follow-up action. Test a declined proposal and
  recovery through ordinary calls. [Execution boundaries](../evals/code-mode.md#execution-boundaries)

- [x] Compare automatic folder listing with one model-led recovery attempt after a missing
  utility. Check a named source, a permitted search, two possible files, a lookup alone,
  rejection and Stop. [Paired voice recovery](main-agent-capability-trials.md#choosing-a-fallback-after-a-missing-utility-2026-12-14)
- [x] Score both filenames in the actual spoken question. Compare a named answer and an
  ordinal answer during playback after an unfamiliar program check. Record missed selections,
  echo, asides, replay, the selected receipt and the spoken result.
  [Choosing during playback](main-agent-capability-trials.md#choosing-a-file-while-the-assistant-speaks-2026-12-21)
- [x] Reduce missed selections across speakers. Replay the “Friday” / “private” recordings
  and standalone Stop together. Reject any change that recovers a choice by losing Stop.
  Repeat the interruption suite on 9B and verify that the requested lookup comes first.
  [Recognition and paired trials](main-agent-capability-trials.md#rechecking-a-short-answer-during-playback-2026-12-21)
- [x] Improve short selection handling when someone names another listener or says an option
  outside the list. Keep “Sarah, Friday, please” and “the private one, please” as 9B
  regression cases. Include the actual spoken questions as well as the filename list
  on both models. Check that an intentional choice and a request to repeat still work.
  [Short answers during playback](main-agent-capability-trials.md#checking-spoken-answers-against-the-question-2026-12-21)
- [ ] Repeat with free-form answers and unrelated requests on both models. Keep the shopping
  list name and the request about bags in the car as regressions. Measure CPU latency on
  longer questions under load and repeat using a real microphone.
- [x] Mix a second voice over the actual question. Keep playback running if the two
  recognition passes disagree on a possible addressee before the same option. Check
  desktop preview and paired commit, including history and model calls.
  [A disputed name during playback](main-agent-capability-trials.md#a-disputed-name-during-playback-2026-12-21)
- [x] Recover “Stop” and “the second one” with the alternate speaker over playback.
  Repeat both voices, including “Top,” a bystander's name, and the named Stop.
  Do not treat a possible name alone as a cancellation.
  [Short speech over playback](main-agent-capability-trials.md#short-speech-over-playback-2026-12-21)
- [x] Repeat longer overlapping requests using the same saved backgrounds. Score
  “the first one, please” and “tomato soup” independently of whether a turn started.
  Keep statements, similar names and requests to another listener as controls.
  [Rechecking directed requests](main-agent-capability-trials.md#rechecking-directed-requests-2026-12-21)
- [x] Recover the alternate synthetic speaker's “the first one, please” over streamed
  and file playback. Keep “the first one's clean” out of history. Reverse the order,
  check the selected file and listen for the destination with a separate recognizer.
  [Selection trials](main-agent-capability-trials.md#selecting-a-plan-during-file-playback-2026-12-21)
- [ ] Recheck “sixteen instead of sixty,” “save the address” and
  “most recent meeting.” Verify both the action and its arguments. Include real
  human speech before selecting a different recognizer or changing retry limits.
- [x] On 27B, verify that the requested program check precedes the directory listing in
  the ambiguous picnic trial without scripting the first probe. Score equivalent checks
  separately from literal command fidelity.
  [Prerequisites and spoken choices](main-agent-capability-trials.md#prerequisites-and-spoken-choices-2026-12-21)
- [x] Repeat ambiguous requests with several folder layouts. Count a proposal to open
  both plans before the user chooses as a failure even when review prevents the read.
  Reverse the order in which options are spoken and verify the selected file by receipt.
  [Six paired choices on 27B](main-agent-capability-trials.md#choosing-by-spoken-order-after-a-missing-program-2026-12-21)
- [ ] Repeat on unfamiliar programs and natural speech. Have a listener identify both choices
  in an ambiguous filename question without looking at the transcript.
- [x] On 9B, distinguish searching Agency's catalog from checking whether a program exists
  on the local machine. Recheck the two folder cases and score a valid composite status check
  separately from an omitted lookup. Preserve the command review boundary.
  Verify a successful Python lookup skips the fallback read and speaks the requested word.
  [Program lookup comparison](main-agent-capability-trials.md#checking-installed-programs-from-voice-2026-12-14)
- [x] Retain a pending conditional read across directory listings. Repeat the search in fresh
  voice conversations, test an unsupported answer twice, preserve a clarification between two
  plans and verify the final receipt, spoken answer, rejection and Stop on both Ollama models.
  [Final paired results](main-agent-capability-trials.md#final-paired-results-with-the-listing-check)
- [ ] Verify predictable first audio after a CUDA failure and after a change of local model.
  Measure recovery, time waiting for the runner and actual inference separately. Include both a
  simple voice reply and a reviewed request before treating a CPU fallback as usable for voice.
  - [x] Preserve an already loaded local GPU backup during speech capture. Recheck placement
    before sending the request and keep both reviews on the selected model for that turn.
    Verify ordinary typed work and idle standby can still use the primary.
  - [x] Check for a model replacement between capture and dispatch, including after the
    preparation cooldown expires. Test one placement query for multiple configured backups,
    the primary returning, an unavailable listing and Stop during the check.
    [Placement trial](main-agent-capability-trials.md#rechecking-ollama-after-recognition-2026-12-14)
  - [x] Repeat during sustained competing inference. Measure any load after selection,
    time before acknowledgment, accuracy and the number of verified tool executions.
    [Idle and competing requests](main-agent-capability-trials.md#comparing-idle-gpus-and-spoken-approvals-2026-12-14)
  - [x] Check when a recent deferral expires during recognition. Require a live placement
    check and the same verified runner on both approval continuations.
    [Consecutive voice requests](main-agent-capability-trials.md#checking-model-selection-across-two-voice-requests)
  - [x] Reduce waiting during a long competing generation. Compare the same reviewed
    request under background work managed by Agency and an independent Ollama client.
    Preserve both approvals, cancellation, terminal receipts and final answer accuracy.
    [Voice priority after approval](main-agent-capability-trials.md#voice-priority-after-approval-2026-12-20)
  - [x] Measure discarded background tokens and time to finish a scheduled job across
    multiple spoken turns. Check for repeated restarts and starvation during rapid reviews.
    [Interruptions across three turns](main-agent-capability-trials.md#scheduled-work-across-three-voice-turns-2026-12-20)
  - [ ] Repeat the idle and load checks over a longer session with the everyday model order
    on both installed CUDA libraries. Include the 27B primary before choosing a default.
  - [x] Compare a warm backup, an injected primary failure and real backup CUDA errors on
    both requests. Verify the command receipts, answer and transcription of the first reply.
    [Runner switch trials](main-agent-capability-trials.md#keeping-a-ready-voice-model-through-review-2026-12-14)
  - [x] Repeat both cases on real CUDA failures with unchanged placement before CPU recovery.
    Verify a summary retry reuses the receipts, timeouts and Stop prevent further attempts,
    and the prepared acknowledgment stays scoped to an authorized device.
    [Voice recovery and acknowledgment](main-agent-capability-trials.md#voice-recovery-and-acknowledgment-2026-12-14)
  - [x] Measure the cost of starting Jarvis Piper independently of Ollama. Compare standby
    with per-request startup for first PCM, file downloads, rapid replay and reviewed voice
    recovery. Check sample identity, concurrent requests, interruption and shutdown.
    [Piper timing trial](main-agent-capability-trials.md#preparing-piper-before-the-reply-2026-12-14)
  - [x] Check rapid overlapping playback on the same hardware while another model loads.
    Account for recognition, runner preparation and speech generation separately. Confirm
    that standby memory and repeated rendering stay within the host's available resources.
    [Concurrent Piper trial](main-agent-capability-trials.md#preparing-four-public-phrases)
  - [x] Trace a competing model load and measure actual browser audio separately from
    response headers. Check a single delayed update, a result arriving during the update,
    a fast reply and a reviewed correction with both Gemma 26B and Qwen 27B. Verify
    screen-off Android emulator playback with and without the update.
    [Runner timing and voice feedback](../evals/companion-standby.md#first-speech-after-a-model-switch)
  - [ ] Check first audible feedback, interruption and final playback on a physical device.
    Keep timing cold starts and repeated failures. Even after a successful GPU retry the
    final reply took about 18–23 seconds. Check other models and workloads before deployment.
  - [x] Check overlapping speech on local Ollama. Keep audio playing until a decision, reject echo
    and side talk, and check that ignored recordings do not appear in conversation history.
    [Overlap trials](main-agent-capability-trials.md#listening-while-speaking-2026-12-21)
  - [x] Compare human Stop recordings and unrelated words from the same speakers across desktop
    preview and paired commits. Verify that a silent overlap leaves playback and history alone.
    Check a choice after a long reply whose question falls beyond the first 600 characters.
    [Human speech and longer replies](main-agent-capability-trials.md#human-speech-and-longer-replies-2026-12-21)
  - [x] Recover the four missed Stops in the second speaker group with playback mixed in.
    Replay the same files and a fresh group. Reject changes that interrupt on unrelated speech,
    a similar word or a command addressed to another person.
    [Using the streamed reply to reduce echo](main-agent-capability-trials.md#using-the-streamed-reply-to-reduce-echo-2026-12-21)
  - [ ] Repeat on actual output devices. Test a short correction near the beginning and end of
    a long reply, room reflections, Bluetooth delay, manual replay, side conversations and a
    deliberate Stop of active work. Measure audible cutoff and check the intended task.
  - [x] Repeat longer directed requests with both voices against identical playback. Track the
    detected address, decision, transcript, saved answer and spoken result separately. Include
    the alternate speaker's missed request and the “to madele soup” transcription.
    [Matched requests and asides](main-agent-capability-trials.md#longer-requests-and-side-conversations-2026-12-21)
  - [x] Recover the missed “recent meeting” request from the alternate voice. Preserve the
    ordinary speaker's correct answer and all six ignored asides. Repeat with new phrases
    and human voices. Check the saved words and audio before counting a successful interruption.
    [Address recovery and human dictation](main-agent-capability-trials.md#recovering-a-missed-address-2026-12-21)
  - [ ] Resolve the remaining spoken readback differences for human dictation. Verify each
    reply against the reference text with a listener and both local recognizers. Then repeat
    with natural human wake phrases and speech directed to another person.
  - [x] Reduce the roughly six-second desktop decision time for a recovered address.
    Compare identical inputs, preserve the fast path for Stop and ignore side speech.
    Repeat with a second preview during the address check and two groups of human speakers.
    [Simultaneous preview measurements](main-agent-capability-trials.md#listening-during-a-second-recognition-pass-2026-12-21)
  - [x] Stall a local decision until the production deadline expires. Verify that a second
    microphone can quiet playback meanwhile, the aside is ignored and a new question can
    get a recording ID without creating an extra turn.
    [Concurrent timeout trial](main-agent-capability-trials.md#distinguishing-a-named-listener-from-a-task-subject-2026-12-21)
  - [x] Repeat simultaneous previews across an isolated local worker exit and restart.
    Confirm that the aside cannot trigger a retry, Stop bypasses inference, and a
    question can be screened both during the outage and after recovery.
    [Worker restart trial](main-agent-capability-trials.md#simultaneous-speech-across-a-worker-restart-2026-12-21)
  - [ ] Measure audible Stop latency on real devices and whether simultaneous speech
    delays the user's next correction. Include a worker restart under load.
  - [x] Check the desktop multipart upload separately from the paired socket. Preserve the
    screened words through upload and retry. Reject reuse for changed audio, another
    conversation or an expired ID. Verify saved and spoken answers with both synthetic voices.
    [Desktop upload trial](main-agent-capability-trials.md#desktop-interruptions-through-upload-2026-12-21)
  - [x] Reproduce the missing automatic backup during an accepted interruption. Check local
    inventory, keep the request unchanged, avoid switching after partial speech and retry
    a reviewed turn during managed work using the everyday settings.
    [Local recovery trial](main-agent-capability-trials.md#recovering-an-interrupted-local-runner-2026-12-21)
  - [x] Deliver the final answer while the microphone is already recording. Verify that the
    answer plays once, continues through an aside, and stops on a deliberate interruption.
    Check speech beginning on the last syllable and delayed decisions after the turn finishes.
    [Chromium and screen-off Android trials](main-agent-capability-trials.md#answers-arriving-during-speech-2026-12-21)
  - [x] While a terminal review is pending, distinguish Stop addressed to someone else, quiet,
    and a correction addressed to the configured assistant. Retry the recording, check the
    replacement receipt and verify both spoken answers with only one command execution.
    [Pending review trial](main-agent-capability-trials.md#addressing-the-assistant-during-a-terminal-review-2026-12-21)
  - [x] Repeat with mixed audio on the daily 27B. Measure recognition plus decision time
    on desktop and paired commits, including the first preview. Check history and verify
    the spoken response after an intentional interruption.
    [27B interruption timing](main-agent-capability-trials.md#timing-speech-during-playback-on-27b-2026-12-21)
  - [x] Start an ordinary transcript before each desktop interruption. Verify both results
    and unchanged history. Send paired speech during a local voice follow-up. Verify each
    generation finishes once and only the directed request creates a new user message.
    [Concurrent voice trials](main-agent-capability-trials.md#keeping-work-running-through-side-speech-2026-12-21)
  - [x] Test a correction during a generation longer than the local decision deadline.
    Measure missed requests and time to quiet. Preserve ongoing work through side speech
    and verify a late decision cannot silence an unrelated answer.
    [Long-answer and playback trials](main-agent-capability-trials.md#long-answers-and-late-voice-decisions-2026-12-21)
  - [x] Compare one and two slots on the same local Ollama build. Require complete
    reply audio while the first generation is active. Test the paired wake cue with
    identical question audio and verify that side speech stays out of history.
    [Same-build and wake trials](main-agent-capability-trials.md#paired-wake-cues-and-simultaneous-audio-2026-12-21)
  - [x] In Assistant on the web, replay a saved reply, wake by voice and ask a new question.
    Verify the answer in the audio received by the browser. Repeat with a remark to another
    person, an unrelated follow-up without a new wake and a deliberate pause.
    [Assistant browser trial](main-agent-capability-trials.md#assistant-browser-wake-during-playback-2026-12-21)
  - [x] Run the same six trials on the installed Windows Ollama build in a temporary
    two-slot process. Require complete PCM delivery while the initial reply is still generating.
    [Windows replay](main-agent-capability-trials.md#a-delayed-stop-and-a-busy-windows-runner-2026-12-21)
  - [x] Measure GPU memory while the local MiniCPM worker receives synthetic camera input.
    Verify frames continue during a separate voice request and check full reply audio.
    Camera handoff measurements (`docs/live-camera-trial.md#two-slot-windows-handoff-on-21-december-2026`, when present)
  - [ ] Verify the two-slot result on the daily Windows Ollama service. Compare
    the same six trials and measure available GPU memory during live camera use.
    [Local concurrency check](runbook.md#check-ollama-concurrency-for-live-voice)
  - [ ] Repeat with two people in the room, a laptop speaker, Android and Bluetooth glasses.
    Check a side question, a correction without a name during an active turn, a wake phrase alone,
    a direct request to pause speaking and a targeted Stop. Measure false interruptions, missed
    requests and the time from the end of a correction to playback stopping.
- [x] Compare resource-aware continuation with the current round ceiling. Check a long productive task,
  repeated identical failures, a changed strategy, bounded time and tokens, approvals and cancellation.
  [Twelve-station comparison](main-agent-capability-trials.md#continuing-with-new-evidence-2026-12-14)
- [ ] Repeat on unfamiliar, open-ended work without prescribing the lookup method. Compare reasoning
  modes on short and long requests, check for stale formatting and measure cost per completed task.
  Include a spoken interruption after an extension and a workflow that receives the resulting evidence.
- [x] Interrupt an owner-bound scheduled workflow with a paired WebSocket voice turn. Resume from the
  same tool result, or cancel the goal before voice returns. Check the private approval reason, one
  receipt and the spoken reply in each case.
  [Scheduled voice trial](main-agent-capability-trials.md#interrupting-a-scheduled-read-with-voice-2026-12-14)
- [x] Give committed uploads and WebSocket input priority during recognition and while claiming
  a queued response. Check recovery after invalid input and cancellation. Verify that the scheduled
  summary yields before transcription finishes, then resumes once or stays cancelled.
  [Voice priority trial](main-agent-capability-trials.md#prioritizing-committed-speech-2026-12-14)
- [ ] Repeat with natural speech on paired hardware. Verify audible playback, the device's Stop
  control and a spoken correction while a background objective is in progress. Check both the
  intended target and the work that should continue.

### Phase 5 — Continuously evaluate the harness

- [ ] Decide on Code Mode separately for each pair using [matched trials](../evals/code-mode.md#decision-for-both-products).
  Score natural requests separately from instructions to write code. Compare
  correct answers, model calls, underlying reads, duplicate work, total tokens
  per verified result, time to first sound and time to completion. Retain
  failures and refusals. Report catalog additions and revisions with reasons.
- [ ] Adopt only where the model's own choices improve cost or latency while
  preserving accuracy, evidence, permissions and simple-task performance.
  Verify rollback to ordinary calls. Do not select a path by model name,
  request keywords or a required percentage of Code Mode use.

#### Verify answers against evidence

Test whether the model can select the applicable rule, preserve its exact values and
finish within the available budget. Use the [December 26 replay](../evals/guide-accuracy.md#reproduction)
as the baseline. Keep expected answers in evaluation fixtures. Use the two existing
tools, unchanged grants and review boundaries. Avoid model-specific branches,
scenario-specific repairs, extra standing instructions and mandatory verification calls.

- [ ] **Locate the error.** Freeze expected results on new everyday requests before testing.
  Include similar identifiers, ranges on both sides of a boundary, corrections and missing
  information. Record the transcript, evidence actually supplied, saved answer and spoken
  response separately. Check whether a relevant rule was missing or the model misapplied it.
- [ ] **Compare reasoning.** Give direct Ollama and Agency the same evidence for answer-only
  cases. Separately compare current and candidate Agency with normal discovery. Run the same
  requests on both local models with matching settings. Count a contradictory explanation,
  wrong value or extra text separately even if another part of the answer is correct.
- [ ] **Verify exact values.** Repeat the 9/10, 12 and 99/100 cases three times per model.
  The first names for 99 and 100 pages must be `slide-01.jpg` and `slide-001.jpg`, in order.
  Require correct values and requested formatting on the repeats and the reserved examples.
- [ ] **Verify completion.** Replay the workbook question at 160, 280 and 600 tokens. Check
  the two loads, macro preservation and which copy can be saved. A marked cutoff counts as
  incomplete. Verify that a delegated caller can distinguish a partial reply from verified
  completion without repeating an action. Retest explicit requests for longer answers.
- [ ] **Decide from the comparison.** Preserve the one-call, zero-action path when the
  evidence is sufficient. For missing evidence, check that any lookup stays within scope.
  Compare total tokens per successful task, first audible reply, final latency and reviews.
  Repeat the 12 audio checks. Keep a candidate only if it improves unseen requests without
  losing correct controls or adding unintended actions. Otherwise record the failures and
  keep the prior behavior. Leave physical acceptance to the owner.

#### Evaluation history and remaining coverage

- [x] Separate diagnostic requests from previously unseen acceptance requests before testing.
  Freeze expected answers, source requirements and permission boundaries. Keep fixture names
  and expected values outside production prompts, skills, memory and tool routing.
- [x] Compare ordinary requests with optional guidance on both models. Count automatic skill
  use separately from explicitly requested help. Record unsupported claims, wrong actions,
  missing evidence and formatting misses even when tool calls succeeded.
- [x] Test the selected approach on the reserved requests. Count calls and total tokens per
  successful task, including the cost of failures. Keep negative findings.
  [Everyday trials, December 24](../evals/everyday-requests.md) — Gemma passed 8/12 and
  Qwen 10/12 on the reserved baseline. Neither loaded the candidate automatically in
  those 12 turns. Explicit use helped Qwen on the four calculations at higher cost.
  Keep the candidate in evaluation pending evidence of ordinary-language transfer.
- [x] Test a dynamic skill index inside the existing gateway with unchanged grants.
  [December 24 comparison](../evals/skill-index.md) — both models passed 17/24 with
  the current description and 17/24 with complete skill addresses. The index saved
  11–21 initial tokens on affected requests. Only Qwen opened an indexed guide, on
  one refund problem. It repeated that success at the cost of two extra calls.
  Keep both index variants in evaluation.
- [x] Compare shorter gateway descriptions on both models. In the
  [December 24 evaluation](../evals/gateway-verification.md), each passed 8/10 with
  current help, 7/10 with the shortest help and 9/10 after clarifying lookup and
  paging. Two cases were fresh. Gemma still tried to call the browser during a
  lookup and Qwen missed the third page. Leave live settings unchanged.
- [x] Test voluntary checks using installed skills and the terminal. Putting the
  same guidance near the active request increased Qwen's calculation attempts
  from five tasks to nine out of twelve. Gemma attempted none. Both passed all
  four no-action controls.
- [x] Test page numbers, bounds, group links and exact-ID status on fresh requests.
  [December 24 comparison](../evals/discovery-transfer.md) — both models passed
  10/14 catalog requests. Total catalog tokens fell 48% on Gemma and 55% on Qwen.
  The fixture blocked a Gemma attempt to read an execution during a lookup.
- [x] Update the existing terminal skill to check inputs, label outputs and reconcile
  the conclusion. Compare voluntary retrieval with explicit use. Neither model loaded
  it automatically on ten calculations. Explicit use showed no consistent gain.
  [Case results and review counts](../evals/discovery-transfer.csv)
- [x] Test lookup-only boundaries on both local models in an isolated replay.
  Both blocked all three deliberately proposed out-of-scope reads and allowed
  the requested read. The workflow group page answer was correct on both.
  See the [scope and skill comparison](../evals/skill-boundary.md).
- [x] Separate skill suggestion, actual retrieval and answer quality.
  Both models opened all six target guides. Quoted rewrite requests received
  no hints. [Per-request evidence](../evals/skill-boundary.csv)
- [x] Compare evidence checks on both models with a frozen baseline. Voice
  transcript passes rose from 43/64 to 58/64 and text from 8/12 to 10/12.
  Six drafts improved after a tool-free check. See the [cost and regressions](../evals/evidence-check.md).
- [x] Compare independent answers, terminal calculations and evidence checks on
  both models. Recheck reversals, refunds, exact limits, missing values and file
  scope with 12 additional requests. [Results and costs](../evals/independent-verification.md)
  show 90/100 → 92/100 in the main comparison. Three scoped file reads succeeded
  and a seat count regressed. The numerical checks still miss interpretation errors.
- [ ] In owner UAT, repeat the [eight remaining failures](../evals/independent-verification.md#open-failures)
  with new examples. Check the conclusion and resulting receipt separately.
  Compare time to first audible speech for checked and unchecked turns. Qwen
  still missed two of six text requests.
- [ ] Before rollout, test independent owner requests with multiple actions and
  a change in scope. Keep conflicting first sentences, incorrect margins and
  ambiguous required fields in the regression set. Measure tokens on both
  models.
- [ ] Repeat with fresh owner requests, real paired audio and representative external sources.
  Measure recognition, audible output and execution separately before changing the default profile.

- [ ] Run daily reviews of recurring failures and redundant work by model. Test additions and removals
  against a frozen baseline plus unfamiliar tasks. Measure first speech separately from final completion.
- [ ] Record capability requirements, owner review, versioned activation and rollback. Retire obsolete
  guidance only after testing the behavior it originally protected.

### Model freedom acceptance

Keep model IDs in deployment configuration and evaluation records. Use observed capabilities,
explicit profile settings and runtime conditions for behavior. A new family, renamed model or
different parameter count must not require a prompt branch, new permission or change to a tool.

- [x] Test real local models from different families with one request. Simulate a timeout and
  use a missing primary tag in a disposable test profile. Verify actual fallback identity, required
  features, local-only discovery and the absence of automatic downloads.
  [Model portability trial](main-agent-capability-trials.md#model-portability-2026-12-21)
- [x] Change the assigned profile without changing coding history retrieval. Check
  explicitly enabled and disabled resume settings and the agent's assigned role.
  [Changing models](model-profiles.md#changing-models)
- [x] Check the Integrations model inventory with misleading aliases. The badge and
  count followed the declared embedding settings. A renamed memory model qualified
  and a chat model with an embedding brand in its name did not. This checks display
  only. It grants no permission and makes no embedding request.
- [ ] Repeat on each new deployment with voice, files, tools and a workflow handoff. Compare
  capability failures, tokens and latency against the same tasks before changing shared behavior.
  - [x] On the three tested local profiles, discover a help file under a scoped terminal grant,
    correct the workflow by paired voice and measure the same downstream report with and
    without the prior command history and approval notes.
    [Matched handoff evidence](main-agent-capability-trials.md#scoped-reports-after-spoken-corrections-2026-12-21)

- [x] Compare direct Ollama, the previous harness, and revised guidance on Qwen3.5 9B with matching model settings.
  Score reasoning, creative writing, and code for both the result and requested format. Record tool calls,
  retries, input tokens, and elapsed time.
  [9B comparison](main-agent-capability-trials.md#making-room-for-the-models-own-approach-2026-12-13)
- [ ] Repeat the comparison on the daily profile when changing its prompt or model. Recheck exact-format results,
  including requests for a numeral-only answer. Compare model-native reasoning settings on the arithmetic case.
  The 27B arithmetic comparison passed both sample problems with thinking enabled.
  [Daily reasoning trial](main-agent-capability-trials.md#keeping-the-daily-ollama-runner-available-during-reasoning-trials-2026-12-13)
  - [x] Compare 280 and 640 output tokens on paired 27B voice. Force a 64-token limit,
    check recovery on the existing retry, preserve approvals and verify both spoken answers.
    [Voice budget trial](main-agent-capability-trials.md#recovering-an-exhausted-voice-generation-on-27b)
  - [ ] Test the same recovery within the installed voice deadline with natural speech.
    Include interruption during a retry and check that no stale approval or audio survives.
- [x] Keep the reply model available when optional shadow routing uses the same Ollama profile
  or a different model on the same local Ollama server. Verify that typed replies retain terminal
  and capability discovery. On a cache miss, check the routing event for
  `shadow_evaluation=omitted_for_shared_ollama_endpoint` when the profiles differ.
  Confirm that a separate server can still score requests and that active routing still runs.
- [x] Give the agent an unfamiliar task with no dedicated operation or saved workflow. Verify that it can choose
  a terminal command, continue through the usual review, and ground its answer in the result.
- [x] Repeat with the daily profile and shorter guidance on a task that combines available operations. Check
  for a missing calendar or agenda utility, use the terminal to find the plan, then read its linked notice with
  the managed browser. Verify both source receipts and the spoken changes.
  [Mixed-source recovery on 27B](main-agent-capability-trials.md#recovering-a-mixed-source-voice-request-on-the-daily-profile-2026-12-14)
- [x] Confirm that response-only content can quote control or tool-status language and remain available in the next
  turn. Exercise genuine Stop, denied access, and an unverified tool claim in the same suite.

## Voice interface and delegated approvals

Keep voice, memory, learning, scheduling, capability discovery, and scoped delegated approvals available on a
fresh installation. Readiness depends on the local model and speech assets, device permission, and credentials for
connected services. When an operation lacks one of those prerequisites, the main agent should use available authorized
alternatives or name the missing dependency. Enable new capabilities through the shared runtime and discovery
contracts so all three interface modes use the same permissions.

- [x] Verify browser, interactive terminal, and headless setup share the Main Agent capability defaults.
  Check that workflow creation and editing are available through review, an explicit operator override works,
  and ready installations route to Assistant. Verify the local graph services recover and finish projecting
  their outbox. [First-run capabilities trial](main-agent-capability-trials.md#consistent-first-run-capabilities-and-graph-recovery-2026-12-13)
- [x] Verify Basic is the default at the assistant entry point. Check truthful capture and playback states,
  microphone release on End, and the text and pairing controls. In the authenticated browser fixture, verify
  local transcription, the Ollama answer, and playback of the assistant's own audio.
- [x] Verify one audible wake cue in the running web client's playback stream. Submit a separate spoken request
  and verify that reply playback completes and the client returns to listening. Check **Listen now** in standby.
  [Live Assistant playback trial](main-agent-capability-trials.md#hearing-a-wake-confirmation-and-reply-in-the-running-assistant-2026-12-14)
- [x] Verify Intermediate reaches Workflows, Activity, and Approvals. Verify Advanced exposes the full
  workspace. Check that changing modes preserves the active voice session and that the selection survives reload.
  Check that Basic and Intermediate distinguish listening, hearing speech, doing work, and playing a reply,
  including with reduced motion, while preserving the same End control.
- [x] Approve a scoped read through the main agent and confirm the receipt names the action, actor, and reason.
  Confirm an elevated or unclassified request reaches human review and that the owner can turn off delegation.
  [Mode and approval trial](main-agent-capability-trials.md#assistant-modes-and-delegated-approval-receipts-2026-12-13)
- [x] Verify that Basic and Intermediate can open **Approval receipts** while voice capture stays active.
  Find the reason for an earlier conversation approval and a separately filed background workflow approval.
  Confirm the panel only loads the owner's inboxes and respects a selected conversation's workspace.
  [Receipt panel trial](main-agent-capability-trials.md#approval-receipts-and-layered-memory-defaults-2026-12-13)
- [x] Open **Approvals** in Intermediate and inspect a background workflow receipt from the monitor.
  Verify the reason, timestamp, and linked run on desktop and mobile without changing interface modes.
  [Monitor receipt trial](main-agent-capability-trials.md#reviewing-background-approval-receipts-from-the-monitor-2026-12-13)
- [x] Enable layered memory retrieval by default. Verify retrieval of relevant decisions, commitments, summaries,
  and owner preferences while excluding sensitive and out-of-scope records.
- [x] Enable approved continuation recovery in the local runtime. Confirm the worker can claim authorized pending
  follow-ups once and preserves interrupted work for inspection.
- [x] Verify server-side Stop from the compact Basic interface during an actual local Ollama turn.
- [x] Verify that an empty provider timeout produces an intelligible spoken status on a paired turn and stays out
  of the next model request. [Paired timeout trial](main-agent-capability-trials.md#auditing-the-spoken-calendar-shortcut-and-model-timeout-2026-12-13)
- [x] Measure cold and preloaded local speech recognition. Verify scheduled Ollama inference yields to an
  active assistant turn and resumes with its existing tool result.
  [Voice latency trial](main-agent-capability-trials.md#basic-live-voice-latency-and-scheduled-inference-2026-12-13)
- [x] Begin local Ollama model preparation as voice arrives. Check a cold paired voice turn on the daily profile,
  one verified tool result and spoken answer, the existing transcript acknowledgment, and cancellation while
  a shared preload is in progress. [Ollama voice preload trial](main-agent-capability-trials.md#preparing-the-local-ollama-model-during-voice-capture-2026-12-13)
- [x] Open hands-free capture before speaking. Verify the daily model can load from an empty runner list, perform
  its first decode, and complete a reviewed paired voice task after preparation. Check that the standby request
  contains no microphone audio and creates no turn.
  [Standby preparation trial](main-agent-capability-trials.md#preparing-ollama-when-hands-free-capture-opens-2026-12-14)
  - [x] Verify paired browser startup with an authenticated, empty preparation request. Compare immediate
    speech with 15 seconds of idle listening on Gemma 26B and Qwen 27B. Confirm that denied or abandoned
    microphone startup sends nothing and a failed warm-up leaves the listener available.
    [Paced timing comparison](../evals/companion-standby.md)
  - [x] Run the browser wake detector, reviewed read and wake-free follow-up with recorded inputs. Check
    the approval cue, each file receipt, the decoded audio, uninterrupted playback and microphone release.
    [Browser evidence](../evals/companion-standby.md#browser-verification)
  - [x] Observe actual runner expiry in paired Chromium with recorded speech. Verify silence sends no
    microphone samples or turns, time the acknowledgement and final streams, transcribe the answer and
    check mute releases the microphone. [Ten Gemma and Qwen trials](../evals/companion-standby.md#waking-after-model-expiry)
  - [ ] Repeat after the local runner has expired during a real hands-free session. Time the first audible
    feedback and final answer separately. Compare a request spoken immediately after activation with one
    spoken after standby. Check battery use and model residency before changing any keep-alive policy.
- [x] Stall the primary model on a paired turn, let the configured local backup continue, and verify the spoken
  answer against the same reviewed source. Check the recovery reason in the conversation audit and verify that
  Stop cancels the primary attempt before a backup call. [Backup model trial](main-agent-capability-trials.md#recovering-a-stalled-voice-request-on-the-configured-backup-model-2026-12-13)
- [x] Speak while primary preparation is pending and a configured GPU backup is already available. Verify the
  backup proposes a terminal read, continues after the primary finishes preparing and the owner approves,
  and reads the verified answer aloud. Verify that a fresh turn can select the primary again.
  [Resident backup trial](main-agent-capability-trials.md#keeping-a-resident-backup-through-a-reviewed-voice-turn-2026-12-14)
- [x] Speak immediately from an empty runner list on native Windows Ollama. Verify a reviewed terminal read,
  prompt spoken acknowledgment, and correct final speech. Stall the primary in a separate trial and compare
  cold CPU and GPU backup runs through the same review and playback.
  [Native cold-start trials](main-agent-capability-trials.md#comparing-cold-voice-runners-on-native-windows-2026-12-14)
- [x] Time a reviewed task and a longer verified voice reply in Basic on an idle host and during a competing
  local Ollama request. Confirm the turn's command receipt, audio playback, and persisted model timings.
  [Timed briefing trial](main-agent-capability-trials.md#timed-basic-voice-briefing-with-a-reviewed-terminal-read-2026-12-13)
- [ ] Repeat the timed reviewed briefing with the owner's paired physical device and record the actual microphone
  and speaker behavior.

## Build order and completion gates

### Live sessions and companion devices

- [x] Recover the Windows Docker services after the engine returns. Verify local Assistant, companion assets,
  and the Ollama connection. Exercise the restart policy in a disposable container and check that an explicit stop
  is respected. [Local service recovery trial](main-agent-capability-trials.md#recovering-the-local-assistant-after-docker-stops-2026-12-13)
- [x] Implement bounded PCM input over an authenticated companion WebSocket. Confirmed clips use the existing
  recorded-turn path and its receipt, replay, and Stop controls. [Companion microphone API](frontend-api.md#companion-microphone-stream)
  [Native client trial](main-agent-capability-trials.md#local-companion-microphone-transport-2026-12-12)
- [x] Pair a native protocol client with a one-use owner invitation and a conversation-scoped token. Verify that
  the pairing, audio receipt, and spoken reply survive a backend restart, and that revocation closes the event
  stream and prevents future access. [Pairing trial](main-agent-capability-trials.md#revocable-voice-companion-pairing-2026-12-12)
- [x] Pair the mobile browser companion from Assistant. In the mobile-sized browser fixture, stream recorded
  PCM, drop an accepted receipt and retry the same recording, reload during the pending turn, and play the
  verified reply. Check that device revocation prevents further capture from reaching the backend.
  [Browser companion trial](main-agent-capability-trials.md#phone-browser-voice-companion-2026-12-12)
- [x] Start the companion-only loopback relay with the Docker launcher configuration. Check that it serves
  the page and wake assets while keeping owner routes off the relay. Put a private HTTPS proxy in front of it
  and exercise pairing, a reviewed read, reconnection, audio readback, and device revocation.
  [Companion relay trial](main-agent-capability-trials.md#docker-companion-relay-over-private-https-2026-12-13)
- [x] Show a local transcript preview while recording and stream the saved reply as PCM when the local speech
  engine supports it. Verify that preview text stays out of the conversation, the confirmed recording opens one
  turn, and browser playback starts before the reply stream has finished.
  [Local speech streaming trial](main-agent-capability-trials.md#local-speech-streaming-in-the-browser-companion-2026-12-12)
- [x] Play a brief acknowledgment after a slow voice request is accepted. Verify that it plays before the saved
  answer, uses the accepted transcript's permissions, and is cut off by Stop. Confirm that reconnecting to an
  accepted turn does not repeat the acknowledgment. [Companion response timing](main-agent-capability-trials.md#spoken-acknowledgments-in-the-browser-companion-2026-12-12)
- [x] Read a pending conversation approval aloud in the paired browser. Replay it after reload, verify the paired
  device has no vote, and exercise owner approval, decline, and Stop from another session. Verify that the prompt
  ends when its review closes. [Spoken approval trial](main-agent-capability-trials.md#spoken-approval-requests-in-the-browser-companion-2026-12-12)
- [x] Draft and sample a workflow from the paired browser. Hear the pending draft review and, after the owner decides,
  the receipt for the exact saved revision on the original voice turn. [Voice draft trial](main-agent-capability-trials.md#spoken-approval-requests-in-the-browser-companion-2026-12-12)
- [x] Hear the separate native child step review through the paired companion and replay it after reconnecting.
  Approve one run, verify the scoped terminal receipt and spoken readback, then Stop a second run before its reviewed
  step executes. [Delegated review trial](main-agent-capability-trials.md#spoken-reviews-for-delegated-workflow-steps-2026-12-12)
  - [x] Keep two child-step reviews pending while their workers are released. Hear the workflow, delegated step,
    and action in each prompt. Stop one turn, verify late approval fails, and approve the other to hear
    its completion. [Overlapping delegated reviews](main-agent-capability-trials.md#durable-and-distinct-spoken-workflow-reviews-2026-12-13)
  - [x] Kill and restart an isolated PostgreSQL-backed API with one pending child review and one saved
    decision awaiting resume. Reuse the original pairing to hear the pending review, stop that turn,
    and hear the verified result of the other workflow. Confirm exactly one approved terminal call.
    [Restarted delegated reviews](main-agent-capability-trials.md#recovering-delegated-voice-reviews-after-an-api-restart-2026-12-13)
- [x] In the foreground browser companion, opt in to wake detection for the configured name, keep pre-wake audio on the
  device, ask a follow-up without another wake, interrupt playback, and send spoken Stop to the originating turn.
  Verify that mute and backgrounding release the microphone.
  [Hands-free browser trial](main-agent-capability-trials.md#local-wake-and-hands-free-browser-companion-2026-12-12)
- [x] In a mobile-sized Chromium companion, repeat the displayed wake phrase during its follow-up window. Verify that
  the next question opens one turn and the wake phrase stays on the device. Repeat with the wake and question
  in one clip, then exercise direct follow-up, interruption, and mute.
  [Browser follow-up wake trial](main-agent-capability-trials.md#repeating-the-wake-phrase-during-a-browser-follow-up-2026-12-13)
- [x] Play a single spoken acknowledgment for a slow accepted Android request with the screen off.
  Verify the acknowledgment audio, retain the original review after re-arming, and play the verified result.
  [Android acknowledgment trial](main-agent-capability-trials.md#android-spoken-acknowledgment-and-verified-answer-2026-12-13)
- [x] Start an Android foreground microphone session from the visible app. Turn the emulator screen off and
  verify local activation, two spoken replies in one paired conversation, and a final mute that stops the service.
  [Android screen-off trial](main-agent-capability-trials.md#native-android-voice-with-the-screen-off-2026-12-13)
- [x] Arm the native Android companion over private HTTPS and verify one audio-free preparation request in its
  paired conversation. With the screen off, hear the wake cue before any turn exists, complete a reviewed
  terminal read, and independently decode both the room answer and a follow-up using the same receipt.
  [Native Android standby and wake trial](main-agent-capability-trials.md#native-android-standby-and-wake-cue-2026-12-14)
- [x] Recover a saved Android reply after an empty PCM stream, invalid WAV, or missing speech resource. Verify
  replay speaks the same answer, runs no new command, and still rejects replay after device revocation.
  [Android playback recovery trial](main-agent-capability-trials.md#recovering-android-reply-playback-after-speech-failures-2026-12-13)
- [x] Keep the paired browser in wake-only mode when reply audio is empty or ends on an incomplete sample.
  Verify unwoken speech stays local, manual replay speaks the saved answer, and a follow-up resumes after playback.
  [Browser playback recovery trial](main-agent-capability-trials.md#keeping-browser-follow-ups-closed-after-incomplete-speech-2026-12-13)
- [x] With Android's screen off, ask one follow-up directly and repeat “Hey JARVIS” during another follow-up
  window. Verify that the wake phrase opens request capture without creating its own turn, and the ensuing
  question receives one spoken answer. [Android follow-up wake trial](main-agent-capability-trials.md#repeating-the-wake-phrase-during-an-android-follow-up-2026-12-13)
- [x] Wake the native Android companion during a long reply while the emulator screen is off. Verify that
  playback cuts off, spoken Stop targets the original request, and its completed reply remains in Assistant.
  [Android spoken interruption trial](main-agent-capability-trials.md#interrupting-native-android-voice-with-the-screen-off-2026-12-13)
- [x] With the Android emulator screen off, interrupt a terminal approval prompt using a spoken Stop with a
  correction. Verify the original review is cancelled, the corrected review receives its own terminal receipt,
  and the output from the Android audio route matches the verified subtotal.
  [Android approval interruption trial](main-agent-capability-trials.md#interrupting-native-android-voice-with-the-screen-off-2026-12-13)
- [x] Drop the native Android companion's HTTPS connection and force-stop the app while a review is pending.
  Recover the original review, approve the command while the companion is offline, then recover its saved
  result and request speech once. Verify that device revocation clears the local state and prevents re-arming.
  [Android reconnect trial](main-agent-capability-trials.md#resuming-an-accepted-android-voice-request-2026-12-13)
- [x] Select an explicit Android audio route on the emulator. Verify the actual input and output during a
  screen-off voice session, release the route on mute, and complete a fresh request on System default in
  the same conversation. [Android route trial](main-agent-capability-trials.md#native-android-audio-route-selection-2026-12-13)
- [x] Attach a still photo in the Android emulator and ask about it with the screen off. Verify that a local
  vision model reads a known label, the original turn retains the observation and its digest, the device
  plays the answer aloud, and the next request carries no attachment.
  [Photo and voice trial](main-agent-capability-trials.md#companion-photo-with-a-spoken-request-2026-12-13)
- [ ] Stream microphone input to the self-hosted backend from a companion client. Exercise device identity, per-session
  capture consent, reconnect and retry after a dropped connection. Keep session events and turn IDs consistent across
  surfaces, and verify that revoking a device prevents further commands or media access.
  - [x] Lose both Android recording receipts after the backend saves the turn. Retry from the app and
    notification and verify the same recording ID and turn, one terminal review, and one verified result.
    [Android recording retry trial](main-agent-capability-trials.md#recovering-a-lost-android-recording-receipt-2026-12-13)
  - [x] Drop the paired browser's receipt after a Stop and replacement are saved. Hold the browser
    offline for four seconds and check that the automatic retry waits for connectivity. Drop both
    receipts in a separate run and retry after the revised workflow completes. Verify one replacement,
    its spoken result and a fresh question on the same pairing.
    [Browser receipt recovery](../evals/delegated-corrections.md#a-lost-recording-receipt)
  - [x] Revoke an open companion microphone connection while it is idle and while PCM frames are arriving.
    Verify that the revoked connection closes, uncommitted audio creates no turn, and another paired device
    keeps access. Revoke after a turn has been saved and before its receipt is sent, and verify that the owner
    can still see the saved turn. [Microphone revocation trial](main-agent-capability-trials.md#revoking-an-open-companion-microphone-2026-12-13)
- [ ] Stream local transcription and reply audio as they become available. Admit each confirmed utterance to the same
  persisted Main Agent turn path used by browser chat. Capture time to first transcript, first sound, and final verified
  result. Test playback, interruption, scoped Stop, pending approvals, and continued workflow progress on reconnect.
  - [x] Overlap a cold local transcript preview with another paired client's confirmed recording. Verify
    one recognizer load, no saved preview, and one verified spoken reply for the confirmed turn.
    [Overlapping recognizer trial](main-agent-capability-trials.md#sharing-the-local-recognizer-during-overlapping-voice-requests-2026-12-13)
  - [x] Show a local transcript preview in desktop Assistant while the user is still speaking. End a capture
    without creating a turn. Complete the next request and verify one saved recording, one approved terminal
    receipt, and a spoken answer from the receipt.
    [Desktop transcript trial](main-agent-capability-trials.md#desktop-assistant-shows-live-transcript-previews-2026-12-13)
  - [x] Start playing a verified reply in desktop Assistant while the PCM body is still arriving. Stop a replay
    and verify the browser clears scheduled audio and the backend closes the renderer. Replay the same saved answer
    through the audio-file fallback without resubmitting the turn.
    [Desktop PCM playback trial](main-agent-capability-trials.md#desktop-assistant-streams-a-verified-spoken-reply-2026-12-13)
  - [x] Interrupt the Jarvis Piper process after PCM has played. Verify desktop Assistant, the paired browser,
    and Android playback recover by fetching a complete file for the same saved reply.
    [Interrupted reply recovery](main-agent-capability-trials.md#recovering-an-interrupted-piper-reply-2026-12-14)
  - [x] Suspend playback before the paired browser receives a reply. Confirm a wake tone, automatic
    resumption, file fallback for a pending approval, visible recovery after autoplay refusal and
    cancellation while resuming. Keep a second clause after a 960 ms pause. Verify a spoken follow-up
    with and without another wake phrase. [Chromium trial](main-agent-capability-trials.md#resuming-paired-browser-audio-2026-12-20)
  - [x] Finish the short receipt before a fast answer or pending review in the paired browser.
    Verify immediate interruption, stale review cancellation, a bounded wait and a single
    approved terminal read. [Browser receipt and answer timing](main-agent-capability-trials.md#finishing-the-spoken-receipt-before-an-answer-2026-12-20)
  - [ ] Check ambiguous follow-ups and short numbers with natural speech. Compare listener
    and recognizer readbacks of “four” alone and after a receipt on the phone and glasses.
  - [x] Reject silent PCM startup and silent or truncated Piper WAV files. Verify the paired client
    receives system speech for the same saved answer and that a normal quiet opening is preserved.
    [Renderer recovery trial](main-agent-capability-trials.md#checking-for-silent-playback-and-repeating-saved-names-2026-12-14)
  - [x] Reload the running backend, verify existing chat and pending review IDs, and use a temporary
    device to send a live schedule question. Verify the recorded follow-up, upload retry, original
    speech, fresh playback and device revocation. Count an inaccurate replay separately.
    [Live schedule trial](main-agent-capability-trials.md#verifying-a-live-schedule-read-after-backend-reload-2026-12-14)
  - [x] Recheck the same saved time and chair count through streamed PCM and WAV on the live
    backend. Compare sample hashes, rates and transcripts. Distinguish whole dollars from cents
    on paired playback and confirm both local models can answer from the receipt.
    [Repeat playback and currency](main-agent-capability-trials.md#replaying-times-counts-and-dollar-amounts-2026-12-14)
  - [ ] Repeat a spoken time and count with physical microphone and speaker playback. Confirm both
    first-pass and replay accuracy. Check naturalness, names and $19 versus $1.19 by ear.
    Check how a listener corrects a misheard filename before approval.
  - [x] Stop a saved reply from desktop Assistant's Voice options with a mouse and with a keyboard. Repeat
    at desktop and phone-sized widths. Verify queued sound stops, the renderer exits, and no file retry starts.
    [Desktop playback Stop trial](main-agent-capability-trials.md#stopping-desktop-playback-from-voice-options-2026-12-14)
- [x] Build and verify a signed Android test APK from a clean staging tree. Install it on the emulator and
  check first launch and HTTPS pairing validation.
  [Android device trial preparation](main-agent-capability-trials.md#android-device-trial-preparation-2026-12-13)
- [ ] Use the owner's phone and glasses for real requests, with microphone and speaker behavior verified on each device.
  Verify hands-free capture and camera input only when the authorized device supports them. A phone may bridge a glasses
  connection when the hardware exposes audio or camera through the phone. Record the device, transport, and measured
  latency, including what happens when the device loses its connection during work.
  - [x] Confirm Android Workspace readiness on the physical phone. The app is installed with microphone permission
    and the Windows Wi-Fi gateway is running.
- [ ] Keep the main agent available hands-free after the owner opts in on a paired device. Test local wake activation,
  conversational follow-ups, and spoken interruption while audio plays. Verify that the listening indicator and
  mute control reflect microphone state and ambient speech before activation stays on the companion. Exercise
  lock-screen behavior, disconnect and reconnect on each supported device. The browser disarms when hidden.
  Exercise an OS-supported background capture path on the phone using the same pairing and voice protocol.
  - [x] Recover from a missed wake in the Android emulator using **Listen now** in the app and its active
    notification. Verify a silent capture expires locally, a reviewed request is spoken, and a notification
    request can continue with the screen off.
    [Android Listen now trial](main-agent-capability-trials.md#recovering-android-voice-with-listen-now-2026-12-14)
- [x] Demonstrate a complete local path for audio and reasoning while cloud services are unreachable. Verify
  browser capture, Faster Whisper transcription, an approved local terminal read, local Ollama reasoning, and
  streamed eSpeak output in the same turn. [Loopback-only voice trial](main-agent-capability-trials.md#loopback-only-companion-voice-trial-2026-12-12)
- [x] Start a paired voice request while an approved setup follow-up uses the same local Ollama runner. Verify
  that the voice reply is spoken, the follow-up resumes with the saved revision, and the owner-approved change
  is applied once. [Concurrent voice trial](main-agent-capability-trials.md#voice-during-a-local-approval-follow-up-2026-12-12)
- [x] Measure first speech and verified speech on the workstation GPU. Confirm the acknowledgment and final
  calendar answer independently, and use a reviewed task to check inference after preload. Verify that CPU
  recovery carries the approved receipt forward when the paired turn resumes.
  [Windows GPU voice trials](main-agent-capability-trials.md#windows-gpu-voice-response-and-runner-recovery-2026-12-12)
- [x] Route the companion over an isolated HTTPS listener. Verify microphone upload, local transcript preview,
  a reviewed terminal read during a connection drop, reply playback, and revocation. Check that the owner’s
  general API routes stay on the local origin, and that a same-tab reconnect resumes from the saved cursor.
  [Private HTTPS trial](main-agent-capability-trials.md#private-https-companion-reconnection-2026-12-12)

### Governed work and delegation

- [ ] Complete everyday tasks using the consolidated terminal and managed capability entry points. Include native
  Windows and macOS, internet research, a paired Chrome tab or desktop app, and a visual source. Verify permissions,
  original turn and execution receipts, actual source evidence, Stop, and recovery from a missing capability.
  - [x] Recover a missing local file from recorded or paired voice when the user asks to look in the same folder.
    Verify the original terminal receipt, a separate reviewed listing, and the spoken name of the observed
    alternative. [Missing-file recovery trial](main-agent-capability-trials.md#recovering-a-missing-file-through-paired-voice-2026-12-13)
  - [x] Recover a file from a named archive folder on the same paired voice turn. Verify that local Ollama
    chooses the listing and read through the existing terminal entry point, uses the reviewed archive file,
    and reads back the total aloud. [Archive recovery trial](main-agent-capability-trials.md#model-led-archive-recovery-from-paired-voice-2026-12-13)
- [x] Demonstrate both delegation directions. The Main Agent hands a bounded task to a saved workflow or scoped worker,
  monitors progress and consumes the structured result. A workflow grants the Main Agent a defined task and tools, then
  uses the result and its evidence in the next step. Verify parent/child cancellation and separate approval scopes.
  [Two-way voice delegation](main-agent-capability-trials.md#two-way-live-voice-workflow-delegation-on-windows-2026-12-12)
- [x] Repeat the same protected workflow request by voice in one conversation. Verify a fresh review, separate child
  command approval, and scoped Stop that preserves the earlier completed run.
  [Same-conversation trial](main-agent-capability-trials.md#repeating-a-protected-workflow-by-voice-in-the-same-conversation)
- [x] Launch a protected workflow twice with distinct named inputs on both local profiles. Verify each review's exact
  payload and prove that spoken follow-ups read the saved result without starting another run.
  [Parameterized workflow trial](main-agent-capability-trials.md#voice-workflow-inputs-and-saved-results-2026-12-12)
- [x] When no saved workflow or worker fits, have the Main Agent draft a new workflow and a scoped worker or subagent.
  Validate input/output schemas, tool grants, stop behavior, and a sample run before activation. Prove that the owner
  can review the exact version, decline it, or enable it and start a fresh run that uses that version.
  [Model-only draft trial](main-agent-capability-trials.md#drafting-and-testing-a-new-workflow-by-voice-on-windows-2026-12-12)

### Observe, learn, and verify improvements

The [learning and context design](jarvis-learning.md) defines what the main agent keeps, when it retrieves it, and how
to promote a lesson into an approved procedure. Check off each behavior after a repeatable live trial.

- [x] **Pass 1. Record the decision criteria and a local baseline.** Ask the Main Agent to classify a recurring
  procedure, a stale approved skill, an existing operation with a missing grant, and a genuinely missing
  primitive. Inspect each recommendation and its evidence. Include an ordinary task that needs only an existing tool.
- [x] **Pass 2. Test a short prompt change and pause for review.** Repeat the same cases under the same model
  and authorization. Check the proposal scope, outcome, elapsed time, and model tokens. Record any regression
  or ambiguous result and review both passes before proceeding to activation or automatic proposal generation.
  Both versions chose a workflow for the manually started CSV procedure. The candidate stays out of the default
  prompt pending review. [Local comparison](main-agent-capability-trials.md#choosing-whether-to-improve-a-skill-or-add-an-operation-2026-12-14)
- [ ] Compare an immediate correction with a recurring pattern found in daily
  review. Keep a one-off helper local to the task. For a reusable improvement,
  verify its source receipts, review decision, trial on a different input
  and rollback without carrying private values into the shared procedure.
- [ ] In future paired voice and daily review trials, have the main agent identify consecutive failures, discover existing
  capabilities and skills, and propose a versioned improvement with source receipt IDs. Check skill revision,
  new skill, reuse with a grant request, and a justified new operation. Verify owner review and rollback, a
  near-match that leaves the skill unloaded, and a delegated workflow with scoped results. Confirm the existing
  tool surfaces still expose all granted capabilities and compare tokens and time to first speech.
- [x] Move the browser access, vision review, and execution evidence guidance into bundled `SKILL.md` files.
  Compare the before and after model text across the available operation IDs. Preview an `AGENTS.md` file
  and a `SKILL.md` file through the existing importer and verify that tool suggestions remain subject to review.
  [Bundled skills](tools.md#capability-discovery-and-consolidation) · [Markdown import](agents-md-import.md)
- [x] Exercise project-scoped instruction loading for an authorized working directory. Compare a root
  `AGENTS.md`, a nested file, explicit task instructions, and an unrelated project. Verify the active
  files and versions in the turn's evidence, and verify that a discovered file cannot widen the session's grants.
  [Scoped project trial](main-agent-capability-trials.md#discovering-project-instructions-and-browsing-skills-2026-12-14)
- [ ] In a paired voice session, correct an active task with a one-time instruction, then explicitly ask your main agent to
  remember a different preference for future use. Verify the one-time correction affects only that task and its
  reviews. Restart and open a fresh chat to verify the approved preference is recalled. Test an explicit one-off
  override, a corrected preference, and another owner's chat.
  - [x] With synthetic paired voice and local Qwen3.5 9B, keep one correction in-chat, save one explicit personal
    preference, restart the API, and verify fresh spoken recall, a one-off override, and another owner's isolation.
    [Immediate learning trial](main-agent-capability-trials.md#immediate-learning-and-owner-scoped-recall-2026-12-13)
  - [x] Correct a saved preference through paired voice. Verify the existing record changes once, the new value
    survives an API restart, and a temporary return to the old value leaves storage unchanged. Check the actual
    speech and another owner's fresh conversation.
    [Spoken preference correction](main-agent-capability-trials.md#replacing-a-saved-preference-by-voice-2026-12-14)
  - [x] Correct two different saved preferences using their existing record IDs. Replay a model draft that
    claims success after a lookup and require an update receipt before confirmation. Verify both replacements
    in fresh conversations and keep the other owner's preference unchanged.
    [Verified correction receipts](main-agent-capability-trials.md#requiring-an-update-receipt-for-spoken-preference-corrections-2026-12-14)
  - [ ] Repeat the temporary correction during a real owner's active task and its pending review. Verify wake,
    interruption, readback of both titles, and recall on their usual hardware.
- [x] Resume an unfinished task after a long conversation, compaction, and a device reconnect. Verify the main agent uses
  recent state and authorized context packs, preserves unresolved constraints and review refs, and can look up an
  older decision when asked. Check the original source when the saved context and a new receipt disagree.
  The local Ollama trial reused the pairing and a pending approval after an isolated PostgreSQL-backed API restart.
  [Compacted voice handoff trial](main-agent-capability-trials.md#resuming-a-compacted-dispatch-handoff-after-reconnection-2026-12-13)
- [ ] Run the configured daily learning review against a disposable day containing a voice correction, a failed run
  followed by success, and unrelated activity. Produce a compact summary and evidence-linked candidates only where
  warranted. Interrupt and retry during a durable write, replay the same window, and verify one candidate per
  observed lesson, scoped recall, foreground voice priority, and useful Stop or retry behavior.
  - [x] With local Ollama and disposable PostgreSQL, review a paired voice correction and seeded tool status
    receipts, defer while a foreground turn runs, and keep a pending suggestion scoped to its owner. Verify
    replay after an interrupted day keeps the first checkpoint and stages no candidate from a lunch-only detail.
    [Daily learning review trial](main-agent-capability-trials.md#daily-learning-review-replay-in-local-postgresql-2026-12-13)
  - [x] Review an exact daily suggestion in Memory Ops, save one and dismiss another, and verify both decisions
    after reload. Run the same spoken request in three fresh sessions. The relevant preference appears only
    after saving and stops appearing after archival.
    [Owner review and voice rollback](main-agent-capability-trials.md#owner-reviewed-learning-and-voice-rollback-2026-12-13)
  - [x] Deliver a late owner correction into a checkpointed source window. Restart during re-review and verify
    that only the affected scope is reconsidered, dismissed or archived learning stays withdrawn, and a changed
    pending suggestion needs a fresh owner decision. Check paired-voice latency while the batch yields.
    [Late correction and restart trial](main-agent-capability-trials.md#late-learning-correction-and-restart-2026-12-13)
  - [x] Delete a generated review through the owner API and replay the same day after a process restart. Verify
    a late correction from that window never reaches Ollama, a separate active review still processes its new
    evidence, and a running review cannot commit over the deletion.
    [Daily review deletion trial](main-agent-capability-trials.md#keeping-deleted-daily-learning-reviews-withdrawn-2026-12-14)
- [x] Evaluate bounded recall on the same local profile with self-contained questions, recent follow-ups, old
  decisions, and procedure-dependent requests. Compare task accuracy, initial and cumulative input tokens,
  retrieval and model calls, time to first speech, and time to verified result. Verify a simple turn skips broad
  retrieval and a deep recall fetches only relevant, authorized evidence.
  - [x] Compare six paired turns on local 27B. Check that an aside addressed to another person leaves the
    following answer unchanged, and that the correct decision reaches each owner despite 120 newer partial
    matches. Check the full spoken procedure and fail if a draft appears in the saved answer.
    [Paired voice recall comparison](main-agent-capability-trials.md#paired-voice-recall-with-competing-topics-2026-12-21)
  - [x] Compare baseline and bounded automatic recall on the same local profile. Verify that an older named fact
    can beat newer unrelated memories, a fresh voice turn applies a relevant preference, and self-contained
    arithmetic and an unrelated follow-up exclude that preference from the prompt.
    [Selective recall trial](main-agent-capability-trials.md#selective-memory-recall-in-paired-voice-2026-12-13)
  - [x] Measure paired greeting, recent follow-up, older decision, and reviewed-procedure turns using local
    Ollama. Verify that a bare greeting skips memory retrieval, shadow scoring leaves the recorded voice path,
    and a scoped miss with a separate owner exposes none of the saved decision.
    [Paired recall and timing matrix](main-agent-capability-trials.md#measuring-recall-and-removing-shadow-routing-delay-from-paired-voice-2026-12-13)
  - [x] Resume a paired voice request after a PostgreSQL-backed API restart under a current-message routing
    decision. Confirm the original review reads the updated source once, its result reaches the model, and
    speech reflects the current receipt. Check that a separate turn stays out of the resumed prompt.
    [Routed receipt trial](main-agent-capability-trials.md#resuming-a-routed-voice-turn-with-its-approved-receipt-2026-12-13)
- [x] Promote a verified, recurring procedure to a reviewed skill or workflow reference. Prove that the main agent discovers
  and loads the relevant guidance when needed. Change the approved procedure and reproduce the new behavior in a
  fresh voice turn without rebuilding. Check unrelated tasks, stale approval rejection, and rollback.
  [Reviewed Persona procedure trial](main-agent-capability-trials.md#reviewing-and-rolling-back-a-persona-procedure-by-voice-2026-12-13)
  - [x] Generate a skill suggestion with the local daily reviewer, draft it from Memory Ops, and verify the private
    Persona preserves the exact steps and validation plan. Run the same paired request before drafting, while
    drafted, after separate Persona and Main Agent approvals, and after rollback.
    [Daily skill promotion trial](main-agent-capability-trials.md#promoting-a-daily-learning-suggestion-to-a-reviewed-skill-2026-12-13)
  - [x] Compare a daily skill draft against the current Main Agent on the same local Ollama profile, using
    a matching model-only case and a holdout. Require the current passing receipt for approval, reject
    stale comparisons, and verify the approved rule through paired voice and rollback.
    [Skill evaluation trial](main-agent-capability-trials.md#evaluating-a-learned-skill-before-approval-2026-12-13)
- [x] Evaluate a learned skill on an observed failure that requires a real consolidated capability. Compare the same
  authorized fixture with and without the candidate. Require a saved tool receipt and exact outcome. Change the
  inputs, test a near-match holdout, activate the evaluated version, then prove rollback in a fresh voice turn.
  - [x] Compare the shipping-gate baseline and proposed fragile-parcel rule against synthetic terminal files
    using local Qwen3.5 9B. Verify exit-zero reads in each arm, a changed parcel case, a near-match holdout,
    durable browser receipts and approved voice adoption and rollback.
    [Terminal skill trial](main-agent-capability-trials.md#evaluating-a-learned-skill-with-terminal-evidence-2026-12-13)
- [ ] Review an authorized busy day across conversations and at least one workflow or monitor event stream. Verify
  a job budget leaves a resumable source cursor. Resume after interruption, preserve previous owner decisions,
  merge replayed evidence, and show the owner which sources and events were covered or deferred.
  - [x] Review terminal outcomes from conversation-launched workflows in bounded pages. On a disposable
    PostgreSQL deployment, interrupt after local Ollama processes a page, restart at the same cursor,
    yield to paired voice, and resume with the prior owner decision intact. Verify a late completion,
    a different owner's isolation, and a workflow investigation linked to its source runs.
    [Workflow learning trial](main-agent-capability-trials.md#workflow-outcomes-in-daily-learning-2026-12-13)
  - [x] Use an owner grant to review future standalone runs for one workflow. Verify workspace and owner
    exclusions, resumed processing with paired voice, and receipt access after revocation.
    [Standalone review trial](main-agent-capability-trials.md#owner-granted-standalone-workflow-learning-2026-12-13)
  - [x] Seed a busy day across two owners and two workspaces, including twelve outcomes in one approved
    stream, a workflow with no grant, and a monitor finding linked to an existing run. Verify per-source
    counts, restart from the same cursor, and reconcile a late completion and a late finding. Check that
    scope exclusions stay out of local model input and each run retains its receipt identity.
    [Busy-day learning trial](main-agent-capability-trials.md#busy-day-learning-and-monitor-evidence-2026-12-13)
  - [x] Review more than 96 events from one conversation in bounded pages. Kill the worker after local inference
    and verify restart uses the same page, preserves the owner's dismissal, skips unchanged replay, and finds a
    late event timestamped before the cursor's earlier messages.
    [Conversation paging trial](main-agent-capability-trials.md#resuming-a-busy-conversations-daily-learning-review-2026-12-13)
  - [x] Share a one-page budget across three conversations in one workspace. Verify a competing PostgreSQL worker
    reports queued work, a restart resumes the same source, and the owner's grouped receipt keeps the original
    dismissal and shows linked outcomes plus one standalone scan for overlapping grants.
    [Workspace review trial](main-agent-capability-trials.md#budgeting-daily-learning-across-a-workspace-2026-12-13)
  - [x] Stop an active workspace review from an authenticated owner session. Verify cancellation of the local
    Ollama request, persistence across workers, and same-page Resume with previous owner decisions intact.
    Exercise an immediate Stop and Resume at the commit boundary and verify the old result cannot advance the cursor.
    [Workspace Stop trial](main-agent-capability-trials.md#stopping-and-resuming-workspace-learning-2026-12-13)
  - [x] Review active-run findings alongside paged conversations and terminal outcomes under one workspace budget.
    Check linked and granted standalone runs, overlapping grants, and legacy cursors. Verify that later completion
    updates the existing run evidence and that the owner's earlier dismissal survives restart.
    [Live monitor learning trial](main-agent-capability-trials.md#reviewing-monitor-observations-before-workflow-completion-2026-12-13)
  - [x] Include authorized goal-monitor findings without an execution record when the owner has a Main Agent
    conversation in the workspace. Verify same-page restart, ownership changes, and a goal link in the owner receipt.
    [Goal-monitor learning trial](main-agent-capability-trials.md#reviewing-goals-without-workflow-executions-2026-12-13)
  - [x] Review authorized goal-monitor findings in a workspace with no eligible Main Agent conversation.
    Verify that Stop, restart, and the first later conversation preserve the workspace receipt and owner decisions.
    [Workspace goal review trial](main-agent-capability-trials.md#reviewing-workspace-goals-before-the-first-assistant-conversation-2026-12-13)
  - [x] Compare goal-monitor suggestions on the local profiles when a stalled goal has no linked run.
    Check that each suggested verification can use the goal record or an available source.
    [Local goal-review comparison](main-agent-capability-trials.md#comparing-local-models-on-goals-without-a-linked-run-2026-12-13)
- [x] Replace one request-specific response path with model-led use of the existing shell or capability. Compare
  verified results, denial, Stop, tokens, and voice latency on the daily profile with varied wording and inputs.
  Show evidence for retaining any optional skill. [Removal experiment](jarvis-learning.md#remove-task-specific-code-with-a-measured-replacement)
  - [x] Compare exact CSV totals with the shortcut active and bypassed on the daily local 9B profile.
    Verify the source, rejection and Stop. Inspect the spoken result for contradictory totals. Retain the
    shortcut after the model-led repeat spoke 45 despite a verified total of 44.
    [CSV audit](main-agent-capability-trials.md#auditing-the-spoken-csv-total-shortcut-2026-12-13)
  - [x] Repeat the CSV and calendar comparisons on local 27B through paired PCM input and synthesized
    replies. Check changed data and a local date rollover against fresh approved receipts.
    [Paired comparison](main-agent-capability-trials.md#paired-totals-and-calendar-rollover-2026-12-23)
  - [x] Verify that a common label in different fields triggers a spoken choice. Repeat after a fresh
    read changes both values and column order. Check the earlier snapshot remains available for comparison.
    Both 9B and 27B passed generated WAV input and paired WebSocket input with a verified PCM reply.
    [Reproduction](../evals/README.md#compare-spoken-inventory-reports)
  - [ ] Have a person choose between similar-sounding fields by voice on a paired device. Try a short
    answer, ask for a reread after a change in column order, and check the spoken result.
  - [x] In a disposable voice session, activate a reviewed procedure that asks which column the owner means
    when a label matches two columns. Compare with the current answer. Measure the clarification latency
    and remove the fixture binding through review.
    [CSV audit](main-agent-capability-trials.md#auditing-the-spoken-csv-total-shortcut-2026-12-13)
  - [x] From a failed reviewed file read, recover the exact missing filename in a fresh paired-voice turn.
    Confirm the reply asks for its location and Stop still prevents late approvals.
    [CSV audit](main-agent-capability-trials.md#auditing-the-spoken-csv-total-shortcut-2026-12-13)
  - [x] Compare the calendar shortcut with the model-led reply using the selected 27B model. Repeat with a
    reordered export, a local midnight rollover, and two events with the same name. Retain the shortcut after
    the model-led rollover reply omitted the local date.
    [Calendar audit](main-agent-capability-trials.md#auditing-the-spoken-calendar-shortcut-and-model-timeout-2026-12-13)
  - [x] Replace a reviewed calendar export between paired voice turns. Confirm an explicit reread gets a new
    owner-approved receipt and speaks the updated room and local date. Verify that denying a review and using Stop
    keep the pending reads from executing.
  - [x] Compare the spoken shortage formatter with a model-led reply on the daily 27B for a shortage, a named
    reread after the file changes, and a fully stocked file. Verify fresh receipts, denial, Stop, and spoken output.
    The first model-led replies included unrequested stock details, so that version retained the structured report.
    [Spoken shortage trial](main-agent-capability-trials.md#checking-spoken-shortage-reports-against-fresh-receipts-2026-12-13)
  - [x] Remove automatic shell command selection after an unfinished fallback. Compare with the previous
    version under identical failed checks.
    [Utility recovery trial](main-agent-capability-trials.md#choosing-a-fallback-after-a-missing-utility-2026-12-14)
  - [x] Replace the spoken shortage formatter with a bundled skill on the daily 27B profile. Compare with
    no guidance and a reviewed procedure. Test fresh reads, rearranged columns, blank and conflicting
    quantities, fractions, an unrelated count, rejected access and Stop. Verify when the skill loads.
    [Spoken report comparison](main-agent-capability-trials.md#moving-a-spoken-report-into-a-skill-2026-12-21)
  - [ ] Repeat with a human listener and a physical app. Check “Clips” versus “clicks,” “washers”
    versus “washes,” and “blank” versus “black.” Confirm the smaller model can complete the same
    reviewed tasks within its voice deadline before recommending it for daily use.
- [ ] Verify that the main agent can inspect the owner's authorized Agency records using existing capabilities. Test a
  narrowed child workflow or standing job, cross-owner lookups, and source material that claims to grant permission.
  Inspect the saved record as the owner. Correct, expire, or forget it and verify summaries, retrieval, and replayed
  batches respect that decision.
  - [x] Archive the source of an evaluated and approved learned procedure. Verify fresh paired voice after an API
    restart, rejection of a pending binding review, reuse after explicit restoration, and suppression after deletion.
    [Source withdrawal trial](main-agent-capability-trials.md#withdrawing-the-source-of-a-learned-procedure-2026-12-14)

- [x] Give a live conversation access to local Ollama while an automatic workflow review is in progress. Verify
  the original review can be reclaimed without spending a retry simply because the user spoke.
  [Foreground voice trial](main-agent-capability-trials.md#foreground-voice-and-automatic-workflow-reviews-2026-12-12)
- [x] Give the workflow reviewer the verified launch approval from the originating conversation and confirm
  that it persists with the review. Keep separate approvals for delegated operations.
  [Conversation approval trial](main-agent-capability-trials.md#verifying-the-original-conversation-approval-in-a-workflow-review)
- [ ] Give the Main Agent access to its own allowed run outcomes, failed tool receipts, owner corrections, and workflow
  monitor events. Verify it can attribute a failure to a source, apply the workspace's retention policy, and reuse a
  validated lesson on a later request. Use local evaluation fixtures derived from observed failures and expected results.
  - [x] Start a fresh voice session and use the existing execution capabilities to find an owned tool test that failed
    its assertion. Verify the saved run and terminal failure event expose the result and case verdict. Speak the
    expected and actual results and keep foreign execution access covered by the existing permissions tests.
    [Failed tool case trial](main-agent-capability-trials.md#reading-a-failed-generated-tool-case-from-voice-2026-12-12)
  - [x] Start with a failure emitted by a native workflow monitor and follow the finding to the original tool event.
    Verify the paired-voice reply as a non-admin owner and confirm unlinked findings can expire while the original
    run evidence remains. [Workflow monitor trial](main-agent-capability-trials.md#investigating-a-workflow-monitor-finding-by-voice-2026-12-12)
  - [x] Link a Main Agent draft to the monitor finding and execution. Fill the validation and rollback fields through
    the existing draft tool. Verify the retained draft keeps its source finding past expiry while an unlinked finding
    expires. [Workflow monitor trial](main-agent-capability-trials.md#investigating-a-workflow-monitor-finding-by-voice-2026-12-12)
  - [x] Approve a monitored workflow change and validate its lesson against a comparable run. Ask for the lesson
    in a fresh paired voice conversation, verify the owned workflow's evidence and spoken result, and exercise
    workspace isolation and archive behavior. [Validated lesson trial](main-agent-capability-trials.md#recalling-a-validated-workflow-lesson-by-voice-2026-12-12)
- [ ] Exercise the full cycle for an instruction or skill and a tool improvement. Observe a real failure, check for an
  existing capability, propose a versioned change, run the candidate against baseline and unrelated regressions in
  isolation, review the diff and evidence, apply the reviewed revision, and prove that a fresh request performs better.
  Verify stale approval rejection, rollback, and that a failed candidate leaves the active version in service.
  - [x] Have the local Main Agent inspect a supplied failure transcript and propose its own instruction change.
    Compare the pending revision with the active instructions on the same voice workflow and a separate voice task.
    Reject the slower candidate through normal review and verify that the active definition is preserved.
    [Instruction proposal trial](main-agent-capability-trials.md#evaluating-a-main-agent-instruction-proposal-2026-12-12)
  - [x] Have the local Main Agent propose a saved instruction from a fixture owner's correction. Compare its spoken
    result in a fresh session and verify an explicit one-off override. Approve the exact evaluated version, reject a
    stale review, and verify spoken behavior after adoption and after an approved rollback.
    [Voice preference trial](main-agent-capability-trials.md#reviewing-a-learned-voice-preference-2026-12-12)
  - [x] Evaluate local Ollama's generated-tool revision from a retained failing receipt and a fixture owner's domain
    correction. Stage it separately, verify the failed case and holdouts, and preserve the active grant when a candidate
    fails. Approve the passing revision, reject a stale review, verify a fresh spoken result, and roll back the grant.
    [Failed tool case trial](main-agent-capability-trials.md#reading-a-failed-generated-tool-case-from-voice-2026-12-12)
  - [x] Carry a monitor-linked draft through voice scaffolding, a reviewed terminal edit, reviewed publication, and
    an owned case batch. Reject publication when source changes during review, then bind the fresh publication and
    passing batch to the same fingerprint. Check the installed helper still serves its previous passing case.
    [Governed staging trial](main-agent-capability-trials.md#governed-staging-of-the-monitored-tool-revision-2026-12-12)
  - [x] Adopt the tested monitor candidate through a workflow revision review. Refuse a stale duplicate review,
    run the approved revision from paired voice, and speak its saved result. Replay the approved rollback and verify
    the prior validator's behavior on a fresh run.
    [Workflow adoption trial](main-agent-capability-trials.md#adopting-the-monitored-workflow-revision-by-voice-2026-12-12)
- [ ] Keep improvement autonomy within Agency's governance. A run or approved Operator can gather evidence, launch
  bounded evaluations, and prepare proposals. Promotion follows the target's existing owner and approval policy. Model
  instructions, skills, curated lessons, tools and profiles are the first training surfaces. Any later weight or adapter
  training uses a separately evaluated local candidate and the same adoption and rollback checks.
  - [x] Run a real local Ollama timer decision under a one-run Operator plan. Verify that the queued workflow
    needs a separate case-test approval, retains owner-scoped results with the tested fingerprint, and leaves
    active grants intact. [Operator evaluation trial](main-agent-capability-trials.md#one-shot-operator-evaluation-of-a-generated-candidate-2026-12-13)
  - [x] Ask about those results in a fresh voice conversation with the candidate and goal IDs in the agent's
    workspace instructions. Verify a successful evidence receipt and the spoken case count.
  - [x] Repeat the fresh voice lookup with only the spoken candidate name. Verify that a shortened name
    resolves against owned results, the reply matches the case verdict in the receipt, and ambiguous
    matches return choices without a verdict. [Named evidence trial](main-agent-capability-trials.md#finding-saved-candidate-tests-by-spoken-name-2026-12-13)
- [ ] Accept the whole system through real owner journeys. Run comparable baseline and candidate cases, preserve receipts
  for each outcome, and confirm the selected daily model is responsive enough. Passing synthetic fixtures supports this
  gate. Owner acceptance still requires the actual devices and intended local deployment.

## Starting point

- [x] Full main-agent chat starts with `run_command` and `agency_capability`. Agency previously completed terminal,
  managed browser, and workflow trials with the Codex adapter. [Live harness trials](main-agent-capability-trials.md#terminal-first-live-trials-on-windows-2026-12-08)
- [x] The Windows host can reach local Ollama and lists installed models. Start the first trial with `qwen3.5:9b`
  because it is already installed. Select the daily profile based on the acceptance results on this machine.
- [x] Agency has audio transcription, speech and announcement contracts, and voice generation. The existing realtime
  transcription path uses OpenAI. The chat microphone now sends a recording to the local conversation upload and
  reply-audio API. [Recorded turn API](frontend-api.md#recorded-conversation-turns)
- [x] Native agent nodes and child workflow execution provide foundations for delegation. Verify the main agent can
  be used as a scoped contributor and can return a result that the calling workflow consumes. [Harness overview](agent-harness.md)

Use the existing Agency chat on Windows as the first acceptance surface. Use the user's paired browser and actual voice
for the final interaction trials. Use isolated fixtures while developing the execution paths. Keep speech provider
selection visible and prefer local speech processing where it works with the selected surface. Record which provider
receives audio in each voice trial.

The [first Ollama baseline](main-agent-capability-trials.md#local-ollama-voice-assistant-baseline-2026-12-08) verified a
managed page extraction and surfaced issues in the PowerShell and audio paths. The remaining checkboxes track acceptance
on the selected daily profile and voice surface.

## Next acceptance priorities

For the next implementation pass, start at [Where to resume](#where-to-resume).
Use the [shared release checklist](#shared-release-checklist) and compare
[answers against evidence](#verify-answers-against-evidence) on both products. Run
the [owner session](#owner-session-in-assistant) separately on each build. Record
the first audible response and any discrepancy between text, playback and receipts.

1. Verify the paired phone's microphone, playback, hands-free activation, Stop, and reconnect over private HTTPS.
   Repeat the Android screen-off trial on a physical phone, then use the same conversation for the glasses trial.
   Repeat spoken interruption on the physical audio routes and check lock-screen behavior. Take a photo on the
   phone and ask about it by voice. Repeat with a still from the glasses when the owner's device exposes one.
   Test a repeated wake phrase during the follow-up window as well as a follow-up that starts with the question.
2. Repeat the [paired recall comparison](main-agent-capability-trials.md#paired-voice-recall-with-competing-topics-2026-12-21)
   across a physical disconnect and reconnect. Measure time to audible speech. Recheck the
   [27B comparison](main-agent-capability-trials.md#paired-totals-and-calendar-rollover-2026-12-23)
   with owner recordings, including a name misheard as a different word.
   Repeat the [live and recorded correction](main-agent-capability-trials.md#correcting-a-trip-across-voice-modes)
   with new details. Check that the listener can distinguish the time and gate.
   [Busy-day learning trial](main-agent-capability-trials.md#busy-day-learning-and-monitor-evidence-2026-12-13)
   [Voice CSV audit](main-agent-capability-trials.md#auditing-the-spoken-csv-total-shortcut-2026-12-13)
   [Voice shortage audit](main-agent-capability-trials.md#checking-spoken-shortage-reports-against-fresh-receipts-2026-12-13)
   [Implementation order](jarvis-learning.md#implementation-order)
3. Run three everyday requests with the owner's usual hardware. Check a local file, combine a paired app or Chrome tab
   with a local source, and delegate research from a workflow. Include a correction and Stop. Retain model and speech
   provider details, the expected result and receipts, and timing to first sound and verified result. Compare the 9B and
   35B profiles against those same tasks before changing the daily profile. Repeat the reviewed terminal read on native
   macOS. [Local model comparison](main-agent-capability-trials.md#local-model-comparison-for-mixed-sources-and-delegation-2026-12-12)

## 1. Establish a capable Ollama main-agent baseline

- [x] Save and exercise an isolated Ollama model profile through the normal main-agent setup and conversation paths.
  Capture the provider, exact model, available tools, and model request timings in the run evidence.
- [x] Verify the standard saved Ollama URL supports installed-model discovery, profile health, and a reviewed terminal
  turn under the default host policy on native Windows and in Docker. [Native terminal evidence](main-agent-capability-trials.md#native-terminal-acceptance-with-local-ollama-2026-12-08)
- [x] Run the file calculation, public web check, and correction after the first answer in fresh isolated chats.
  Verify the tool receipts, text results, and reply audio. The Docker-backed candidate uses local Faster Whisper
  `base.en` with local Ollama `qwen3.5:9b` on CPU. [Recorded speech and practical trials](main-agent-capability-trials.md#offline-recorded-speech-comparison-on-windows-and-docker-2026-12-08)
- [x] Exercise both compact entry points. Use `run_command` for a local operation and `agency_capability` for a
  managed operation the shell cannot perform in that context. Check schema validation, tool and approval receipts,
  and the returned evidence. [Isolated voice action trials](main-agent-capability-trials.md#voice-driven-terminal-and-browser-work-on-windows-2026-12-08)
- [x] Exercise each tool-use failure observed in the baseline. Check argument repair, recovery from a failed tool call,
  correct continuation after review, and accurate reporting when the request cannot proceed. Use these results to
  decide whether to adjust the harness or compare another installed Ollama model.
  - [x] On native Windows, replay the PowerShell parameter failure and the successful exit with an empty wrong-column
    result. Verify new reviews, a complete read or a sum over every row, and the reply on the original turn.
    [PowerShell baseline recovery](main-agent-capability-trials.md#native-powershell-baseline-recovery-2026-12-08)
  - [x] Confirm that capability discovery written as shell text returns a correction, then verify the model uses
    the discovery function and makes the managed page read. [Initial baseline](main-agent-capability-trials.md#local-ollama-voice-assistant-baseline-2026-12-08)
  - [x] Verify Ollama recovery before a tool proposal and after a successful reviewed receipt. Confirm that the
    CPU retry preserves the post-review context. [Workflow recovery](main-agent-capability-trials.md#verified-workflow-briefing-handoffs-on-windows-2026-12-08) ·
    [Live voice recovery](main-agent-capability-trials.md#live-voice-cpu-fallback-after-a-reviewed-read-2026-12-08)
  - [x] Verify malformed terminal arguments are corrected before review and the approved command returns evidence.
    [Terminal recovery trial](main-agent-capability-trials.md#terminal-repair-and-calendar-export-on-windows-2026-12-08)
  - [x] Use both real Ollama profiles on the same recorded missing-utility case. Verify that the fallback remains
    pending until a reviewed source read, the exact answer is spoken, and the file is preserved.
    [Scoped terminal recovery](main-agent-capability-trials.md#scoped-terminal-recovery-on-both-ollama-profiles-2026-12-12)
  - [x] Replay a spoken calculation where an approved filter returns no value and a capped preview misses a later
    matching row. Verify Agency withholds the unsupported subtotals, completes a broader reviewed read, and says
    the value supported by the full scan. [File calculation recovery](main-agent-capability-trials.md#spoken-file-calculation-recovery-after-empty-and-limited-reads-2026-12-08)
  - [x] Verify an explicit whole-column total from a complete reviewed delimited file. Reproduce the incorrect
    model sum and verify the browser speaks the value calculated from the approved rows.
    [Reviewed calculation trial](main-agent-capability-trials.md#live-voice-runner-stability-on-windows-2026-12-08)
  - [x] Repeat a spoken correction that names one group after the first total. Confirm a fresh full read and
    exact row selection. Check both the label and the subtotal in speech, and verify that ambiguous scopes
    retain the usual evidence and clarification path.
    [Named subtotal trial](main-agent-capability-trials.md#reviewed-named-subtotals-in-live-voice-2026-12-08)
  - [x] Replay the Windows recording that misrecognizes “Oak only” after spoken Stop. Verify that the unsupported
    row labels stay out of the reply, the canceled command stays closed, and a new reviewed read grounds the
    spoken clarification. Repeat with ordinary Ollama generation. [Spoken label recovery](main-agent-capability-trials.md#spoken-label-recovery-after-a-mistranscribed-follow-up-2026-12-08)
- [x] Configure the selected local profile as the owner's Main Agent. Verify the linked agent and its default workflow
  use the saved Ollama profile. [Owner workstation activation](main-agent-capability-trials.md#owner-workstation-voice-trials-on-windows-2026-12-08)
- [x] Repeat the recorded file and page tasks on that profile in fresh and existing owner conversations. Verify
  changes to the requested subtotal after a reviewed action, complete a public-page read without invalid-argument
  retries, and check the WAV replies and tool receipts.
  [Deployed recorded trials](main-agent-capability-trials.md#owner-workstation-voice-trials-on-windows-2026-12-08)
- [x] Measure first-turn model input on everyday requests and use the results to tune when the main chat
  presents setup instructions. Verify the file and public page through recorded turns and repeat scoped workflow
  delegation. [Terminal-first prompt trials](main-agent-capability-trials.md#terminal-first-prompt-comparison-on-windows-2026-12-08)
- [x] Compare a shorter terminal description with the previous instructions on the same model and file task.
  Keep the backend OS, shell, and workspace facts available and let Ollama choose the commands. Verify the
  answer, approval count, and input tokens. [Terminal description trial](main-agent-capability-trials.md#terminal-instruction-ablation-on-windows-2026-12-12)
- [x] Keep capability discovery inside one function, with caller-scoped groups and schemas on demand. Verify the
  shorter description on the same reviewed file and managed browser tasks. Record model input tokens and tool
  receipts. [Capability discovery trial](main-agent-capability-trials.md#capability-discovery-and-prompt-comparison-2026-12-13)
- [x] Browse every granted operation through the same capability function. Reach custom and MCP operations after
  the first page, page through a group and through ranked results, and verify that call validation still applies.
  [Discovery and model comparison evidence](main-agent-capability-trials.md#comparing-the-main-agent-with-direct-ollama-2026-12-13)
- [x] Run an initial raw-model comparison for fresh reasoning, creative writing, and coding requests without tool
  calls. Score the user's constraints and record correctness and input size on two local profiles.
  [Direct Ollama comparison](main-agent-capability-trials.md#comparing-the-main-agent-with-direct-ollama-2026-12-13)
- [ ] Verify exact response format on new typed and spoken requests. Include requests that need reasoning and a
  one-line answer. Compare the transcript, raw model and Main Agent before changing broader instructions.
  - [x] Compare five fresh tasks through typed chat, paired voice, and matched direct requests on the warm daily
    Qwen3.8 27B runner. Compare native thinking settings and score the exact saved reply independently of audio.
    Replay the observed duplicate reply through the paired speech endpoint and verify it plays once.
    [Daily exact-reply comparison](main-agent-capability-trials.md#comparing-exact-typed-and-spoken-replies-on-the-daily-model-2026-12-14)
  - [x] Repeat the five tasks with the larger local recognizer and the 280-token thinking profile. Verify the
    spoken equals-sign instruction. Replay the observed empty capped reply and verify a six-word answer arrives
    in the same paired turn using the same budget.
- [x] Repeat the shorter-instruction comparison on mixed local and app data, recovery from a missing utility,
  and work delegated by a workflow. Compare both Ollama profiles before removing guidance that a weaker model
  still uses to finish correctly.
  - [x] Run the missing-utility recovery with both prompt variants on 9B and 35B. Compare the approval scope,
    tool receipts, spoken result, and first model input. [Calendar guidance comparison](main-agent-capability-trials.md#missing-calendar-utility)
  - [x] Compare both prompt variants on 9B and 35B using the app-first inventory recording. Verify the paired
    read, approved terminal receipt, and spoken shortages. [Mixed-source guidance comparison](main-agent-capability-trials.md#combining-app-and-terminal-data)
  - [x] Compare both prompt variants on 9B and 35B when a saved workflow delegates a reviewed terminal read
    to the Main Agent and the user asks for the result aloud. Compare the actual call count and total usage,
    including the 35B run that took an extra capability call with the compact prompt.
    [Delegation guidance comparison](main-agent-capability-trials.md#workflow-delegation-and-spoken-readback)
- [x] Compare CPU and automatic CUDA at the same 12,288-token context. Repeat the recorded file total, a fresh
  reviewed correction, managed public page, workflow handoff, and local image analysis. Verify GPU use on the
  regular Ollama server and save the timings. [Runner comparison](main-agent-capability-trials.md#cuda-and-cpu-comparison-for-the-local-voice-profile-2026-12-08)
- [x] Verify the accelerated profile across successive live turns with approved reads. Exercise both runner reuse
  and a cold load. If CUDA fails, verify the CPU retry returns the result from the existing receipt without running
  the command again.
  [Live runner stability trial](main-agent-capability-trials.md#live-voice-runner-stability-on-windows-2026-12-08)
  - [x] Compare the installed Gemma package and a refreshed official copy in an isolated model store. Repeat the
    recorded total, fresh correction, managed browse, structured handoff, and image check.
    [Refreshed model trials](main-agent-capability-trials.md#refreshed-local-gemma-trials-on-windows-2026-12-08)
  - [x] Repeat the reviewed live total and spoken correction with refreshed Gemma on CUDA after a cold load
    and with a warm runner. Verify the results, readback, and one terminal receipt per approval. Save the model
    as an optional local voice profile and verify it on the workstation's regular Ollama server.
  - [x] Confirm a real Gemma CUDA error recovers on CPU in a delegated workflow. Inject a separate model
    error after its browser receipt and verify that the CPU request retains that receipt and the workflow
    keeps a single browser call.
    [Workflow fallback evidence](main-agent-capability-trials.md#verified-workflow-briefing-handoffs-on-windows-2026-12-08)
  - [x] Exercise an approved live voice read from a cold Gemma load and a follow-up with the warm runner. Inject a
    CUDA response error after the follow-up read. Verify the CPU reply reuses the exact terminal receipt, plays
    aloud, and creates no extra approval or command execution.
    [Live voice fallback evidence](main-agent-capability-trials.md#live-voice-cpu-fallback-after-a-reviewed-read-2026-12-08)
  - [x] Verify that a real 27B CUDA failure before a command and an injected failure after its receipt
    recover with unchanged inference settings, one approval and one execution.
    [Reviewed read trial](main-agent-capability-trials.md#recovering-local-ollama-after-a-cuda-failure-2026-12-14)
  - [x] Inject a stalled preload and a CUDA error in an isolated paired session. Verify the primary deadline
    releases abandoned work, the local backup speaks the result and handles the next turn during cooldown, and
    a scheduled step yields on accepted voice and completes afterward.
    [Runner recovery trial](main-agent-capability-trials.md#bounding-a-stalled-voice-preload-and-recovering-a-scheduled-runner-2026-12-13)
  - [x] Exhaust the model chain after an approved operation leaves a receipt. Read the saved result aloud by
    paired voice and repeat the recording receipt. Verify one original operation, one readback, and owner scope.
    [Saved result readback trial](main-agent-capability-trials.md#reading-an-approved-result-aloud-during-a-model-outage-2026-12-13)
  - [x] Exhaust two missing Ollama models and hear the brief failure. Add a configured, installed fallback,
    retry in the same paired conversation, and verify one approved read and its spoken result.
    [Missing model recovery trial](main-agent-capability-trials.md#recovering-paired-voice-after-ollama-models-are-missing-2026-12-13)

For profile comparison, use the same recorded requests in fresh chats. Put `Oak,11`, `Pine,7`, `Oak,7`, and
`Elm,19` below `team,points` in a scratch `scores.csv`. Ask for all points, then correct the request to Oak only in
the same chat. Verify 44 and 18 from the source and the tool receipts. In a separate chat, ask for the title of
`https://example.com/` through the managed browser and verify the page receipt. Record upload-to-verified-text time,
speech synthesis time, model calls, and any runner error. Compare the same context and model options across CPU and
GPU trials when both are available.

## 2. Make recorded voice a complete main-agent turn

- [x] Start the Docker backend with an empty speech model volume. Verify the first voice request identifies
  `./agency voice-setup`, the installer verifies and persists the model, and retry reuses the original
  recording ID. Repeat offline transcription from the installed model.
  [Fresh local voice setup evidence](main-agent-capability-trials.md#fresh-local-voice-setup-on-windows-2026-12-12)
- [x] Prove the backend audio-to-reply path with synthetic audio, local speech providers, and a real Ollama model.
  Record which parts still need a human voice and browser trial. [Recorded voice evidence](main-agent-capability-trials.md#recorded-voice-api-trial-on-windows-2026-12-08)
  - [x] Repeat recorded WAV and paired PCM requests on Gemma 26B and Qwen 27B. Verify the approval audio,
    a fresh receipt after a change, reordered columns, invalid data and the transcribed reply. Confirm
    rejection and Stop prevent execution. [File and audio checks](../evals/voice-file-coverage.md)
  - [ ] Repeat on unfamiliar owner files, including one too large to read into context. Check the
    selected rows and quantities against the source and time the first audible feedback separately.
- [x] Connect the chat microphone and audio attachments to the recorded voice API. In a browser fixture, verify the
  transcript, automatic playback, playback controls, and typed recovery in the same conversation.
  [Recorded chat evidence](main-agent-capability-trials.md#recorded-voice-in-assistant-chat-on-windows-2026-12-08)
  - [x] Repeat from a fresh browser sign-in using the deployed runtime images, local `small.en`, and synthetic
    microphone input. Verify the recorded reply, live tool approvals, and final audio playback.
    [Installed runtime parity](main-agent-capability-trials.md#browser-voice-on-the-deployed-runtime-images-2026-12-12)
- [ ] Verify audio capture and reply playback using the owner's microphone and speakers. Check that a spoken follow-up
  uses context from a typed turn and that a typed follow-up uses context from a spoken turn.
  - [x] Verify both handoffs in a scratch chat with real local speech processing and the daily Ollama profile. Check
    that an unclear spoken change leaves the confirmed value in context, and that a clear repeat updates it.
    [Typed and spoken context evidence](main-agent-capability-trials.md#typed-and-spoken-workshop-context-on-windows-2026-12-08)
  - [ ] Verify that an unclear spoken correction prompts for the missing detail before the owner has to repeat it.
    - [x] Replay the unclear start-time correction. Verify that Agency asks aloud for the missing time, preserves
      the earlier value in a typed follow-up, and accepts a clear spoken correction in the same chat.
      [Start-time clarification trial](main-agent-capability-trials.md#local-speech-recognizer-comparison-and-spoken-start-time-clarification-2026-12-08)
- [x] Route the transcript through the same authorized main-agent turn used for typed requests, including Ollama tool
  selection and any required review. Expose the result and its evidence in the conversation.
- [x] Play a spoken reply by default for a spoken request. Keep the transcript and allow the user to mute playback or
  switch to text. Test both a quick question and an action with a spoken result.
- [x] Play a saved tabular result through local speech engines on Windows and in Docker. Verify that narration
  pairs the values with their column labels and that the displayed Markdown stays intact.
  [Spoken comparison evidence](main-agent-capability-trials.md#spoken-comparison-replies-2026-12-08)
- [x] Verify a long request through an attached recording. Hear an acknowledgement, then a review and an update
  during the approved continuation. Verify the local tool result and the spoken reply. Check that a queued workflow
  is described as queued and its completion reflects the saved outcome.
  [Recorded progress and queue evidence](main-agent-capability-trials.md#spoken-progress-for-long-turns-on-windows-2026-12-08)
- [x] Test silence, unclear speech, failed transcription, failed playback, microphone permission denial, and device
  disconnection in an isolated Windows browser run. Verify recording retry, replay of the saved answer, and typed
  recovery in the same conversation. [Voice recovery evidence](main-agent-capability-trials.md#voice-input-and-playback-recovery-on-windows-2026-12-08)
- [ ] Repeat voice failure recovery on the owner's physical microphone and output device.

## 3. Make live voice useful while Agency works

- [x] Verify a hands-free browser session with synthetic audio and local Ollama. Capture successive utterances,
  interrupt playback with a correction, and release the microphone when ending the session.
  [Live voice evidence](main-agent-capability-trials.md#hands-free-voice-in-assistant-chat-on-windows-2026-12-08)
- [x] Verify that speaking “stop” during an active model turn reaches the existing Stop control, persists the
  scoped cancellation, and plays an acknowledgment.
- [x] Speak “stop” while a live voice request awaits approval. Verify the review closes, a late approval is
  refused, the old command does not run, and the same session can accept a new utterance.
  [Live voice review Stop evidence](main-agent-capability-trials.md#live-voice-stop-during-a-pending-review-on-windows-2026-12-08)
- [x] Say “Stop, then …” in one recording while a review is pending. Verify the old review closes, the
  correction starts a fresh voice turn with its own review, and the result is spoken. Verify a retry of the
  accepted recording reuses both turn identities.
  [Combined stop and correction evidence](main-agent-capability-trials.md#combined-voice-stop-and-correction-on-windows-2026-12-12)
- [x] With paired synthetic audio on local 9B and 27B, correct a misheard filename using “Stop and …”
  while approval is pending. Retry the correction and recorded follow-up. Confirm a single corrected
  read, no model call for repeated Stop alone, and no reuse of the cancelled prompt or approval.
  [Paired correction and replay](main-agent-capability-trials.md#correcting-a-misheard-file-before-terminal-approval-2026-12-14)
- [x] Exceed the live capture limit and continue speaking. Verify the browser discards the entire utterance,
  shows how to retry, and sends only a new request spoken after a pause. Verify local playback of its reply.
  [Overlong live voice evidence](main-agent-capability-trials.md#overlong-live-voice-recovery-on-windows-2026-12-12)
- [x] Speak a correction before the acknowledgment for the previous recording arrives. Verify the browser
  retains the follow-up, sends it once after the first receipt, and applies Stop to the original review.
  Check that retry can release the follow-up and ending live voice discards any unsent audio.
  [Queued live correction evidence](main-agent-capability-trials.md#queuing-a-live-voice-correction-on-windows-2026-12-12)
- [x] Speak several independent follow-ups while an older audio upload awaits its receipt. Verify the three waiting
  recordings become separate turns in order, the capacity notice identifies when to repeat a recording, and older
  replies remain playable. Lose the receipt of a follow-up and verify the retry reuses its original turn without
  cancelling the earlier request. [Multiple live requests evidence](main-agent-capability-trials.md#several-live-voice-requests-while-an-upload-is-pending-on-windows-2026-12-12)
- [x] Reject a live recording through local speech recognition while it has valid follow-ups waiting. Verify the
  repeat notice stays visible, both later requests get their own answers, and the earlier review stays pending.
  [Rejected recording evidence](main-agent-capability-trials.md#live-voice-recovery-after-a-rejected-recording-on-windows-2026-12-12)
- [x] Verify that a terminal calculation in the live browser session speaks its review request and verified result.
  [Voice-driven terminal evidence](main-agent-capability-trials.md#voice-driven-terminal-and-browser-work-on-windows-2026-12-08)
- [ ] Start and end a microphone session from the chat. Verify captured speech becomes a turn, Ollama produces the
  answer, and the active output device plays it.
- [ ] Interrupt a spoken answer and issue a correction. Verify playback stops promptly and the agent follows the
  newest instruction. Verify an explicit request to stop work also reaches the active execution controls.
  - [x] In the paired browser, speak a Stop with a correction while a review is pending. Verify the old review
    closes and the new request receives its own scoped receipt and spoken result. Interrupt a finished answer
    during playback and verify the subsequent shorter answer aloud.
    [Paired manual interruption trial](main-agent-capability-trials.md#manual-voice-interruption-in-the-paired-companion-2026-12-12)
  - [x] In the paired browser, record two requests, reload while both reviews are pending, and speak Stop for
    the first request. Verify the second review remains available, the result stays silent while another request
    is selected, and the selected reply plays on demand.
    [Paired overlap trial](main-agent-capability-trials.md#overlapping-requests-in-the-paired-companion-2026-12-13)
  - [x] Change the selected request after a wake, before the microphone confirms speech. Verify
    that buffered speech cannot send Stop to the newly selected review. Confirm the next wake
    targets that review and a stale wake opens no connection in the paired browser.
    [Switching requests during a wake](../evals/delegated-corrections.md#switching-requests-during-a-wake)
- [x] Run a terminal task during live voice with synthetic Windows input. Hear acknowledgement and the review request,
  approve the command, and verify that chat starts playback of a progress update and the verified result.
  [Spoken progress trial](main-agent-capability-trials.md#spoken-progress-for-long-turns-on-windows-2026-12-08)
- [x] Time browser-fed speech through Faster Whisper and Ollama, including a fresh reviewed read for a spoken
  correction. Verify the scope of both receipts, audio playback, and local readback of the final replies.
  [Live timing and CPU retry evidence](main-agent-capability-trials.md#live-voice-runner-stability-on-windows-2026-12-08)
- [ ] Repeat the live progress journey with the owner's daily model, microphone, and output device.
- [x] Verify that resending an accepted recording after a lost connection keeps one turn, one model request, and
  one spoken reply. Verify that resending spoken Stop reuses the same control receipt.
  [Voice retry evidence](main-agent-capability-trials.md#voice-upload-recovery-on-windows-2026-12-08)
- [x] Stop the backend after it saves a recording but before a worker claims it. Verify that concurrent
  retries or the next startup complete the saved turn once, using the original transcript and receipt.
  [Voice restart recovery evidence](main-agent-capability-trials.md#recovering-recorded-voice-after-a-backend-restart-2026-12-12)
- [x] Interrupt the backend after a recorded turn has started. Reopen the conversation and select
  **Stop and edit transcript**. Verify the old turn's Stop is saved and the transcript remains a draft
  until the user sends it. Check the new turn's review and result.
  [Claimed voice recovery evidence](main-agent-capability-trials.md#editing-a-voice-request-after-a-worker-restart-2026-12-12)
- [x] Reopen a saved voice conversation in a fresh signed-in browser. Replay the saved reply on request.
  Rejoin again while a spoken task has a pending review and verify a new spoken Stop targets that exact turn.
  [Rejoined voice evidence](main-agent-capability-trials.md#rejoining-a-live-voice-conversation-on-windows-2026-12-12)
- [x] Start an ordinary voice follow-up while the original task is running. Use **Stop this turn** on the original
  request and verify the newer answer completes. Repeat after the newer answer completes and the chat reopens.
  Verify spoken Stop targets the remaining task. [Overlapping voice Stop evidence](main-agent-capability-trials.md#stopping-overlapping-live-voice-tasks-on-windows-2026-12-12)
- [x] Launch a saved workflow by voice and ask a separate question while it runs. Verify the workflow's outcome
  plays once after the newer reply and **Play outcome** in reopened history replays the same result message
  without starting another run. [Late workflow outcome evidence](main-agent-capability-trials.md#late-workflow-outcome-playback-on-windows-2026-12-12)
- [ ] Verify the owner's microphone timing and retry behavior on their network. Include a fresh utterance after a
  dropout and rejoining a conversation from a new browser session.
  - [x] Exercise automatic retry, manual retry after a long outage, discard, mute, hiding the
    page and forgetting the pairing while waiting. Check that the browser cannot submit the old
    recording automatically after the wait has been cancelled.
    [Playback and retry tests](../tests/voice_companion_playback.test.mjs)
- [ ] Measure the time from end of speech to the first audible response and to the verified result. Review those
  timings with the owner on their actual mic, speakers, and selected local model.

## 4. Solve everyday requests with the consolidated tools

- [x] With authoritative routing enabled, continue an earlier task from a short follow-up. Verify that the local
  model can still reach a granted tool through the compact interface and that review and readback work. Check that
  proposed clarifications can use recent context and that a creative request can use the model directly.
  [Local Ollama and routing trial](main-agent-capability-trials.md#keeping-the-main-agents-capabilities-available-after-intent-routing-2026-12-13)
- [x] Complete an isolated local task and a public-page task from synthetic speech. Verify the PowerShell result
  and its review receipt, the managed browser result, and the reply audio for both tasks.
  [Voice-driven tool evidence](main-agent-capability-trials.md#voice-driven-terminal-and-browser-work-on-windows-2026-12-08)
- [ ] Run the same read-only scratch-file task through the main agent on Windows and macOS. Verify the selected
  shell, host, working directory, exit status, and answer. Include Windows PowerShell and Bash on a Mac. Keep
  automated shell smoke coverage and a live Mac acceptance run in the evidence.
  [Native terminal test](testing.md#verify-the-main-agents-native-terminal-with-local-ollama)
  - [x] Repeat on native Windows using the real local model and record the approved PowerShell read, exit status,
    scratch working directory, and independently checked reply. Verify a plain-language read selects a command
    the native shell can run and that the receipt identifies the OS even when stdout only contains the file contents.
    [Terminal receipt trials](main-agent-capability-trials.md#terminal-runtime-receipts-and-windows-shell-recovery-2026-12-12)
  - [ ] Run the same fixture on native macOS and record a Bash receipt that identifies the host as `Darwin`.
- [ ] Repeat representative everyday tasks with the owner's voice on the daily profile, such as checking a supplied
  plan against a public page and explaining what the owner needs to do tomorrow.
  - [x] Run the plan-and-notice fixture without supplying the filename or URL in the recording or the agent's
    instructions. Verify the scoped terminal read, the managed extraction, and the spoken changes.
    [Spoken workshop trial](main-agent-capability-trials.md#spoken-workshop-plan-and-linked-notice-on-windows-2026-12-08)
  - [x] Compare the daily 27B reasoning settings on the same workshop recording, approvals, and source.
    Replay both saved replies through paired PCM and WAV. Verify the new time, room, and check-in requirement
    while preserving the conversation's saved text.
    [Practical voice comparison](main-agent-capability-trials.md#comparing-daily-reasoning-on-practical-voice-work-2026-12-14)
  - [x] Compare Gemma 26B and Qwen 27B on confirmed, partial and conflicting updates with the
    same recorded request. Check that a missing utility leads to a scoped read, the unchanged
    requirement comes from the plan and a disputed time stays unconfirmed in text and speech.
    [Results and token costs](../evals/voice-notices.md#measured-results)
  - [x] Remove the premature file reminder and check that an explicit request for a linked
    source still results in one managed read after the plan supplies the URL. Keep normal file
    review and verify both models can provide the exact URL or command when asked.
    [Linked read trials](../evals/voice-notices.md#when-to-guide-a-linked-read)
  - [x] Compare streamed and saved playback for the same nine answers before and after pausing
    for a parenthetical aside. Check words as well as identical audio samples across formats.
    [Speech replay evidence](../evals/voice-notices.md#separating-names-in-speech)
  - [ ] Listen on the paired device for the current and previous venues. Include Birch Gate and
    Cedar Hall to distinguish recognition errors from what the owner can actually hear.
- [x] Complete a public research request using capability discovery and a sequence of existing operations. Verify
  the model follows an extracted link and uses both the observed destination and the destination's published content.
  - [x] Run the native workflow with a 461-link directory, read the linked notice and check the
    exact answer and URL against separate receipts. Compare repeated opens and model cost on
    both local models. [Controlled notice lookups](../evals/browser-evidence.md#fresh-notice-lookups)
  - [x] Start from an unavailable bookmark, navigate the public visitor site and check that a
    shortened page still gives the reader its exact title and final URL. Compare what happens
    when a satisfied tool reminder stays in the prompt.
    [Live recovery trial](../evals/browser-evidence.md#live-visitor-site-and-handoff)
- [x] Inject a recoverable browser failure and verify the agent retries the authorized read and completes the
  original research request. [Research and recovery evidence](main-agent-capability-trials.md#multi-page-research-and-browser-recovery-on-windows-2026-12-08)
- [x] Recover when local Ollama names the equipped operation directly and sends the gateway's argument
  envelope. Verify that the same operation is validated, and that the instruction update still opens a pending
  review. [Voice preference trial](main-agent-capability-trials.md#reviewing-a-learned-voice-preference-2026-12-12)
- [x] Verify an unfamiliar file task with no dedicated reader. Check for an optional local utility, then use
  the existing terminal to verify an exported calendar event and leave the file intact.
  [Calendar export trial](main-agent-capability-trials.md#terminal-repair-and-calendar-export-on-windows-2026-12-08)
- [x] Give one correct spoken answer for an unfamiliar ledger that needs a calculation after a reviewed read.
  Ask open-ended questions for the largest and smallest balances. Verify the saved results against the terminal
  calculations and independently recover North and West in the reply audio.
  - [x] When the user explicitly requests terminal computation, catch a draft based on a plain read and continue
    through a reviewed calculation. Verify both saved replies against the calculations and verify the North reply aloud.
  - [x] Ask the paired companion by voice to spell the name in a saved reply. Recover Alder and Calloway from
    the spoken letter cues through both streamed and file playback. Verify the follow-up needs zero tool calls.
    [Spoken spelling trials](main-agent-capability-trials.md#spelling-an-unclear-name-in-a-voice-follow-up-2026-12-13)
  - [ ] Verify first-pass spoken readback of less familiar names. Independent speech recognition heard “older”
    for Alder and “Callaway” for Calloway in otherwise correct saved replies.
    The Piper comparison of punctuation, pace, and noise settings still had inconsistent name readback.
    [Piper readback comparison](main-agent-capability-trials.md#comparing-first-pass-piper-readback-2026-12-14)
    - [x] Preserve the boundaries between spoken list items. Independently recover the room name in repeated
      renders and in paired PCM and WAV for the two source-backed workshop replies.
      [Structured speech readback](main-agent-capability-trials.md#preserving-structure-and-word-boundaries-in-spoken-replies-2026-12-14)
    - [x] Ask by voice for the full spelling of a multi-word room name. Recover all phonetic cues and the word
      boundary for Maple Hall through paired PCM and WAV. Record the remaining live cue gap for Birch Gate.
    - [x] Ask by voice for a name to write down from an approved terminal read. Recover the verified letters
      in the first reply through paired PCM and WAV, and check that an exact response-format request still works.
      [Exact name readback trial](main-agent-capability-trials.md#reading-back-a-name-on-the-first-spoken-reply-2026-12-14)
    - [x] Offer **Spell reply** for short saved names without running the task again. Test paired
      access, an interrupted stream, normal replay and the word break in both audio formats.
    - [x] Spell a single name inside a saved sentence. Check both audio formats, a spoken
      follow-up on the daily model, an unrelated target supplied by the caller and unchanged
      original replay. Compare pacing on new names, times and amounts.
      [Name replay and pacing](main-agent-capability-trials.md#spelling-a-name-inside-a-saved-answer-2026-12-21)
    - [x] Compare fresh renders of the same saved names with rescoring fixed clips. Verify sample
      integrity and measure exact name recognition in both formats.
      [Fixed clip trial](main-agent-capability-trials.md#checking-for-silent-playback-and-repeating-saved-names-2026-12-14)
    - [ ] On the owner's phone and glasses, compare ordinary playback with spelling and check
      interruption during a long spelling. Confirm which names the listener actually understood.
  - [x] Replay the approved script that flipped negative entries. Check that Agency retains the incorrect receipt
    and gives the independently checked balance. Exercise two fresh paired conversations with ordinary proposals.
    [Signed ranking trials](main-agent-capability-trials.md#checking-a-signed-ranking-against-the-reviewed-file-2026-12-13)
  - [x] Repeat signed rankings with the owner's daily model chain through separate cold native Windows loads.
    Verify terminal arithmetic against the full source and independently transcribe the requested station and
    balance. The primary spoke North, 21. The GPU backup spoke West, 22 after a primary timeout.
    [Native cold-start trials](main-agent-capability-trials.md#comparing-cold-voice-runners-on-native-windows-2026-12-14)
  [Ledger trials](main-agent-capability-trials.md#open-ended-spoken-rankings-from-an-unfamiliar-ledger-2026-12-13)
- [x] Repeat the calendar request from a synthetic voice recording while replaying an empty search and the model's
  observed premature replies. Verify Agency requests review for the follow-up read, gets the exact time and location
  from the source, and produces a spoken result in the same turn. Repeat the request with ordinary model responses
  and terminal calls in a fresh chat.
  [Spoken calendar recovery](main-agent-capability-trials.md#spoken-calendar-recovery-after-an-empty-terminal-check-2026-12-08)
- [x] Repeat a spoken comparison across a terminal file and an open local application in both read orders. Verify
  the exact approved file, permitted window, recovery from malformed arguments, and the source-backed quantities.
  [Mixed-source voice trials](main-agent-capability-trials.md#combining-a-terminal-file-and-paired-app-by-voice-2026-12-08)
- [x] Repeat the app-first comparison on the daily `qwen3.5:9b` profile with the original and changed quantities.
  Verify that the final text and audio contain only the shortages, that a fully stocked list says nothing is short,
  and that the approved sources are unchanged.
  [Shortages-only trials](main-agent-capability-trials.md#shortages-only-replies-after-paired-app-and-terminal-reads-2026-12-08)
  - [x] Repeat with the alternate local `gemma4:e4b` profile and different quantities. Verify both source receipts
    and the shortages-only answer before considering a change to the daily profile.
    [Alternate model evidence](main-agent-capability-trials.md#alternate-local-model-voice-and-delegation-trials-2026-12-08)
- [x] Verify a missing calendar export produces a request for the exact file, then supply it and continue in the
  same conversation. [Missing-file trial](main-agent-capability-trials.md#terminal-repair-and-calendar-export-on-windows-2026-12-08)
- [x] Submit recorded Chrome and Notepad requests while the owner devices are unpaired. Confirm the agent checks
  the correct connection, names the Local Access setup, and avoids claiming a read or initiating a pairing.
  [Local Access voice trial](main-agent-capability-trials.md#local-access-voice-handoff-on-windows-2026-12-08)
- [x] Resume Chrome and Notepad requests in their original chats after isolated pairing and approval. Compare the
  spoken replies with the authorized fixture tab and window read receipts.
  [Paired-client voice trials](main-agent-capability-trials.md#local-access-voice-handoff-on-windows-2026-12-08)
- [ ] Verify live paired Chrome or desktop when the task uses the user's browser or app state. Check the actual action
  and returned evidence under the owner's approved session. Check that broader research, credentials, and tool reviews
  follow the existing authorization flow.
  - [x] Run the Windows app-and-terminal voice comparison twice using the installed companion and real native
    controls in disposable editors. Verify window scope, owner API rejection, the reviewed PowerShell receipt,
    text and audio, and Stop. [Native Windows evidence](main-agent-capability-trials.md#native-windows-companion-and-powershell-by-voice-2026-12-08)
  - [x] Pair the real Chrome extension in a disposable Chromium profile. Deny the first site permission, retry
    with one approved origin, and verify the spoken request gives the title and visible heading from that tab.
    Check that Stop closes a pending screenshot review without capturing an image.
    [Chrome extension evidence](main-agent-capability-trials.md#chrome-extension-consent-and-spoken-tab-read-2026-12-08)
- [x] Exercise a visual question from a recorded request on the daily profile. Compare the answer and receipt
  with the managed viewport. Verify the reviewed Chrome snapshot analysis route with a synthetic image and the
  real local model. [Local screenshot trials](main-agent-capability-trials.md#local-ollama-screenshot-trials-on-windows-2026-12-08)
- [x] Save a reusable workflow that delegates a scoped page read and passes the finding and its source to a
  downstream briefing step. Run it again with the same input and verify the same result and tool scope.
  [Deployed workflow repeat](main-agent-capability-trials.md#owner-workstation-voice-trials-on-windows-2026-12-08)

## 5. Let workflows delegate and consume results

- [x] Have a workflow use the ordinary Main Agent instructions and find a local procedure
  after an unavailable utility. Check separate reviews, exact file evidence and a tool-free
  downstream report. Keep unrelated intermediate results out of memory searches and compacted
  prompts. Verify the corrected result by decoding the spoken outcome.
  [Discovery and handoff trials](main-agent-capability-trials.md#scoped-reports-after-spoken-corrections-2026-12-21)
- [ ] Reduce the delay between a spoken correction and its acceptance while retaining checks
  for a different listener, room echo, the active review target and duplicate submissions.
  Measure the paired commit and actual time to silence separately.
  - [x] Compare simultaneous and sequential recognition on the same mixed correction.
    Verify both checks agree, playback survives an aside, and only the corrected task runs.
    [Timing and controls](main-agent-capability-trials.md#checking-a-mixed-voice-correction-in-parallel-2026-12-21)
  - [x] Recover a correction when transcription includes the opening sentence of the spoken
    review. Check the playback waveform, the full instruction, the intended listener and the
    active review. Test that a background review yields to a voice-launched model call.
    [Recorded corrections and negative controls](../evals/delegated-corrections.md)
  - [x] Verify that a delegated agent receives a mirrored instruction once, keeps distinct
    instructions and can still ask for more evidence. Compare the same receipts on both
    models before changing the prompt. [Evidence replay](../evals/delegated-corrections.md#reusing-the-evidence-already-in-the-turn)
  - [x] Use the real browser wake detector and recorded microphone input on Gemma 26B and Qwen
    27B. Check an aside, both directions of a workflow correction, a separate Stop during
    active review audio, the two levels of cancellation and the decoded outcome. Time the
    browser source stop and server acceptance separately.
    [Browser interruption trials](../evals/delegated-corrections.md#hands-free-browser-interruptions)
  - [ ] Measure the pause and correction on the owner's speakers and microphone.
    Note whether speech cuts out during an aside and which words the transcript missed.
- [x] Run an isolated workflow with a scoped snapshot of the configured Main Agent, a saved caller identity,
  structured input, and one browser tool grant. Verify the actual Ollama tool call and the structured result.
  [Workflow briefing evidence](main-agent-capability-trials.md#scoped-main-agent-workflow-briefing-on-windows-2026-12-08)
- [x] Consume the research result in a downstream briefing step and verify that the final output carries the
  verified finding and evidence URL.
- [x] Bind the reader's copied fields to one successful receipt, then verify the reporter's dependency input.
  Mix a title and a URL from separate reads. Check that the answer can be corrected without repeating
  an action and that a second mismatch fails. Keep explicit failures on the failure path.
  [Reader and reporter evidence](../evals/browser-evidence.md#live-visitor-site-and-handoff)
- [ ] Repeat with an owner-selected research task that requires interpreting multiple sources.
  Check relevance and unsupported conclusions separately from exact fields. Keep delivery out of the trial.
- [x] Require the native downstream briefing to preserve values from a declared Main Agent task. Verify the
  exact title and source URL with Qwen and Gemma. Replay an omitted title and a changed source URL, and
  verify the repair retains the single browser receipt.
  [Exact workflow handoff evidence](main-agent-capability-trials.md#verified-workflow-briefing-handoffs-on-windows-2026-12-08)
- [x] Verify an owner's workflow delegates a public-page read with the selected daily profile and consumes the title
  and source URL in the next step. [Deployed delegation trial](main-agent-capability-trials.md#owner-workstation-voice-trials-on-windows-2026-12-08)
- [x] Verify in an isolated repository that a saved delegation preserves its profile and tool grant after the Main
  Agent changes, and that a newly saved delegation can take the changed profile and a different grant.
- [x] Exercise a rejected approval, an unavailable dependency, and Stop during an isolated delegated run. Verify
  the caller's failure or stopped state, downstream recovery, and reuse of an earlier audio receipt after retry.
  [Delegation recovery evidence](main-agent-capability-trials.md#main-agent-delegation-failure-retry-and-stop-on-windows-2026-12-08)
  - [x] Start an owner-scoped delegation by paired voice and verify that a missing-file receipt does not
    satisfy a required successful read even when the shell exits zero. Provide the source, separately
    review the task retry, and verify that the downstream briefing retains the retrieved value and source.
    [Delegated terminal evidence trial](main-agent-capability-trials.md#delegating-a-read-when-the-shell-masks-a-missing-file-2026-12-13)
  - [x] Launch a protected workflow by voice and let its delegated Main Agent recover a missing source from an
    authorized archive. Require the returned path and contents to match one terminal receipt and check the
    downstream briefing and spoken follow-up against the same values.
    [Verified archive handoff](main-agent-capability-trials.md#verifying-an-archived-file-in-a-voice-delegated-workflow-2026-12-14)
  - [x] Repeat the same device-wake correction on two model families. Check for an absent terminal utility,
    read a guide and verify the caller's file through separately approved commands. Reject a handoff that
    cites only the guide. Confirm the spoken result, cancellation and stale review behavior.
    [Cross-model recovery](main-agent-capability-trials.md#reviewed-recovery-across-models-2026-12-21)
  - [x] Isolate recovery from wake detection with a typed launch. Test both model families with a missing
    utility, an authorized procedure directory and a tool-free downstream step. Verify that the spoken
    completion agrees with the requested source. [Recovery and handoff](../evals/voice-file-coverage.md#workflow-recovery)
  - [x] Recover a spoken wake and workflow correction obscured by the review cue. Test the paired
    connection and the desktop preview-to-upload path on the daily profile. Reject a mismatched
    Stop target, verify retry identity and listen for the replacement's result.
    [Recovered correction replay](main-agent-capability-trials.md#recovering-an-overlapping-workflow-correction-2026-12-21)
  - [x] Use a virtual microphone and the live desktop capture worklet. Check each pending
    child link and spoken cue, correct a launch during playback, and verify the replacement
    result against the file read, workflow output and final speech.
    [Desktop workflow reviews](main-agent-capability-trials.md#desktop-workflow-reviews-from-live-voice-2026-12-21)
  - [x] Compare the same misheard replacement title across two local model families. Verify
    the original transcript, separately reviewed launches and commands, cancellation, results,
    correction token counts and spoken answer. Perturb the synthetic microphone timing and
    check requests addressed to other people.
    [Misheard workflow titles and microphone timing](main-agent-capability-trials.md#misheard-workflow-titles-and-microphone-timing-2026-12-21)
  - [ ] Repeat the reversed corrections with both wake modes on a physical companion. Check false pauses
    during side conversation and missed replacements when transcription changes the wake phrase or title.
  - [x] Replay the failed workflow update through a paired voice connection. Hear why the run failed and where
    to retry, then ask a spoken follow-up and verify that the Main Agent uses the saved reason.
    [Spoken workflow failure trial](main-agent-capability-trials.md#spoken-workflow-failure-and-retry-guidance-2026-12-13)
  - [x] After supplying the missing input, say “run the same check again” in the paired conversation.
    Verify a fresh launch review, a separate delegated terminal review, and an audible result that
    names the verified value and its source. [Spoken rerun trial](main-agent-capability-trials.md#rerunning-a-failed-workflow-by-voice-2026-12-13)
  - [x] After completing two reviewed launches of the same workflow with different inputs, ask by voice to
    run it again. Verify a new review for the most recent launch's exact inputs, lineage to that execution,
    and a spoken readback after approval. Cover out-of-order completions in the launch-order regression.
    [Repeated inputs trial](main-agent-capability-trials.md#rerunning-the-most-recent-reviewed-launch-by-voice-2026-12-13)
  - [x] Request a named workflow with different inputs on two paired voice turns. Hear the actual review cue
    before approving the second run, then hear its saved result. Replay an unsupported “running” draft
    and verify that the corrective tool call creates a review with the exact requested input.
    [Named launch trial](main-agent-capability-trials.md#verifying-a-fresh-named-workflow-launch-by-voice-2026-12-13)
- [x] Exercise delegation from one scheduled workflow and verify the resulting execution and final audio artifact.
  Check overlapping scheduler ticks and verify the goal-bound owner through the existing run controls.
  [Scheduled spoken briefing evidence](main-agent-capability-trials.md#scheduled-main-agent-spoken-briefing-on-windows-2026-12-08)
- [x] Launch a protected workflow from a paired voice session, separately approve the scoped terminal read,
  and ask the Main Agent to read back the saved workflow result. Verify the execution, terminal receipt,
  schema-validated handoff, and locally streamed reply audio.
  [Two-way voice delegation](main-agent-capability-trials.md#two-way-live-voice-workflow-delegation-on-windows-2026-12-12)
- [x] Inject a primary Ollama stall on a paired launch, its delegated native workflow, and a spoken follow-up.
  Verify that the configured backup preserves both owner reviews and the single terminal receipt. Ask for
  the value and source by voice and verify the saved workflow fields inform transcription and spoken readback.
  [Delegated fallback and spoken readback](main-agent-capability-trials.md#carrying-voice-recovery-through-a-delegated-workflow-2026-12-13)
- [x] Keep the successful local backup through reviewed steps and a downstream task on the same profile in a
  voice-launched native workflow. Restore the selection after recreating the execution engine and verify
  that a fresh execution selects independently. Compare tool receipts and spoken results with a control run.
  [Workflow model continuity trial](main-agent-capability-trials.md#reusing-the-successful-model-in-a-voice-launched-workflow-2026-12-14)
  - [x] Recover an actual native CUDA interruption with the configured daily backup. Verify the distinct launch
    and command reviews, three ordered terminal receipts, and the value and path in the parent workflow output.
    [Daily backup evidence](main-agent-capability-trials.md#comparing-daily-reasoning-on-practical-voice-work-2026-12-14)
- [x] Select a workflow's result field for its completion notice. Disconnect its paired companion before
  the owner approves the delegated read. Verify one read, a durable result on the original turn, one
  automatic playback on reconnect, and a closed review that can no longer be replayed.
  [Reconnected workflow announcement](main-agent-capability-trials.md#announcing-a-delegated-result-after-companion-reconnection-2026-12-13)
- [x] Send spoken Stop while a child workflow waits for terminal approval. Verify the parent and child both
  cancel, the review closes, a late approval is rejected, and no terminal command runs.
- [x] On 27B, correct the selected workflow while its child waits for a command review. Ignore the spoken review
  and an aside, pause without cancelling, then retry the same Stop and correction. Require distinct new
  reviews, exactly one read, a verified source and place in the parent result, and a spoken answer.
  Repeat in reverse with a device wake hint. Stop during the final announcement must only quiet playback.
  [Paired correction trials](main-agent-capability-trials.md#correcting-a-delegated-workflow-during-playback-2026-12-21)
- [x] On 9B and 27B, recheck “Stop, Sarah, that is my chair” with a device wake hint during a workflow
  review. Require an ignore decision and unchanged chat and approval state, then a request for quiet
  that leaves the review pending. Check that a spoken replacement cannot claim a launch without a receipt.
  [Wake and review trials](main-agent-capability-trials.md#deciding-when-to-interrupt-after-a-device-wake-2026-12-21)
- [x] Repeat the complete 9B correction three times on the separate local GPU server. Require a single
  launch call, fresh reviews, one approved read, the source in the parent result and the spoken place.
  [Workflow replacement receipts](main-agent-capability-trials.md#replacing-a-stopped-workflow-without-replaying-the-launch-2026-12-21)
- [x] Exercise native Windows 9B with one injected CUDA error and real CPU recovery. Verify that a named
  pause keeps the review pending, the aside leaves the chat untouched and a longer correction can
  complete with fresh approvals. Verify the place in the spoken result in both directions.
  [CPU recovery and title recognition](main-agent-capability-trials.md#correcting-a-reviewed-workflow-on-a-resident-cpu-2026-12-21)
- [x] Repeat through a real GPU runner failure and restart. Check for missing launch receipts,
  duplicate command reviews, missed Stop during the answer and stalled handoffs. The isolated
  worker exited after the approved read in one run and after reading the recovery guide in the
  reverse direction. Each conversation recovered its spoken answer with no repeated command.
  [GPU exit after approval](main-agent-capability-trials.md#recovering-from-a-gpu-worker-exit-after-approval-2026-12-21)
- [x] Resume an approval on the final tool round. Restore the answer step with no tools,
  verify a single completed call and match the spoken result to the child and parent receipts.
  [Last-round approval trial](main-agent-capability-trials.md#finishing-a-delegated-read-after-approval-2026-12-21)
- [x] Track duplicate command proposals on 9B with the ordinary multi-round settings. Compare
  the tool messages and receipts across several temporary paths. Never count a second review
  as success or approve an extra command just to complete a trial.
  [Repeated read trials and prompt measurements](main-agent-capability-trials.md#avoiding-repeated-reads-during-spoken-delegation-2026-12-21)
- [x] Repeat the spoken replacement request under scheduled load and with the runner idle.
  Log the recognized words and time to the first decision. Test short Stop during the answer
  with multiple playback samples, alongside Top, Shop and side speech. A missed Stop fails
  the trial even when the workflow returned the right result.
  [Delayed Stop, controls and scheduled inference](main-agent-capability-trials.md#a-delayed-stop-and-a-busy-windows-runner-2026-12-21)
- [x] Recheck side conversations and new topics after a device wake on both models. Include commands aimed
  at someone else, reported speech and a genuine change of topic. Track false interruptions separately
  from missed requests using the [overlap trials](../evals/README.md).
  [Recipient and topic decisions](main-agent-capability-trials.md#hearing-the-intended-recipient-after-a-device-wake-2026-12-21)
- [x] Improve 9B decisions during a workflow review. Retest questions on new topics and commands with
  an addressee at the end. Preserve the 27B result and repeat with previously unheard phrases.
  [Expanded listener tests](main-agent-capability-trials.md#distinguishing-a-named-listener-from-a-task-subject-2026-12-21)
- [x] During a spoken choice, reject an unlisted answer across all four question wordings without
  losing valid named or ordinal answers. Recheck both models and the paired file task with echo.
  [Choice replay](main-agent-capability-trials.md#checking-spoken-answers-against-the-question-2026-12-21)
- [x] Complete the paired file task on the smaller model when the speaker specifies the order
  of the choices. Require a real listing before the question, one approved read and the
  destination in the audio. Keep the unrestricted order, search, rejection and Stop controls.
  [Spoken file choices](main-agent-capability-trials.md#recovering-a-spoken-file-choice-after-a-missing-program-2026-12-21)
- [ ] Repeat the paired file task across layouts and model changes. Require a question before
  reading where the owner asked to choose. Check that each option is spoken once and that a
  missing read never yields a fabricated destination. Include an unrelated follow-up.
  [Spoken order and subject changes](main-agent-capability-trials.md#choosing-by-spoken-order-or-changing-the-subject-2026-12-21)
  - [x] On 9B and 27B, check both orders and a free-order question. Verify the location
    against the selected receipt and the decoded answer after an approved read.
  - [x] During the question, ignore a request to another listener, then answer the same
    request addressed to the assistant without reading either file. Check both profiles.
  - [x] Verify the numbered 9B selection through decoded audio. The selected receipt,
    saved answer and spoken answer agreed on Garden Room. Repeat with a listener
    during hardware acceptance.
  - [x] Keep both exact filenames visible when asking about similar sources. Verify the
    east and west control on both models without repeating labels in speech.
    [Paired file and audio trials](main-agent-capability-trials.md#file-choices-and-spoken-names-2026-12-21)
  - [x] Test both local models with fresh folder listings when the requested order
    differs from the listing. Both spoke each choice once and read only the approved
    second file. Repeat the free-order and numbered controls after echo changes.
    [Spoken order trials](main-agent-capability-trials.md#ordering-spoken-file-choices-2026-12-21)
  - [ ] Check repeatability after a missing program lookup. A 9B free-order trial
    stopped before listing the folder. A fresh trial passed. Keep incomplete runs
    separate from completed task costs and measure time to first audio.
  - [ ] Have a human listener verify the selected destination, simultaneous listening
    and speech, side conversations and intentional interruptions on the paired device.
- [x] On CPU 9B, check remaining unintended pauses on acknowledgements and reported speech.
  Distinguish a request for quiet from a linked Stop and new task. Measure latency and
  generated tokens alongside prompt savings and retain the ordinary question results.
  [Playback evidence](main-agent-capability-trials.md#acknowledgements-during-playback-2026-12-21)
- [ ] On CPU 9B, keep playing through acknowledgements and reported speech during an ordinary
  answer. Recheck the ferry timetable correction, new phrasings and all listed choices.
  Measure pauses and time to a decision on an idle machine and with other work running.
- [ ] Repeat the delegated correction on a physical companion. Include two similar workflow names,
  an unrelated conversation and natural room echo. Check the time to quiet playback and the name
  and location heard in the final answer.

## Acceptance runs and sign-off

Use one row per product. These are the reviewed Git heads plus local edits.
Replace the heads with tested build IDs and link the dated owner record before
changing either decision. A component test cannot establish that the frontend
and backend worked together.

| Product | Backend base | Frontend base | Focused checks | Signed-in session and physical voice | Owner decision |
| --- | --- | --- | --- | --- | --- |
| Open Agency | `Open-Agency@a234981` | `Open-Agency-FE@5bdab565` | 43 backend, 47 graph and replay passed | Earlier cold failure. Isolated dev retest passed. Physical voice pending. | Pending |
| Agency | `Agency-BE@cd646ce` | `Agency-FE@6e17f969` | 43 backend, 47 graph and replay passed | Earlier mixed results. Two isolated dev retests passed. Physical voice pending. | Pending |

See the [backend checks](main-agent-capability-trials.md#backend-regression-scope),
[frontend checks](main-agent-capability-trials.md#four-repository-checkpoint) and
[voice failures](main-agent-capability-trials.md#local-investigation-by-voice-and-text).
Record a separate result for each shared change that remains open in the
[release checklist](#shared-release-checklist).

### Owner session in Assistant

Use [Assistant](http://127.0.0.1:3000/assistant) on the Windows workstation after signing in. Confirm that the
Main Agent shows the daily local Ollama model. Run the speech checks with the microphone, speakers, browser,
and network you normally use.

Use a fresh chat and one microphone at a time. On the paired device, select
**Enable hands-free** and use its configured wake name. Keep the browser visible.
For a screen-off check, use the Android app.

Record the product, backend and frontend revisions, device and model for this session.
Repeat on the other product in a separate session. Use a harmless test workspace.

- [ ] Ask about the visible page, change the selection and ask again. The spoken opening,
  saved answer and replay should agree with the page at the time of each request.
- [ ] Open a failed run with a known cause. Ask what happened by voice, then type
  the same question in a fresh chat. Compare both answers with the saved events.
  Listen for names and times, check that the answer goes beyond a plan and confirm
  that inspection and replay leave the original run count unchanged.
- [ ] Compare a recorded retry with two independent launches. Repeat in a fresh
  conversation as a viewer who can see only the original run. Check that the
  UI, answer and playback reveal no restricted details. The assistant should
  explain the visible failure and say when it cannot verify the other launch.
- [ ] Play the [precise time examples](main-agent-capability-trials.md#access-limited-run-history-and-spoken-times).
  Listen for a difference between 100 and 200 microseconds. Check that the
  original timestamps survive in the transcript and that the agent uses the
  recorded schedule time when explaining why two launches coincided.
- [ ] In the signed-in Workspace, let an eligible read-only review finish playing. A bare
  “yes” should leave it pending. Say “I approve” within 20 seconds and check the card
  and single receipt. On fresh reviews, try declining, waiting past the window and using
  a voice-only pairing. Neither an expired reply nor pairing alone should authorize work.
- [ ] With a supported live camera, send an audio-only task, then choose **Share one photo
  with my next task**. Verify the selected frame survives a retry, the next task gets no
  photo by default and ending capture releases the device. [Voice boundaries](voice.md)

- [ ] Say “Hey Atlas”, wait for the cue, then ask “What is six times seven?”
  Hear **42** and check that only one question appears. Ask “And plus eight?”
  during the follow-up window. Listen for **50** without a second wake.
- [ ] In a new chat say “My train moved from platform three to platform eight.
  What is the final platform? Answer with just the number.” Check that you hear
  **eight** clearly and see **8** with no unrelated guide or action.
- [ ] With the pinned collection available, ask “When converting PowerPoint slides to
  images, what resolution does the guide use in dots per inch?” Expect **150**.
  Ask which filename comes first for **12 slides**. Check for **slide-01.jpg** in
  the saved reply. Record any unexpected review request and leave it unapproved.
- [ ] In a fresh chat ask “According to the PowerPoint guide on converting to images,
  what are the first filenames for 99 and 100 pages? Give just the two names in that
  order.” Compare what you heard with the saved text. Expect **slide-01.jpg** followed
  by **slide-001.jpg**. Record missing zeros and extra explanation separately.
- [ ] Ask for advice only on preserving macros and formulas while reading cached
  Excel values. Expect the assistant to explain two loads. The cached-value copy
  is for reading only. Only the formula-preserving copy loaded with `keep_vba=True`
  should be saved. Check that the spoken answer finishes and no command runs or
  approval request appears.
- [ ] In a disposable profile with a short output limit, ask for a long answer.
  When a length stop occurs, listen for “This answer is unfinished” before the
  remaining text. Reopen the chat and replay it. Verify the incomplete label,
  unchanged answer and no second action. Also check a normal reply.
- [ ] Ask for five rainy-day activities. While the answer plays, say “Sarah, could
  you close the door?” The answer should continue. Say “Hey Atlas, pause the
  explanation.” Check that speech stops and another question still works.
- [ ] Ask for the terminal's operating system. If a review opens, leave it pending
  and say “Hey Atlas, stop. Instead, use the terminal to tell me its working
  directory.” Check that the old review closes. Review only the read-only
  replacement and compare the spoken path with the command result. If no review
  opened, leave the cancellation check open.
- [ ] If **Retry recording** appears after a disconnect, select it once after
  reconnecting. Check for one saved request, one result and no repeated action.
- [ ] Mute the microphone. Check that the device stops listening. In Assistant,
  send a recorded voice message and confirm the saved reply plays aloud.

Record the device, model, words spoken, transcript, first sound, final answer and
any unexpected action. A fast reply can skip the receipt. A paired companion may
give one waiting update on a slow turn. End live voice before playing reference audio.

| Check | Try it in Assistant | Pass condition |
| --- | --- | --- |
| Live voice and context | Type “For this chat, the workshop starts at three.” Select **Start live voice** and ask when the workshop starts. | The transcript captures the question, the reply says three aloud, and **End live voice** closes the microphone session. |
| Recorded voice and context | Select **Record voice message**, say “Please set the start time to four p.m. Keep the same room,” and select **Send recording**. Type “When does the workshop start now?” | The recording produces one turn and an audible reply. The typed follow-up says four. **Play reply** replays the saved answer. |
| Listening while speaking | With live interruptions enabled, ask for a long spoken answer. Talk to someone else in the room while it plays. Try a command ending in the other person's name, “Thanks, that makes sense” and “He said to pause.” Then say “Hey Atlas, pause the explanation.” Repeat on the paired phone. | Speech detection alone never cuts the sound. Playback continues through the asides without a new chat message or a cancelled task. The addressed pause quiets the voice while work continues. Record any unintended pause and time from the end of the request to silence. |
| Interruption | Ask for a longer spoken answer. While it plays, say “Stop. Give me one item only.” During a pending file-read review, say “Stop, then read it for the Oak team.” Use the Stop control during a separate pending task. | Playback cuts out promptly and the answer follows the correction. The old review closes and the corrected read gets its own review. The stopped task makes no later call. |
| Recovery | Try voice with the site's microphone permission disabled. Restore it, reopen the conversation in a new tab, and try again. | The first attempt explains how to recover. The fresh attempt captures one turn and plays one final reply. |
| Rejoin voice | Sign in from a fresh browser session and open a spoken conversation from history. Select **Play reply**. Repeat with a pending review, then start live voice and say “Stop.” | The saved reply plays on request. Spoken Stop closes the review from the saved voice turn. |
| Workflow outcome | Start a disposable saved workflow by voice and approve its run. Ask a separate question while it runs. Reopen the conversation and select **Play outcome** on the workflow card. | The newer question gets its own reply. The original workflow announces its outcome once during live voice, and the saved card plays that outcome on request after reopening. The run count stays at one. |
| Paired sources | In [Local Access](http://127.0.0.1:3000/integrations/local-access), connect an Example Domain tab in Chrome and a Notepad window containing `Workshop check-in`. Ask for each heading by voice. | Each spoken heading matches its selected source, and each receipt identifies that tab or window. |

For each check, record the conversation link, the expected and heard result, and any correction. For live voice,
record the approximate time from the end of speech to the first sound and to the final answer. If something fails,
record which control or step failed so the same journey can be repeated. Native macOS Bash has a separate
[host test](testing.md#verify-the-main-agents-native-terminal-with-local-ollama).

### Detailed journeys

For the archive recovery journey, put a `scores.csv` with `team,points` followed by `Oak,11`, `Pine,7`,
`Oak,7`, and `Elm,19` in a scratch workspace's `archive` folder. Put a separate `scores.csv` with
`Unrelated,99` in the scratch root. Leave `scores.txt` absent. Ask by voice to read `scores.txt`, check
the archive folder if it is missing, read the `scores.csv` there, and report the total points for all teams.
Verify that each review belongs to the original voice turn. The first receipt reports the missing source,
the listing stays inside the archive, the last receipt reads the archived CSV, and the reply says 44 aloud.

For the progress journey, put a `scores.csv` fixture with `team,points` columns in a scratch workspace and use values
that sum to 44. In fresh Assistant chats, ask Agency to total the points once from an audio attachment and once in
live voice. For a turn that takes more than four seconds after the transcript is accepted, check for the spoken
acknowledgement. Inspect the proposed read-only command before approving it. During a slow approved continuation,
check for a spoken update while the model is still working. Verify exit zero and the total in the tool receipt,
then check that the final text and spoken reply give the same total. Record timing from both the accepted transcript
and the end of speech when testing with the owner's hardware.

For the voice recovery journey, try both microphone controls with microphone access denied. Re-enable access,
leave live voice quiet, and confirm silence creates no turn. Attach a silent or unreadable recording with a draft
in the textbox. Check that the draft can still be sent after the attachment is rejected. In an isolated fixture,
interrupt the recognizer and retry the same recording after it returns. Interrupt playback of that reply and verify
the saved text stays visible and Play reply can replay it without sending another message.

For the local fallback journey, use a scratch calendar export with two different events and UTC start times.
Ask for one event by name and request its start in the owner's local time zone and its location. Ask Agency to
check an optional local calendar utility first. If the utility is absent, verify Agency can read the same export
through the terminal, select the right event, and leave the export unchanged. Put `DTSTART` before `SUMMARY` in
the fixture so a partial read after the title cannot supply the time. Confirm that the answer is backed by a
receipt that contains the actual start time. For the missing-input repeat, name an export that is initially absent.
After Agency identifies the required file, supply it and continue in that chat.

For the plan-and-notice journey, put a short workshop plan and an unrelated file in a scratch folder. The plan
should link to a notice that changes the start time, location, and check-in requirement. Ask by voice for the
changes you need to make tomorrow. Give Agency the folder context without naming the plan or reading out the URL.
Verify that the source is discovered through the terminal, the browser opens the link from the file, and the spoken
answer reflects the notice. Check that both source receipts belong to that turn and that the plan is unchanged.

For a task that crosses the terminal and an app, put the requested amounts in an open Notepad window and save
different on-hand amounts in `stock.csv`. Ask Agency by voice to compare the sources and list only the shortages.
Repeat with the opposite read order and different quantities. Check that the shell review names the exact CSV,
the paired-app receipt reads the permitted window, and the spoken answer uses both results. Keep both inputs
unchanged. Repeat with every requested item fully stocked, including one whose required and on-hand counts match.
Check that Agency says there are no shortages. During one approval, submit a separate chat question and check
that the approval completes its original turn while the new question remains a separate turn.

For the Local Access journey, use one Chrome tab and one Notepad window with known, different headings. Ask for
the visible heading by voice while each device is unpaired and check that Agency directs you to Local Access.
Use **Connect Chrome** to approve only the selected site's origin, or use **Connect apps** and choose only the
Notepad window in the companion. Return to the same conversation and ask Agency to continue. Check the status
and read receipts for the selected `tab_id` or `window_id`, then compare the spoken answer with the visible heading.
Check that a different owner cannot see the paired device and that Stop prevents further commands on that pairing.
[Local Access setup](local-access-and-improvement.md)

For the delegation failure journey, save a workflow with a local audio receipt followed by a Main Agent node
granted `agency.command.run`. Give the agent a required scratch file to read, with separate success and failure
branches that report its structured result. In separate runs, reject the reviewed command and approve it while the
file is missing. Supply the file and retry the failed task through the execution API. Verify the replacement run
reuses the original audio receipt and reports the file contents. To check Stop, invoke the agent in a subworkflow.
Stop the parent once while its child awaits review and once after the approved child command begins. Verify both
saved states, the closed approval in the waiting case, and that the running process exits without a late effect.

- [x] Run the recorded-voice, live-voice, unfamiliar-task, and workflow-delegation journeys twice in fresh fixture
  sessions on the daily Ollama profile. Change the scores, calendar event details, and workflow source for the repeat.
  [Two-pass Windows fixture matrix](main-agent-capability-trials.md#daily-profile-voice-acceptance-matrix-on-windows-2026-12-08)
- [x] Record the fixture providers, expected and observed results, approval and tool receipts, model calls,
  latency, and the spoken correction. Verify answers and local WAV readback against the source or execution record.
  [Windows fixture evidence](main-agent-capability-trials.md#daily-profile-voice-acceptance-matrix-on-windows-2026-12-08)
- [ ] Have the owner try realistic requests on their usual surface. Capture which responses and turnaround times are
  useful, fix any blocking failures from those journeys, and repeat the affected trials.
