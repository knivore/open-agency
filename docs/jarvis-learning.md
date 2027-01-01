# Main agent learning and context management

This design is part of the [Main Agent goal and acceptance checklist](ollama-voice-assistant-uat.md). The main agent should
use an owner's correction immediately, retain useful information for future work, and investigate patterns in the
background. A future request should benefit from a specific lesson or procedure without carrying a day of chat
history into the prompt. The stages and targets below distinguish shipped behavior from planned work. Here, learning means changing what
Agency can recall or which reviewed behavior it uses. Model-weight training has its own acceptance path.

## Existing pieces and gaps

| Agency already has | What the main agent needs |
| --- | --- |
| Conversation history, scoped DB-backed memory, and context packs | Decide when an item belongs to the current task, deserves durable memory, or needs to go through review. Retain source references and scope across compaction. |
| Ranked memory, layered retrieval, and prompt usage reporting from Ollama | Give the active turn an explicit retrieval budget. Measure what each layer adds and retrieve additional details when the task calls for them. |
| A configurable daily summary scheduler | Turn a bounded, authorized evidence window into reviewable learning candidates. The current summary service saves excerpts from a conversation day. |
| Workflow monitor findings, validated workflow lessons, and versioned adoption and rollback | Include owner corrections and conversation outcomes in the same evidence discipline. Evaluate reusable procedures and Main Agent instructions on fresh tasks. |
| A Markdown importer that recognizes SKILL.md and versioned Persona packages | Bind one approved procedure section to the Main Agent through its existing review. Keep discovery scoped and load the section on a matching request. |

Fresh installations enable layered retrieval, daily summaries and review, automatic context packs,
prompt injection of packs, and history compaction. Capture the current behavior before changing retrieval budgets. [Memory reference](memory.md) · [Workflow review and improvement](local-access-and-improvement.md#improvement-cycle-and-human-approval) · [Markdown importer](agents-md-import.md)

## Continuing a chat across devices

Use the same authorized conversation ID when switching between voice and text or moving to another device.
For full-thread requests the default history threshold is 40 messages. An earlier handoff can be triggered
by estimated history size. With a known model window, the trigger is the smaller of one third of that window
and the configured raw history token threshold. The recent window starts at 12 messages by default and
adjusts for size and whole turns. The active request, unresolved calls and recent browser or terminal
evidence keep their existing protections. The service only removes a prefix from model input when the
injected handoff covers it. A concurrent message cannot extend that handoff beyond its measured endpoint.

The context meter estimates the prompt from readable saved handoffs and remaining messages. It reports
`summarized_message_count` without creating a summary. A daily learning receipt records review progress and
cannot replace a chat handoff. Summaries are selective and the source transcript remains available.

## Reviewing the Main Agent's own work

The Main Workflow's Self-review node reports failed turns and tool calls. A successful tool call can still
give the wrong answer. Daily review can compare a user's correction with the earlier request and verified
outcomes. A server-recorded failed reply contributes a failure status only. It cannot establish the cause
or a user preference. A lesson based on that status needs a new check and stays pending human review.
Health monitoring and daily review have separate controls. Neither changes model weights.

## What to retain

| Where it belongs | What it holds | When the main agent uses it |
| --- | --- | --- |
| Active turn and short-term context | Current intent, a correction for this request, intermediate findings, open questions, and source or receipt IDs. A context pack can preserve a long task across devices and restarts. | Start with the current request and recent relevant messages. Restore a compact pack when resuming work or approaching the context limit. Preserve unresolved constraints and open reviews by reference to their live records. |
| Long-term memory | Stable owner preferences, verified project facts, decisions, active commitments, and validated lessons. Store scope, source, status, and applicable expiry or recheck date. | Recall when the request depends on a known person, project, preference, commitment, previous outcome, or lesson. Fresh receipts and the owner's current instruction take precedence over remembered context. |
| Approved skill or procedure | Reusable steps, when they apply, expected evidence, and when to stop or ask. Use a reviewed, versioned SKILL.md-style document or existing Persona package. | Discover by name and purpose. Load the relevant section when the request fits. Link to the existing workflow, source, or capability where that already provides the procedure. |
| Base instructions and policy | Brief defaults for deciding, retrieving, learning, and reporting. The runtime supplies authoritative permissions, approval, cancellation, and resource limits. | Keep the common instructions small. Revise them only when a measured change benefits varied tasks. |
| Source records and learning candidates | Authorized transcripts, execution events, tool receipts, monitor findings, and proposed lessons or changes linked to them. | Query evidence by source ID during investigation or evaluation. A candidate can inform an investigation and becomes guidance only after the applicable verification or review. |

A correction such as “use the back door today” changes the active plan and expires with the request or its stated
time. “Remember that I prefer spoken totals first” can create a narrowly scoped owner preference through the existing
memory policy. An inferred preference or a workaround from one failure goes into review with its evidence. A tested
procedure for recurring work can become a skill. A conversation that yields no reusable information can end without
a memory write. Record which owner, workspace, workflow, or conversation the information applies to before storing
or retrieving it.

## Immediate learning

1. Apply the correction to the current task. Check whether it affects a pending command, review, or delegated run.
   Use the existing Stop and revision flows when an action must be withdrawn or reviewed again.
2. Let the model decide whether the information is temporary, explicitly durable, or worth investigating later.
   A direct request to remember may use the existing scoped memory operation if policy permits it. Save the short
   fact or preference with provenance and expiry when appropriate. Uncertain, sensitive, shared, or behavioral changes
   follow the applicable review policy. A background candidate can reference its source until the review runs.
3. Read back the useful action in context, such as “I’ll use the back door today” or “I saved that preference for
   future spoken updates.” Confirm a save or policy decision from its receipt. Keep ordinary turns free of a mandatory
   second model call for learning.

Immediate memory writes and daily review share the same temporary-instruction markers. When a turn has a temporary
instruction and no recognized standing or memory-edit request, the runtime keeps durable memory unchanged. The model
can use the correction immediately. To replace a saved preference, it can look up the existing owner-scoped record
and update that ID through the existing capability. The tool receipt records which turn made the change. A replacement
without a new summary clears the old summary so fresh recall uses the new content.
The model sees the record's `memory_id` beside its type. An update confirmation requires a successful update receipt.
When an explicit correction produces a draft confirmation after only a lookup, the model gets one chance to perform
the requested update before the final reply.

### Choosing a home for a lesson

| Signal | First action | Admission rule |
| --- | --- | --- |
| Owner corrects the current task or gives a deadline | Update the plan and check in-flight work. Keep a note in the conversation or a resumable task pack while it matters. | Carry the constraint into a resumed task by reference. Expire a one-off when the task or stated time ends. |
| Owner asks to remember a standing preference or stable fact | Save the smallest useful statement with the existing memory operation if the session may write it. | Keep scope, source, and any expiry. Confirm only after a write receipt. Make a one-off override local to that turn. A durable correction supersedes the previous value in the same scope. |
| Owner corrects a silent assumption, a tool fails, or a later attempt succeeds | Continue the task and retain the source IDs for possible review. | A single result can justify investigation. Generalize only when the evidence covers the intended use, including where the conclusion might fail. |
| A validated method applies to repeated work | Draft a small versioned skill with its trigger, prerequisites, expected evidence and stop condition. | Link an existing workflow if the sequence already lives there. Add a workflow when the owner needs repeatable execution, durable state, or a schedule. |
| A failure repeats across unrelated tasks or models | Compare the current instructions, the smallest scoped change, and a simpler baseline. | Change common instructions only for a measured cross-task improvement. A model-specific hint can stay on that profile while it earns its cost. |

A single event can have two lifetimes. “Use receiving door B this time” can fix the active delivery now. Three
deliveries that missed a recently changed entrance can justify a later skill candidate that checks the current
site instructions. The first turn keeps the decision for that delivery. The proposed procedure points to an
authoritative source and gets tested before future turns use it.

## Daily review

The daily reviewer is enabled by default. It uses the summary scheduler and the conversation's saved local
Ollama profile. The local runtime controls are `MEMORY_DAILY_SUMMARY_ENABLED` and
`MEMORY_DAILY_LEARNING_ENABLED`. The reviewer requires local Ollama and keeps review data on that host.
The scheduler wakes at the configured local time even when the regular poll would fall later. Deferred
reviews and unfinished pages retry within 30 seconds while the service is running.
`MEMORY_DAILY_LEARNING_LOOKBACK_DAYS` sets its default three-day lookback. A dated
conversation record checkpoints completed work. Partial days can retry. The existing
`POST /memories/daily-summaries/run` endpoint supports an admin-triggered run and dry run.

Each pass scans up to 16 conversation events and can reuse up to eight preceding evidence items. The next
pass resumes from the saved cursor. The model receives up to 24 bounded conversation items per pass.
The reviewer also reads terminal workflow outcomes and monitor observations
directly from the execution store when the run belongs to the owner and its originating user turn belongs
to the same conversation. Each pass can advance through eight workflow records. A new page can reuse
up to eight preceding outcomes so a failure and a later success can be compared across pages. The model
receives run and workflow IDs, the recorded terminal outcome when available, and a bounded monitor classification.
A finding without an outcome in the review window can support a proposed investigation. Its evidence carries
the recorded category, severity, and time. A later outcome in that window updates the same run reference.
On the next pass, older cursors recount the expanded stream and retain existing owner decisions.
A conversation notification or monitor finding for the same run shares that run's evidence identity. The record keeps suggestions in `metadata.learning_review`
with source references and proposed validation. Under **Memory Ops → Summaries**, the owner can open
**Learning suggestions** to see how many events were scanned, whether more are queued, and the exact evidence
for a proposed preference, then save it
or dismiss it. Saving creates an owner-private preference and records the decision together. The approval binds
to the displayed version and its current evidence. Archive the resulting preference through Memory Ops to remove
it from new turns. A skill suggestion with current reusable evidence can become a private Persona draft.
The draft carries the reviewed steps and source references into Persona Factory. Its evaluation compares a
matching task and a holdout on the local Main Agent's Ollama profile using synthetic inputs and exact JSON
expectations. A terminal fixture gives both arms equivalent temporary files and requires a verified read
through the existing terminal executor. The evaluator retains read receipts and file hashes. Approve the
package against the passing receipt, then use the separate Main Agent procedure review to activate it. Instruction and lesson candidates can be dismissed here.
[Owner review and voice replay](main-agent-capability-trials.md#owner-reviewed-learning-and-voice-rollback-2026-12-13)

### Workflow outcome coverage

Memory Ops shows how many workflow positions the reviewer scanned, how many were monitor observations
without a terminal outcome, whether another page is queued,
and a link from a cited outcome to its run. When both streams are authorized, it shows separate counts
for conversation and standalone runs. The daily-run API returns `workflow_outcomes_scanned` and `workflow_pages_pending`.
A scanned position can be rejected by the scope check or refresh an earlier receipt, so the count measures
scan progress. Each conversation-day stream orders records by the later of the run update and its newest
trusted monitor finding, with execution ID as the tie-breaker. A late completion or finding can reopen an
earlier day within the configured lookback. For a finding, Ollama receives its ID, category, severity and
recorded time. Detailed evidence stays with the run. The workflow cursor and candidates commit
with the conversation's ownership and source snapshots checked against PostgreSQL. A foreground voice
turn can defer the model without advancing the cursor. The scheduler checks for pending pages again
within 30 seconds. A status-only comparison can stage an investigation as a lesson for review.
When the model names a run by its execution evidence ID, the reviewer includes that receipt among the
citations. Suggestions that cite a run outside the supplied evidence are rejected.

### Standalone workflow review

In **Memory Ops → Summaries → Standalone workflow learning**, choose an open conversation you own and
one of your workflows in the same workspace. **Allow workflow review** grants access to owner-attributed
top-level runs launched from that point onward. The status receipts go to that conversation's daily
review when daily learning is enabled. The workflow's launch snapshot must confirm the same owner and
workspace. Unattributed schedules, child runs, and runs linked to a conversation are excluded from
this grant. Each grant has its own cursor and advances up to eight records per pass. Suggested lessons
remain pending for your review.

You can replace or revoke the grant in the same panel. Replacing it starts a fresh launch window.
Revoking it removes access to its receipts and stops stale writes at the checkpoint. The decision record
stays available for audit. [Standalone review trial](main-agent-capability-trials.md#owner-granted-standalone-workflow-learning-2026-12-13)

### Workspace review budget and receipts

Automatic review shares a budget across conversations in each owner and workspace for a dated window.
Set `MEMORY_DAILY_LEARNING_PAGE_BUDGET` to change the default of four conversation pages per pass.
A page can include conversation messages, conversation-launched outcomes, and granted standalone outcomes.
PostgreSQL lets one worker hold the workspace pass at a time. The scheduler saves its place among the
conversations, and the existing checkpoints commit the source cursors and owner review records. When two
active grants in the same scope point to the same workflow, the oldest grant supplies the standalone stream.
Memory Ops shows reviewed conversations and queued coverage by date. The local model receives bounded
evidence for each page. The owner can open the existing suggestions from that receipt.

**Stop review** holds that owner's selected workspace and date, cancels active inference, and retains
completed pages and owner decisions. The hold persists across worker restarts. **Resume review** clears
the hold and requests one scoped pass from the saved position. A result from a stopped worker cannot
advance the checkpoint even if another worker has already resumed the day.

Goal-monitor observations without an execution record use the same workspace page budget. If the owner has
an eligible Main Agent conversation, the oldest one can carry the stream. A workspace that starts reviewing
goals before its first conversation records a dated workspace receipt in Memory Ops. It keeps that same goal
cursor and earlier owner decisions if a conversation opens during the review window. Both sources link their
investigation suggestions to the monitored goals and use the workspace's Stop and Resume controls.

The monitor records the owner, workspace, category, severity, status, and time separately from editable goal
metadata. The reviewer rechecks ownership before inference and at commit. A monitor pass can re-observe a
current condition originally recorded in legacy metadata and retain the existing supervisor decisions.
An owner can ask to investigate a particular run or say “learn from this” during a turn. Broader lookups
from an evidence digest and multi-source investigations need the same review and progress records.

1. Record the owner, workspace, standing grant, scheduled window and a separate cursor per evidence source.
   Page through eligible conversation events, verified execution outcomes and workflow monitor findings. Link an
   outcome to its correction or retry using persisted IDs when available. A busy period that exceeds a batch
   budget should remain queued at its cursor. Report policy exclusions or source gaps without exposing their contents.
2. Rank signals by likely value to future work. Repeated failures, explicit corrections, and a verified recovery
   carry more weight than raw volume. Use an evidence ref, outcome and compact excerpt for the first model
   pass. Fetch more through the normal authorized read if it could change the proposed lesson. Bound this loop
   by the job's token, time and source limits. Keep raw audio and secrets out of review. Yield to foreground
   voice and expose Stop and progress through the existing job controls.
3. Return zero or more candidates with the source refs, observed outcome, proposed destination, uncertainty,
   scope, and a check that could disprove the lesson. Two conflicting sources can yield an investigation record.
   Recheck source access and version before writing and at recall. Advance the cursor after the checkpoint
   and candidate writes commit together. Replays reuse the saved identities and preserve owner decisions.
4. Give the owner a daily receipt with the window, sources covered, pending work, proposed changes, and links
   to outcomes. Record approval and activation independently. Owner-issued memory changes can use the existing
   memory path immediately. Inferred changes and updates to an active skill, workflow, tool, profile or base
   instruction follow the target's review rules. Compare the same model, request, tools, permissions and
   expected result in isolated trials. Keep failed candidates for investigation and prove rollback in a fresh run.

### Late or corrected evidence

Each scheduler pass checks its configured lookback. The existing conversation-day record stores fingerprints of
the bounded, normalized evidence. An unchanged window skips local inference. A late message timestamped within
that window, or an edit to an included message, can trigger a new review. The model sees the changed source IDs
and a small set of prior suggestions. It can link a correction to an earlier suggestion. Memory Ops shows
that link and marks an affected pending suggestion as superseded. A replacement requires a fresh owner
decision. Existing saved and dismissed decisions stay recorded, and replay leaves archived preferences archived.

The checkpoint and the updated suggestions commit together against the preceding record. If the batch stops
before committing or an owner decision races the update, the next pass reads the current checkpoint and can
retry. The default automatic lookback is three daily windows. Each conversation cursor uses when Agency
recorded or edited the event, with the message ID as a tie-breaker. The original message time determines
which day's review includes it. A late event can therefore be scanned after the previous pass finished.
The daily-run API reports `messages_scanned` and `message_pages_pending` for the current pass. Older dates
require a targeted run. A later conversation enters its own day's review and follows the same recall rules.

Deleting a generated daily review removes its content and suggestions and keeps a deletion record for that
conversation and date. Scheduled runs and targeted retries skip that window before sending evidence to Ollama,
even if a message arrives late. A review already in progress cannot save its result over the deletion. Other
conversations and later dates remain eligible for review. The deletion applies to the generated review. The
conversation and any separately saved memories have their own retention controls.

## Reviewed procedures

A Persona package can carry reusable steps in a titled workflow section. The owner approves a version in
Persona Factory, then reviews a Main Agent update that pins the version, the section title, and up to five
trigger phrases. The same agent update operation can restore an earlier approved version or remove the
binding. The review shows the exact steps. The saved Main Agent reference carries the review ID and section
fingerprint. The procedure stays in the Persona package and the review stays in the owner's conversation.

In a fresh Main Agent turn, Agency checks the owner's existing bindings in that workspace against the request.
Trigger phrases match complete words. When several sections match, the longest matching phrase wins and a tie
leaves the choice to the turn without adding procedure text. Agency verifies the approval and the pinned section
again before attaching that section to the active model request. The saved transcript keeps the original user
message. Archived sources and changed sections stop loading. The procedure uses the session's existing tool grants
and approval rules. A workflow or specialist uses its own configuration.
[Preparing and reviewing a procedure](persona-factory.md#using-a-reviewed-procedure-with-the-main-agent) ·
[Voice adoption and rollback](main-agent-capability-trials.md#reviewing-and-rolling-back-a-persona-procedure-by-voice-2026-12-13)

For a procedure learned from daily review, Agency checks that the source review is active and its cited evidence
still matches the approved version. This check runs when the owner reviews a binding and when a matching turn
would load it. Archiving or deleting the source suppresses the procedure in new turns and blocks approval of an
open binding review. Restoring the same source with the same evidence makes the
existing binding usable again.
The owner can remove the binding through the ordinary review while retaining the approved version for audit.
[Source withdrawal trial](main-agent-capability-trials.md#withdrawing-the-source-of-a-learned-procedure-2026-12-14)

## Retrieval and context budget

Deterministic handoff packs put recent owner decisions and constraints before historical tool results. Each result
retains its source message ID. When a paired voice request explicitly asks to reread a file named in the injected
handoff, the direct Ollama turn requests a current read under the usual terminal review. Agency checks that a
successful read of the named file belongs to that turn. If a draft arrives without that receipt, the model has
one chance to continue the read within the same scope. The assistant reports that it could not verify the
current result if the receipt is still missing.

Paired-voice trials now show selective lexical recall in both the local test runtime and PostgreSQL. The current
implementation keeps conversation context, searches eligible durable memories by active request terms, and caps the
automatic memory excerpt. An explicit memory query uses the same scoped lookup. Configured semantic retrieval,
wider language coverage, and first-speech latency remain part of acceptance.
[Selective memory evidence](main-agent-capability-trials.md#selective-memory-recall-in-paired-voice-2026-12-13)

An exact, bare greeting recorded for local Ollama uses the current utterance as its conversation context.
An attached source, application context, or applicable reviewed procedure keeps the normal context path.
For other recorded turns, read-only shadow scoring stays off the foreground path. Authoritative routing
still follows its configured rollout. The model retains its usual scoped tools and context when it needs to
follow up, recall a decision, or apply a reviewed procedure.
[Paired recall and timing matrix](main-agent-capability-trials.md#measuring-recall-and-removing-shadow-routing-delay-from-paired-voice-2026-12-13)

1. Assemble the minimum first prompt from current instructions, the active user turn, recent relevant context,
   and the two consolidated tool entry points. Reserve space for the model response and tool receipts. For a simple
   self-contained turn, skip broad memory search. When the task names a project, person, or known preference, use
   bounded authorized memory retrieval.
2. Rank only after filtering permissions, scope, visibility, expiry, and supersession. Prefer exact name or evidence
   references, then lexical and optional local semantic matching. Use recent state for follow-ups and resumption.
   Fetch longer-term decisions, lessons, or skill excerpts when they could change the next action. If matches are
   ambiguous, ask a focused question or check the source. Retrieve full records only when the details matter.
3. Fit each optional context addition in the remaining turn budget and deduplicate across recent history, context
   packs, summaries, and skills. Compact old settled work before sacrificing current instructions, unanswered
   questions, decisions, or open review references. A stale or revoked source must stop influencing new prompts.
4. Measure initial and cumulative input tokens, memory and skill tokens, retrieval/model calls, time to first
   spoken output, time to verified result, and task accuracy. Use measured Ollama usage where available. Compare
   the existing prompt path, bounded automatic recall, and on-demand recall on the same local profile. As a first
   experiment, cap automatically recalled long-term context at 10% of the model window, about 1,200 tokens for
   a 12,288-token profile. Tune or remove that cap using accuracy and voice latency on both the selected daily
   model and any replacement candidate.

### Context selection during a turn

| Situation | What to load first | When to fetch more |
| --- | --- | --- |
| Self-contained request | Current request, brief operating instructions, and the available tool entry points. | Look up a memory only if an unresolved reference or preference would change the outcome. |
| Follow-up or resumed task | Recent relevant messages or the compact task state, including active constraints and IDs of unresolved work. | Check live workflow, approval or tool status before acting on state saved in a pack. Pull the exact earlier source when its wording or provenance matters. |
| Prior decision or recurring request | Short authorized memory matches and relevant procedure names or summaries. | Fetch the exact decision, source record, or approved procedure section when the summary leaves an ambiguity. Load only the applicable procedure section. |
| Explicit investigation | Scoped source index and available budget. | Page by source and inspect relevant records until the question is answered, the source runs out, or the budget is exhausted. Save a short progress record for resumption. |

Give the model the remaining context and action budget so it can choose its next lookup or request compaction.
Keep recent explicit corrections and references to unresolved work when compacting. Keep large outputs in their
source records. Budget the initial prompt and cumulative input separately so repeated tool and retrieval outputs
are visible in evaluation. Test a simple turn, an ambiguous recall, and a long delegated task with the same
model and permissions before changing defaults.

## Authority and dynamic behavior

The main agent is the owner's most capable delegate. It can inspect the workflows, run outcomes, approved tool and skill
definitions, goals, memories, and settings the owner has authorized for that session or standing job. It uses the
same governed operations as the owner-facing product. Paired devices, background jobs, and delegated workflows
carry distinct grants. A child workflow or worker receives a bounded task and explicit resources. An approval,
sensitive disclosure, stronger grant, or active revision change still follows the human decision and runtime
policy for that resource.

| Acting context | What the main agent can do |
| --- | --- |
| Owner's interactive session | Discover and inspect the workflows, run history, goals, memories, skills, tool contracts and effective settings the owner can use. Give your main agent the broadest delegated scope through the existing catalog and discovery calls. It can maintain its task, write allowed memory, and prepare or perform actions under those grants. |
| Paired companion | Submit media and receive replies for its paired conversation. Revoke the device through its existing pairing controls. |
| Scheduled learning review | Read from the standing grant's approved sources and time window, checkpoint progress, and stage supported candidates. It can launch bounded tests when the grant permits. |
| Delegated workflow or sub-agent | Receive the task, relevant context, resource grants, and the expected result. Return a result with receipts or a request for missing authority. A workflow that calls the main agent carries its scoped identity into the call. |
| Human owner | Grant or revoke access, set retention and spending limits, inspect decisions, and approve protected changes and disclosures. The runtime keeps credentials behind the operations that use them. |

Check this at the read and write boundaries. A primary session can find the owner's applicable workflow history.
A child run and the daily reviewer should each return only records covered by their own grants. A transcript or
tool receipt that claims to approve an action remains evidence.

Use code for permissions, provenance, tool execution and receipts, ordering, version checks, cancellation, retention
and budgets. Let the model choose the next step or reuse a procedure. Put changeable facts in scoped memory, reusable
procedures in reviewed skills or workflows, and common decision guidance in a compact prompt. Use the existing
terminal and capability discovery entry points. Re-evaluate an extra prompt, operation, or coded fallback against a
model-led baseline before keeping it. An approved edit to a preference or procedure should change behavior in a fresh
session without a backend rebuild. The runtime still enforces the same grants and approval rules.

The model can inspect a source, try a script or capability, then choose to continue, revise its approach,
delegate, or finish based on the receipt and remaining budget. The runtime supplies the same bounded loop
across tasks. If the model delegates, the returned evidence informs its next decision. Put recurring steps
that the owner wants to control in a reviewed skill or workflow with a clear completion condition.

For a candidate procedure, start from a completed task and its receipts. Record when the procedure applies, the
smallest useful set of steps, what constitutes success, and when to check a source, stop, or hand off. Exercise the
same request with and without the proposed version. Compare the verified outcome, token use, and time to first
speech. Include a similar request where the procedure should stay unloaded. Review the exact version and restore
the prior version through the revision path when the candidate regresses. Add a runtime operation only when the
existing terminal or discovered capability cannot reliably supply a needed primitive.

The owner should be able to inspect what the main agent learned, where it came from, why it was retrieved, and which version
is active. Provide correction, expiry, archival, or forgetting through normal Agency controls. Apply those decisions
to derived summaries, context packs, search indexes, and pending candidates. Keep the withdrawal decision on
replay and revalidate an active skill's link to withdrawn evidence before loading it. Expose the decision
to the owner while preserving audit evidence under the applicable retention policy.

### Choosing between an existing capability, a skill, and a tool

The agent can invent a way to finish today's task without deciding to maintain it forever.
Let the model choose how to use the authorized terminal, operations, skills and workflows.
The [Code Mode prototype](agent-harness.md#temporary-programs-in-code-mode) lets the
model compose authorized execution reads for one reply. Keep the evidence and
review the method before deciding what deserves a permanent home.
These choices require no separate planning call. Diagnose the gap before
proposing a permanent change. If the agent can solve the task once it sees
the current operation's inputs and outputs, test a smaller discovery hint.
If it already finds the right evidence but reports the wrong answer, check
the calculation, transcript and first claim before revising a tool.
[Trial and counterexamples](main-agent-capability-trials.md#discovering-reads-through-skills)

| What the evidence shows | What the main agent should propose |
| --- | --- |
| An existing shell command, managed operation, or workflow can do the job | Reuse it. If the current assignment lacks a grant or dependency, report the specific requirement and use the existing request or recovery path. |
| The pieces exist but the task needs a different combination or data shape | Write a task-local helper, test it on a small sample and revise it as needed. Verify the full result. Leave the catalog unchanged. |
| A correction or new constraint changes this task | Adapt the helper or its inputs immediately. Recheck affected results. Keep the exception in working context unless the owner asks to retain it. |
| A project convention applies across tasks | Propose a scoped `AGENTS.md` update. Keep repeatable methods in `SKILL.md` and personal preferences in scoped memory. |
| The authorized operations work and a reviewed procedure already covers the task | Update the smallest relevant section of the existing skill when its steps or evidence checks are stale or incomplete. Preserve the previous version and identify what changed. |
| The authorized operations work and a repeatable method has no home | Draft a scoped `SKILL.md` with when to use it, prerequisites, the minimal useful procedure, evidence of success, and when to stop or ask. Use a workflow when the job requires a schedule, durable execution, or an explicit handoff. |
| A reusable helper needs tested executable code alongside a method | Keep a reviewed, parameterized script with the procedure where supported. Load it on demand and run it within existing grants. |
| An existing operation has a reproducible defect or a missing input, output or behavior | Propose a versioned change to that operation. Test existing callers and rollback. Keep task-specific transformations in the helper. |
| Discovery and representative attempts establish a missing execution capability | Show why composition, a skill, an existing workflow or a revision cannot supply it. Propose the smallest operation in a suitable group with defined inputs, outputs, access, errors, evidence and cancellation. |
| The scope or cause is still uncertain | Record the gap and the next narrow check. Ask the owner if a specific missing decision or permission blocks that check. |

**What survives a turn.** Keep temporary code scoped to the task. Retain the ordinary
audit evidence and retrieve the relevant parts by reference. A single success does not install a tool or add instructions
to future prompts. Preserve a reusable method when the owner requests it or the evidence
supports reuse. Daily review can compare related outcomes, including abandoned approaches,
duplicate reads and successful corrections. Extract the method, remove private inputs and
replace task-specific values with parameters. Check a fresh case and a similar case where
the method should stay unused. Review a change against its previous version before adoption.
On regression, restore that version and retain the evidence for the next review.

Use a proposal to preserve the decision, alternatives examined, scope and source receipt IDs. Include the test
that would falsify the recommendation. A procedure describes how to use capabilities and carries no authority
to grant access. An operation executes under the existing runtime and review rules. Prepare a draft through
the existing skill, workflow, tool, or owner decision path when the session allows it. If the current path
supports only advice, describe the recommendation and its evidence for the owner.

The first two passes compare recommendations from a local Main Agent with and without short guidance.
Later acceptance covers proposal creation, review, activation and rollback, alongside scoped discovery and
retrieval in paired voice, daily learning and delegated workflows. Test matching cases, a near match and
an ordinary one-off task. Compare result quality, prompt tokens, tool calls and latency before widening
the guidance. [Two-pass acceptance checklist](ollama-voice-assistant-uat.md#observe-learn-and-verify-improvements)

### Remove task-specific code with a measured replacement

The [shortage report comparison](main-agent-capability-trials.md#moving-a-spoken-report-into-a-skill-2026-12-21)
replaced one response path with a bundled skill. Calendar and column-total responses remain candidates.
Keep the shared receipt and authorization checks. Exercise each task through the normal Main Agent loop with the existing
terminal and capability entry points. Use a short approved skill only if the same local model demonstrates a
repeatable gap with model-led execution. For example, a stock-check skill can point to the sources and define
what evidence confirms a shortage. The model can choose how to parse and compare the data.

For each candidate, run the active path, model-led path, and any learned guidance on the same local profile,
inputs, grants, and stop controls. Vary wording, input order, and format. Include missing or conflicting
evidence and a nearby unrelated request. Score the verified result and denial behavior before comparing input
tokens, model and tool calls, and time to first speech and final reply. Delete the task-specific branch when
the simpler path meets those checks. If a guard is still needed, retain the smallest shared invariant and a case
that documents what would break. Repeat this audit on the current daily profile and before switching models.
[Conversation runtime](../app/services/conversations/core.py) · [FreeHand](https://microsoft.github.io/FreeHand/) ·
[Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/)

For a short spoken report that needs help after a terminal read, first test the existing
model without guidance. If it repeatedly misinterprets verified data, compare a reviewed
procedure with a short [bundled skill](../app/tools/skills/report-shortages/SKILL.md).
Only registered, shipped skills can declare `metadata.voice-reports`. Each entry names
the complete report scope after a phrase such as “list only.” Matching ignores case,
punctuation and an initial “the.” Treat aliases as data and keep them specific.

The local voice path checks the existing tool grants and evidence requirements before
loading a single unambiguous match. An existing skill, a reviewed procedure or a request
for a table or code block takes priority. The saved answer records the skill and body
digest. Imported Markdown cannot register itself or approve a read.

For tabular reports a shipped skill can declare `metadata.table-columns`. The first
column identifies a unique key. A complete CSV or TSV read with those headers gets
checked for duplicate keys or headers, empty required cells and malformed rows. A
failed check records a fixed issue label. Agency states that issue directly and
asks for corrected data, saving a model call and avoiding guessed amounts.
File values stay in the tool receipt. A partial schema, such as an on-hand file paired
with a separate list of requirements, leaves the comparison to the model. Recheck rejection,
Stop, incomplete data and an unrelated request using the [voice comparison](../evals/README.md#compare-spoken-inventory-reports).

## Implementation order

1. Use the verified terminal skill comparison as the starting point for evaluating a scoped change. It
   covered paired baseline and candidate reads, varied inputs, a near-match holdout, voice adoption, and
   rollback. [Terminal skill trial](main-agent-capability-trials.md#evaluating-a-learned-skill-with-terminal-evidence-2026-12-13)
2. Use the CSV response audit to guide future removals. The daily 9B returned a contradictory total after a
   complete terminal read, and the existing shortcut provided the exact number with one fewer model call.
   Test the next response path or a stronger local model against comparable fixtures. Remove a branch
   after result, denial, Stop, and latency checks pass.
   [CSV audit](main-agent-capability-trials.md#auditing-the-spoken-csv-total-shortcut-2026-12-13)
3. Extend workspace learning to owners with supervised goals and no eligible Main Agent conversation in that
   workspace. Measure overall job coverage and foreground voice contention on the daily profile.
   [Workspace budget trial](main-agent-capability-trials.md#budgeting-daily-learning-across-a-workspace-2026-12-13)
4. Complete the recall and resumption matrix on the daily profile. Include expiry, supersession, a one-off
   override, precise source lookup, reconnect, and exclusion across owners, workspaces, standing jobs and
   delegated runs. Record tokens and voice latency. Apply archival or forgetting to derivatives and replay.
5. Extend reviewed improvement to an instruction or tool revision where comparable trials establish the
   need. Keep any model-weight or adapter training a separate evaluated decision.

Use the [learning acceptance tests](ollama-voice-assistant-uat.md#observe-learn-and-verify-improvements) to mark
each step complete with retained evidence.
