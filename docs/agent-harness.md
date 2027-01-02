# Shared agent harness and capability growth

The overview and acceptance checklist describe the current Main Agent. The dated verification notes record what
worked in each trial.

## Product contract

Users describe an outcome to the main agent in the same conversation across supported devices. The Main Agent chooses how
to prepare, execute and verify the work. It can carry out the request directly or hand off work that needs a workflow
or a scoped worker. Agency records actions and reviews and gives the user controls to pause or stop work. For
continuing work, link runs and verified outcomes to a durable goal.

The [self-hosted Main Agent goal](ollama-voice-assistant-uat.md) defines acceptance for everyday requests,
local live media and companion devices, capability recovery, two-way workflow delegation, and evidence-based
improvements. Codex helps build and evaluate these capabilities. Agency's Main Agent serves requests on the owner's
host using its own model profiles and the governance controls described here.

Harness capabilities belong in the tool registry. The main agent coordinates the work, with broad policy-authorized tool
access; workflow agents receive explicit tool assignments. Operators can bind resources and activate event or timer
evaluation. Workflow dispatch is separately approved by default, or follows an exact setup-approved fixed plan with a
bounded run allowance; see the timed activation contract below for restart, pacing and recovery limits. A capability
must not depend solely on a private chat dispatch branch if other agents are expected to use it.

## Execution boundaries and rationale

A tool definition supplies its ID, input/output contract, implementation and security policy. Assignment and approval
are separate from implementation:
registering a tool does not grant it to an agent or prove it works.

- Chat resolves the conversation identity and policy, requests approval when required, and invokes the operation after
  acceptance.
- Workflow execution enforces assigned tools and runtime approval policy. Setup adapters resolve ownership from the
  persisted execution, not model arguments, and reject a mismatched workflow identity.
- Shared service handlers implement the operation. Calling one directly is not an authorization mechanism; new entry
  points must implement the caller checks.
- Results distinguish recorded state, static validation, executed tests and live behavior. A successful API response is
  not evidence for an unexecuted workflow.

Persona, goal and Operator setup use shared service handlers. Generated-package list/scaffold/publish use
`app/services/generated_tool_tools.py` from both chat and
`WorkflowToolExecutor`. The HTTP package endpoints use the underlying workspace service. Other catalog families still
need parity auditing; this is not a claim that every Agency feature is already available to every harness.

## Model response loop

Full main-agent chat defaults to [terminal-first tooling](tools.md#terminal-first-main-chat). The model receives the
approved command interface when equipped and can discover browser, desktop, MCP, connectors, and Agency operations
through one capability interface. The selected operation owns execution and review. Native workflow nodes continue
to use their saved tool IDs and execution contracts.

The terminal-first rollout reduced the 156-operation catalog from 84 model functions to 2 and the initial serialized
schemas from about 173 KB to 2.3 KB. Windows PowerShell and Git Bash executed pipeline checks. The isolated browser image
passed all 11 Patchright scenarios and extracted `https://example.com/` with Patchright, Scrapling, and Playwright MCP.
The PR smoke workflow covers native shell execution on Windows and macOS. The evidence log also covers live paired
Chrome on Windows. Live native macOS still needs host validation.
[Live Chrome trial](main-agent-capability-trials.md#live-agency-chrome-connection-reading-and-navigation-2026-10-13)

### Working context in local Ollama chat

Terminal-first chat retains standard task guidance by default. Set the model profile parameter
`terminal_guidance` to `brief` for a shorter variant. It leaves the agent's own instructions and
capability grants intact. Compare each model on the same tasks before changing its profile.

Both guidance levels ask the model to decide what a search would add on its first call.
It can answer, clarify, propose a known operation or search immediately. There is no
separate planning request. The later check for overlapping searches remains a fallback.

When a client describes automatic behavior but supplies no handling decision, a simple
page context omits unrelated entity instructions and the catalog's example calls.
The terminal and catalog keep their schemas, grants, skills, pagination and review rules.
An explicit client decline leaves the usual shortcuts available. Selected entities and
page providers keep their targeting instructions. After a review, the model sees a
reminder beside the receipt that it proves only that operation. Stored results stay intact.

#### First-call replay on 2026-12-22

The same nine voice transcripts ran in isolated test conversations against the preceding
and updated harness with local Ollama `qwen3.8:27b`, temperature zero, thinking off,
12,288 context tokens and a 280-token output budget. The fixture used a short owner
instruction, a client description and a temporary report. Only catalog searches and
a reviewed `cat report.txt` were allowed in the replay. Counts include input and output
on all calls, including the response after review.

| Transcript group | Calls before → after | Tokens before → after |
| --- | ---: | ---: |
| “Can you bring up the observatory?” with no client receipt | 3 → 1 | 5,547 → 1,423 |
| Client action plus reading the report | 6 → 2 | 13,696 → 3,032 |
| All nine, including context lookup, two file reads, autosave, missing passages, writing and quotation | 19 → 12 | 38,258 → 17,611 |

For acceptance, check the actual proposals and replies. The mixed request must propose
the file read first, wait for approval, report the file contents and leave the client
outcome unconfirmed. Repeat with the default Main Agent prompt. Ask explicitly for a
workflow ID and a browser schema to check that deliberate discovery still works.
The standard ten-case Ollama suite passed nine cases before and after. Both missed
the spool arithmetic case. These are transcript tests, with no microphone, playback
or window state verification.

The [five milestones](ollama-voice-assistant-uat.md#five-outcome-milestones) track everyday outcomes.
Use the [engineering phases](ollama-voice-assistant-uat.md#five-phase-harness-goal) to trace changes
to the guidance. Each direct model request records an estimated breakdown in the context health event
under `estimated_prompt_components`. It separates standing instructions, named control messages, user and
assistant text, calls, tool results, schemas and framing. The estimates use the existing character heuristic.
Compare full-turn Ollama input and output counts for acceptance. The meter gives remaining tool rounds and
approximate space after reserving completion tokens during execution, large-result replay and near the round
limit. Unknown windows omit the token estimate.

Local terminal-first turns start with eight model rounds for tool work. Explicit router limits
take precedence, including zero. When a review suspends a local turn, Agency saves counters and
short fingerprints in the approval metadata. Only the same turn's approved record restores them.
Time waiting for a human and work performed outside the model loop are excluded. No extra tool
or model call is needed to track progress.

After eight rounds Agency can continue up to sixteen, one decision at a time. Each extension
requires at least two distinct results, new evidence during the last two rounds, under 120 seconds
of active loop time and projected context use under 85% of a known window. Usage so far plus two
copies of the projected request and reserved reply must fit in 65,536 tokens. This allows room for
a summary. Agency checks known context pressure, elapsed time and projected usage from the
first response onward. A running call can take longer or use more tokens than estimated.
Normal provider timeouts and Stop still apply. Extended or curtailed local turns report
model calls, tokens, active seconds and any stop reason in `turn_usage`. Its `calls` list
separates prompt, completion, cached tokens and search counts. Totals include repeated
prompt context across requests. Cached tokens are a subset of input.

When a fresh voice turn ends in a user message, the Main Agent places the
speech style and active turn reminder immediately before that request. This
keeps the speaker's question together with the history it refers to. Reviewed
tool results retain their call and receipt order. No extra planning call or
mandatory read is added. [Voice comparison](main-agent-capability-trials.md#voice-request-order-and-playback)

For an ordinary spoken answer with a completion budget, the Main Agent aims for
one word per four available output tokens, between 1 and 70 words. The user's requested
length and format take priority. Calculations, reviewed procedures and replies after
tool use retain their own guidance. The provider's output limit stays unchanged.
When the provider reports a length stop on a nonempty direct answer, Agency saves
the text with `metadata.output_truncated` set to `true`. Treat that reply as partial.
Chat and the companion mark it incomplete. Playback says “This answer is unfinished”
before the remaining text. The stored answer is unchanged.
A cut-off tool proposal cannot request approval or run. A native workflow retains
the response in its model event and reports `IncompleteModelResponseError` through
the normal failure path without retrying the task or asking to rerun it.
A natural stop still needs a check against the requested facts and format.
[Exact values and reply budgets](../evals/guide-accuracy.md)

The catalog tracks returned entries across differently worded queries. Previously listed
operations appear by ID. Search by exact ID to retrieve full schemas.

During initial local discovery, a new keyword search can return mostly familiar options.
When at least half its results repeat and some are new, the Main Agent can use its next
model call to decide what remains. This happens at most once per turn, while there is
still room to act. It skips explicit paging, skill results, exact lookups and mixed batches.
The model sees a compact list of matches and the original request. It can answer, clarify,
identify a step that still needs tools, or describe an automatic client responsibility.
The last option requires a quote from the client description and is unavailable if the
client declined the request. A quote establishes what the client advertises. It does
not verify execution. If any steps remain, Agency folds repetitive search results into
a short reminder of the outstanding work and restores the original tools. Invalid
decisions return to the original transcript. Normal tool validation and reviews apply.
When a review pauses the turn, the approval checkpoint retains a bounded copy of the
outstanding work. On approval the model sees its proposal alongside the actual receipt.
The proposal supplies context only and cannot grant permissions or change command arguments.
The decision uses the normal time and token budget. Inspect `turn_usage.calls[].decision`
to see which option the agent chose.

After at least three searches, two consecutive search-only rounds without new information
trigger a final answer.
Browsing more operation names alone cannot earn extra rounds. Real operations, skill content
and context reads can still provide new evidence.

After two identical failed requests the model gets one opportunity to change its approach.
A third identical failure ends tool work and requests a summary of the evidence and gaps.
Repeated successes alone cannot earn unlimited extensions. The original grants, review checks
and command receipts apply throughout. [Local comparison](main-agent-capability-trials.md#continuing-with-new-evidence-2026-12-14)

For a local terminal-first chat with command access and a capability gateway, Agency builds a working view
from the same rendered terminal receipts available in that conversation. Agency drops an exact duplicate
presentation of successful stdout at any size. Errors, stderr, truncated results and distinct presentations
retain their existing rendering. Results up to 1,200 characters remain visible in full. Larger
results are readable through the existing gateway. After an approval, the first model call usually
includes the full result. If the estimated input plus reserved reply reaches 85% of the known
window, Agency tries to fit every line into one page. Failing that, it shows matching lines or
a labeled preview. The estimate is approximate and cannot guarantee that every input will fit.

When Agency selects an excerpt, it puts the evidence before the command and directory in
the model's view. This helps the model distinguish a location in the report from the folder
where the command ran. After approval of a large read, the turn reminder asks the model to
respect requests for a value alone. It keeps the Stop instruction. Agency leaves the answer
and the stored receipt intact. [First-read comparison](main-agent-capability-trials.md#answering-from-the-first-reviewed-read-2026-12-14)

On follow-up turns, Agency can show up to 240 characters of matching lines per larger result when
terms in the request occur once in that result. A clarification naming the source can reuse the
previous lookup. If the same term matches different lines across results, a short reminder beside the
current question asks the model to distinguish the sources. Only local references enter the reminder.
Agency skips it when the matching command terms identify a single source. A shared filename
component can match several commands while a more specific component identifies one. The model still
sees both excerpts. Grouped messages, multimodal inputs and questions already wrapped in task guidance
keep their original layout. Without a match, Agency keeps stdout below 4,096 characters in full
and usually shows a 180-character preview for longer results. If a request singles out one of
several commands without a unique row match, Agency first tries a lossless one-page representation.
For a named source with one remaining search term in the text, Agency can show every line
containing it in original order, including duplicates. The tool message labels the case-insensitive
search and its `all_matching_lines`. An ambiguous source gets no automatic selection. If neither
representation fits, a full named report among multiple reports can still appear when affordable.
Agency leaves explicit folds intact and checks estimated free space after reserving reply tokens,
allowing one token per serialized UTF-8 byte. An unknown budget keeps the preview.

`stdout_all_lines` preserves line order. Strings are literal lines. A repeat includes the line
and its total count. A numbered range gives a shared prefix and suffix with inclusive, consecutive
fixed-width numbers. Agency checks each line before including it in a range. Any gap or change
ends the range. A partial set of lines is never labeled complete. Context queries and offsets still
address original stdout. During automatic history compaction, Agency keeps the originating request
and its tool evidence with any retained answer linked to that turn.
Folding changes the model's view only. The original receipts remain intact.

```json
{"action":"context","result_id":"r1","query":"ticket-431"}
{"action":"context","result_id":"r1","offset":1200}
{"action":"context","result_id":"r1","note":"Compared the inventory counts. Two exceptions remain."}
```

Use the current transcript's result IDs. A query searches for case-sensitive literal text. At offset zero,
a single-line query matching multiple rows can return `all_matching_lines` when the entire match set
fits in 1,200 serialized UTF-8 bytes. Other reads return up to 1,200 characters with a continuation
offset. Omit the query to page the original text, including adjacent lines. A note of up to 320 characters folds
the output. Agency saves the note with the assistant reply or a pending tool approval message, outside
the proposed action. On resume, the note applies only to its original receipt while both records remain
in the conversation history. Two reports containing the same key keep separate previews and result IDs.
Notes are advisory and never create durable preferences. Context requests consume tool rounds and make
no filesystem, repository or credential calls. A result ID cannot fetch another chat, recover withdrawn
history, authorize a command or satisfy a request for fresh evidence.

### Deciding what the harness should do

| Responsibility | Owner |
| --- | --- |
| Choose the approach, script commands, ask for help and verify the user's outcome | Main Agent |
| Capture after a local wake, play replies, and handle a spoken correction or Stop | Paired companion and conversation runtime |
| Supply scoped identities, capability discovery, timeouts, approvals, cancellation and receipts | Agency runtime |
| Run a saved process or give a worker a bounded assignment when the request calls for it | Workflow runtime |
| Record recurring failures, test candidate instructions or tools, and retain the reviewed revision | Agency's improvement workflow |
| Decide whether a correction belongs to the active task, durable memory, or a candidate for later review | Main Agent with scoped memory and review services |

Start with the shell for tasks it can complete with its existing access. Use capability discovery for an authenticated
browser session, desktop interaction, a connector, or a governed Agency action. Add new operations under an existing
group when they need those managed boundaries. Expose the operation schema when the model asks for it. Let the model
browse the entire granted catalog or page through filtered results, including operations outside the built-in families.
Let the model batch shell work and set a timeout within the runtime limit. It can keep notes and intermediate files
in its authorized workspace. Agency keeps the durable conversation and audit records separately.

### Catalog lookups in the capability gateway

Use `agency_capability` with `action=search` to inspect a schema or list the current session's operations.
Only `action=call` executes a managed operation. A catalog response grants no access and proves no action ran.

For equal keyword scores the catalog puts simple reads first. They must
be marked read-only, have no required arguments and need no approval,
sandbox or dangerous access. The tool ID breaks remaining ties. This
changes neither the score used to attach a schema nor the order when
browsing `*` or a whole group. Search never performs the read.

The [execution evidence skill](../app/tools/skills/execution-evidence/SKILL.md)
connects workflow names, run IDs and event payloads. The existing selector
can offer the shorter read hint when comparing runs, including when the
request supplies no operation name. The gateway checks the referenced
grants before advertising it. A hint conveys no record, permission or
claim that the workflow exists. [Discovery trials](main-agent-capability-trials.md#finding-records-without-a-supplied-operation)

For a firm boundary in Main Agent chat, start the message with `/lookup`, for example
`/lookup Which inputs does agency.workflow.run require?` The direct reply offers only granted
catalog and skill searches. The server rejects commands, direct aliases and operation calls before
review or dispatch, including a call in the same batch as a search. The restriction expires with
the reply. The transcript retains the prefix and the reply metadata records `catalog_only`.
Normal conversation history, retrieval and audit still apply. This controls tool dispatch in
the reply, not independent workflows or client actions.

Ordinary questions retain the full tool surface. When catalog evidence precedes the first
managed action, clients with async structured generation, including Ollama, can check scope
in a tool-free round. The model sees the request and original proposals without the catalog
text. A malformed verdict leaves only inspection. A negative verdict blocks that
proposal and leaves only inspection unless the narrower read below passes both checks.
A positive verdict only returns the original proposals to normal validation and review.
This check uses the existing turn budget. Direct answers, search-only turns and a command
that already stops for human review avoid that extra inference. Natural-language scope is
a model judgment. Use `/lookup` for a guaranteed restriction on the reply.

The first proposed workflow list or execution read on this surface also
goes through the permission check, even when the model already knows the
operation. This includes a proposed Code Mode program. After a positive
decision, a second short call classifies the requested records. It sees
the request and any selected run ID. It receives no proposed IDs, code or
page descriptions. Neither decision can replace a proposal or grant a tool.

A later proposal to change state needs a separate decision. After the
record check, a batch that proposes a managed operation marked as writable
gets a tool-free check against the original request. The model must
confirm the user asked for the changes. A negative, incomplete or invalid
answer blocks the proposal. A positive answer still goes through the
existing access policy and any required approval. This is an intent check
by the model. A second read alone does not trigger it.

For named runs the server checks each ID against the request or selection
and allows only exact matches. It rejects workflow and execution lists,
skips replacement history on detail reads and checks program reads before
using a saved result. The same selection applies to retries in the reply.
When no run is visible for a detail, events or artifact read, the receipt
names only the requested ID and marks the result as access-filtered.
A hidden record and a missing record give the same response. Event receipts
retain the applied agent and task filters. An empty page identifies the
run and marks payload values unknown. It establishes how many matching
rows were returned, without establishing a measured quantity.

Code Mode records the empty receipt IDs and their runs in
`empty_event_pages`. When a comparison covers the visible list and
every event chain, an unfiltered empty read can now take part in the
existing independent check. A complete log containing only unrelated
status events can also lack measurements. In either case,
`missing_measurements` names the numeric fields seen in the other runs.
Only an actual empty page gets an empty-page marker. The original events
remain in the receipt. The compact view can replace receipt
IDs with these measurements within the same size limit. Filtered,
truncated or conflicting pages cannot establish an empty run. A
program's sum of zero alone does not verify the measured amount.
[Exact reads and fresh information](main-agent-capability-trials.md#checking-an-id-again-after-no-visible-match)

For local English Piper playback, short lists of labels and measurements
use the existing pauses between values. Two or more matching numeric
entries can share a list with a one-word status. The written reply and
receipts stay unchanged. Check names and IDs on the intended device.
[Gateway and speech trials](main-agent-capability-trials.md#from-a-proposed-lookup-to-a-spoken-result)

A request for workflow definitions alone excludes run reads.
A request to discover runs can use the normal
access-filtered list. A missing or invalid selection closes record access.
The classification can be wrong. [Phase 2 trials](main-agent-capability-trials.md#checking-a-single-run)
track both refused work and unwanted reads.

**Correcting a single operation.** The gateway checks a proposed call
against the granted schema before asking the model whether it fits the
request. Missing required inputs can return the complete call shape
with the operation ID and the input schema in separate fields. No
placeholder is executed. A correction goes through the ordinary intent,
scope, validation and approval checks.

**A source named by the user.** When a user answers a clarification,
the existing record check separates run IDs from workflow names and IDs.
A copied workflow reference limits the search even if the reviewer also
selected general browsing. The server checks the reference against user
text. Standalone requests without a matching prior name keep the usual record check. An exact name
filter taken from the user can narrow an ordinary discovery request when
the agent looks up that name. Once scoped, a run list must use
that exact ID or one verified against visible workflows in this turn.
An exact name or ID returned with a definitions-only decision now limits
the visible definitions and any following detail read. It does not
authorize reading executions. When the proposed name filter differs
from every selected reference, Agency stops before that lookup and asks
for clarification. [Redirection trials](main-agent-capability-trials.md#changing-from-a-launch-to-an-inspection)

After a result, the user can repeat the name of a workflow from the
immediately preceding turn. Agency checks for a paired workflow list
call and successful receipt in the same conversation, with the current
read grant. A matching name activates separate fields for individual
run IDs and workflow references in the existing target review. The
review sees the new request without the previous results or proposed
arguments. The model must still select a reference from the user.
Before reusing an ID, Agency checks that the same unique workflow is
visible now. A changed or ambiguous match needs clarification. The
binding supplies neither run IDs nor permission to read. Ordinary calls
and Code Mode still need an in-turn run list for workflow-scoped events.

When old tool results are present, the active turn marker precedes the
new user request. The budget estimate stays ahead of the new call and
result so the latest read remains at the end. Resuming a pending
operation preserves its call order. A repeated run list can present
the varying fields as a table with the ID first when it saves space.
A final column keeps optional fields on their original rows without
inventing values. Truncated results retain their warning and original
format. The stored result, scope, paging information and inputs to
Code Mode are unchanged. A lookup rejected before dispatch carries
`executed: false`. It gives no evidence about the current state or the
existence of the requested records. When the selection fails validation
before any operation runs, Agency asks for the record name or ID
directly. If other work already ran, the reserved reply can use the
existing receipts to ask for the missing detail.
The next turn keeps the original question and goes through normal review.
An explicit choice to read no records still permits catalog discovery.
The [follow-up trials](main-agent-capability-trials.md#when-the-record-target-is-unclear)
measure errors, recovery and cost.

Reading a workflow definition alongside a complete set of execution
events allows a narrow check of a proposed run ID. Code Mode still
requires the same complete list and event coverage. The independent
review receives only the projected measurements and the request.
Two conflicting bare run IDs yield an inconclusive reply. The event
projection cannot replace a general answer about the definition.

An empty event history and an absent measurement within a series
both leave a gap. The independent check asks for the equations and
gaps using the existing receipts. If the check stays inconclusive,
times out or runs out of turns, Agency withholds the unverified
numeric draft. A measured zero remains usable. If a numeric comparison
omits a run with no measurements, the reply states that it covers
only measured runs. The check cannot establish that a comparison
covers every condition in the request.
See the [selection and verification trials](main-agent-capability-trials.md#choosing-the-scope-of-a-fresh-lookup).

An unsuccessful name lookup rules out reusing that name as an ID. A
successful list supplies the run IDs for subsequent event and detail
reads, including reads inside Code Mode. Cached data cannot bypass this
check. Explicit cross-workflow browsing remains available.

A missing or ambiguous match reserves the next reply for clarification.
The model sees the filtered receipt and gives a single answer. The runtime
marks the reply as awaiting clarification so that a correction can continue
the task even when the reply ends in a period. The next user message still
goes through normal review. A recognizer can hear a different valid name,
and a model can omit a source. The check cannot establish what was spoken.
[Source selection trials](main-agent-capability-trials.md#checking-the-workflow-before-reading-runs)

**Short replies.** A new message still takes priority for skill discovery.
If it is part of a clarification and has no match, Agency ranks the
user's words across that exchange against the current grants. It omits
assistant suggestions, earlier tool results and old grants. A short
parenthetical or bracketed example can follow the question. The
fallback supplies only the existing optional hint. Explicit resource
discovery, catalog-only limits and approval checks remain in force.

For a single read with a nonempty argument object during a clarification,
the proposal reviewer can see the canonical read ID and arguments directly.
This requires a granted, read-only operation without an approval or danger
flag and an exact gateway request shape. The original call stays intact
for execution. When the previous user turn named that catalog entry,
a substantive follow-up is reviewed against the user's own words. This
also covers reads with empty arguments. It keeps an assistant's offer
out of the decision to move from documentation to real data. A bare
confirmation still needs the question it answers. Batches, changes and
Code Mode programs keep their original representation.
A gateway read with a declared empty default gets the same review
whether its input object is empty or omitted. A single explicit call
can also put the exact granted tool ID alone inside `arguments`.
Before review, the gateway can recover that shape for a safe read
with a declared empty input. The reviewed proposal and the dispatched
one must agree. This excludes catalog searches, lookup-only turns,
mixed calls, extra arguments, dangerous operations and approvals.
A record read still needs both intent and record scope.
For an unfiltered list after a substantive clarification, the first
review asks whether answering requires existing records now. A request
for guidance, an example or access later does not require a read now.
The independent record decision sees the full exchange without the
proposed arguments. It selects the requested scope and verifies references
against user text. Both checks must pass before a record read.
When an exact reference matches multiple workflows, the receipt gives
their names and IDs for clarification. Descriptions and other details
of those candidates are withheld. A missing or ambiguous match cannot
support a conclusion about the requested workflow's contents.

A proposed managed change after a clarification, a record read or a failed tool request
gets a separate, tool-free decision before dispatch. It sees the request,
question, reply and unchanged proposal. It uses the same explicit-change
instruction in each case. A refusal, a malformed decision or a truncated
decision leaves only catalog inspection available. A positive decision
cannot change the arguments, grant access or approve a protected workflow.
Terminal approval policy still applies separately.

When a complete, comparable set of event receipts arrives at the last
permitted answer, the existing record checker can compute directly from
the measurements in that slot. It rechecks access and has no tools. The
`computed` outcome distinguishes this single calculation from checking
a provisional answer. A missing or unsupported calculation has no draft
to fall back on, so the agent reports that it could not verify the result.
Partial pages or extra filters still exclude a list from this path.
An ordinary reread can overlap pages read in Code Mode. The receipts
must agree on the next event at every cursor and on where the history
ends. A complete chain counts each event once. Any conflict or broken
link disqualifies that history.

When the draft consists of a run ID alone, the agent can still use the
same independent review as a numeric answer. The comparison must have
complete, authorized receipts and room in the turn budget. This can
use one existing review slot to check whether the answer omitted a
requested measurement.

After tool use, an unstreamed local reply consisting solely of a
`<tool_call>` envelope with no structured call is treated as an empty
answer. The agent can retry within the existing turn budget. It never
executes the envelope. A requested verbatim quotation stays available.

For both the last call and a draft review, a calculation must cite a
measurement from the event payload. A missing value can instead be
identified by its event position. Run, task and agent identifiers can
appear in the answer, but their digits alone cannot support arithmetic.
The same Code Mode check covers explicit integer comparisons in
record reviews, user-supplied quantities and complete file receipts.
It uses one isolated worker with no read functions. It accepts
addition, subtraction, multiplication, parentheses and comparisons,
including complete equations on separate lines or separated by
semicolons. Labels remain outside the worker. No model or record
call is added. A contradiction makes the review inconclusive and
withholds the draft, which could repeat the same mistake.

When every checked expression contains an equality, the verifier
compares new whole numbers in the answer with the numbers in those
expressions. If the answer also reports the result of an equality,
the worker can check intermediate values inside that same equality
in the original call. For example, a check of `8 * 15 + 6 = 126`
supports an answer giving both 120 and 126. It cannot support 120
as the only result or 121 as the subtotal. Only expressions from
the restricted numeric grammar enter the worker. A label or unexecuted
explanation cannot support a new number. An inequality can establish a constraint without spelling
out the total. A record review that repeats an unsupported number from
the draft also withholds it.
[Answer checks](main-agent-capability-trials.md#when-the-equation-and-the-answer-disagree)

Prose, decimal calculations, incomplete expressions and unavailable
workers provide no arithmetic verdict. The original evidence rules
still apply, including keeping an existing draft on other inconclusive
reviews. Correct arithmetic alone cannot establish coverage, units
or the choice of records.
[Follow-up review trials](main-agent-capability-trials.md#recovering-a-lookup-after-a-short-reply)

If the model declines a single proposed program or an unfiltered run
list before any operation runs, it can propose a smaller read once.
This option needs time in the existing turn budget. The new proposal
sees the user's request alone. It can choose a granted detail or event
read for up to 12 distinct IDs copied from that request. It can also
decline. No generated code, tool arguments or page text enter this choice.

The server holds the original proposal blocked. The replacement must pass
a fresh operation check and an independent selection of exactly the same
named runs. The ordinary dispatcher still checks the grants and record
ownership. After the batch the model gets one tool-free answer. A declined
replacement leaves only catalog search. A malformed initial decision,
a mixed batch, explicit lookup and a failed record selection do not start
this retry. Human reviews and authorization failures remain binding.
[Recovery trials](main-agent-capability-trials.md#recovery-after-a-declined-program)

Topic searches can return one strongly matched bundled skill alongside the operation results.
The existing ranking uses the granted guide names, descriptions and bodies. Exact operation
addresses and applicable reviewed procedures take priority. An optional first-turn suggestion
is metadata. Only a resolved read appears in `loaded_skills`. Quoted examples are excluded
from suggestion ranking. Explicit skill addresses remain available.

A bundled skill can include one short page hint in its trusted metadata. See
[execution evidence](../app/tools/skills/execution-evidence/SKILL.md). The page
supplies the surface name. Agency uses the matching `page-surfaces` entry only
when all `page-tools` are already available to this turn. The `page-hint` text
is limited to 320 characters. It neither grants access nor runs anything.
Catalog-only requests skip it. The full procedure remains available on demand.

For run reads, `evidence_truncated` describes a shortened model view. The saved
result stays intact. On event reads `has_more` reports whether the current filters
matched additional events. Continue with `next_after_sequence` when needed.
An older receipt without that field may have unknown coverage.

The Main Agent's run list applies workflow, agent, status and active filters
together, then counts readable runs toward the requested limit. The model
sees `visible_runs` and `other_runs: unknown` during the turn and on replay.
The saved result keeps its original `items` and `count`. A private run cannot
take a readable run's place or change the reported count.

For lists with a known positive limit, `limit_reached` says whether the
server returned that many readable runs. A full page could be the last one.
A shorter page can still have shortened fields. Check `evidence_truncated`
separately. An older receipt may have no limit. These flags say nothing
about inaccessible rows. A Code Mode helper reads the authorized source
records and their original fields.

To fit more evidence in a reply, the model view skips null columns and
empty metadata, metrics and redaction lists on run and event rows. It keeps
the values inside payloads, including nulls and zeroes, subject to the
existing excerpt limit. Inactive runs with no staleness checks show just
eligibility and the stale flag. The detail read and saved receipt still
carry the diagnostic clocks. [Comparison](main-agent-capability-trials.md#run-and-event-receipts-in-voice-chat)

Run detail checks the caller's access to each linked execution before returning
its record. If the reply is excerpted, authorized retry links survive in the
compact view. Event evidence can establish why a run failed. Launch history
can establish whether another run replaced it. A missing link alone leaves
that question open. [Repeat the evidence comparison](../evals/README.md#investigate-a-recorded-run)

| Search query | What it returns |
| --- | --- |
| A complete operation ID | The matching schema and `exact_match=true`. When available, `catalog_group.query` links to the group. A recognized alias returns its canonical ID with `matched_by=alias` and `exact_match=false` |
| An unavailable qualified ID | `exact_match=false` with any related results. This says nothing about another session's access |
| `agency` | Granted group queries and counts |
| A group query such as `agency.workflow` or `agency.workflow.*` | Operations within that group. Append keywords to narrow it |
| Keywords | Ranked matches across grants. Optional `group_queries` help narrow the search |
| `*` | All granted operations, including MCP operations |
| `skills` or a complete `skill:` address | Available procedures or the selected instructions |

For an operation list, keep the same query and choose either a one-based `page` or a zero-based `offset`.
For example, `{"action":"search","query":"*","page":3}` goes directly to the third page.
Read `total_pages`, `total_matches`, `page_size` and `offset` from the response. A nonempty page aligned to
a page boundary also reports `page`. If another page exists, `next_offset` and `last_offset` give the next
and final starting positions. The final page has no next offset. An empty result past the end preserves
the count. When overlapping results are shortened, use `item_order` for a mixed page or
`previously_listed` if all of its entries were already seen.

The [local terminal skill](../app/tools/skills/local-terminal-work/SKILL.md) covers checking derived
quantities against source data. Label each value in a command's output so that a later step can tell
which changes it already includes. The current request still controls what the agent may do.

The compact instructions let the model choose how to reason, write, and build a solution. Terminal-first Main Agent
turns keep their granted command and discovery interfaces when the optional intent router predicts a text reply, a
tool group, or a clarification. The router can focus the context, and the Main Agent can still resolve ambiguity
from nearby messages, call tools outside the predicted group, or continue earlier work. The runtime enforces the
session's grants and reviews when the model acts. Explicit specialist handoffs use the specialist's own tool scope.

For typed and spoken follow-ups, the Main Agent interprets a short reply in the same conversation with the
question it answers. The router and tool reviews can use up to four adjacent question and answer exchanges
within 4,096 characters of prior dialogue. Tool outputs, page text and approval records stay outside this
dialogue. An approval or Stop record breaks the chain. The original user messages remain unchanged.

When a likely detail is available, ask one yes/no question. If an unstreamed local Ollama draft asks an open
question, one tool-free check can look for a single matching name or value in the previous user message.
Multiple candidates or an unverified suggestion leave the question open. A bare “No” stops tool use for
that reply. A correction such as “No, the May report” can continue the task with the new detail.
Confirming a detail never grants tool access or satisfies an approval request.

Treat the capability catalog as a description of what the agent can access. The user request defines what it is
trying to accomplish. Use the smallest standing prompt that explains the runtime. Load operation-specific guidance
and reviewed skills when they apply. When a repair heuristic rewrites or retries an answer, test that it distinguishes
a claim about actual execution from text the user requested as part of the answer. Use runtime records for approvals,
tool results, and Stop.

Test reductions against the same model, request, permissions and expected result. Include failure recovery and Stop
where the task can run long or make changes. Remove instructions when tests show that the model can make the decisions
reliably. For reasoning, writing and coding tasks that need no tools, use the same model directly as a baseline for
checking instruction-following. Use fresh tasks that combine existing capabilities to check generalization. Keep
brief, on-demand guidance for failures the local model still exhibits. FreeHand's reported results
vary by model tier, so measuring with Agency's own Ollama profiles matters.
[FreeHand](https://microsoft.github.io/FreeHand/) · [Anthropic's harness guidance](https://claude.dev/blog/unhobbling-agent-harnesses/) ·
[Agency comparison](main-agent-capability-trials.md#capability-discovery-and-prompt-comparison-2026-12-13)

The Codex adapter accepts one response envelope per model call. That is not a one-tool limit for the entire user
request: Agency can feed each result into the next model call. The adapter instructions explicitly ask for the next
needed tool, continued repair within scope, and truthful reporting of actual pending approvals. A live trial showed that
ambiguous "next turn" wording led the main agent to describe future actions and stop. Prompt changes are tested for inclusion
but require live behavioral verification; durable scheduling is a separate concern.

### Checking derived quantities

For spoken decisions and numerical text questions, give the decisive fact or short
calculation before the verdict. The user's requested format takes priority.
A local terminal-first Ollama turn with budget left can check a draft once before
publishing it. The check has no tools and
receives only the current request, complete reviewed file text and the draft.

The check looks for at least three distinct numeric values in up to 2,048 characters
of input and a new value in a draft of up to 1,600 characters. It skips catalog and
skill context, mixed operations, failed or truncated results and unaccounted numeric
terminal output. This shortcut can miss qualitative errors and numbers written as words.
Eligible drafts wait for the check before streaming, which can delay first speech.

The calculation must mention a number from the original request or complete read.
A proposed replacement must mention a number from that calculation. If either link
is missing, the agent keeps the draft and records `check_inconclusive`. This can
reject a valid revision expressed entirely in words. Matching digits alone cannot
verify a sign, a unit or whether a transaction counted.

In `turn_usage.calls`, `checked` means the model kept the draft and `corrected` means
it changed the wording. Neither guarantees accuracy. An unavailable check also retains
the draft. If an internal review reaches the provider's output limit,
keep the length stop with the review in `evidence_check` or
`clarification_check` metadata. The listener hears the unfinished-answer
warning only when the reply itself was cut off.
See the [first comparison](../evals/evidence-check.md) and the
[draft-free and terminal experiments](../evals/independent-verification.md).

For bare filenames, the terminal description suggests trying the named file
relative to the workspace first. An unknown operation in a granted namespace does
not trigger this hint. Explicit paths still count as file references. The suggestion
does not restrict the filesystem or authorize a command.

### Learning from interactions

Keep turn-specific state in the conversation or a compact pack. Let the main agent retrieve relevant scoped knowledge
and load approved procedures when it needs them. Use bounded daily review to turn retained evidence into candidates
for evaluation. Code enforces access, revisions, and execution rules. Reviewed memory, instructions, skills,
and workflows carry the behavior that needs to change over time.
[Learning lifecycle and context budgets](jarvis-learning.md)

## Workflow delegation from a conversation

The Main Agent launches a saved workflow through the same approval and execution APIs used by Assistant.
The execution records its owner, conversation, and originating turn before dispatch. A protected launch
has its own review. A workflow step that needs an approved tool still requests review for that invocation.

Conversation Stop cancels active workflow runs linked to the selected turn through execution control.
Child workflow cancellation follows the persisted parent and owner. Completed runs remain available for
review. The spoken acknowledgement records the execution IDs that received the Stop request.

For a follow-up, the Main Agent reads recent workflow outcomes from the execution store, using the
conversation's owner, origin, and execution ID to verify the link. It sees bounded final output alongside
the run status. The Monitor retains the complete run, node results, and approval records.

### Complete terminal reads

Workflows can require a single complete read with `required_terminal_read_evidence`.
A successful process can still return a preview or binary data. The terminal
keeps binary diagnostics in `stderr` and preserves any text in `stdout`.
Only a complete read without diagnostics can supply `verified_read`. Any
recorded process codes must agree on success. The same check runs before
the workflow accepts a path and its contents.

The agent can try another authorized read while tools are available.
If none qualifies, a final formatting step cannot supply the evidence.
The workflow records `RequiredToolResultError` and can follow its failure
route. A later complete receipt still allows normal answer formatting
and validation. [Delegated read trials](main-agent-capability-trials.md#when-a-command-succeeds-without-a-complete-read)

### Testing a new workflow before owner review

For a data-only task, the Main Agent can call `agency.workflow.propose-create` with a goal and a `sample_trial`
containing `input_payload` and `expected_output`. The builder drafts a native task and a scoped worker using
the selected Ollama profile. The sample supplies the input and output fields and their JSON types. A complete
native definition can supply its own schemas and several model-only tasks.

Agency runs the sample in an in-memory execution store with no tool grants. The review records the expected and
actual output and the tested definition and profile hashes. A failed sample or changed profile requires a new trial
before that workflow can be approved. The workflow and worker become available after approval. A declined draft
stays in the editor and requires an explicit owner decision before it can launch.

## Growing reusable capabilities

Use the owner's outcome and the evidence from the attempt to decide what to build.
A local script or a temporary program can adapt several operations to one request.
Keep the shared tool catalog small. [Capability growth decisions](jarvis-learning.md#choosing-between-an-existing-capability-a-skill-and-a-tool)

### Reading capabilities in an ordinary workflow

Open an agent or its linked tools in the workflow graph. **Current capabilities**
lists relevant bundled skills. Expand **Tool groups and approvals** to see
which operations share a model tool and which need review. An explicit
task list replaces the agent defaults for that task. Its operations appear
under a separate task heading. The labels describe the current draft and
registry. Use execution receipts to check what actually ran.

The editor requests `GET /tools?view=workflow` with its existing catalog read.
The response keeps display metadata separate from the tool definitions.
The server applies module and user visibility, then derives groups, skill names
and Code Mode eligibility from the runtime registries. The graph intersects
those results with each agent's assignments. It stores no capability snapshot
in workflow saves. Related skills provide guidance. A Code Mode label means
the operation is compatible with the Main Agent's program runner, subject to
its own grants and model support. Native workflow tasks use their assigned
tools directly. No label changes access or bypasses approval.

### Temporary programs in Code Mode

**Phase 2 backend prototype.** The model can already write scripts through
`run_command`. For records behind the gateway, it can now use
`agency_capability` with `action=compose` and a `code` string. The string is a
Python function body. It can define helpers, loop, join records, transform inputs
and check results. Each attempt starts fresh. A second attempt can change the
algorithm and reuse authorized evidence. The helper cannot install itself.

For a pure calculation the worker also accepts a single undecorated
function definition with no parameters. It calls that function once
inside the same bounded worker with no read bindings. A definition alone
cannot start a lookup. To use authorized reads, supply the body with
an explicit call and return or print the result. The worker does not
pick among multiple helpers. [Paired worker trials](main-agent-capability-trials.md#checking-a-draft-with-an-independent-program)

**When it appears.** A named operation, a catalog result (even a mixed page)
or a successful read can expose the corresponding program functions. A
matching bundled skill can also make them available from the first call.
The worker exposes only granted `list_executions`, `get_execution` and
`list_execution_events` calls. It generates signatures from their input
schemas. A catalog lookup grants no access. A lookup-only turn cannot run a
program.

**How to make an existing read easier to find.** First check whether the
agent can already solve the task once it knows the operation and return
shape. If discovery is the gap, a trusted bundled skill may include
`metadata.read-hint` of up to 240 characters. See the
[example](../app/tools/skills/execution-evidence/SKILL.md). Name the exact
operation IDs, required inputs and useful output fields. Keep task examples,
answers and selection rules out of the hint. Changing skill text cannot
register a callable function or widen the worker's allowlist.

On a matching new request the short contract replaces the gateway's usual
shortcuts for that turn. Every referenced operation must be available,
read-only, safe and free of approval requirements. A missing grant suppresses
the whole hint. Explicit resource selection, page context and review
continuations have their own guidance. Ordinary calls, search and the terminal
remain available within the same grants. Compare free choice with the hint
withheld and include unrelated requests before retaining a hint.

**Example for testing.** With the list and event reads granted, a model could
use this body to count events for the three newest visible runs. A page at its
limit means the count may be partial.

```python
def count(run):
    events = list_execution_events(execution_id=run["id"])
    return [run["id"], len(events["items"]), events["has_more"]]

return [count(run) for run in list_executions(limit=3)["items"]]
```

**Limits and evidence.** The pinned [Monty interpreter](https://pydantic.dev/docs/monty/concepts/security/architecture/)
provides language-level isolation. The host supplies no filesystem mounts, shell,
network client or credentials. Each attempt uses a fresh worker with a 16 MiB
interpreter memory limit and a 12 second outer timeout. Code and returned JSON
are each limited to 4,096 characters. A direct reply gets two attempts, up to
12 read requests including cache hits and 2 MB of serialized read data in total.
The worker checks current grants and ownership before reusing identical list
and event reads in that reply. Detail reads run again because linked records
can have different permissions. If the dependency is missing or the budget is
exhausted the model can still use ordinary calls.

**Final answer after a program.** A normal turn can still answer, run
another read or change approach. When the harness has already reserved
a tool-free reply and a program succeeded, a client with asynchronous
structured output gets a single `answer` field. Only its text reaches
the user. An incomplete object, an extra field or a tool proposal cannot
become a final answer or trigger another action. The model still sees
the evidence, including missing inputs and unsuccessful attempts.
This uses the existing reply budget. [Delivery trials](main-agent-capability-trials.md#when-a-successful-program-gets-no-spoken-answer)

**Shared run fields.** In the live and replayed list, identical
descriptive strings can appear once in `shared_run_fields`. Each
visible run inherits those fields. The run ID, its payloads, differing
fields and numeric values remain with the row. Stored results and
Code Mode reads retain the full rows. A shorter page can preserve
outputs inside the same excerpt budget. Check the page limit and any
truncation marker before drawing conclusions.
[Measured coverage and costs](main-agent-capability-trials.md#sharing-fields-across-run-receipts)

**Verifying a comparison before delivery.** An ordinary read or a Code
Mode program can leave the same authorized receipts in the turn cache.
For a complete list of two to twelve visible runs in one workflow,
the harness can reconstruct each run's event history. Each chain must
start at the beginning, follow every returned cursor in sequence and
end on a page with no continuation. Filtered, conflicting, truncated
or missing pages cannot establish a complete comparison. This check
uses cached receipts only and never grants a new read.

Event type, task and agent separate numeric series. Each run must
cover the same series. A missing field stays null within its series
and a recorded zero stays zero. Comparisons are bounded to 32 events
per run, four numeric fields across series and 1,536 projected characters.

When one successful program used every cached source in a complete
comparison, the live report can show `measurements_by_run` in place
of the receipt IDs and field-name summary. The replacement must fit
in the serialized space those fields occupied. The saved report keeps
the original IDs, program result and audit trail. An unrelated source,
an incomplete read or an oversized projection leaves the references
in place.

If a later program fails without reading any sources, the existing
reviewer can use the preceding complete comparison. This applies to a
single program retry with no other proposed operations. The reviewer
checks access again, sees no program text or failed result, and has
no tools. It may give a supported answer or leave the decision open
for the ordinary agent if budget remains. No new tool round is granted.
[Comparison and recovery trials](main-agent-capability-trials.md#using-measured-values-in-the-live-report)

A numerical conclusion can reuse an input, for example when another
reading was zero. A draft containing a quantity in this scoped comparison
can use one remaining call for an independent answer.
After rechecking grants, the harness supplies the request and projected
records. For a [clarification](main-agent-capability-trials.md#checking-the-calculation-separately),
the request includes the user's original question and subsequent answers
within a combined 2,048 characters. Longer requests skip this check.
The reviewer receives no draft, assistant suggestions, tools or other
conversation history. It cannot fetch more events. A replacement needs
a numerical link to the evidence.
An inconclusive check keeps the draft. The review records a decision
in turn usage and does not publish the provisional answer. A changed
answer can be a shorter restatement. It is no guarantee of correctness.
[Results and limitations](main-agent-capability-trials.md#checking-a-conclusion-against-receipts)

**Remaining attempts.** After a program runs, its live tool result
includes `compose_attempts_left`. A failed attempt counts too. An
exhausted read or byte budget makes this zero even when only one
program has run. This counts the worker's capacity at that point.
The overall turn budget, Stop and all normal grant checks still apply.
The count is left out of saved results and cannot make repeated data
look like fresh evidence. [Comparison](main-agent-capability-trials.md#showing-the-remaining-program-attempts)

**Checking field names.** A program can return zero or an empty list
when it looks up the wrong field. If the program mentions `"payload"`
and none of its string literals name a key in the observed payloads,
`observed_payloads` can show the numeric keys and how many events had
each combination. For example, `[{"keys":["mass"],"events":8}]` says
eight events carried a numeric mass. It does not establish what was
weighed or whether every event should contain a measurement.

Only the current program's permitted event reads count. Repeated reads
of a run and sequence count once. Events without numeric fields are
omitted. Zero counts and booleans do not. The hint is omitted if there
are more than three combinations, over four numeric keys per event or
a numeric key outside the short identifier format. The receipt adds no
field values, calls or grants. A computed key may already work. The
model can choose to check the result, revise the program or ask for
clarification. [Field trials](main-agent-capability-trials.md#repairing-a-program-that-read-the-wrong-field)

**Missing measurements.** A successful Code Mode receipt can list up to
three `missing_event_values` with run ID, sequence and field name. The
worker compares events in the same run with the same type, task and agent
using only the current program's permitted reads. If a short field name
appears as a string literal in the program and has a numeric value on
one event, an absent or null value on another is worth checking. Zero
counts as recorded. The marker includes no field values. It grants no
additional access and does not require another model call.

This is a clue about uneven data. A field may be optional or intentionally
filtered out. Computed keys, nested fields and measurements absent from
every event can go undetected. `more_missing_event_values` indicates
additional gaps. `incomplete_sources` flags limited results, including
a tail read without the earlier pages. A successful program that followed
an entire unfiltered chain can clear the flag for that run using its
own receipts. Other runs keep their flags. [Page checks](main-agent-capability-trials.md#checking-results-across-event-pages)
can establish coverage even when a measurement is missing. In earlier
[trials](main-agent-capability-trials.md#missing-measurements-in-code-mode),
both models sometimes gave a definitive answer despite a known gap.

Full redacted receipts stay in the conversation. The model gets a bounded
answer with host-supplied source IDs and possible incompleteness flags.
A successful program establishes that it ran. Its conclusion still needs
checking against the request and the records. A program cannot authorize a
write. Use the existing review path for actions. The [first comparison](main-agent-capability-trials.md#code-mode-in-the-conversation-loop)
and [skill discovery trials](main-agent-capability-trials.md#discovering-reads-through-skills)
cover synthetic run histories. Spoken interaction and delegation still need acceptance.

**Contract for expansion**

- **Choice.** Let the model respond directly, use a single operation, batch
  ordinary requests, run a local pipeline or write a small program. It can
  choose again after seeing a result. Avoid a mandatory planning turn.
- **Discovery.** Within `agency_capability`, derive callable names, parameters
  and return shapes from the granted operations the model selects. Make them
  available on demand, including after a list reveals dependent reads. A
  catalog-only request stays a lookup. Keep the initial tool list and prompt small.
- **Adaptation.** The model can define its own temporary functions, normalize
  inputs, combine results, validate a sample, fix a failure and try a different
  approach. Reuse current, authorized receipts. Changes to the helper apply only
  to this task. A new shared implementation follows the review path below.
- **Execution.** Start with isolated, bounded reads. The host enforces each
  operation's contract, caller scope, budgets, review and cancellation. Keep
  credentials, unrestricted network, the host shell and further code execution
  outside this worker. Hand any proposed side effect back to the existing review path.
- **Results.** Accept an explicit return value or, when absent, bounded printed
  output. Separate these from diagnostics and operation requests. The host
  supplies source IDs, scope, errors and truncation flags. Verify the answer
  against the receipts before reporting completion or speaking the result.
- **Recovery.** Keep completed reads available under their original permissions.
  On an empty result, expose what succeeded. When a budget runs out, stop further
  program attempts for that turn. Use remaining authorized evidence or report
  the precise gap. Stop cancels outstanding work. A reconnect cannot repeat it.

For example, a user asks which trips overlap with appointments, then changes
the question to morning appointments only. Given authorized records, the agent
can adjust the time filter in its helper and check the original dates again.
The calendar and travel operations stay unchanged. If a source is unavailable,
the answer identifies which comparison could not be made. Keep such examples
in evaluation fixtures, outside the runtime's decision logic.

### Changes to shared tools

If the underlying operation is incomplete, draft a revision against its current
version. Test old callers, the newly required behavior and a denied request.
Record the change, source receipts, decision and rollback path. A missing grant
goes through the existing access review.

When the evidence reveals a missing execution primitive, define the smallest operation that supplies it.
Prefer an extension within an existing capability group so the model can keep using the existing surface.
Give the operation a clear input and output contract, test it in its execution environment, and use the
existing registration, review and assignment paths. Exercise the reviewed operation in the target workflow
and retain evidence of the improvement.

Generated definitions carry `generated_tool`, `agent_assignable` and a package association tag. Listing is read-only;
scaffolding and registration require approval in the catalog and chat path. The source validator reports static checks
separately from runtime tests. Registration does not automatically assign the tool to the main agent. Reviewed adoption and
composed runtime dispatch require current owned passing case evidence and the reviewed source revision; republication
cannot reuse old equipment or approval. These gates do not establish autonomous continuous improvement or cover every
alternate mutation entry point. This is reusable code and knowledge growth, not retraining model weights.

## Browser behavior

The main agent's managed browser tools retain sessions in a stable conversation scope. Previously each call used a new execution
identifier, so follow-up calls could not address the page. Non-browser tools retain separate execution identifiers.
Setup reconciles built-in browser grants under `enable_computer_use` and refreshes saved schemas without weakening saved
approval/security settings.

In full chat, select **View browser**, then **Refresh sessions** and **View page**. The viewer displays refreshable
snapshots and can close a session. It is not an interactive embedded browser. Run details also have a Browser tab, but
its live session viewing has not been verified in the same way as chat.

Conversation viewing is owner-only. Screenshot responses disable caching and the frontend releases image object URLs
when the viewer unmounts. Closing a page does not stop all agent work; chat interruption, run cancellation and goal
controls have separate scopes. Previously submitted actions cannot be undone by closing it. Personal Chrome uses a
separate extension/pairing path and remains unverified.

A live trial exposed a challenge-classification error: successful pages behind a CDN were classified as challenges
merely because they lacked article markup. The classifier now requires blocked status, a challenge title or explicit
mitigation headers for that header-based branch. Real challenge signals remain covered by tests; no browser security
warning was bypassed.

### Teaching browser checks

Keep browser procedures in [browser-access](../app/tools/skills/browser-access/SKILL.md) and
[browser-verification](../app/tools/skills/browser-verification/SKILL.md). Use
[desktop-apps](../app/tools/skills/desktop-apps/SKILL.md) for the companion and
[execution-evidence](../app/tools/skills/execution-evidence/SKILL.md) for historical runs.
Search `skills` in the capability catalog or use `/skill browser-verification` with a request.
Only skills relevant to granted operations are discoverable. Loading instructions grants no access.
On a clear match the first model call can include one short description and its search key.
The model decides whether to retrieve the instructions. The suggestion disappears after that call.
Keep skill descriptions specific to the procedure and check [retrieval and control cases](../evals/skill-choice.md)
when changing them.

### Writing a guide for section retrieval

Use level-two Markdown headings for independent topics in a registered `SKILL.md`.
Put shared requirements and prerequisites before the first heading. Agency includes this
introduction with selected sections. Keep an ordered procedure in one section, with level-three
subheadings for individual steps. Keep references with the sections that need them.
Leave short, inseparable procedures as plain Markdown.

The Main Agent ranks sections against the active request locally and can read several
in source order. Short guides with fenced examples stay intact. For long guides with
fences, Agency uses Markdown block boundaries to distinguish actual headings from sample text.

Automatic previews from the pinned local collection require the terminal grant and use at most
4,800 characters of guide text. If a long guide yields a single section made entirely of
one-line bullets with bold labels, the preview can select individual entries. Use that
layout for independent reference topics. Keep required steps together in an ordered list.
If no matching section fits, Agency can supply the opening blocks that fit, or omit the
preview if even the first block is too large. The [guide trials](../evals/pinned-guides.md)
cover this fallback and the distinction between retrieval and answer quality.

To bypass selection, use `/skill connector-setup/full` followed by the task.
The capability search equivalent is `skill:connector-setup/full`. Both require the same grant
as the ordinary lookup. Reviewed owner procedures, exact spoken reports and operation schemas
keep their existing behavior.

Inspect the assistant message's `metadata.loaded_skills` to see the original guide hash.
An excerpt also records a hash of the text supplied and, when selected, the section names.
An additional full lookup has its own entry. These records show what the model received.
Check the reply and execution receipts separately. See the [section comparison](../evals/skill-sections.md).

When an explicit guide links a bundled reference, its catalog address travels with the guide.
The model can search that address without assuming the reference exists in the project directory.
Every search still resolves against current grants. After context trimming, Agency checks what
the model can still see in this turn. An identical catalog result can point back to the visible
copy. A full guide can supply just the additional sections alongside an earlier excerpt.
If that excerpt has fallen out of context, Agency sends the full result. This only changes
the next model input. Tool call IDs, action receipts, approvals and fresh file reads remain
intact. See the [evidence reuse trials](../evals/evidence-reuse.md).

Ordinary questions can be answered without a skill lookup, so keep essential review boundaries in the
agent's standing instructions and enforce them at execution.

### Discovering resources in a request

The Main Agent scans the current message for explicit addresses before suggesting
a guide. It treats a URL, a path or a `skill:` key as a unit. A dotted operation ID
inside one of these addresses does not count as a request for its schema.

For up to four distinct skill addresses the agent checks the available catalog.
When it finds a match, the model gets the exact search key, including any registered
reference path. A missing link can show up to three registered alternatives from
the same visible guide. Owner-reviewed procedures still require a live lookup.
The model can also see which existing route reads public URLs and, for mixed
requests, which route reads local files. The hint uses registered names and leaves
user-supplied paths, URLs and query strings in the original message.

Discovery does not read the target, issue a command, open a page or grant access.
The model can quote an address directly, choose a different route or ask for more
information. After a review, Agency checks grants again and distinguishes a restored
catalog result from an outstanding read. A pending operation still needs a fresh
decision. See the [resource discovery comparison](../evals/resource-discovery.md).

### Writing references for questions that combine sources

Give each independently useful procedure a short heading. Keep the action and
its evidence together. For example, the [terminal reference](../app/tools/skills/local-terminal-work/references/terminal-cases.md)
separates the evidence for running a test from the evidence for reading a file.
One question can require both. In the [voice reference](../app/tools/skills/voice-reliability/references/paired-voice-cases.md),
the example name and its spoken cue form one quotable phrase.

When an answer mixes up sources, check the loaded keys and the receipts first.
If the model had the right evidence, replay the question with a clearer reference
and the same tools before changing the runtime. Reverse source order, include a
plausible competing value and check a fact that appears in only one source.
Score the source of each answer as well as the value. A correct value in a
contradictory answer still fails. See the [source attribution trials](../evals/source-attribution.md).

### Verifying named operations

When the current request contains a dotted tool ID, Agency checks for an exact match in
the current agent's granted catalog. It can supply up to four matches in a 512-character
list. Parentheses contain top-level input names and an asterisk marks a required input.
Complex or oversized entries can appear as an ID alone. If the list lacks a detail, such as
a default, allowed value or numeric limit, the model can search for the complete schema.
An omitted ID alone cannot establish that an operation is unavailable.

The assistant message records the IDs supplied by the local index in
`metadata.catalog_evidence.provided` and the exact schemas returned by successful model
lookups in `metadata.catalog_evidence.searched`. Local turns that resume from an approval
keep the latter IDs in their existing progress checkpoint. This record cannot authorize a
call or prove an action ran. Check the operation's execution receipt for that.
The [completion trials](../evals/completion-checks.md) compare both kinds of discovery
with file reads, missing IDs and requests for additional detail.

### Resuming catalog checks after approval

A model can request a catalog search and a reviewed action together. In a local
terminal-first turn, the first approval pauses that batch. Agency keeps up to four
exact lookup keys in the existing server-side turn checkpoint. These can identify
already resolved schemas, bundled guides and their registered references, or valid
searches that came after the pause. The checkpoint does not retain the lookup bodies,
free-form searches or an execution queue.

When the same conversation and turn resume with an approved request and matching
tool result, Agency checks those keys against the grants available now. It can
rebuild a schema, selected input properties named in the request, a skill excerpt
or a reference. The model sees these as paired catalog searches and results, separate
from the execution receipt. Check `metadata.catalog_evidence.restored` on the reply
for the keys supplied this way. The model can still search again for more detail.

The additional results have a combined limit of 4,096 characters. Agency skips
entries that do not fit or would consume the reserved answer or next round.
Unrelated commands, writes and other operations in the paused batch do not run
automatically. A later request starts without the checkpoint.
See the [approval replay results](../evals/approval-evidence.md).

Editing a default document does not update an installed profile. Back up the owner instructions,
preserve any customization, then synchronize the agent and the embedded default-workflow copy with
`MainAgentSetupService.sync_active_main_agent_instructions`. Compare with the same requests and grants
before rollout. See the [voice comparison](../evals/lean-voice-comparison.md).

### Reading execution receipts

For a staged voice submission the authenticated client can return `handled` and an optional
`window` containing the action and local target paths. The server records `metadata.client_receipt`
on the original turn and copies a positive receipt to its acknowledgement. `dispatched` means the
client queued an action. Verify page load or contents separately. Older clients report only
`handled` or `not_handled`. A missing decision is unconfirmed. A page inventory provides no evidence of action.

Each saved tool result has `metadata.execution_receipt` with the operation, call ID and status.
Read the original result for details. A failed command can precede a successful fallback.
For a queued run, check the run's subsequent events before reporting completion.

Codex's bundled Browser plugin is enabled through **Settings > Browser** in Codex
([built-in browser guide](https://learn.chatgpt.com/docs/browser?surface=app)). It belongs to the Codex host. Agency
uses its own managed browser runtime and assigned `agency.browser.*` tools; it does not inherit Codex plugins. Personal
Chrome extension pairing is a separate integration and remains unverified.

The managed runtime now supports exact operator-approved local origins through
`BROWSER_LOCAL_ALLOWED_ORIGINS`, together with session host grants. Empty grants retain public-only access. See
`unified-browser.md` for the managed MCP provider, settings parity and Docker host addresses. Personal Chrome remains a
separate connection; local access does not inherit desktop authentication. Content verification searches rendered body
text for a literal substring; pass only the expected phrase, not a natural-language instruction. A live agent trial
exposed a false failure from the old instruction-style tool description, which has been corrected. A matching document
title alone is insufficient. Screenshots must be inspected for layout findings. Console/network/accessibility checks
need additional evidence and must not be inferred from a successful page open.

Runtime verification (2026-10-03): the dedicated browser container's isolated Patchright self-test passed all 11
scenarios, including JavaScript rendering, redirects, popups, challenge handling, download blocking, timeout handling,
concurrent sessions and profile cleanup. These are runtime checks, not proof of an autonomous main-agent QA run or an
authenticated private-app check.

A separate real main-agent training conversation, **Browser check training**, completed a read-only IANA page check. The
first attempt exposed the instruction versus literal-text mismatch; after the catalog/prompt correction, the agent
repeated open, literal verification and close with score 100. The correction was saved as an owner-scoped workflow
lesson. Visual inspection, private-app QA and automatic recurring browser checks remain unverified. The conversation
records the tool calls and both reports.

## Goals, control and Operators

Chat-created goals and runs carry their owner's identity. Child workflow launches inherit their parent's owner and goal,
and recheck stop state before starting. Goal pause/cancel requests control linked active runs; run cancellation
traverses owned descendants and records partial failures. Distributed stop races and child pause propagation are not
fully resolved. Cancellation is a request, not rollback.

Operator drafts support standing orders, resource bindings, linked goals, pause/stop, model-backed dry-run decisions and
saved trigger definitions. Preview results are explicitly non-authoritative and do not launch work. Event triggers can
now activate a bounded evaluation path after an owned goal, standing order, model profile and resource preflight.
Heartbeat, cron and at triggers can also be activated for retained evaluation when the server workflow scheduler is
enabled. Event evaluation retains a decision. Timed activation can dispatch an exact setup-approved fixed plan within
its run allowance; default dispatch requires review. Preview token/deadline checks do not establish a verified cost cap.

## Local development persistence and reloads

The development Compose stack mounts `./generated_tools` at `/app/generated_tools`. Agent-authored packages therefore
survive backend container recreation and are available for source review. Treat that directory as trusted executable
workspace content, not as an upload area for arbitrary files. Preserve packages from an older container before
recreating it with this mount; otherwise its writable-layer files will be hidden or lost. The live trial package was
copied and checked before the local stack was recreated.

The development server excludes `/app/generated_tools` from automatic reloads. Uvicorn's watcher can observe
working-directory Python files even with a narrower reload directory; scaffolding previously restarted the backend
mid-conversation. Backend application source remains watched. Generated tool execution/reloading is managed separately
by the tool runtime; this exclusion does not certify cache invalidation after a published implementation changes. The
Compose command uses the current development entrypoint from the mounted workspace.

## Validation and remaining work

The chronological [capability trial log](main-agent-capability-trials.md) records failures, fixes and live evidence.
Current verified journeys include a main agent goal and a complete synthetic Persona
review/synthesis/approval/publication/invocation journey, a synthetic review workflow, generated-package listing,
managed browser open/view/user-close, and a guided generated-tool journey through implementation, tests, registration,
main agent assignment and actual execution. No personal accounts have been imported.

Focused tests cover shared setup routing, approval dispatch, owner isolation, static generated-source validation,
browser classification and cancellation. Mocked routing tests prove dispatch boundaries; they do not prove a real agent
can implement, test, register, assign and use a new tool. A synthetic workflow agent has now executed the same generated
checker used by the main agent, with matching call/result events. Automatic main agent assignment, durable recovery of uncertain
running follow-ups and complete feature setup remain unfinished. Pending follow-up recovery has separate tests/live
evidence below. Latest frontend TypeScript checking passes.

## Current recovery guarantees and open boundaries

| Area                  | Implemented and checked                                                                                                                                                                          | Still open                                                                                                    |
|-----------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| Child workflows       | Shared queued dispatch, stable launch receipts, persisted result waits, recoverable handoff intents, owner/goal/deadline checks, Stop/pause invalidation                                         | Hard-process termination and takeover of an active child worker; broader startup/checkpoint races             |
| Worker ownership      | Atomic SQL/Mongo claim; owner-scoped renewal/release; shared local/isolated supervision cancels cooperative work after observed lease loss; memory, SQLite and isolated PostgreSQL/process tests | No execution epoch fencing all stale-worker writes or external side effects; live Mongo not exercised         |
| Generated tools       | Shared source inspection, publication, owned case trials, reviewed assignment and pinned execution                                                                                               | Automatic main-agent adoption, all alternate mutation paths, full live improvement cycle                      |
| Browser access        | Managed snapshots; paired Chrome/Windows controls with local review and Stop; live Agency Chrome connection/list/read/same-tab navigation verified on localhost                                  | Live Chrome viewer/vision, broader interruption paths and authenticated private-app audit; native-app pairing |
| Goals and Operators   | Durable goal records, control tools, evaluation and bounded fixed-plan dispatch                                                                                                                  | General durable autonomous goal pursuit and full live timer/monitor-to-improvement journeys                   |
| Personal second brain | Synthetic Persona publication/use observed                                                                                                                                                       | Selected personal GitHub/Notion authorization/import and actual Persona synthesis/use                         |

Cancellation is cooperative. It does not undo submitted effects or physically terminate synchronous Python threads.
Resolving ordinary input/event/sleep waits still has a separate resume-recovery gap. A passing fixture does not
establish live provider behavior or recovery after a hard process kill. Historical signed-in observations are not proof
that the current browser session is authenticated.

## Completion evidence for the full harness objective

This is a completion checklist, not a declaration that the goal is finished. Each row requires evidence through Agency's
own harness and the relevant shared workflow tool path. The trial log is authoritative for observed runs; an isolated
unit test does not substitute for the full user journey.

| User requirement                                          | Current evidence and remaining gate                                                                                                                                                                                                                                          |
|-----------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Turn requirements into durable, stoppable goals           | Setup/child goals retained through the main agent; direct assistant Stop verified in Chrome with persisted cancelled response. Autonomous pursuit, restart behavior and Stop across every activated action remain gates.                                                             |
| Configure Persona as a second brain                       | Complete synthetic source/review/synthesis/approval/publication/invocation journey verified through Agency. Version and approved-memory provenance read back. The user's selected personal sources and actual second brain remain gates.                                     |
| Configure and operate workflows                           | Synthetic workflow and generated tool execution observed. A live reviewed event Operator automatically dispatched one fixed-notes workflow to successful completion. Audit the complete feature surface, assignment and mutation parity, with stop and restart verification. |
| Configure monitors and Operators                          | Event evaluation and Stop observed; one live main agent setup/activation/event/automatic dispatch journey completed a fictional workflow. Timer dispatch and resume have focused runtime tests; live timer/resume and monitoring-to-improvement remain gates.                    |
| Reuse existing authenticated Chrome and show browser work | Agency Chrome pairing, allowed-tab discovery, reading and same-tab navigation live-verified on localhost through the main agent. Chat Stop during pending screenshot approval also verified revocation. Viewer/vision, other interruption paths and private-app work remain gates.   |
| Share every new capability with other agents              | Registry/shared handlers and equipped worker tests exist; audit remaining catalog parity and actual operator/workflow reuse of every new family.                                                                                                                             |
| Grow and equip capabilities from observed needs           | Generated package/tool implementation and usage observed; source-specific cases now retained in SQL. Automatic main-agent assignment, ongoing improvement and complete restart/approval recovery remain gates.                                                               |
| Personal account setup and import                         | GitHub/Notion sources selected; Outlook, Telegram, personal WhatsApp, Google Calendar/Tasks/Drive and GitHub require end-to-end connection/import evidence. No personal import claimed.                                                                                      |
| Company browser-only sources                              | Deferred by user; demonstrate compatible existing-session browsing and interruption without claiming direct Jira/Confluence/GitLab connectors.                                                                                                                               |
| Document behavior and reasoning                           | Harness guide and chronological trial log updated per change; maintain both as further gaps are resolved.                                                                                                                                                                    |

## Documentation standard for further changes

Every change should update its relevant guide with behavior, rationale, usage, verification and limitations. Put
non-obvious invariants near the code; keep long architecture explanations here or in another linked guide. Record live
trials without turning unverified intentions into feature claims. Update registry contracts, shared handlers and caller
paths together, then test the target harness.

## Adding tools to an existing agent

The chat `agency.agent.propose-update` tool accepts an additive patch:

```json
{
  "agent_id": "<target-agent-id>",
  "patch": {
    "add_tool_ids": [
      "generated.note_evidence_check"
    ]
  }
}
```

Agency expands this into the proposed agent definition before showing the existing approval diff. Existing grants keep
their order; repeated IDs are deduplicated. Do not supply `tool_ids` and `add_tool_ids` together: replacement and
addition have different meanings. This avoids making the model copy a large grant list merely to equip one capability.
Non-list values and blank/non-string IDs are rejected.

This helper constructs a proposal; it does not grant access, publish a tool, or prove that a tool works. New tool IDs
must exist in the registry at proposal time and again at approval. Existing legacy grants are preserved so the user can
edit or remove them even if their tools no longer exist. Registry validation does not replace generated-tool runtime
testing or execution permissions.

Agent proposals retain the reviewed agent definition. Approval rejects stale or legacy proposals lacking that baseline
before accepting them. An atomic conditional repository write also prevents a concurrent edit after preflight from being
overwritten. In that race the acceptance is retained with
`agent_mutation_status=conflict`, and the API reports that no update was applied; request a fresh proposal. SQL compares
all persisted agent fields in the update predicate; the in-memory store compares and writes without yielding.

Focused tests cover missing/deleted tool IDs, stale approvals, a race after acceptance, positive
persistence/continuation, and two SQL-backed writers claiming one baseline. SQLite is the exercised SQL backend.
Cross-table registry deletion racing the final agent write, concurrent workflow synchronization and live main agent
assignment remain unverified or incomplete. Workflow proposal routing is described below. This is not yet a claim of
complete automatic capability assignment.

## Continuing after a setup approval

HTTP approval requests schedule an assistant follow-up after saving workflow, agent, or tool-definition changes, just as
approved tool executions do. This lets an agent verify its new configuration and continue the user's setup request. The
saved approval tracks pending/running/completed/failed continuation status. The follow-up does not replay the approved
mutation on provider failure. HTTP background tasks and the recovery worker both claim persisted `pending` follow-ups
atomically. After restart, only unclaimed pending work can resume. Running, interrupted, failed and completed follow-ups
are never automatically replayed. See the recovery contract below for controls and remaining durability limits.
Agent-update persistence-before-continuation, workflow scheduling and failed continuation behavior are covered by
focused tests. Model willingness to take the next step and newly added tool execution require separate live evidence.

## Preserve capabilities during workflow edits

Natural-language workflow updates run automatic tool matching only for new or changed tasks. Unchanged tasks retain
their existing assignments, including an intentional empty list. Otherwise a small agent-grant edit can re-scan old
instructions such as "do not write files" and incorrectly add filesystem/browser tools. An empty changed-task set also
preserves planning metadata untouched. The builder still produces a reviewable proposal; review its actual diff because
model-generated changes and matching for changed tasks can remain overbroad. A regression covers an agent-only update
with negative task instructions, and the existing 13 builder tests pass. This is not general natural-language negation
understanding or a guarantee that all generated proposals preserve scope.

## Long conversation trial limitation

The same workflow inspection/run request stalled in a conversation with over 200 messages but completed successive tool
calls in a fresh conversation referencing the same durable goal. This is evidence for investigating context management,
not a universal workaround or proof of causality. Current history compaction depends on enabled memory/context-pack
settings and an available pack. Unknown model context windows also limit threshold reporting. A user should not need to
restart chat manually to recover ongoing work; automatic recovery remains unfinished.

## Goal control ownership

Pause/cancel forwarding requires both a goal link and matching non-empty goal/run owners. A legacy execution_ids entry
or matching goal_id alone is not authority. Foreign or ownerless active runs are skipped; the control report records a
count and partial_failure without returning their identifiers. Repair ownership from trusted provenance before
controlling legacy records. The goal status is saved first, so new goal-driven launches are denied while existing
control requests are attempted. Eight focused tests cover matching owners, stale links, ownerless and foreign records,
partial failures, and status updates. Cancellation remains cooperative and cannot undo already submitted side effects.

## Immediate stop tool

`agency.goal.stop` (`stop_goal`) is an equipable control tool for user stop requests. It validates the caller's identity
and goal ownership, persists cancellation, and requests cancellation of active owned linked runs without another
approval round. Chat and workflow adapters share the same operation; the API tool runner also requires an actual owner
and honors policy denial. Existing cancel/resume approval settings remain unchanged. Main-agent tool reconciliation
grants the new tool when goal management is enabled. Other agents need explicit assignment.

Repeating stop on a cancelled goal retries outstanding control requests. Other terminal goals are reported as
already_terminal. This is cooperative cancellation, not rollback or proof that an external action was undone. Seven
shared setup tests pass, including owner denial, retry, API dispatch and existing cancel compatibility. A live Agency
chat trial reached a started native run: execution status became cancelled, state.cancelled=true, with no completed
nodes or final output. This does not verify termination of every provider process or other runtime adapters; see the
capability trial log for exact IDs and timestamps.

## Operator draft contract and preflight

Create payloads use `name`, `purpose`, `default_model_profile_id`,
`standing_order: {instructions, ...}` and optional `resource_bindings` entries with
`resource_type`, `resource_id` and `role`. Do not send `lifecycle`, `status`,
`standing_instructions`, `constraints` or `model_profile_id`; the domain rejects unknown fields, and lifecycle state is
server-owned. Policy dictionaries have explicit names such as `autonomy_policy` and `delivery_policy`.

OperatorService.preview_create validates the draft and resource access without saving it. The main chat tool loop runs
this preview before requesting creation approval, feeding validation failures back to the model for repair within the
remaining tool-call budget. Approval execution validates again before saving. This pre-approval repair currently covers
chat Operator creation, not every tool mutation or workflow approval path. Seventeen Operator/conversation tests pass,
including invalid-then-repaired creation producing exactly one approval and no premature record. At that draft trial,
background activation and scheduling were not implemented. Current event/timed activation and bounded automatic dispatch
are described below.

Simulation payloads use `payload_summary`, a non-blank string of at most 16000 characters. The registry conditionally
requires this field and operator_id when action is simulate, rejecting other payload keys. Chat validates the Operator
tool schema before approval, allowing model repair rather than repeated unusable approval cards. Service errors also
name the exact field. A second conversation regression covers malformed-then-corrected simulation with only one
approval.

Live Operator draft creation and a decision preview are verified. The initial preview failed at the model
token-estimation guard; the optional-count repair below was then exercised successfully through Agency chat. Current
activation contracts are described below; this earlier trial did not verify them. The trial log records both the failure
and successful retry.

### Optional model token counts in Operator previews

Model clients may return None from count_tokens. Operator previews now fall back to the existing harness text/message
estimator only for that documented absence; exceptions and malformed counts still fail. The response schema is included
in the estimate for both paths, and estimated input is deducted before requesting an output allowance. Over-budget
inputs still fail before generation.

Budget metadata names the estimator and explicitly reports total_token_limit_verified and provider_output_limit_verified
as false. Local estimates are not billing measurements; notably, the ChatGPT CLI adapter does not enforce the requested
output limit. The response deadline bounds the caller's wait but cannot guarantee that an already-started provider
request has stopped. These previews remain read-only and must not be advertised as a hard spending-cap feature.

The 16 Operator tests pass, covering the unavailable-count fallback, malformed counts, over-budget rejection without a
model call, schema allowance, no action execution, and response timeout. Live verification is recorded in the trial log.

## Retained Operator evaluations

prepare_operator action=evaluate accepts payload {request_id, payload_summary}. It reserves a durable evaluation before
calling the model and retains completion, failure or cancellation in the Operator aggregate. inspect_operator
action=evaluations and GET /operators/{id}/evaluations expose owner/workspace-scoped history; POST on the same route
evaluates once. Other equipped agents use the same tool. The prepare tool's approval requirement is unchanged.

A retry with the same request ID and signal returns the existing evaluation; reusing the key with different content is
rejected. SQL revision checks prevent duplicate reservations. Only one evaluation may be running per Operator. Pause and
Stop mark running evaluations cancelled before forwarding goal controls; a late model result cannot replace that
cancellation. Changed aggregate revisions also invalidate the result, preventing stale instructions/grants from
producing an accepted decision. Generic stored failure text avoids retaining raw provider errors that may contain
private request details.

This supplies durable decision evidence, not a background queue. The retained result reports persisted=true and
activation_verified only when evaluated by an active Operator. The candidate action remains unexecuted until separate
dispatch. No workflow is dispatched by evaluation. Process loss may leave a running record:
inspect and Stop it rather than automatically replaying an uncertain provider call. History retention/pagination and a
leased background evaluation worker remain necessary before scheduled activation. Seventeen Operator tests pass,
including SQL reload, retry reuse, owner isolation, concurrency exclusion and stop while a model call is outstanding.
Live evidence is tracked separately.

## Dispatching a retained workflow decision

prepare_operator action=dispatch_evaluation accepts evaluation_id, goal_id and an explicit workflow input object. The
existing approval-required tool reviews that payload. The service requires a completed run_workflow decision of the
current standing order, rechecks the active workflow binding and access, and requires an owned, runnable goal already
linked to the Operator. It calls ExecutionService with the actual owner and links the run to the goal before queueing,
preserving normal runtime controls. It does not activate background Operator scheduling.

A durable preparing reservation precedes creation. Repeated requests return the saved dispatch state; changed input or
goal is rejected. Creation/queue errors are retained as failed or cancelled and are not automatically replayed. A crash
may leave preparing or a created-but-not-queued run; inspect the goal/run rather than retrying blindly. Stop during
creation cancels the created run and avoids queueing it. Checks around queueing reduce stop races but are not a
distributed transaction or a guarantee that no external side effect can occur.

The dispatch test checks binding/goal requirements, owner propagation, duplicate reuse, conflicting retry input and Stop
during creation. Live dispatch evidence must be recorded separately; scheduled activation is still incomplete.

The synthetic retained-decision dispatch is now live verified through the main agent:
creation, goal linkage, dispatch approval, completed execution inspection and retained-record readback. See the trial
log for IDs and evidence. dispatch_status records whether dispatch was accepted; inspect execution_id for current run
status. Background activation remains a separate unfinished capability.

## Completing the evidence loop

The main-agent planning contract now explicitly instructs it to inspect completed run results, attach verified
criterion-linked evidence, evaluate sufficiency, and complete/read back the specific goal through normal approval. It
must check existing evidence, use stable IDs, and keep parent goals open when only a trial succeeds. This addresses a
live trial where monitoring reported missing evidence after successful execution. Prompt guidance is not a durable
background worker or a guarantee that every future model turn will follow through.

The current deterministic evaluator matches evidence to criteria; its sufficient result is not independent factual
verification. Inspect actual referenced tool results before approving completion. A live prompted repair attached
evidence, evaluated all five trial criteria and completed only the synthetic trial goal.

## Reviewable improvements and budget visibility

The main agent has live-created and read back a draft workflow improvement proposal from an actual monitor finding. Creating a
review record is separate from enabling automatic proposals or applying a workflow change; current monitoring policy
still disables automatic proposal generation. The trial log identifies the draft.

Chat tool-result redaction permits exact known token-accounting keys only when they hold non-negative integers (and
total_token_limit_verified only as a boolean). Strings, credential keys and explicit per-tool redaction rules remain
redacted. This makes new budget readbacks inspectable without treating usage counts as secrets. Existing stored redacted
messages are not reconstructed. The focused regression covers nested metrics, credential values, malformed types and
explicit redaction overrides; fresh browser readback is still required.

Budget display verification remains incomplete: the main agent can report the numerical fields, but the stored result card still
redacts them. The frontend now permits only known typed metrics and preserves credential/string redaction (focused card
test passes). Investigate upstream persistence redaction before claiming the UI fix is complete; fresh tool readback is
required.

Budget display is now live verified after full browser reload: the stored message already contained typed values and the
updated expanded result preserves them. The prior uncertainty about an extra persistence redactor was ruled out by
read-only database inspection. No observability redaction was weakened. See the trial log and
agency-budget-metrics-verified.png for evidence.

## Publication readiness gate

GeneratedToolWorkspaceService.publish_tool now runs source validation before importing authored code or saving a
ToolDefinition. Known scaffold placeholders, syntax errors and other source-validation findings reject publication. The
saved tool metadata includes source-validation results and file hashes for provenance. Both HTTP and shared agent tool
publication use this service.

This prevents a known unfinished scaffold from appearing as a usable registered tool. It does not prove behavior,
sandbox isolation, dependency safety or test coverage; runtime_tests_verified remains false. Runtime test evidence tied
to the published source revision, nested-module coverage and protection against source changes between validation/import
still require work. Five focused workspace tests pass, including rejection before import/registry write and successful
publication of an implemented fixture. Live chat publication retry is pending.

## Malformed command argument recovery

The CLI model adapter now regenerates once when arguments_json is invalid JSON or decodes to a non-object. It returns
corrective contract guidance to the model without executing partial arguments. Both synchronous and asynchronous text
paths share this helper. Provider failures and unavailable-tool errors are not retried by this mechanism; a second
encoding failure terminates normally.

This addresses a live publication trial that failed before run_command execution and misleadingly appeared as an
unreachable-model message. Two regression tests cover repair, the retry bound and provider-error non-retry. Live
verification and more precise final error wording remain outstanding. This does not replace tool schema validation or
authorize broader commands.

## History accounting for continuation

Conversation history estimates now include tool arguments/results instead of only short display labels. Model-message
estimates also count assistant tool-call arguments, which are serialized outside content. Two focused tests verify a
large tool result crosses the compaction threshold and large arguments increase the estimate. These remain
character-based estimates, not provider token counts.

This corrects an undercount that can delay configured compaction. The existing
`_ensure_context_pack_for_prompt` can create a deterministic handoff pack when automatic creation is enabled. History
trimming separately requires prompt injection, history compaction, and an accessible handoff pack. The repeated
unsupported tool-interface-reset response remains unresolved until a fresh live continuation demonstrates recovery.

### Compaction configuration diagnostic

The inspected installation enables context-pack support but disables automatic creation, prompt injection and history
compaction. The trial chat contains 170 messages and approximately 87,351 estimated history tokens. This snapshot is not
provider usage or proof of causation. Enabling flags alone is not a verified repair: pack coverage must be established
before older messages can safely be omitted. Preserve user constraints, pending actions, and tool-call/result pairs when
changing this path.

### Covered-history boundaries

History trimming now requires a pack whose recorded start matches the beginning of the supplied history and whose end is
present in that history. It removes only the covered prefix, retaining at least the configured recent window. Packs
without provenance or covering only an interior range do not justify trimming. This prevents a stale pack from hiding
later requests or completed tool results. The boundary rewinds for tool calls with retained results or no result yet,
including overlapping calls, so pending approvals are not silently summarized away. Automatic creation refreshes a stale
pack when enabled instead of treating any existing pack as sufficient. These checks concern range coverage, not the
semantic completeness of the generated summary.

Five boundary tests, two token-accounting tests and three conversation-level compaction tests pass. The latter fixtures
now carry actual source boundaries. Runtime flags remain unchanged. Pack injection/routing consistency, summary quality
and live approval continuation still need verification before enabling compaction as the default setup behavior.

### Prompt injection and trimming use the same pack

The memory-prompt builder now passes the pack snapshots it actually formatted to history compaction. Compaction no
longer queries for a possibly newer pack after the prompt was built. When routing skips memory retrieval, no pack is
supplied and raw history is preserved. This ties removal to available replacement context and avoids both a memory-free
routing gap and a concurrent pack-refresh race.

Two asynchronous regression tests cover absent injected context and trimming against the exact supplied snapshot. All
seven boundary/injection tests and the two conversation tests for existing-pack and automatically created-pack use pass.
The first test run exposed a slots-based mock assignment issue in a new test; class-level mocks corrected the fixture,
and the affected suite then passed. Runtime compaction remains disabled; live continuation recovery and summary semantic
completeness remain unverified.

### Tool evidence in handoff summaries

Tool-result transcript entries now use their stored payload rather than short UI labels such as "ok". The deterministic
handoff renderer includes up to four recent result excerpts (500 characters each) with source message IDs, explicitly
labeled historical and requiring current-state verification. This closes a gap where tool outcomes disappeared unless
they happened to match a keyword rule. The existing sensitivity checks still apply to generated pack content. This is
bounded evidence, not a complete ledger: long results can be truncated and older outcomes omitted. Durable goals,
executions and tool definitions remain the source of truth; a summary must not authorize replay or imply completion.

Two focused tests verify payload preservation and bounded recent evidence. Live compaction and continuation remain
unverified with runtime flags disabled.

### CLI continuation reminder placement

The CLI envelope contract now ends with a concise current-turn reminder after the full tool catalog. This directly
addresses live responses that mistook the one-response envelope for a one-tool-per-user-request restriction, despite the
existing earlier instructions. It identifies prior tool messages as results, permits requesting the next available tool,
and preserves normal approval, cancellation and non-replay requirements. It does not retry final responses, execute
tools automatically, or change permissions. Three adapter tests pass, including placement after the catalog and
unchanged call/final schema. This is prompt guidance; effectiveness on the failing live chat remains unverified.

### SQL tool provenance persistence

The live publication readback exposed that SQLToolRepository discarded framework hints and tags and omitted display_name
from its mapping. Migration 20260928_0002_tool_metadata adds JSON columns for tags and framework hints; create/save/read
now preserve all three fields. Existing rows receive empty metadata, not invented validation evidence. Previously lost
metadata needs republication or another explicit update from an authoritative source. A SQLite repository test verifies
create and update across fresh repository instances, including source hashes. Live PostgreSQL readback after
republication remains to be verified. These records document static validation, not proof of runtime tests or sandbox
safety.

Live follow-up: at 19:39 Singapore, same-definition republication and a subsequent `get_tool` call by the main agent verified persisted
generated-tool metadata, both source hashes, display name and catalog tags after the SQL migration. Static validation
flags remained distinct from runtime test evidence. Approval-to-readback continuation completed without a second user
instruction. This closes the observed SQL persistence gap; it does not validate every generated-tool lifecycle or
runtime.

### Scheduled continuation respects goal Stop

Agency already supports schedules that create or continue goals and optionally wake the goal supervisor. Continuing a
goal now rejects paused and terminal states before execution creation. After creation, linking reloads the current goal
instead of saving the earlier snapshot, and status is checked again before queueing. If the goal stops during creation,
the newly created execution receives a cancellation request and is not queued. This prevents the observed path from
overwriting a newer pause/cancel with an older active snapshot.

Four targeted scheduler tests pass: all paused/terminal states reject creation, a pause injected during creation cancels
without reactivation, and existing goal creation/continuation behavior remains valid. This is cooperative checking, not
an atomic cross-worker transaction: a stop between the final check and queueing, concurrent linking updates,
cancellation failure, and scheduler ownership still need broader audit. No live schedule was created for this test.

### Owner-bound scheduled goal runs

A scheduled run previously recorded `created_by=scheduler`. Goal Stop deliberately controls only runs whose `created_by`
matches the goal owner, so an otherwise valid owner goal could leave its scheduled execution untouched. Managed schedule
creation now records the authenticated actor as `schedule_owner_actor` and checks that a continued goal belongs to that
actor; create-goal schedules may create only for the same owner. Updates keep that actor binding. The scheduler
attributes a goal-linked run to its owner only when the stored binding matches the goal owner, allowing the existing
owner-scoped Stop path to control it. Other actors cannot update, trigger, enable, disable or delete that managed
schedule through the service, HTTP route or shared tool path.

The full scheduler suite passed (23 tests), including a real owner-linked run whose goal cancellation requested
execution cancellation, and rejection of foreign goal binding and management. Legacy schedules without a verified owner
binding continue as scheduler-owned; no owner is inferred from mutable goal metadata. Schedule listing, legacy schedule
ownership, concurrent updates and runtime dispatch race behavior still need broader access review. No live user schedule
was created in this verification.

When a foreground conversation needs local Ollama, a scheduled native run yields its current
model call and retains the messages and tool results. The worker checks for cancellation
while waiting for voice, during the provider call and before consuming the reply. Stop can
therefore end the worker while the conversation continues. This check uses the existing
in-process execution state and adds no model call or prompt text. It does not reverse a
completed tool action. Manual Pause still uses the existing workflow checkpoints.
[Paired voice trial](../evals/README.md#interrupt-scheduled-work-with-paired-speech)

### Chat and workflow identity at the shared tool boundary

A live main agent trial exposed a gap in the owner-bound schedule change: generic shared tools arrived at
ToolRuntimeExecutor with actor=None. The schedule was saved without schedule_owner_actor; its execution was
created_by=scheduler, and Goal Stop recorded skipped_unowned_count=1. The run later completed, so that trial did not
prove cancellation.

ToolRegistry now carries the authenticated conversation owner as actor_user_id through ToolExecutionContext. The generic
workflow tool adapter passes it to system tools for chat calls. In workflow runs it ignores that field and reloads the
owner from the persisted execution, checking the workflow ID, so model arguments cannot supply ownership. The shared
schedule service then binds the schedule owner and the scheduler attributes eligible goal-linked runs to that owner. A
focused test covers chat, workflow and attempted owner override.

The follow-up local Agency chat trial used a fresh disabled manual schedule and synthetic notes. The main agent created the
schedule with schedule_owner_actor matching the goal owner, triggered it once, stopped the goal on the next tool step
and read the run back. Goal Stop recorded one requested execution, no failed IDs and skipped_unowned_count=0. The
execution reported created_by equal to the owner, goal_id equal to the test goal, status=cancelled,
state.cancelled=true, and no final workflow output. This verifies the owner-control path for that live run. Cooperative
cancellation does not undo actions already completed and does not prove every scheduling or distributed race is closed.

### Schedule visibility and event ownership

Authenticated schedule setup records the caller as `schedule_owner_actor`. That same identity now controls schedule
listing, detail lookup, patching, enabling, disabling, manual fire, deletion, and user-submitted event dispatch through
both the HTTP routes and equipable `agency.schedule.*` tools. The scheduler's internal event and timer loops remain
system-wide; they can continue legacy schedules without pretending those records have a verified human owner. Legacy
ownerless schedules are hidden from user-facing reads and cannot be claimed by patch or fired by a user. An explicit
migration with verified ownership is required for user management.

The HTTP event endpoint filters candidate schedules by authenticated owner and the scheduler rechecks ownership before
creating each run. This prevents one user-submitted event from starting another user's matching workflow. The result is
a per-user event-dispatch endpoint, not a trusted global event bus. Service-level owner checks are also used by shared
tools, so attaching a tool to a workflow does not bypass the same boundary. This does not make repository-level direct
scheduler calls a user-facing authorization API; integrations that publish global events must use a separately trusted
path. Concurrency across independent schedule mutations is still not transactional.

### Multi-step follow-through

The main-agent planning contract instructs the main agent to execute every authorized, available tool action in a multi-step
request and read back the result before a final reply while its turn budget remains. It explicitly disallows ending with
an acknowledgement or partial first result when more requested tool actions are available. If a real budget or blocker
intervenes, the final reply must name the exact unfinished actions. This is a model instruction, not a durable
background continuation mechanism or a guarantee against premature final answers; live behavior needs to be tested after
each orchestration change.

## Event-driven Operator activation

`prepare_operator action=activate_event` is an approval-required, owner-scoped activation step for draft Operators.
Preflight requires standing instructions, an accessible model profile, an owned runnable goal linked for Stop control,
valid active bindings including a workflow, and at least one enabled event trigger with `metadata.event_type`. It
rejects clock or mixed trigger sets. Automatic dispatch is opt-in through the fixed-plan contract below. Activation
persists the active lifecycle state and versioned standing order activation time. It does not register a timer or launch
work.

`agency.operator.event action=receive` is an equipable shared tool, also exposed by authenticated
`POST /operators/{id}/events`. It accepts event_type, a retry request_id and bounded payload_summary, matches an enabled
trigger on the active owned Operator, and runs one retained decision. Evaluation history stores the event type and
trigger ID so a retry key cannot silently cross signals. A matching retry reuses the saved evaluation. Stop/Pause reject
new events and propagate control to linked goals; an in-flight evaluation is cancelled rather than published after Stop.
By default an event decision requires the separate approval-required dispatch_evaluation tool. Opt-in continuation uses
the activation-approved fixed plan below.

The event source must explicitly call the tool or endpoint: external feeds, webhooks, timers and lifecycle events are
not wired to it yet. This is not a self-running monitor. Event receipt stamps last_fire_at atomically with the
evaluation reservation. A busy or stale delivery does not stamp the trigger or invalidate another model decision.
Provider failure remains inspectable in evaluation history. The SQL aggregate compare-and-swap protects duplicate
reservations and firing state; leased recovery of abandoned provider calls remains future work.

The September 28 live synthetic trial verified the entire event decision and Stop path through the main agent; see
`main-agent-capability-trials.md`. Its initial trigger payload put `event_type` at top level and failed only after a
human approval. The prepare tool now constrains create_trigger input to known trigger fields, points the agent to
`metadata.event_type`, and requires operator_id; invalid shape can be rejected before the approval request. Six approval
decisions were needed for one synthetic setup, so a reviewable batched setup operation remains a usability improvement.

## Timed Operator activation (October 3, 2026)

`prepare_operator action=activate_timed` and authenticated
`POST /operators/{id}/activate-timed` activate a draft after the same ownership, standing-order, model, workflow-binding
and linked-goal preflight as event activation. Each enabled trigger must be heartbeat, cron or at, with an explicit
`metadata.payload_summary` of 1–16000 characters. This is the approved signal the model will evaluate on each wake;
activation does not retrieve new account data. `WORKFLOW_SCHEDULER_ENABLED=true` is required. The worker runs separately
from workflow scheduling at `WORKFLOW_SCHEDULER_INTERVAL_SECONDS` cadence.

The trigger deadline and Operator next_evaluation_at are saved at activation. Each due firing atomically advances the
trigger and reserves a durable evaluation in the SQL aggregate before the model call. Multiple workers race through the
same revision check: only one can reserve that firing. Stored deadlines survive restart. Missed heartbeat/cron ticks
coalesce into one evaluation and schedule the next deadline from the current time, preventing a catch-up burst. An at
trigger is consumed once. Timed evaluation retains its scheduled_fire_at and trigger_id, result and bounded provider
failure. By default it does not dispatch a workflow. The opt-in automatic dispatch contract below supplies a fixed
approved plan; the manual dispatch tool remains available.

Before every active evaluation, Agency rechecks the owner, linked goal stop/pause state, model and active resource
bindings. Failed timer preflight marks the Operator degraded with a safe diagnostic; it cannot continue waking.
Pause/Stop cancel running evaluations and discard late results. A process loss can leave a running reservation: the
worker will not replay an uncertain provider call. Inspect and Stop that Operator; automatic abandoned-call
recovery/resume is still outstanding. The worker processes Operators sequentially, so provider latency affects other
timer wakes; deadlines are eligibility times, not exact execution guarantees. History remains unpaginated.

Active hours and nonzero debounce/coalescing/cooldown/jitter options are explicitly rejected at timed activation until
their runtime semantics exist. Event-source ingestion and actionable decision continuation remain separate gaps. Timer
scheduling currently requires SQL aggregate CAS in production; the generic in-memory test repository is not a
multi-worker claim implementation. Seven SQL-backed scheduler tests cover persisted timing, shared-tool activation,
simultaneous claims, cron UTC deadlines, restart readback, missed-tick coalescing, one-shot consumption, Stop during
provider work, goal pause and disabled scheduler/pacing rejection. The owner-scoped timed HTTP route also passed
readback/foreign-owner rejection. A busy-event regression verifies firing state remains unchanged during another
evaluation. The user is now signed in through existing Chrome; live timed activation/dispatch/resume verification
remains required.

## Operator activation readiness (October 3, 2026)

The equipable `inspect_operator action=readiness` and owner-scoped
`GET /operators/{id}/readiness?workspace_id=...` report whether event and timed activation can pass their current
preflight. The main agent and workflow agents can use this before requesting activation approval and resolve the next reported
blocker rather than discovering it through a failed approved mutation. Both modes reuse the activation validators,
including linked goals, resources, draft lifecycle, trigger configuration and the timer scheduler switch. Timed
preflight computes proposed deadlines on a detached aggregate; inspection never saves state or contacts a model. It does
not verify provider health or ingest new account data.

Readiness is a snapshot, not a reservation or authorization. Activation repeats preflight and uses revision checks after
approval; a Stop or changed resource can invalidate a prior ready result. The response reports the first blocker per
mode, not an exhaustive setup checklist. Missing resources produce a generic owned- resource diagnostic rather than
revealing foreign resource details. Tests cover nonmutation, owner isolation, disabled scheduler, ready event/timer
modes, Stop after readiness and routing through the shared workflow tool executor. Existing Chrome sign-in is available;
this readiness journey still needs live main agent verification.

## Resuming paused Operators (October 3, 2026)

`prepare_operator action=resume` accepts `payload: {mode: event|timed}` and uses the prepare tool's approval gate. The
owner-scoped HTTP route is
`POST /operators/{id}/resume?workspace_id=...` with `{mode: event|timed}`. Only a previously activated, paused Operator
can resume. Stop stays terminal; a draft that was paused before activation cannot resume. The control tool keeps its
approval-free pause/stop contract and cannot start work.

Resume reuses activation preflight: all linked goals must already be runnable, resource access and trigger configuration
must still pass, and timed resume needs the server scheduler enabled. The main agent can explicitly resume a paused goal through
the goal tools, then inspect Operator readiness and request Operator resume approval. Readiness automatically checks
resume rather than activation when the Operator is paused. This separation avoids silently reactivating a goal or old
run the user intended to keep paused.

Timer resume computes a fresh heartbeat/cron deadline from now. It does not replay missed ticks; an expired enabled
one-shot is rejected. Consumed one-shot triggers stay disabled. Cancelled evaluations remain cancelled. The original
activation timestamps remain historical evidence and metadata.resume_report records the resumption without claiming any
goals or executions were resumed. The aggregate revision check means a concurrent Stop wins over stale resume. Resume
restores decision wakeups and, when explicitly approved, the fixed automatic dispatch plan below. Recovery of abandoned
calls and live main agent verification remain separate required work.

## Automatic workflow continuation (October 3, 2026)

Operators can now continue a retained `run_workflow` decision through the normal execution service, when setup
explicitly opts in. Configure this draft policy:

```json
{
  "auto_dispatch_workflow": true,
  "workflow_dispatch": {
    "workflow_id": "owned-bound-workflow",
    "goal_id": "owned-linked-goal",
    "input": {
      "approved_input": "fixed value"
    },
    "max_runs": 1
  }
}
```

The activation or resume request must include that exact `workflow_dispatch`
object in its payload. The shared prepare tool requires approval and therefore shows the concrete plan to the user.
Readiness reports it for review. A missing or changed plan cannot silently acquire a dispatch grant. Activation persists
a server-owned plan and approval time in the Operator aggregate; draft payloads cannot supply those grant fields. HTTP
activation/resume use the same explicit plan contract and require authenticated operators:write access.

Every automatic dispatch checks the persisted grant against the current policy, requires the decision's selected
workflow to match, and rejects a different selected goal. Input comes only from the approved plan; model
requested_action cannot supply or change it. Resources and goal state are rechecked through the existing dispatch path.
Normal workflow execution and tool approvals still apply. A queued workflow is not a completed task or proof of
successful actions. Manual dispatch remains separately approved and can use another reviewed input.

`max_runs` is 1–1000 and bounds automatic **reservations over the Operator's lifetime**, including failed/cancelled
attempts. Pause/resume does not reset it. The SQL aggregate CAS reserves a dispatch before creating a run, so competing
workers cannot spend the same allowance twice. The saved evaluation exposes
`dispatch_source`, execution_id and dispatch_status. A blocked plan, mismatched decision or exhausted allowance retains
a safe dispatch_blocker for inspection; the worker does not retry it on every tick. Manual dispatch can still be
reviewed. This limit is not a cumulative token/cost budget or a concurrency policy.

After the queue accepts the run, the retained evaluation reports `authoritative_result.action` as `run_workflow`
and `status` as `queued`, with the linked workflow, goal, and execution IDs. Read the execution record for the
current run status and any required tool approval. Previously saved queue receipts are reconciled when loaded.

After evaluation, the service attempts continuation. The Operator worker also finds completed, unclaimed decisions after
a restart, even when no timer is due. An event retry can continue such a decision without calling the model again. A
preparing dispatch is uncertain and never replayed automatically. Pending continuation waits while another decision is
running to avoid invalidating its revision. Stop/Pause still win over stale saves, and Stop during run creation cancels
the created run without queueing it. One-shot triggers remain consumed. External signal ingestion, abandoned-request
reconciliation, broader decision kinds (such as create_goal/notify), and live main agent verification remain incomplete.
Earlier evaluation-only trial results remain historical evidence for the default mode; they do not verify this opt-in
path.

## Automatic continuation runtime evidence (October 3, 2026)

Two synthetic integration tests now exercise the actual ExecutionService, control plane, native workflow engine,
task/agent definitions, model/tool runtime and execution store after a timer evaluation and automatic dispatch. The
simple workflow reaches execution.completed with its expected output, owner, goal and approved input. The second
workflow requests an approval- required echo tool: it reaches waiting_for_approval without a tool.call.completed event,
and Operator Stop cancels the waiting run and linked goal. Automatic setup approval therefore does not bypass the
workflow's tool approval boundary. The Operator aggregate uses SQL in these tests; other test repositories are
in-memory. Operator decisions and workflow text use deterministic synthetic model clients. No user account data is read,
no real LLM behavior is proven, and these tests do not replace live main agent setup verification.

## Inspecting and registering generated capabilities (October 3, 2026)

The main agent and equipped workflow agents can use `list_generated_tool_packages` with
`package_id` and `include_details: true` to read the package README preview, manifest, file inventory, source validation
and registered definitions. The catalog schema requires a nonempty package ID for detailed inspection. This shared
read-only route does not execute authored code and reports runtime tests as unverified. It gives the harness access to a
tool's documented purpose and reasoning when deciding whether to reuse or enhance it.

Publication now checks the declared top-level function with Python's syntax tree, instead of importing the authored
module during registration. The module must be a source file inside the selected generated package. Explicit synchronous
and asynchronous functions are supported; imported aliases and dynamically constructed callables need an explicit
wrapper function. Decorator behavior, dependencies and results still require runtime tests through the existing approved
execution tools. Static registration is not runtime verification. The shared publication result reports code_executed
false. Generated Python execution now verifies the registered package source snapshot as described below; registration
still does not prove runtime test results.

## Executing generated capability versions (October 3, 2026)

The shared Python function executor now verifies a generated package's registered source inventory and hashes before
importing its entrypoint. Changed or added Python files require inspection, tests and republication; a definition
without source provenance requires republication too. Publication records the execution source policy. This check is
shared by chat and workflow use of that executor, not a private main agent path.

Execution loads verified bytes into a namespace derived from the package revision, bypassing timestamp-based bytecode
caches. Relative package imports resolve to the same verified snapshot, including helpers imported after an async wait.
An in-flight old function keeps its old helper snapshot while a newly registered version executes new code. Absolute
self-imports are rejected because they would escape into Python's ordinary cache. Flat package modules and explicit
top-level entrypoint functions are the supported generated layout; nested package modules need a future recursive
snapshot contract. Scaffold README guidance now explains implementation, documentation, testing, publication, assignment
and republication.

This is code provenance, not process isolation or a proof of safe/correct code. Existing runtime permissions and
approval gates still apply. Installed external dependencies, dynamic external imports, data files and environment are
not pinned. Module names differ from their original source names; code depending on exact __name__ strings must account
for version namespaces. Snapshot modules are cached for the process lifetime so older async calls can continue;
restarting clears the cache. The registered definition's source hashes identify the version but no new runtime-test
claim is fabricated. Tests verify drift rejection, same-size/same- timestamp upgrades, delayed relative helper imports,
inventory changes and legacy provenance rejection, along with ordinary Python tool compatibility.

## Equippable generated-tool runtime tests (October 3, 2026)

`agency.tool.workspace.test` (`test_generated_tool_cases`) is now a shared, approval-required tool for the main agent and
equipped workflow agents. It accepts a registered generated Python tool ID, an owned runnable goal, 1–20 explicit
`{input, expected_output}` cases and one shared batch deadline of 1–120 seconds (default 30). Testing invokes real code
and may have side effects; the approval shows the target and cases. It cannot test arbitrary catalog tools or use a
foreign/paused/terminal goal. Workflow callers resolve their identity and parent execution from persisted state, and
chat uses its conversation owner.

Each case creates an owned test execution linked to the goal, carrying registered source hashes, input/output and
expected-output assertion metadata. Exact JSON comparison distinguishes booleans from integers and output must satisfy
the registered schema. A failed assertion marks the test execution failed, even when the callable returned normally.
Results list execution IDs and verification scope. A passing result proves only those supplied cases against that source
version; it is not general correctness or a publication/assignment authorization. Evidence stays in owned execution
records, avoiding a registry rewrite that could overwrite a concurrent tool publication. The registry definition is
unchanged.

Test execution rechecks goal and parent control state before invocation. Goal Stop/Pause and caller cancellation prevent
later cases; late output is discarded rather than changing a cancelled test back to completed. Response deadlines retain
a failed run for inspection. Synchronous Python functions and module imports now run off the event loop, allowing
control/deadline requests to be processed. Python threads cannot be force-killed: cancelled awaits may leave already
submitted work finishing. This is cooperative control, not rollback or process isolation. A tool whose import/function
causes an external side effect has still performed that effect, even when its test is cancelled. Approval and runtime
permissions remain required. External sandboxed workers are a separate capability.

The authenticated `/tools/{id}/test` route also now records its authenticated owner. Existing direct ToolService callers
may omit ownership only for legacy non-goal tests; the new equipped action always requires it. Tests cover actual shared
workflow execution, ownership and parent/goal linkage, exact assertions, foreign-goal rejection, source provenance, Stop
during an async call and deadline batch termination. Live main agent approval/test setup remains pending sign-in.

### Backend source reload and persistent views

The Docker launcher bounds Uvicorn connection/task draining to 30 seconds by default
(`BACKEND_GRACEFUL_SHUTDOWN_SECONDS`, integer 1–300). Chat and browser streams can otherwise keep a requested source
reload open indefinitely. Clients must reconnect after cancellation. This is a local runtime availability measure, not a
durable-run recovery policy: never infer execution completion, retry safety, or stopped external side effects from a
closed stream. See
[development setup](development.md#bounded-docker-backend-reloads) for configuration and the separate limits of ASGI
lifespan cleanup.

### Workflow agents requesting agent improvements

Equip a workflow agent with the registered `agency.agent.propose-update` tool. The workflow adapter can now submit its
proposal to an Agency chat owned by the saved execution owner. It inherits `conversation_id` from the execution trigger
or metadata, or accepts an explicit owned `conversation_id` argument. A run with no owned review chat must select one;
this bridge does not create a new chat.

```json
{
  "agent_id": "target-agent",
  "conversation_id": "owned-review-chat",
  "patch": {
    "add_tool_ids": [
      "generated.note_evidence_check"
    ]
  }
}
```

The caller must belong to the persisted workflow and have this tool equipped. The execution owner comes from storage,
never the model's actor argument. The selected chat must allow agent management. The adapter checks the execution and
linked goal before lookup and again before producing the review request. Paused, terminal or cancelling executions and
paused/terminal/foreign goals are blocked. These checks are not a transaction spanning Stop and all conversation writes.

Review evidence identifies the requesting workflow agent and source execution; its origin message is an assistant
message, not a fabricated user instruction. No agent update is applied by the workflow tool call. The owner reviews the
saved approval through Agency's normal chat flow, which rechecks registry grants and atomically rejects a changed agent
baseline. Existing workflow approval/assignment checks remain in force; no tool access or approval bypass is added.

Four adapter tests cover proposal and approval, another user's chat, equipment validation, stopped runs/goals, and Stop
arriving during profile lookup. A focused positive check also verifies that approving an additive grant equips the
target agent while preserving its instructions. This proves the adapter/service path; it does not prove a model-driven
workflow or live main agent completed this journey.

### Recovering approval follow-ups

`ApprovalContinuationRecovery` runs independently of the workflow scheduler.
`APPROVAL_CONTINUATION_RECOVERY_ENABLED` defaults to true, with
`APPROVAL_CONTINUATION_RECOVERY_INTERVAL_SECONDS` defaulting to 10 (1–300). Each pass queries up to 20 oldest approved
requests with a saved pending follow-up. The HTTP background task and worker share a conditional pending-to-running
claim; only one can generate that approval's follow-up. SQL claims also compare the prior metadata so they preserve a
concurrent metadata edit rather than overwriting it.

Before generation, both paths require an open owned chat. When the approval records a source execution, its owner must
match the chat and the source must not be paused, cancelling, cancelled or failed. Linked source goals, and explicit
`arguments.goal_id` on approved tool calls, must remain owned and non-paused, non-terminal. Failed checks retain
`cancelled` continuation status. Provider errors retain `failed`; explicit task cancellation retains `interrupted` and
propagates cancellation for clean application shutdown. The approved mutation is not repeated.

A process death during generation can leave `running` work whose subsequent tool calls are uncertain. There is
deliberately no automatic running-work takeover. Ask the agent to inspect saved results and continue through a new user
request. There is also still a crash window between applying a mutation and saving its pending continuation marker; this
is not an atomic mutation/outbox transaction. Claims are per approval, not a distributed serialization of all activity
in one chat. Stop checks precede generation; they do not atomically fence every later provider/tool action. These
remaining gaps must not be described as solved by the pending-work recovery worker.

Tests cover fresh SQL repository lookup, competing claims, HTTP/worker races, non-replay, archived chats, cancelled
source executions, paused goals, cancellation retention, and application worker startup/shutdown. Live main agent restart
verification still requires the local signed-in product session.

### Standalone tool trial evidence and SQL foreign keys (2026-10-03)

The signed-in Chrome main agent trial exposed a gap hidden by in-memory tests:
`ToolService.test_tool` wrote `workflow_id="tool-test"`, but PostgreSQL requires any non-null workflow reference to
exist. The initial insert failed before code execution or retained evidence; it is not a failed runtime assertion or a
passed trial. Standalone trials now persist `workflow_id=null`, while retaining owner, goal, source hashes, case
assertions, output and events. They neither fabricate nor dispatch a workflow. Existing workflow runs still carry their
actual IDs and the foreign key remains enforced for non-null IDs.

Migration `20261003_0002_tool_executions` makes only this reference nullable. Apply `alembic upgrade head` before
running trials on existing installations. Downgrade refuses when standalone evidence exists, rather than deleting audit
records or assigning them to an unrelated workflow. Database regression coverage runs two goal-linked cases with foreign
keys enabled, reloads both records/events through fresh SQL repositories, and rejects a fabricated non-null workflow ID.
The existing cancellation/deadline tests continue to cover bounded trials.

Reusing an authenticated Chrome tab through Codex does not pair Agency's own Chrome extension. These are independent
connections; the live browser-tool status still reports `not_paired`. Account access and desktop pairing remain
unfinished.

### Persisted agent knowledge settings (2026-10-03)

`AgentDefinition.graph_context` configures knowledge retrieval and steering in the native harness. SQL agent persistence
previously omitted this field on both write and read, silently reverting settings after reload.
`agents.graph_context_json`
now retains the complete settings on create/save/update/read, including budgets, intent, memory/event choices and custom
configuration. The atomic approval baseline includes this column, so a concurrent settings edit makes an older tool
assignment approval stale instead of restoring old knowledge settings.

Migration `20261003_0003_graph_context` fills existing rows with conservative frozen domain defaults (disabled
retrieval), then removes the temporary server default. It does not infer previously lost settings, enable retrieval for
existing agents, or alter policy permissions. Reapply an explicitly selected configuration through the normal
setup/update flow if an earlier save lost it. New and reconciled setup agents retain the policy-derived configuration
they are explicitly given. Downgrading this migration drops stored settings and should follow an export when they must
be preserved. SQL regression coverage checks fresh-repository readback, updates, stale approval rejection and a
successful new approval preserving settings.

### Editing knowledge settings through shared agent proposals

`agency.agent.propose-update` now supports a partial `patch.graph_context` object. For example,
`{"agent_id":"<fixture-agent>","patch":{"graph_context":{"default_budget":"brief","max_records":7}}}`
changes only those settings, preserving enabled state, memory/event choices, intent, custom configuration, instructions
and tool grants. If supplied, `config` replaces that custom configuration object; omission preserves it. Invalid
settings and unknown nested fields are rejected by the domain contract rather than ignored. The generated approval
summary identifies the changed knowledge settings, and approval applies through the same complete-agent baseline and
atomic SQL fence. No settings change is applied merely by proposing it.

This is the existing equippable agent proposal tool, shared by chat and authorized workflow callers; no private
main-agent-only operation was added. Updating the canonical agent is distinct from synchronizing embedded workflow
definitions. Read both before claiming a running workflow uses a new setting. Main-agent knowledge settings remain
derived from its configured profile policy during normal setup reconciliation; directly patching that canonical agent is
not a replacement for editing the profile policy.

### Workflow-local agent updates through the same equippable tool

An agent embedded in a workflow may intentionally have no canonical catalog row. Supply both `workflow_id` and`agent_id`
to `agency.agent.propose-update` to edit that local definition. The handler requires the chat owner's workflow
(`created_by`), visibility/mutability and workflow-edit policy, validates new tool grants, and creates a normal workflow
review proposal. It neither promotes the local agent nor invents a catalog record. Without workflow_id the original
canonical-agent behavior applies; there is no ambiguous search across workflows.

Approval retains the complete original workflow definition, rechecks ownership, policy, new grant existence and any
linked source execution/goal control state, and writes exactly one next revision using repository `save_if_revision`with
`expected_definition`. Stale reviews are rejected before acceptance; a competing edit after acceptance can reject
application. Acceptance alone is not successful application. The workflow gets the reviewed local-agent configuration;
an unrelated canonical agent is not changed. Existing workflow validation and repair applies before review, so inspect
the complete proposed workflow diff. No workflow runs as a side effect. This preserves the shared equipped
workflow-agent proposal path and human review controls.

Focused tests cover the new revision and retained disabled/private settings, absence of a canonical agent, a concurrent
same-revision change, foreign ownership, disabled profile editing and a stopped source execution. Catalog-wide atomic
workflow update behavior is a separate audit; this fence applies to this explicit workflow-local proposal path.

### Deterministic Persona source evidence

The live synthetic Persona trial retained a Memory source ID but reported missing source evidence. Deterministic
extraction now retains a literal matched Memory excerpt, its start/end span, excerpt SHA-256 and the complete selected
Memory content hash on each candidate's source reference. Whitespace normalization in the candidate is matched against
original text while the retained quote keeps its original whitespace. Document content_sha256, when supplied, remains
separate from memory_content_sha256; document and Memory chunk hashes are not interchangeable.

`evidence.verified` means a text match in the selected Memory, not verification of the underlying claim or external
source. Review metadata exposes this scope and
`span_space=memory_content`; these offsets are relative to the selected Memory, not an original uploaded document.
Classification, identity and other review flags remain. A candidate without a literal match gets no invented quote/span,
is marked unverified and requires review. Captured quote/hash do not change if the source Memory is later edited. Old
distillation runs are not silently rewritten: create a new run when testing the improved extraction and retain the old
audit evidence.

The conversation-scoped synthetic Maple fixture is labelled as test material and is not a user preference or production
second-brain import. Publication and use remain separate reviewed steps. This extraction fix is in the Persona pipeline
used by HTTP, the main agent and equipped workflow Persona tools.

### Direct assistant turn Stop

The chat composer now offers **Stop assistant turn** as soon as an asynchronous turn is tracked. Existing slow/orphan
turn controls call the same backend operation instead of only clearing browser state. A failed request retains the
pending turn and shows the error; the UI clears it only after the server saves the Stop fence.

`POST /conversations/{conversation_id}/turns/{origin_message_id}/stop` requires conversation write access and a
user-text origin in that conversation. The shared
`agency.conversation.stop` tool exposes the same owner-scoped control through the existing goal/control adapter, without
an additional approval. It is registered, tagged `agent_assignable` and available to equipped workflow agents; their
owner comes from the persisted execution, never a caller-provided actor argument. Normal runtime tool
assignment/approval enforcement still applies to workflow execution.

Reasoning: the Stop belongs to one original user message, rather than all work in the chat. A primary-key-addressed
immutable system message stores `stop_requested`; normal message submission cannot choose the reserved control identity.
Each active turn registers its async operation locally and polls the durable marker once per second, allowing another
backend process to signal it without shared memory. The API reports a saved request and local tasks signalled, not
physical process termination. New turns use distinct identities and can proceed after Stop.

Original turn work, approved tool execution and recovered approval continuations use this cooperative wrapper. Stops
fence model/tool-loop advancement and final assistant writes. Stop closes pending reviews linked to that original turn.
An approval decision checks the stored Stop marker and updates the pending state together. Recovered follow-ups cancel
without regenerating or replaying mutations. Running follow-ups are
cancelled and do not claim completed status. Actual process shutdown remains an interruption and is not mislabeled as
user Stop. Initial turn cancellation saves a stopped assistant response and emits `turn.cancelled`, so the waiting state
also resolves through reconnect/readback.

Limits: completed effects are retained. An already executing synchronous tool or external request may finish after
cancellation; Stop does not kill that Python thread or roll back remote changes. This is not an atomic transaction fence
across all approval acceptance/application races. The UI shows cancelled reviews as audit records and removes their
decision controls. Separate goals, Operators and workflow executions require their own
scoped Stop controls. Old approval records without a recoverable message/turn link cannot be safely associated with a
chat Stop. An HTTP observation timeout does not prove any work has stopped; authoritative task, execution and persisted
control state remain necessary. This feature does not claim full distributed termination or complete automation of all
Agency setup features.

Verification: 82 main-agent/workflow-agent/control regression tests passed; the initial focused control/recovery run
passed 14 checks. The expanded control suite passed 11 checks including actual workflow-tool adapter ownership, active
follow-up cancellation, late-write rejection and real SQL persistence through a fresh repository. Frontend TypeScript
checking passed. Existing signed-in Chrome at
`http://localhost:3000/assistant` displayed Stop while the model was running; clicking it saved a Cancelled activity and
stopped reply. PostgreSQL readback confirmed both the marker and cancelled response for the same turn, with no late
response afterwards. See the trial log for IDs and operational observations.

### Continuing an available, unattempted tool step

A successful preliminary read must not disable continuation of a later requested step. The direct reply loop offers
one corrective model call when a draft admits it has not called a supplied tool, including consolidated aliases such
as agency_capability_goals_write_review. Individual callable names and aliases are resolved from the same authorized
tool definitions used for dispatch. This corrects the observed get_goal -> uncalled evidence-review -> premature final
answer sequence. It does not add a background job, new tool, grant or second retry loop.

All corrections share one allowance per turn and consume the existing round budget, leaving room for an actual tool
attempt and summary. Plan-only requests are excluded. Attempted original tool IDs and model call names are excluded;
a consolidated alias containing an attempted operation is conservatively excluded too. Thus a successful write or
observed tool failure is not selected as an unperformed step. Unsupported interface-reset claims are considered only
before any tool attempt. Explicit next-read-only-check wording is limited to read-only, non-dangerous tools. General
future-work prose, unknown names, ordinary refusals and provider errors do not manufacture a tool call.

The correction asks the model to continue the named step within the user's scope. It never constructs arguments or
executes the inferred action. The next response must request a real tool through normal schema, ownership, policy and
approval checks. Approval-gated operations produce a concrete review and wait; correction is not consent. Stop is
checked before each model round, before correction and before tool dispatch. The existing durable turn marker and
stoppable wrapper cancel pending work and fence subsequent approvals. Completed external actions are not undone, and
cooperative Stop cannot terminate a synchronous external operation already committed.

Regression tests reproduce the premature answer after a real owned-goal read with both individual and consolidated
review names, then verify preparation reaches approval without changing the goal. Tests also cover plan-only scope,
observed failures/no replay, conservative alias exclusion, one correction only, exhausted budgets, permission refusals
and Stop while the corrective model call is waiting. This is a bounded recovery for recognized wording, not a guarantee
that every model response or multi-step setup will finish. Live results and the cleanup review are recorded in the
[capability trial log](main-agent-capability-trials.md#jarvis-continuation-and-cleanup-review-2026-10-13).

### Private Persona handoff and verified publication/use

`@persona` handoffs now check the persisted conversation owner's identity against the Persona's creator before loading a
version, instructions or source knowledge. An unauthorized or ownerless handoff returns the same not-found response as a
missing Persona. Publishing means usable, not publicly shared. This aligns direct chat invocation with the existing
owner-scoped Persona setup tools. Explicit cross-user sharing is a separate feature and is not inferred from
publication. The regression first exposed the missing check; it now verifies that a foreign package/version is never
loaded, while existing synchronous/asynchronous owned invocations remain functional.

The main agent completed the synthetic Maple fixture through separate reviewed actions:
`approve_item`, `synthesize`, `approve_run`, `publish`, then readback. Persona
`c122cca2-1d4c-4e7c-a4c3-55c1c43151a6` now points to published version
`4293e12a-cdc6-4b33-8744-af08013c4bbf` (1.0.0) and canonical agent
`persona-agent-maple-harness-trial`. The package and agent have no tool grants; there is no published/default workflow.
The old run remains needs_review. Its private package retains the exact synthetic/not-user-preference content and source
evidence; it is not the user's personal Persona or an imported second brain.

A live `@maple-harness-trial` invocation correctly advised requesting missing references before approving a fictional
outline and named its synthetic source basis. Persisted response `585fced2-e5de-46c0-87c6-0d1f1f7ee646` identifies
delivery
`persona`, the published version, run, approved candidate and source Memory. Runtime provenance confirms package plus
one approved semantic Persona memory were used; graph context was disabled and no raw-source fallback was used. This
proves actual use of this published fixture, not all Persona features or personal-source ingestion.

### Stop recovery after a worker disappears

A backend reload can destroy the original task before it appends a final assistant reply. The frontend now recognizes
the server-persisted, reserved `turn-stop:`
system note when rebuilding pending state and polling restored messages. The marker must match the conversation, origin
message and turn identity; ordinary notes, foreign scope and an older turn's late Stop cannot release a newer pending
turn. This releases the composer after reconnect without replaying the interrupted work. It acknowledges the durable
Stop fence; it does not prove physical termination of a child process or undo an already completed external action. Four
focused frontend regressions and TypeScript checking pass.

## Managed MCP browser rollout (2026-10-03)

Microsoft Playwright MCP is available behind the existing Agency browser tools; Compose selects it by default and
Patchright remains selectable. Each session has its own persistent protocol process and isolated context. The new
`agency.browser.inspect` tool exposes snapshot, console and network evidence; click/type/select can use native snapshot
references as well as legacy inputs. Existing context settings and runtime limits are carried over, with owner-scoped
trace/video artifacts and exact local-origin grants. Login pages now retain the session for approved authentication
rather than closing it as a terminal error.

The live fixture suite passed 14 scenarios, including actual native snapshot controls and failure-only trace retention.
A separate local frontend trial reached Agency's sign-in page through the managed MCP provider. The real main agent
repeated open, snapshot inspection and close in **Local MCP browser training**. Its diagnostics exposed rejected
JavaScript chunks from the internal hostname; after adding the configured browser hosts to `NEXT_ALLOWED_DEV_ORIGINS`,
the local page loaded its scripts and HMR connection with zero console errors. Authenticated workflow screens and
personal Chrome pairing still require separate verification.

### Long-chat provider input budget

The Codex CLI provider measures the complete UTF-8 request, including its tool catalog and wrapper, before launching
the CLI. `CODEX_CLI_MAX_INPUT_BYTES` defaults to 900,000 bytes and accepts 1 through 1,000,000. Known model context
windows also impose a conservative estimated ceiling after reserving output and overhead. This host setting applies
to ChatGPT CLI authentication; API-key requests retain their provider behavior.

Oversized requests use the existing governance compaction module to excerpt completed assistant text, tool results
and completed tool-call arguments in four bounded passes. Explicit markers explain that excerpts are partial evidence;
call IDs, names and matched results remain paired. All user messages and system instructions remain intact, as do
pending approvals, human-input requests, errors and unmatched tool calls. A successful tool result quoting historical
error prose is still eligible. If protected content alone cannot fit, preparation fails with a short recovery message
before model dispatch. It does not silently drop requirements, replay mutations or extend the tool-round budget.

This is request preparation, not a durable Memory write or a replacement for the user-facing compaction workflow.
Stored messages remain unchanged. The provider guard also covers direct/native CLI entry points; the conversation loop
records counts in the model-request audit and emits a `context.compacted` activity when it reduces input. Stop is checked
again after preparation and before dispatch. Context-health estimates now include tool arguments and schemas, while
the wire-size check measures the actual encoded request.

Failed CLI stdout/stderr can echo prompts and are never copied into chat exceptions. Legacy oversized provider-error
messages receive a short display projection in message lists and events, preventing old echoed prompts from overwhelming
the UI or being interpreted as setup instructions. Their original database records remain available unchanged. Normal
long assistant reports are unaffected. An input-limit error is distinct from an unsupported tool deferral and is not
retried by the continuation correction.

Full-agent direct chat allows eight tool rounds plus a final answer round, so a bounded setup can inspect a goal,
compare revisions, inspect an execution and prepare review in one turn. An explicit authoritative router budget still
wins, including smaller limits. The single continuation correction consumes this budget; it does not add rounds.
It also recognizes an admitted unfinished evidence attachment when the latest user explicitly requested an evidence
review and the approval-gated attachment tool is available and unattempted. Plan-only/prohibited review requests and
attempted attachments are excluded. This narrow recovery rule is not a general guarantee that every incomplete draft
can be recognized. Tool dispatch, approval and Stop continue through the existing harness.

For ChatGPT CLI authentication, that single controller-issued correction uses a response schema requiring one available
tool request with a nonempty allowed name. The provider still only returns a request; Agency performs validation,
authorization, approval and execution. The requirement expires when a tool result follows, so later replies can finish
or report a concrete blocker. It never adds rounds or overrides Stop. Unsupported final-only/ended-turn claims use this
same correction, and historical control refusals are excluded from replay using shared patterns rather than becoming
new runtime instructions. Other providers retain their normal tool-choice behavior.

Fresh-evidence requests receive an additional provenance check. Displayed tool-call receipt IDs must belong to the
current user request, including its approval continuation. An explicitly requested number of fresh reads/receipts must
be supported by that many distinct successful, non-dangerous read-only requests. The same tool with the same canonical
arguments counts once. Older/fabricated IDs and repeated or failed reads cannot establish fresh progress. A freshness
correction may renew only after a new distinct successful read, within the same absolute round limit; ordinary interface
deferrals still receive one correction. If no progress or budget remains, the controller reports incomplete fresh
evidence instead of publishing the unsupported completion draft. This checks receipt provenance and explicit read
quantity, not the truth of every interpretation or the completion of a broader goal. User Stop/plan-only/prohibited
fresh-read instructions remain excluded from correction.

### Historical inspection continuation trials

Earlier trials exercised named next-read-only checks and explicit "should have called" admissions after a preliminary
read. Those cases now share the single continuation policy described above. An earlier live retest was interrupted by
a development backend reload; it is not evidence of a passed recovery. The original trial history remains in the
capability trial log. Keep backend source stable during a live continuation test.

### Historical control records and reviewed tool requests

Reserved `turn-stop:` system notes remain in the database/UI and are read by turn-specific enforcement. They are
excluded from model history, together with the runtime's matching cancelled assistant acknowledgement: an old control
notice is not an instruction to cancel a later user request. Completed tool receipts remain available. Harness guidance
also distinguishes old assistant prose from runtime-enforced current-turn Stop. Each direct provider transcript ends
its historical records with the active turn and latest user-message identity; runtime Stop checks fence every dispatch.
Historical assistant control refusals carrying a turn identity are also excluded from replay when they claim that turn
was stopped or interrupted; their stored records and actual tool receipts remain intact. The CLI adapter places the
runtime notice after its tool catalog, where the immediate turn contract is rendered. API requests retain the system
notice in their normal message list. This is prompt scoping, not authorization to resume a stopped turn.
The CLI tail also quotes the exact latest user request as user-priority data. Message IDs alone cannot identify it in
the CLI's flattened transcript. The quoted request remains subject to all system instructions, tools and approvals,
and its bytes are included in request budgeting. Only system notices are moved; a tool named `current_assistant_turn`
keeps its normal call/result pair.
A draft falsely claiming this/current turn is stopped can use the same single correction only when the latest request
does not ask to stop/pause/cancel and all attempts so far were reads. Stop is checked again before correction. A regression uses a real persisted Stop
marker and cancelled acknowledgement, verifies a new request can execute its read-only tool, confirms both control
messages are absent from model prompts, and retains their stored records. A live new turn subsequently called get_goal rather than
replying "Stopped as requested"; the old notice was a plausible contributor to the earlier response, not a proven sole
cause of model behavior.

Model-facing descriptions for approval-gated tools now explicitly state that a direct-chat tool request submits concrete
arguments for review and is not execution. This matches the existing dispatcher, which returns a persisted approval
request before execution. Stored tool descriptions/security flags are unchanged; channel, ownership and policy checks
remain required. A regression requests a goal change and verifies an approval record exists while the goal remains
unchanged. This clarification addresses a live reply that treated preparing review as silently mutating the goal. It
does not waive consent or assume any review is approved.

### Criterion-scoped evidence bookkeeping

Goal evaluation recognizes `criterion_refs` alongside legacy `criterion_id`,
`success_criterion_id`, `satisfies_criterion_id`, `satisfies`, and `criteria_ids`. An explicitly referenced record is
scoped to those criteria; its kind/type cannot also satisfy unrelated criteria. Kind-only records retain the legacy
matching behavior. Malformed non-scalar references are ignored without crashing evaluation. Matching is bookkeeping, not
independent verification of the evidence's truth or completeness: source/tool/runtime readback remains necessary before
a completion claim. A synthetic Persona trial linked to capability_assessment does not satisfy personal Persona setup,
authenticated browser reuse or durable goal pursuit.

At the reconciliation checkpoint, the Agency goal had 14 criteria and three evidence records. The reviewed update changed only objective
and success_criteria; database comparison confirmed preservation of the original six criteria, all evidence, owner,
constraints, planning status and metadata/history. All eight appended criteria were unverified at that checkpoint. A non-persisted
evaluation of the then-current SQL records matched four original criteria and reported missing evidence for ten criteria;
overall sufficient was false. The 36-test goal evidence/API/execution-control/startup suite passed. Subsequent bounded
trials and current verification limits are recorded in the capability trial log.

### Agent-authored helpers must not restart the harness

A live Operator assessment was interrupted by edits to a temporary recovery helper and another temporary review helper
(both since removed), despite --reload-dir targeting application code. WatchFiles also watches cwd. The Docker/Windows
development launcher now excludes existing non-application top-level directories and helper Python files. Generated
packages and integration packages retain their separate loader lifecycle. Five launcher tests pass, including actual
worker identity before/after a helper edit and an application edit. The idle backend was restarted once after checking
no active executions/Operators and completed/stopped chat states. Its supervisor arguments now include scripts, tests,
generated_tools and other non-application trees. Real application edits still reload and may interrupt an active
request; durable interrupted-running-turn recovery remains a separate gap.

## Local Windows apps and reviewed repairs

The paired Windows companion and owner setup page are documented in
[Local access and verified workflow improvement](local-access-and-improvement.md). The companion is separate from
managed MCP and desktop Chrome. Workflow learning now continues when optional memory consent blocks a lesson, and
distinct targeted task changes no longer collapse into one pending approval. Live personal-app access and Chrome pairing
still require human selection; a pending reviewed repair does not establish successful post-change execution.

### Explicit workflow definitions preserve tool grants

A complete `propose_workflow_create` definition establishes the proposed tool grants, including intentional empty task
grants when the assigned agent carries the tool. The backend does not expand these through keyword tool planning. This
avoids treating prohibitions such as “do not write files or connect accounts” as capability requests. Natural-language
workflow building still plans tools. Validation, reference repair and review continue; always inspect the final payload
because model-driven repairs are a separate path. The live rejected synthetic trial and regression rationale are
recorded in `main-agent-capability-trials.md`.

### Post-approval setup receipts and continued inspection

Approval acceptance and mutation persistence are separate facts. After a successful workflow, tool or agent mutation,
the conversation records a compact backend receipt containing resource identity, revision and approval ID. The resumed
model receives it as a system note; it contains no definition text or credentials and confirms saving only, not
execution, activation or goal completion. A failed save does not produce a persisted receipt. Generic equipped-tool
operations keep their own retained results. This improves grounding but does not guarantee a language model never
contradicts evidence.

A newly created main-agent workflow proposal includes `visible_to_main_agent: true` when neither visibility key is
supplied, before human review. This lets the agent inspect approved setup. Explicit visibility choices and policy
denials remain effective; existing workflows are not retrofitted, and edit permission is not granted. Visibility changes
must be reviewed in the actual proposed payload.

### Read-only generated-tool verification across agents

`agency.tool.workspace.verify` (`inspect_generated_tool_verification`) is a registered, read-only, agent-assignable
system tool shared by the conversation harness and workflow adapter. Supply a generated `tool_id` and an owned test
`goal_id`. The caller identity comes from the conversation or persisted execution, not model arguments. The tool reads
only that owner's goal-linked test executions and registered package hashes; it does not import/run package code, expose
case inputs/outputs, grant tools or change state.

`agency.tool.workspace.test` now retains a complete batch record alongside each case. Inspection cross-checks every
member, case index, output-schema/assertion pass, completed execution status, source snapshot and execution-relevant
contract fingerprint (implementation, schemas, permissions and registered source files). A changed source/contract,
incomplete or failed batch, foreign goal, or old individual-case-only records do not verify a current complete batch.
Historical records remain available; retest them through the reviewed test tool to obtain batch evidence. Passing proves
only the supplied cases and output schema. External dependencies/data are not pinned, and general correctness/safety
remain unproven.

The test deadline is now one shared budget for the entire batch, as documented in the tool schema, instead of restarting
the full allowance per case. Stop/deadline cannot undo side effects or terminate a synchronous Python thread.
Registration, case testing, inspection and reviewed tool assignment remain separate steps. Reviewed agent and workflow
proposals now enforce the assignment evidence gates described below. Automatic main-agent adoption and coverage of every
alternate mutation entry point remain incomplete.

### Tested generated-capability adoption

`propose_agent_update`, `propose_workflow_create` and `propose_workflow_update` accept `tool_test_goal_id`. New
generated Python grants require a complete passing batch in that authenticated owner's test goal for the current
registered source and contract. The check runs before proposal creation and again before approval
acceptance/application. Tests do not replace human review or execution permissions.

Workflow checks compare each task/agent recipient, so moving an existing workflow tool to a new agent is a new grant.
Changed embedded generated definitions must match the tested registered contract; an inline definition cannot bypass
registration/testing. The proposal retains its originally new generated IDs so a concurrent edit cannot make approval
skip their evidence check. Workflow-local agent requests pass their test goal into the same workflow review path,
retaining existing owner, policy, source-execution Stop and conditional-write checks.

Existing grants remain editable/removable without retroactively demanding new evidence. Unchanged ordinary tools retain
their current policy. Historical per-case tests alone need a reviewed batch retest before new adoption. A test goal can
be completed; its owned retained evidence can still be read without restarting the goal. These gates protect reviewed
adoption. The later runtime-evidence and revision-pinning sections describe checks added to execution after this trial.
Automatic adoption, all mutation entry-point parity and the live end-to-end growth journey remain unfinished.

### Stop before approving a canonical agent update

Workflow agents can propose updates to canonical agents through the shared tool registry. Approval now rechecks the
originating execution and goal before accepting or applying the update, matching the workflow-local agent path. If the
source is stopped, paused, missing, no longer owned, or its goal no longer permits continuation, the pending proposal
cannot apply; a fresh proposal is required. This prevents a delayed review from changing an agent after the user stopped
the originating work. It does not undo changes already applied or claim physical termination of a running process.

Workflow inline contract replacement is also checked when the recipient keeps the same tool ID: a generated
implementation cannot avoid the adoption gate by changing its target to an ordinary implementation. The comparison
consults the previous inline definition and registered definition as well as the proposed target. A differing contract
must be published and tested through review before it can be equipped.

The canonical update validator repeats its continuation check after asynchronous evidence/repository reads, so a Stop
observed during those checks prevents review acceptance. Stop and the eventual database commit are not one transaction;
this check does not establish atomic cancellation against a concurrent commit.

### Shared workflow proposal tools for workflow agents

`agency.workflow.propose-create` and `agency.workflow.propose-update` are equippable by workflow agents as well as
the main agent. The workflow adapter now bridges them to the same reviewed conversation service; it previously returned
`requires_conversation_context` even when equipped. An equipped agent can inherit `conversation_id` from its saved
execution's trigger/metadata or supply an existing chat owned by the execution owner. The source workflow's requesting
agent must carry the specific proposal tool. Caller-supplied actor identity cannot select another owner's chat.
Archived/blocked chats and stopped, paused, completed or foreign executions cannot initiate review. Linked goals must
remain owned and runnable.

For example, an equipped workflow agent can call:

```json
{
  "conversation_id": "owner-approval-chat",
  "goal": "Draft a workflow that reviews fictional notes and returns a review draft."
}
```

Use the create tool for that request; use the update tool with `workflow_id` for a visible, mutable workflow the
approval chat is permitted to edit. Natural-language drafting and complete workflow payloads use the same builder/repair
and generated-capability evidence checks as the main agent. No editing policy is enabled as a side effect. The originating
message identifies an automated assistant request, rather than fabricating a human instruction.

Drafting/repair may take time. Before review is persisted, the service rechecks the saved source execution and goal and
writes source provenance into the initial approval record. The ordinary owner review remains required. Approval rechecks
source continuation after asynchronous preflight and before workflow application, so a stopped source or paused goal
cannot authorize a delayed workflow change. A completed source may leave an already prepared proposal for review,
consistent with the existing approval continuation rules; it cannot initiate a new proposal.

These checks do not atomically couple Stop to the eventual workflow database commit, undo earlier changes, or terminate
physical processes. The direct standalone CLI/API proposal path still requires conversation approval context; this
addition covers the equipped workflow adapter. Model-driven workflow/Operator use and live main agent verification remain
pending.

### Responsive shell commands and owned process cleanup

The equippable `agency.command.run` shell executor now advertises an asynchronous registry path. Main agent chat tool calls,
shared workflow agents and native tool trials use that registry, so waiting for a shell command no longer blocks the
agent event loop. Command policy, required approval/sandbox flags, allowed working directories, timeout bounds, output
formatting and binary-output handling remain enforced. The explicit synchronous compatibility entry point used by
standalone contract/CLI calls remains synchronous and does not receive chat Stop signals.

The asynchronous path starts an owned POSIX session group or hidden Windows process group. Cancellation and response
timeout attempt bounded cleanup of the owned group/tree; POSIX uses the session group and native Windows uses
`taskkill /PID <owned-pid> /T /F`. It does not terminate by process name. The standard-library helper lives in
`app/tools/process_control.py` so other command adapters can reuse it without importing the complete Agency application.
Cancellation while spawning recovers the process handle before cleanup. Repeated cancellation signals cannot abandon the
cleanup await.

For a persisted workflow/tool-test execution, the executor checks source state before launch, polls every quarter second
during the command, and checks again before returning output. Stopped/paused executions and paused, terminal, missing or
foreign linked goals terminate the current command and prevent late success. Conversation calls carry synthetic
execution IDs; the existing durable turn watcher cancels their command coroutine. Missing workflow sources fail before
spawn. These internal checks supplement the normal calling runtime's ownership, assignment and approval enforcement.

Verification includes real Linux parent/child commands through the registry and the conversation Stop service,
cancellation during process launch, repeated Stop, execution cancellation, goal pause, timeout, partial output and
absence of a delayed child file write. A native Windows smoke test exercised the same process-tree helper against real
parent/child Python processes and verified child exit and absence of the delayed write. That native test validates
cleanup, not the complete Windows Agency server or browser UI.

Limits remain: detached/reparented processes may escape group/tree ownership, completed external effects are not undone,
and a hard backend kill cannot run coroutine cleanup. No startup orphan recovery is added here. Successful commands that
deliberately leave background work after returning need a separately managed lifecycle. Generated Python threads,
standalone synchronous calls and every other subprocess-based integration are not covered by this shell path. The UI's
saved Stop marker still acknowledges a durable fence, not a general proof that every physical activity has stopped.

### Inspect whether a saved goal has an automation path

The existing equippable `agency.goal.get` tool accepts `include_automation: true`. The main agent and equipped workflow agents
receive the same owner-scoped `automation` snapshot through the shared handler and contract runtime. This addresses the
gap between a saved goal/plan and an actual configured pursuit path. Example:

```json
{
  "goal_id": "owned-goal-id",
  "include_automation": true
}
```

The optional inspection reads reciprocally linked executions (`execution.goal_id` and owner must match), including owned
runs omitted from the goal's stored ID list. It excludes stale/foreign links from the automation snapshot and exposes
identifiers/statuses rather than run inputs or outputs. It lists owned Operators linked to the goal, their enabled
triggers, evaluation-only mode, fixed dispatch grant validity, remaining automatic run budget, and uncertain running
evaluations/preparing dispatches. A changed fixed plan cannot reuse an earlier reviewed activation grant. Timed
configuration requires the workflow scheduler setting; event configuration does not establish an external source
connection.

A saved ready plan alone is `automation_not_configured`. A paused/terminal goal is `stopped_or_terminal`; waiting goals
require user input/review. Nonterminal execution records require inspection before creating duplicate work. Uncertain
Operator work is reported for inspection and must not be replayed. An active Operator with a matching reviewed fixed
dispatch plan and trigger can be `operator_configured`; this is configuration evidence only.
`background_activity_verified` and `completion_verified` remain false. Stored `running` status is not a confirmed live
handle, and activation configuration does not prove a trigger fired or a workflow executed.

The tool never plans, activates, dispatches, resumes or changes the goal. Preparation uses the existing
workflow/Operator tools and required owner review. Ordinary goal-get output remains unchanged unless requested. The
optional snapshot requires exact goal ownership even through the standalone contract runtime. Results include aggregate
counts with at most 50 execution records and 50 Operators and an explicit truncation flag. Runtime resource/provider
health, remote signal ingestion, atomic cross-repository snapshots, worker liveness and successful task completion
require separate evidence.

### One reviewed complete Operator draft

`prepare_operator` (`agency.operator.prepare`) `action=create` now accepts `goal_ids` and `triggers` alongside the
existing standing order, resource bindings and policy dictionaries. The main agent or an equipped workflow agent can prepare the
entire inactive setup in one tool request rather than creating a bare draft and separately asking the human to approve
each goal link and trigger. The normal tool approval reviews the complete payload. Example fictional setup:

```json
{
  "action": "create",
  "workspace_id": "personal",
  "payload": {
    "name": "Fictional note review",
    "purpose": "Review only supplied fictional notes",
    "default_model_profile_id": "selected-model-id",
    "standing_order": {
      "instructions": "Review only supplied fictional notes; return a draft"
    },
    "resource_bindings": [
      {
        "resource_type": "workflow",
        "resource_id": "reviewed-workflow-id",
        "role": "review"
      }
    ],
    "goal_ids": [
      "owned-goal-id"
    ],
    "triggers": [
      {
        "trigger_type": "event",
        "metadata": {
          "event_type": "fictional_notes"
        }
      }
    ],
    "autonomy_policy": {
      "auto_dispatch_workflow": true,
      "workflow_dispatch": {
        "workflow_id": "reviewed-workflow-id",
        "goal_id": "owned-goal-id",
        "input": {
          "notes": "fictional"
        },
        "max_runs": 1
      }
    }
  }
}
```

The preview validates all bindings, owned goal links and trigger configuration before requesting review. Approval's
create path validates again before one aggregate repository write. Goal IDs must be distinct and nonempty. Trigger
identity/firing fields remain server-owned, required trigger parameters are validated, expired one-shot times and
duplicate trigger configurations are rejected. The standalone create-trigger action uses the same validation helper. A
malformed/foreign link or trigger prevents the entire draft from being created. The draft does not resume goals, grant
automatic dispatch, calculate a timer deadline, or start work.

After draft approval, inspect Operator readiness and review `activate_event` or `activate_timed`, including the exact
fixed `workflow_dispatch` plan where automatic dispatch is requested. Activation retains the existing owned/runnable
goal, resource, scheduler and approval checks. A paused goal may be linked in a draft but activation remains blocked
until the user explicitly resumes it. Event configuration does not subscribe to an external account. The draft's
triggers have no `next_fire_at` until timed activation; an enabled draft trigger is configuration, not a scheduled job.

Backend tests exercise the actual chat review/application boundary and SQL aggregate readback, without running a model
follow-up. They do not establish that a live main agent setup conversation or Operator timer completed this journey.
Cross-repository ownership/Stop changes are not one transaction with the final draft commit; activation rechecks control
before work is allowed.

### Operator execution boundary verification

`tests/test_operator_runtime_journey.py` connects actual chat review/application to timed activation, the Operator
scheduler and model decision, fixed-plan dispatch, execution creation, native workflow execution and an equipped echo
tool. A second case holds the workflow model, invokes the shared Operator Stop tool and checks cancellation of the owned
goal/run without a tool call or duplicate execution. Only the model is synthetic; dispatch and runtime controls are not
mocked. The fixture advances the scheduler clock instead of waiting for wall time, uses in-memory repositories, and
disables auxiliary browser cleanup because it creates no browser session.

This proves those backend boundaries work together for a one-shot fictional trial. It does not prove a running
background scheduler service, SQL recovery across this entire journey, a live main agent model choosing the setup tools,
generated-tool execution, external accounts or browser pairing. Those remain separate live verification gates.
Successful execution also leaves the goal incomplete pending criterion evidence.

### Shared paired desktop tools

`agency.connector.desktop_browser` and `agency.connector.desktop_apps` now route through `app/services/desktop_tools.py`
from both main chat and the workflow tool executor. These were already registered as agent-assignable, but workflow
dispatch previously fell through to an unsupported API-runtime route. The bridge resolves workflow identity from the
persisted execution rather than an actor hint, verifies the matching workflow and owned runnable goal, and polls source
permission while waiting for a local command result. Stop remains available to an owned stopped source. Chat coroutine
cancellation, source Stop/pause and inspection failures latch the owner's bridge off and clear pending review. Only
human pairing can restore control.

Existing extension origin permissions, companion application selection, local mutation approval and single-process
pairing limits remain. The stop latch covers the owner's paired connection, so it can also interrupt another pending use
of that same connection. An action already applied on the host cannot be undone. This does not add unattended pairing,
inherit Codex's Chrome access, prove live tab/window operation or provide a rendered in-app browser view. Runtime tool
assignment/approval checks still apply before this dispatcher.

### Fresh authorization before local execution

Paired clients now call the token-scoped `/authorize` endpoint with the pending command ID before execution. The shared
broker accepts only a delivered, unexpired, unfinished command in that owner's active pairing. Poll delivery is not
permission that survives server Stop. A local approval after server revocation is rejected even before the next client
poll, and connection failures do not execute the action. Chrome repeats the check before navigation/script dispatch and
checks the captured review URL against the current tab; a different page on the same allowed origin requires a new
read/review. The Windows companion uses `Client.perform_command` for authorization, execution and result reporting;
rejection reports a result without executing. Exact POST routes for browser and companion pairing tokens remain isolated
from account-authenticated APIs.

Reload the unpacked Agency Chrome extension and restart the Windows companion to load updated client code; updating only
the server does not replace already-loaded clients. Re-pair only through the existing human flow if the connection is
stopped. Tests exercise the real broker/router and companion command client plus the extension in a mocked Chrome
environment. They do not prove live Chrome/Windows execution. The server check and OS/browser action cannot be one
atomic transaction: Stop arriving after the final check may not prevent an action already dispatched. URL binding also
does not prove unchanged DOM contents at the same URL. Inspect results before retrying an uncertain action.

### Shared connector setup and inspection

All registered `agency.system.connector` tools now share owner-scoped handlers between main chat and equipped workflow
agents: capabilities, installation/credential discovery, credential resolution/history/health, setup, onboarding and
desktop connections. Main chat resolves its conversation owner. Workflow calls resolve the matching persisted execution
owner and require a runnable source/owned goal; model-provided actor hints cannot select another account. The shared
dispatcher calls the same credential-summary/redaction and setup services, without creating a fake conversation or user
message. Desktop calls retain continuous pending-command Stop checks.

Setup remains an approval-required tool and creates a pending installation/setup link, not provider consent or a
connected account. Credential health tests may contact the selected provider and retain their existing service checks.
These source checks are preflight, not a transaction spanning a provider request or setup commit: a Stop cannot undo a
request already submitted. This change does not provide personal Chrome screenshots; managed browser viewing and desktop
text/element observations remain distinct capabilities.

### Personal Chrome snapshot viewer

Local Access now has a human-facing snapshot viewer: list allowed tabs, select one, request a screenshot, then select
that tab in Chrome and approve in the Agency extension popup. The extension adds `activeTab` (version 0.2.0), using
temporary access from user invocation instead of persistent `<all_urls>` access. See
Chrome's [activeTab permission](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab)
and [captureVisibleTab API](https://developer.chrome.com/docs/extensions/reference/api/tabs#method-captureVisibleTab).
Reload the updated extension before pairing. Existing exact-origin selection and local review remain required; incognito
and unapproved sites remain excluded. No tab is automatically activated or opened for a capture.

`desktop_browser` exposes the same `screenshot` action to main chat and equipped workflows, requiring an observed tab
ID. Chrome verifies the reviewed URL and selected tab before/after viewport capture, and performs fresh server
authorization checks. The broker validates bounded JPEG data, stores only the latest capture per pairing in process
memory, and returns a private snapshot link/metadata instead of pixels in tool output/history. The authenticated
backend/BFF image route uses no-store/nosniff headers. A capture expires in two minutes, is evicted by the next capture,
and is revoked on Stop, replacement pairing or restart. Expiry is checked on access/pruning and scheduled for removal on
the backend event loop. The frontend uses an authenticated image directly, bypassing the public image optimizer, and
clears observation state across connection changes. No capture is retried automatically.

Capture alone remains a human preview: `image_supplied_to_model` is false in the capture result. Optional, separately
approved snapshot analysis is described below. A continuous live stream, robust DOM identity binding and live Chrome
verification remain separate work. Chrome capture is window-active rather than atomically pinned to a tab: before/after
checks discard observed switches, but cannot prove no transient switch-and-return occurred during capture. Do not
interpret a snapshot as current page state for a later action.

### Reviewed snapshot analysis

Two equippable connector tools extend the existing signed-in Chrome path to image analysis.
`agency.connector.desktop_vision.inspect` checks a current owned snapshot and a selected `supports_vision` model
profile. It returns the private preview link, source URL, resolved model destination origin and a fingerprint of the
image/model settings/endpoint. It sends no pixels and does not test provider health. Review the page image and
destination before using `agency.connector.desktop_vision.analyze`, whose arguments include the fingerprint, destination
and question and whose runtime policy requires approval.

Analysis rechecks snapshot ownership, expiry, Stop and the reviewed model settings before sending. Only the
OpenAI-compatible API adapter and Azure API-key adapter are supported: their message serializers retain image blocks.
Text/CLI adapters and Azure OAuth profiles are rejected; OAuth refresh can replace the reviewed SDK client and its retry
settings. Model fallback is disabled. A profile declaring vision support does not prove that its remote model
understands images; live provider verification remains required.

The request uses transient JPEG image blocks, low image detail, a question of at most 2,000 characters, at most 1,024
output tokens, a 30-second SDK timeout and no SDK retry. Pixels are excluded from tool arguments/results and
conversation tool history; this is not a guarantee about provider retention or independently enabled HTTP logging. Text
analysis, selected model/destination, snapshot digest and whitelisted numeric usage are returned. Usage is not yet fully
integrated into nested LLM billing/event accounting. An analysis never verifies goal completion or authorizes a
subsequent browser action; page content is untrusted.

Main chat and equipped workflow agents use the same owner-scoped connector dispatcher. Workflow calls require a matching
active persisted execution and runnable owned goal, then recheck permission while waiting. Stop/capture expiry discards
late responses. A submitted provider request cannot be undone: the synchronous SDK worker may finish after local
cancellation, bounded by its request timeout. Unknown outcomes are not automatically replayed. The review fingerprint
proves freshness, not human permission; approval remains the existing chat/workflow runtime's responsibility.

To use this path, reuse the user's existing Chrome profile, reload Agency's updated extension if needed, pair it through
Local Access, allow only the selected sites, and capture a reviewed observed tab. Do not launch a replacement
login/profile or silently export browser credentials. The snapshot viewer uses the existing authenticated Agency tab.
Extension pairing/site permission and image-transfer approval remain explicit user controls.

### Local access discovery in agent chat

`list_connector_capabilities` now includes `local_access`: the authenticated owner's Chrome/Windows connection state,
the Local Access setup path and up to 50 declared vision model candidates. This is shared with equipped workflow agents
through the existing owner-scoped connector dispatcher. Discovery reads configuration only: it never pairs a browser,
issues browser commands, resolves an SDK client, refreshes credentials or calls a provider. Missing model-catalog access
is reported as unavailable rather than as proof that no models exist. Secret references, OAuth tokens, profile
parameters and endpoint credentials are excluded.

A connected heartbeat does not establish site permission, visible tabs or a working viewer. Inspect allowed tabs next.
Candidate model routing does not establish a working vision adapter or model: snapshot inspection and approved analysis
retain their own gates. Main-agent guidance now describes discovery → observed existing tab → locally reviewed capture →
image/destination inspection → approved analysis. It requires the observed tab ID for navigation to reuse a signed-in
tab, preserves the human Stop latch and rejects replacement-browser or credential-extraction workarounds. Normal tool
grants and approval policies still apply; this guidance does not equip another workflow agent automatically.

The backend synthetic journey exercises actual conversation tool dispatch, capability and image inspection, pending
approval and image execution through the compatible API adapter with a mocked provider. No image is sent before
approval; image blocks reach the mocked transport after approval, while raw pixels stay out of the main agent's tool
transcript. This does not establish live Chrome pairing, provider availability or image understanding.

### Native workflow connector execution and equipment boundary

The native workflow runtime now resolves Agency's registered connector control-plane definitions as canonical, alongside
other built-ins. Agents may reference their tool IDs without embedding definitions, and an old embedded/catalog copy
cannot remove the current image-transfer approval requirement. Ordinary custom tools retain normal workflow/catalog
resolution. These owner-scoped Agency tools inspect or configure connections and select credentials inside the shared
handler; they no longer require an unrelated externally injected connector binding before they can list connections,
pair a browser or analyze a reviewed snapshot. Ordinary external connector operations still require their exact
credential binding.

Native agent tool execution now checks the same effective equipment used for tool advertisement: nonempty task tool IDs
take precedence, otherwise the agent's tool IDs apply. A model naming an unadvertised canonical/catalog tool is rejected
before graph retrieval, approval or dispatch. Persisted tool-call continuations pass through the same check on resume.
Tool discovery is not permission; adding canonical definitions does not equip every agent. Existing workflows that
relied on a model guessing an unassigned tool must equip it through the normal reviewed workflow/agent setup path.

The synthetic workflow journey uses a real equipped agent, native execution engine, durable approval store, connector
dispatcher and image adapter with a mocked provider transport. It stops at pending approval without sending an image,
recreates the engine, approves through a fresh approval manager, resumes the persisted continuation and completes with
one image request and one tool-completion event. Native tool tests also cover stopped source execution after approval
and stale workflow copies attempting to drop approval. Another full agent test rejects an unequipped image call before
any approval/request. The in-memory durable store survives engine recreation only; SQL restart recovery and a live
Chrome/provider journey are separate verification requirements. Human review is simulated only for synthetic fixtures.

### Chat recovery without mixing turns or replaying uncertain actions

The chat UI scopes new assistant completions and approval handoffs to their persisted turn identity and conversation. A
late response or review from an older turn does not finish a newer pending turn. Pending activity is also filtered by
the pending turn ID. Approval handoff uses explicit turn metadata, the exact user origin, or a known legacy tool origin;
a newer approval timestamp alone is insufficient. An approval whose legacy origin has not loaded remains unresolved
rather than being guessed to belong to the current request. Legacy assistant rows without turn metadata retain
timeline-based compatibility and cannot establish strong identity for overlapping old turns.

A pending response now says “Waiting for” the main agent. After a manual check finds no completed response, it says the
response is unverified, retains Check/Stop controls and explains that the absence does not prove work stopped. It no
longer diagnoses a restart or recommends repeating the request from missing completion alone. Main-agent guidance
requires retained tool results, mutation/approval receipts and saved execution/resource readbacks before continuing
uncertain work. Stop fences future work while preserving completed actions; already submitted external requests cannot
be undone.

This closes a recovery/reporting gap, not generic hard-crash recovery. Main chat still schedules ordinary asynchronous
turns as process-local tasks; it does not yet have a durable worker claim/lease and safe resume protocol for arbitrary
in-flight tools. Neither age nor a stored state row proves worker liveness. The full harness goal remains incomplete
until those semantics and live journeys are verified.

### Source Stop checks for shared feature setup

Shared Persona, goal and Operator workflow tools now recheck the persisted source execution and its linked goal
immediately before dispatch, including after durable approval resumes. The source must have an owner, belong to the
requested workflow and remain in a runnable status (created, queued or running). A linked goal must still exist, belong
to that owner and be neither paused nor terminal. Cancelled, cancelling, paused, completed or failed sources cannot
continue setup simply because their owner is known. Read/setup calls use the same preflight rule; a stored source record
does not prove a live worker.

Narrowing controls remain available from an owned stopped source: goal Stop/cancel/pause, conversation Stop and Operator
pause/Stop. Their handlers continue to enforce target ownership, and runtime approval requirements are unchanged.
Resume, activation and ordinary setup mutations are not exceptions. This prevents a stopped source from reviving itself
while retaining the ability to contain outstanding work. Source checks are preflight rather than a transaction spanning
an entire external operation; Stop cannot undo an action already submitted.

Tests reproduce rejected setup dispatch across Persona, Operator and goal families for stopped/terminal source states,
validate paused/terminal/missing/foreign source goals, and retain narrowing controls without accepting forged actor
hints or mismatched workflows. A native durable Persona approval test pauses the source goal before approval is applied,
resumes the execution and verifies that no Persona is created and the goal stays paused. This is synthetic backend
verification, not proof of a live signed-in main agent setup journey.

### Generated workspace and trial source fencing

Generated workspace list, verification, testing, scaffold and publication calls from workflows now require an owned
runnable source execution and, when linked, an owned nonpaused, nonterminal goal before opening the workspace service.
This closes a reproduced gap where a cancelled workflow could still scaffold a package. Chat calls retain their existing
identity and approval paths; no new grants or automatic adoption are introduced.

Tool trials check their child execution, test goal, parent execution and the parent's separate goal before executing
authored code, every 250 milliseconds while awaiting it, and before accepting output. Parent Stop or source-goal pause
cancels cooperative async work, records a cancelled trial without output, and prevents the next case from running. An
ownerless parent cannot be borrowed by a direct trial caller. This keeps a stopped tool-building workflow from producing
passing adoption evidence after its authority is withdrawn.

These are preflight and cooperative checks, not an atomic transaction across filesystem/registry commits or external
effects. Stop cannot undo a submitted action or physically terminate a synchronous Python worker thread. A dedicated
thread test verifies that Stop returns while the thread remains running and its eventual result is discarded; it does
not claim the thread was killed. Trial creation may leave a cancelled audit record for an invalid source, but authored
code is not dispatched. General process-crash recovery remains separate.

Validation: 42 selected generated-case, shared-setup and tool-registry API tests passed together. Two additional focused
tests passed for the final ownerless-parent check and synchronous-thread late-result discard. These synthetic backend
results do not prove a live main agent tool-building or Chrome journey.

### Runtime evidence for generated tools

The composed ToolRegistry now rechecks generated tools before Python dispatch for both Agency chat and native workflows.
The dispatched definition must match the current registered source/contract fingerprint, and ordinary use requires a
complete passing case batch owned by the caller for that fingerprint. A republished source or changed security/schema
contract cannot reuse historical passing assertions. Workflow identity comes from the matching persisted source
execution; conflicting actor hints are rejected and stopped sources or paused source goals cannot initiate calls.

The test path is separate: an exact persisted running ToolService trial for this tool and source may execute before
passing evidence exists. A caller-supplied test label or execution-ID prefix is insufficient. ToolService retains its
continuous Stop/deadline checks. Missing application evidence context fails closed. The low-level Python executor still
independently validates source bytes and versioned relative imports; direct executor unit tests exercise that loader,
not the composed authorization boundary.

This check does not grant equipment, bypass human approval or sandbox authored Python. Existing generated grants without
owned complete passing evidence now require reviewed case tests before composed runtime use. Historical completed test
goals can supply evidence for unchanged code; their lifecycle is not permission to start new tests. Evidence inspection
currently traverses stored goals and reads executions only for owned goals, so large installations may need an indexed
receipt lookup. No mutable registry verification flag is written.

Limits: this is a dispatch preflight, not an atomic transaction spanning registry changes, source files and side
effects. Passing supplied cases is not general correctness. The same registered ID can be republished and retested;
reviewed generated assignments now retain per-recipient revision pins as described below. Generated execution approvals
also retain their reviewed revision. This gate blocks untested upgrades and stale definitions, but does not claim that
complete revision-pinning feature or live main agent verification.

Validation: all 56 selected generated-case, generated-source-version, tool-registry API and shared-feature-setup tests
passed in the final combined run. Eight new runtime cases cover missing/foreign proof, stale and republished
definitions, source Stop/owner checks, concurrent contract mismatch, misleading test markers, missing composition
context and an equipped native-agent journey. The initial focused bypass test failed before the fix. An intermediate run
of the additional cases found a fixture missing explicit workflow_id=None; correcting that fixture required no runtime
relaxation. No live model, signed-in Chrome action or personal import is proved by these tests.

### Generated execution approvals retain the reviewed revision

Chat tool-execution reviews now save the generated tool's source/contract fingerprint. Acceptance checks it before
marking the review approved, and dispatch checks it again before any tool handler or registry call. Changing code,
schema or security settings requires fresh review even if the replacement passed its own case tests. Replacing a
reviewed generated tool with an ordinary implementation is also rejected. Legacy generated reviews without a fingerprint
require fresh review; ordinary tool approvals retain their existing behavior.

Native workflow tool approvals retain the same digest in durable request and continuation metadata. The durable approval
manager compares the revision as well as the invocation's arguments, then checks the human-facing saved review row
before consuming the decision. A changed continuation cannot relabel an older review as approval of new code. Native
tool dispatch checks the pending reviewed revision even if a replacement definition removes its approval requirement. A
stale native continuation fails before execution and requires a fresh reviewed run; the old review remains historical
rather than silently authorizing new code.

No source text, case input/output or credentials are added to approval metadata: only the digest is stored. Current
owned case evidence, equipment, normal approval and source Stop checks remain separate requirements. These are preflight
checks, not an atomic registry/filesystem/external-action transaction. Reviewed generated equipment now retains
per-recipient version pins as described below; legacy grants require reviewed migration. Ordinary non-generated
approvals are not revision-pinned, and generic worker crash recovery remains separate.

Validation: the combined generated-case/source-version, registry API, shared setup, approval manager, native execution
and desktop vision suite passed all 143 tests. After strengthening the saved-review-row check, all eleven focused
approval-manager/ordinary-target substitution checks and three native generated-approval reruns passed. The SQL case
closes and reopens a file-backed SQLite connection: an old approved revision cannot satisfy new code, while the newly
reviewed revision is consumable after another reopen. This proves database persistence across connection reopening, not
process-crash recovery or a live main agent/browser journey. The first chat replacement test failed before the fix; an
intermediate focused run exposed only a fixture using payload instead of the actual request_payload key, which was
corrected without relaxing runtime checks. Scoped whitespace checks passed.

### Reviewed generated assignments and native direct tool nodes

Generated assignments now retain source/contract digests in recipient metadata.generated_tool_grants. Canonical
Main/agent proposals, workflow agents, explicit task tool lists and direct tool nodes use the same normalization and
evidence checks. The server discards proposed grant metadata and derives new pins from owned complete passing case
evidence; unrelated edits preserve existing pins. Acceptance and application compare the exact reviewed pin with the
registered revision rather than silently refreshing it. Removed assignments lose their pins.

Main chat passes its actual acting agent to shared dispatch, which loads that saved agent's pins and tool IDs. Native
workflow dispatch uses the execution snapshot's actual recipient: an explicit task tool list takes precedence, otherwise
the agent, otherwise the direct tool node. A task cannot borrow an agent's freshly reviewed version. This retains
independent workflow grants while allowing the same registered capability to be equipped by Main, workflow agents and
Operators' workflows.

To refresh an existing generated ID or migrate an old unpinned grant, run approved representative cases, inspect
verification and propose an agent/workflow update with tool_test_goal_id. For canonical agents, add_tool_ids may contain
the existing ID: the new reviewed pin makes it a real update. Workflow refreshes must also supply the matching current
inline tool definition when one is embedded. New tests do not themselves refresh equipment. Legacy generated grants
remain removable/editable, but normal scoped runtime use is blocked until reviewed migration. No bulk migration or live
assignment was applied here. Low-level owner-scoped diagnostic calls without an agent/workflow recipient are distinct
from equipped agent execution; they retain the current owned evidence gate and are not equipment grants.

A real direct-node test exposed a separate native-engine gap: tool nodes were skipped and the run could report completed
without invoking them. Native tool nodes now execute their fixed config.arguments object through ToolExecutor and
ToolRegistry, with ordinary input validation, approval and generated version/evidence checks. They checkpoint actual
outputs, participate in routing/outcome/terminal-node tracking, and skip already completed nodes during durable approval
resume. Non-object arguments or a missing tool_id fail explicitly. This change does not add dynamic input-binding
expressions or claim support for every other graph node type.

Direct nodes check source execution/goal before dispatch, while waiting and before accepting output. Stop, goal pause
and the workflow's remaining runtime budget cancel cooperative work and reject late output. Synchronous Python threads
and already submitted external effects cannot be undone or physically terminated by these checks. Existing native
workflows with configured tool nodes will now execute those nodes rather than skip them; normal reviews and equipment
boundaries remain required. A read-only audit of this owner's saved native workflow catalog found no tool-node
workflows, and no live workflow was started for this change.

Validation: all 159 selected generated, assignment, workflow-agent proposal, approval, native engine, browser-vision,
registry API and setup regressions passed. After the direct-node preflight refinement, five focused node cases passed
for actual output/version enforcement, Stop, goal pause, deadline and approval resume without replaying a completed
node. Six final checks passed for real agent review/refresh through SQL followed by connection reopen, exact configured
node arguments, and four ordinary main-chat tool/approval/agent-update journeys. The initial saved-agent regression
failed before the fix; an intermediate node test exposed the skipped-node behavior and was strengthened to assert output
and a completion event. These synthetic checks do not prove live model selection, a live Chrome/main agent journey,
process-crash recovery or completion of the full feature audit.

### Native agent nodes and trigger routing (2026-10-07)

A synthetic execution of the graph shape used by Main Agent setup exposed a runtime gap: agent nodes were skipped, and
an agent-only workflow returned completed with no agent output or tool invocation. Trigger nodes were also skipped, so
downstream nodes with an incoming trigger edge were unreachable. Both regressions reproduced before implementation.

Native agent nodes now use the existing AgentExecutor/task lifecycle, including model/tool equipment, generated-tool
evidence and version pins, context, structured output, approval, retries, deadlines, checkpoints and cooperative Stop.
An explicit task_id uses the saved TaskDefinition. Without task_id, the engine creates a runtime-only task with stable
ID `agent-node:<node-id>`; it does not change the saved graph or add a persistent task. Its empty tool_ids inherits the
saved workflow agent's exact equipment and revision pins. A conflicting saved task ID is rejected. Agent nodes
participate in terminal tracking and ordinary routing/handoffs.

Standalone node config supports TaskDefinition fields: description, instructions, expected_output, input_schema,
output_schema, human_approval_required, timeout_seconds, max_retries, model_profile_id, max_tokens and approval_policy.
Explicit referenced task contracts take precedence over node config. Tool grants cannot be added through config. For
independently equipped task tools or task-targeted management, use an explicit saved task. Runtime-only IDs are not
saved task-catalog entries.

For a saved task that must produce a tool receipt, use `metadata.required_tool_ids`. Set
`metadata.required_tool_success_statuses` to a mapping of tool IDs to allowed result statuses when the outcome
needs to be checked, such as `{"agency.voice.generate": ["generated"]}` for a spoken artifact. Equip the tool
through the normal task or agent grants. The generated reminder names each required tool and its allowed
statuses. The model sees the tool requirements once, without a second copy in the task input. The runtime
keeps the original task metadata for enforcement. After verification the model can still request another
read, and the reporting step still receives only its declared dependencies. If the agent answers
before attempting any tool and the required tools are equipped, the runtime gives it one chance to call them.
Missing or unsuccessful required receipts cause the task to follow the workflow's existing failure route.
An explicit failure takes precedence over the status list. For example, a receipt with `status: ok`
and `success: false` cannot verify a read or satisfy a required call. The same applies to false
`ok` or `completed_normally` flags. The runtime rejects failure, denial, pending human action and
skipped results even when the task has no status list. A later successful receipt for that tool
can satisfy the requirement. This check neither grants access nor initiates a retry.
For a required terminal result, a recognized file-read fallback that reports a missing source cannot satisfy
the success check on its own. The original command, output, and process exit code remain in its tool receipt.
For a task that passes the full contents of a file to a downstream step, declare
`metadata.required_terminal_read_evidence` with `path_field` and `content_field`. Both name distinct string
properties in the output schema. The task must require `agency.command.run`. The two output values must
come from the same successful, complete `cat` or `Get-Content -LiteralPath` receipt. A directory listing,
an empty or truncated result, or contents from a different file cannot verify the handoff. Recovery can still
use the authorized terminal operations before the final read. Use dependency evidence rules to carry the
verified fields into downstream output.

When the caller selects the exact file, add `"input_path_field": "file"` to that rule and declare
`file` as a string in the task input schema. Pass an absolute path. Agency compares it with the
command's recorded path, using the terminal working directory for relative reads. The output must
carry that full path. Reading a guide or an unrelated file leaves the requirement open. A missing
or relative input cannot verify a result. This is a path check on the recorded command, without
resolving symlinks or changing file permissions. Leave the field out for tasks that can discover
an alternate source, such as a copy in an archive.

A conversation-launched workflow with this failure tells the user that the required input file was missing
and points to Workflow Runs for a retry. The Main Agent can explain the failure in a follow-up using the
saved outcome for that conversation and owner. For a request such as “run the same check again,”
the Main Agent needs a new launch or review receipt on the current turn before reporting progress.
When the conversation identifies one workflow, an explicit rerun can reuse the inputs of its latest
verified launch. Launch order governs the choice when earlier runs complete later. The new review
records which execution supplied its inputs. Delegated work still follows its own approval policy.
For a fresh, explicitly named launch, a unique visible catalog match gives the Main Agent the exact
workflow ID and input fields. The Main Agent supplies the requested values through the existing workflow
capability. Progress reports for the launch require a review or execution receipt for the current turn.

A verified native approval wait releases its worker while the owner decides. Repair checks the saved
wait, review, execution, and invocation before treating a wait as durable. An approved or rejected
decision can resume the existing saved continuation if the decision was recorded before the wait woke.
For a paired voice request, the pending review cue uses the saved parent and child workflow names and
the kind of action. The owner can inspect the full command and its arguments in Workflow Runs.
After an API restart, conversation history and event replay recover missing workflow completion
messages from the saved launch and its owner-scoped execution. A stable message ID keeps concurrent
reads from creating duplicate completion messages.
[SQL restart trial](main-agent-capability-trials.md#recovering-delegated-voice-reviews-after-an-api-restart-2026-12-13)

When a native task declares `depends_on_task_ids`, the model gets those tasks' outputs
in `runtime_context.dependency_outputs`. The same outputs supply the context for its
memory search. The runtime keeps the original receipts for review and validation.
It leaves run-wide tool history out of the downstream prompt and its compaction summary.
For example, a reporting step can use the verified location and source without replaying
the failed lookup, directory listing and guide that helped the reader find them.

The task still receives the workflow input and non-approval wait results. Prior approval
records stay on the execution. To include them in the prompt, declare `wait_resolutions`
in the task input schema's top-level `properties` or `required`. Tasks without declared
dependencies retain the existing run context. Dependency selection controls prompt
context. Review tool grants, shared memory and workflow inputs separately.

Use `metadata.required_dependency_evidence` on a native task when a downstream result must preserve a verified
title, citation, or other value from an earlier task. Declare the source task in `depends_on_task_ids` and the
target fields in the downstream object's `output_schema.properties`. In the workflow proposal tool, provide
the complete workflow definition with these task fields.

```json
{
  "required_dependency_evidence": [
    {"field": "briefing", "dependency_task_id": "read-page", "source_field": "title", "match": "contains"},
    {"field": "evidence_url", "dependency_task_id": "read-page", "source_field": "evidence_url", "match": "exact"}
  ]
}
```

`exact` is the default and compares the entire output field. `contains` requires the exact upstream text
to appear in the target field. The runtime builds the output contract from one successful source result in
the current execution. Missing or ambiguous evidence fails the downstream task before it invokes the model.
A response that drops the required evidence receives one tool-free repair attempt before the normal failure
route. A source task that verifies a page can use `required_tool_ids` and `required_tool_success_statuses`
to require its browser receipt.

Trigger transport has already created the execution; a trigger node records
`{"status":"success", "input":<execution.input_payload>}` and checkpoints it so default/success edges can reach the next
executable node. It does not create an event listener, schedule or second execution. Completed trigger/agent nodes are
preserved by the ordinary approval continuation checkpoint. Existing agent and trigger workflows now do real work when
run. A read-only check found no owned schedules referencing native workflows with agent/trigger nodes; that check is
owner-scoped, not a statement about every deployment or all Operators. No live workflow or schedule was started or
changed.

Focused evidence: six synthetic native-engine checks passed for actual equipped tool invocation, trigger→agent→task
handoff, saved-task precedence, durable approval followed by engine recreation, cooperative Stop dropping late output,
and deadline enforcement. A generated-tool agent-node journey also passed:
missing owned cases blocks dispatch, tested/reviewed equipment executes once, republished code without cases fails, and
retesting new code still cannot borrow the old equipment pin. These use deterministic fixture models, not the main agent's live
configured provider. They do not prove general process-crash recovery, physical termination of synchronous calls or
rollback of submitted effects.

Subworkflow nodes were incomplete at this trial; the later subworkflow and child-wait sections describe their
implementation. Dynamic direct-tool input bindings remain incomplete; not all graph features are supported. The original
Chrome tab remains at sign-in, so the full authenticated Agency setup audit, browser pairing/viewer/vision journey and
personal second-brain setup are still unfinished. The broad harness goal stays active.

Validation update: all 132 combined native-engine, generated-case, workflow-agent proposal, approval-manager and
Operator-runtime regressions passed. The added standalone generated-equipment journey passed separately after the
combined suite had started. The six agent/trigger focused checks also passed. Whitespace checks passed. No live
configured model, authenticated main agent setup or personal Chrome pairing is established by these backend checks.

### Shared child-workflow tool controls and completion (2026-10-07)

Auditing nested workflow execution found two reproducible gaps in WorkflowToolExecutor's existing native/custom-workflow
child-launch path: a child waiting for approval was returned immediately as the tool result, and a foreign target
workflow or conflicting actor hint could pass the parent-only check. The tool also read the legacy `input` argument
while its canonical contract advertises `input_payload`, dropping supplied input.

The shared child-launch helper now verifies the persisted parent owner against a saved user, the source workflow and
goal, and the target's created_by/owner_ids or the verified user's administrator role. Parent identity and goal are
fixed for the duration. It rejects recursive workflow ancestry, cycles, missing or foreign ancestors, and nesting beyond
eight levels. This path requires the application composition root for ownership, goal and cancellation controls;
low-level callers must supply it rather than acquire implicit orchestration permission. Canonical input_payload is
forwarded, with legacy input retained as a fallback, and an explicit runtime_adapter_id reaches registry validation. A
requested different goal cannot override the persisted parent's goal.

For protected targets, a separate durable human approval binds the child workflow fingerprint and input before creating
the child. A changed definition after review is rejected. Existing calling-tool equipment and approval gates remain
separate; the child executes through the ordinary runtime registry with its own agents, tools, approvals and snapshot.
Children retain the parent's owner and goal and are linked in the goal's execution list.

The helper polls source controls while child startup executes and while a child is paused or waiting for a human. Only
persisted completed/failed/cancelled state, with the startup coroutine finished, returns a result. Parent Stop/pause,
source-goal pause, deadline/caller cancellation or startup failure requests owned child cancellation before unwinding.
It does not cancel a child whose original identity can no longer be verified. A cancellation request failure records
child_control.status=request_failed and the child execution ID on the owned parent; no private exception text is stored.
A requested cancellation is not proof of worker termination or rollback of already submitted effects.

This is the existing equippable WORKFLOW_TOOL capability, usable by workflow agents and Operators' workflows; it is not
a Main-only executor. Main chat's separate API workflow-launch path still returns a queued execution and must inspect
its later result before claiming success.

Verification: both initial regression fixtures failed before implementation. A real native-engine fixture launched one
child, suspended for its actual task approval, accepted the fixture human decision, resumed that child and returned its
persisted model output only after completion. A second actual child trial confirmed parent Stop cancels the waiting
child. These use a deterministic synthetic model and no personal content. Further checks cover source-goal pause, caller
cancellation, actor/target mismatch, ancestry, protected review before creation, changed reviewed targets, canonical
input/adapter propagation and persisted cancellation failures. The initial 23 setup cases passed; 102 combined
native/setup/approval/Operator/proposal regressions passed before the final input/cleanup refinements. Five focused
final input/review/cleanup/descendant checks and the actual child Stop case passed after those refinements.

At this trial, child waits retained the parent's coroutine and subworkflow graph nodes were not implemented. The later
subworkflow, durable-wait and handoff sections supersede those limitations. Hard-process recovery remains unverified.
Ownership/revision checks are preflights, not an atomic transaction with target edits and launch. Synchronous threads
and submitted external effects may outlive cooperative cancellation. Dynamic direct-tool input bindings, the
authenticated main agent/Chrome setup audit and the personal second-brain import remain unfinished. No live personal
workflow was launched or modified by these fixture checks. The broad goal remains active.

Composed continuation follow-up: executing a protected child through a real native parent tool initially turned
ExecutionApprovalSuspendedError into a ToolExecutionError and failed the parent. ToolExecutor now preserves typed
pause/cancellation transitions and records suspended/cancelled attempts rather than emitting a false tool failure. The
composed parent suspends, accepts its fixture human review, then launches exactly one protected child and returns its
actual output.

A further agent-level test reproduced a transcript gap: the outer child-workflow tool did not require approval itself,
so AgentExecutor had not saved its tool batch before the nested target review. Recreating the engine replayed an earlier
completed echo invocation (two completion events instead of one). AgentExecutor now checkpoints canonical/custom
child-workflow calls before dispatch and advances the transcript after their result, even without an outer approval
flag. The new-engine resume test passed with exactly one prior invocation and actual parent/child results. This proves
that reviewed pre-launch handoff; it does not prove durable parent recovery after the child has already launched and is
running or awaiting its own approval.

Final validation before that transcript refinement passed 154 combined checks; the earlier final
setup/control-plane/ordinary-chat focus passed 31. After the refinement, the two composed parent review/transcript
checks passed. The final current-source regression run passed all 153 tests in 167.612 seconds across workflow setup
tools, native execution, generated-tool cases and approval management. These are deterministic fixture checks, not
authenticated main agent or personal-account verification.

Read-only completion audit: the original Agency goal was still planning with all 14 original success criteria and three
historical execution IDs. No goal criterion, evidence, approval, plan or lifecycle state was changed through a
repository shortcut. Browser reuse/viewing, live personal Persona setup, live workflow/Operator/monitor automation,
reusable capability adoption through the main agent, durable pursuit, human-control readback and verified live documentation
remain unproved at the requested scope. The retained original Chrome tab still shows sign-in. Next implementation work
must address durable child wait/wake and its pause/resume semantics before claiming generic subworkflow completion; the
full authenticated feature audit remains necessary.

### Native subworkflow graph nodes (2026-10-07)

The native engine previously accepted a saved `subworkflow` node but skipped it, allowing a parent to report completion
without creating any child. Two regression checks reproduced this: a protected target never requested approval, and a
node with no target incorrectly completed. The engine now includes these nodes in execution, reachability, terminal-node
calculation and persisted node outputs.

The configuration contract is `config.workflow_id` (required saved workflow ID),
`config.input_payload` (optional object, default `{}`), and optional
`config.runtime_adapter_id`. Arguments are explicit values; there is no dynamic expression interpolation or automatic
forwarding of the parent's input. A runtime-only node copy dispatches the registered `agency.workflow.run` capability
through the ordinary ToolExecutor; the saved graph is not rewritten and no new private launcher or agent-only capability
is introduced. The same tool remains equippable by Main, workflow agents and Operators. Its existing target-owner,
parent/goal, ancestry, protected-target review, child-result and cancellation checks apply to graph calls too. Missing
or invalid configuration produces a failed node instead of silent success.

Success and failure edges route from the actual child's terminal status. A failed child or unavailable target can route
into a recovery node, while retaining the existing engine policy that a run with recorded node errors finishes failed.
Completed child output is checkpointed: tests reconstruct an engine around both the protected-child review and a later
parent review and verify that only one child was launched. A separate real native-engine fixture holds the child at its
own task approval, verifies the parent remains pending, then completes the child and checks the returned saved output.
Another stops the parent during that wait and verifies the child is cancelled. Fixture models are deterministic; these
checks do not prove authenticated main agent behavior or personal data setup.

This supersedes the earlier statement that subworkflow graph nodes were skipped. Durability is still incomplete **after
a child has launched but before its node output is saved**: the parent currently retains a live waiter, with no durable
launch receipt, wait/wake recovery or general pause/resume continuation. Completed node restoration is not evidence of
recovery in that launch-to-checkpoint gap. Cooperative cancellation does not guarantee physical termination of
synchronous threads or rollback of already submitted external effects. The existing Chrome tab was retained; live
verification remains pending Agency sign-in. The full 14-criterion goal remains active.

Validation follow-up: the shared workflow validator now reports missing/blank child IDs, direct self-recursion,
non-object inputs and malformed adapter IDs before execution. Its tool-reference analysis includes `agency.workflow.run`
for subworkflow nodes. The actorless validator does not inspect another target's contents or claim ownership
authorization; dispatch still verifies owner access, ancestry and protected review. Four invalid variants reproduced
acceptance before the fix; all four and a valid configuration passed the focused check afterward. The combined
workflow-setup/native-engine suite passed 95 tests in 89.261 seconds before this validation-only follow-up. The final
current-source setup/builder API suite passed 65 tests in 84.146 seconds. These suites overlap in setup cases; their
counts must not be added as unique tests. Scoped diff checks also passed. No authenticated main agent trial or
personal-account operation was performed.

### Child-workflow control-plane dispatch (2026-10-07)

Tracing the outstanding child recovery gap exposed a separate prerequisite:
`WorkflowToolExecutor` called `runtime_registry.start_execution` directly. That bypassed the shared control plane's
worker lease, runtime revision preparation, execution-host selection and global isolation setting. A regression fixture
configured required isolation and rejected any inline adapter execution; it reproduced the bypass before the fix.

The shared child launcher now requires an available `control_plane.queue_start`
before creating work and dispatches through that queue. The queue receipt only records an accepted request; the launcher
still reads the saved child until its actual terminal status and output, while checking parent/goal controls. Canonical
`agency.workflow.run`, custom workflow tools, agent calls and subworkflow graph nodes share this path. It does not
introduce a private Main-only tool. Existing control-plane worker leases and runtime-host/isolation selection now govern
child runs, including deployment-wide isolation that cannot be downgraded by a per-run preference.

The isolation-routing fixture passed through the actual control-plane queue and lease into a mocked isolated-worker
preparation, with one child and no inline adapter call. This proves dispatch selection, not creation/execution of a real
Docker container. The native child approval/completion/Stop and reviewed parent/child graph journeys also passed in the
37-case setup suite (41.185s). Storage/control-only tests explicitly mock queue dispatch and are not worker or isolation
evidence. A separate missing-control-plane test ensures no child is created when dispatch controls are unavailable.

This fixes dispatch, not durable child continuation. The parent still holds a live waiter between launch and its saved
node/tool result. Durable launch receipts, wake/recovery after interruption, general pause/resume semantics and live
authenticated main agent/browser verification remain required. No personal account was imported and no live user workflow
was launched for these checks. The broad goal remains active.

Queue handoff follow-up: a controlled lease barrier reproduced another Stop gap. A queued worker overwrote a
cancellation, cancelling state, pause or approval wait that had been persisted while it was acquiring its lease.
`_run_execution` now re-reads the execution after lease acquisition and dispatches only if it remains queued, releasing
the lease without changing the winning lifecycle state otherwise. All four variants failed before this check and passed
afterward. This is a post-lease preflight, not an atomic transaction spanning subsequent runtime/container preparation
and an arbitrary later Stop.

Before the lease refinement, the combined child-setup, queue/isolation/shadow hosting and descendant-cancellation focus
passed 45 tests in 48.362 seconds. The final setup/control-plane/descendant-cancellation suite passed all 73 tests in
79.270 seconds after the fixture timing refinement described below. Scoped diff checks passed. These checks do not prove
durable recovery across process death or actual authenticated personal automation.

The first 73-case final run had two failures: ordinary approval and computer-use approval asserted completion after a
fixed 50ms sleep, while the saved execution was still running. Those fixtures now wait for persisted
waiting-for-approval and completed states through their existing bounded status helper, preserving the
approval/event/output assertions. Both focused journeys then passed in 4.652s. The complete 73-case rerun then passed in
79.270 seconds; the earlier failed run is retained as diagnostic history, not counted as a passing result.

### Native child launch receipts and explicit parent replay (2026-10-07)

A regression reproduced duplicate work at the launch/result gap: repeating the same saved tool call through a fresh
WorkflowToolExecutor created a second child execution. Native calls now carry server-supplied node and model-iteration
coordinates through ToolExecutor, ToolRegistry and ToolExecutionContext. The launcher hashes node/task/agent, provider
call ID, iteration and persistent-cycle number, anchored to the persisted parent execution. Different nodes, iterations
and cycles remain different launches even when a provider reuses a call ID.

RuntimeAdapterRegistry derives a stable child execution ID and persists a server-written `metadata.child_launch` receipt
binding parent, owner, goal, target workflow, selected native adapter, invocation key and original-input digest. A
repeated invocation must match that binding; changed input/target is rejected without creating a replacement.
Runtime-owned wait resolutions may be added to execution input afterward; they do not change the original launch
binding. This is not a general ban on internal execution metadata updates.

The native adapter prepares the record through `create_execution_once`, which never merges a fresh CREATED record over
an existing running/completed child. SQL uses its execution primary key as the cross-process creation claim; memory uses
an uninterrupted lookup/insertion; Mongo uses its mandatory `_id` uniqueness rather than depending on an optional
domain-ID index. Only a new preparation emits the created event. SQL/memory are exercised by fixtures; this change does
not claim live Mongo verification. No database schema migration is needed.

The shared launcher validates the receipt before reading the saved child snapshot or result. An already-authorized child
retains its launch snapshot even if the editable target changes afterward; observing that existing child does not
request authorization to launch the edited target. Parent owner/goal/Stop checks and the child's
owner/workflow/goal/receipt are still checked. Active or completed children are observed without requeue; a saved
CREATED/QUEUED child uses the control-plane queue. Canonical workflow tools, custom workflow tools and subworkflow nodes
share this implementation, so this remains an equippable capability rather than a private Main-only route. Alternative
adapters and legacy low-level calls without saved call coordinates retain the existing non-receipt behavior; no
durability claim is made for them.

Tests cover fresh-executor reuse, changed input/target refusal, distinct call coordinates, observing an active child
without requeue, original protected-child snapshot reuse, concurrent creators and one created event, SQL concurrent
insert claims, and SQL store reopening without losing running progress. A full native subworkflow parent is also
reconstructed after a file-backed SQL store reopen: its fixture explicitly restores the parent's launch/result-gap
state, then verifies the same child ID and original tool output with no new queue call. That fixture first exposed a
naive/aware timestamp subtraction failure; Execution now normalizes persisted lifecycle timestamps to UTC, and the
journey passed. The fixture edits only its synthetic parent state; it is not a real process kill or evidence of
automatic scheduling/recovery of a live user run.

This supersedes the earlier statement that there is no durable launch receipt. It does **not** complete durable pursuit:
the parent still retains a live waiter until a child result is returned, and automatic parent wake/recovery, structured
pause/resume, safe recovery of an in-flight child worker and crash-point tests remain required. Stable execution
creation does not guarantee exactly-once external side effects. Worker leases and owner/Stop checks remain separate
preflights, not one transaction with every subsequent action. Live authenticated main agent, Agency's own paired
Chrome/viewer and personal Persona/integration trials remain unproved. The full 14-criterion goal remains active.

Snapshot follow-up: a tampered saved snapshot revision was initially accepted by the existing-child observation path. It
now uses Agency's shared
`resolve_execution_workflow` identity/revision check, rejecting that mismatch before accepting the result. The
regression reproduced acceptance before this refinement. The broad receipt/setup/native/generated/control-plane suite
passed 197 tests in 237.792 seconds. After the snapshot-resolver refinement, the final receipt module passed all 11
cases in 24.471 seconds, including SQL parent reconstruction and snapshot mismatch refusal. These suites overlap; their
counts must not be added as unique tests. Scoped diff checks passed. No live personal workflow or authenticated main agent
trial was performed, and the broad goal remains active with automatic recovery/wake and the original live feature
criteria unfinished.

### Durable native child-result waits (2026-10-07)

Native graph and model calls with saved node coordinates now persist an EVENT wait bound to the existing child launch
receipt, then unwind the parent worker. This closes the live-coroutine dependency while a child runs or awaits its own
approval. The ordinary startup/periodic wait reconciler observes the real saved child row; a queued child or human wait
is not completion. After terminal child state it resolves the wait and queues the parent's saved continuation. The
shared workflow tool still supplies the actual child result and snapshot checks, so the capability remains available to
equipped Main, workflow and Operator agents. Legacy low-level calls without node coordinates continue polling.

Before waking, the reconciler checks parent/child owner and goal binding, the launch receipt, source-goal authority and
the absolute caller deadline. It defers while a healthy parent lease may still be writing the checkpoint. Generic event
wakeup excludes these waits, and direct resolution also checks actual terminal child state; caller-authored completion
payloads cannot substitute for it. Task attempt and deadline metadata preserve the caller's budget across suspension.
Parent Stop closes pending waits and cancels owned descendants. Pause closes the child wait and requests child
cancellation; it does not promise resumable child work. An expired caller deadline or stopped source goal cancels the
child and leaves the parent paused for inspection.

Verification: the child-wait/service/receipt/setup suite passed 65 checks in 85.975 seconds. Fixtures hold a native
child model open, verify parent worker release, finish the child and wake the parent to its actual saved output. They
also cover Stop, pause, expiry and rejection of invented completion events. Additional SQL-reopen, lease and
agent-transcript checks are recorded below when complete. These fixtures use synthetic data and fake providers, not
personal accounts or live main agent feature setup.

Limits: this supersedes the earlier live-parent-waiter limitation for native calls with node coordinates, but does not
establish full crash-safe pursuit. Wait creation, parent checkpoint/status, resolution and resume dispatch are separate
writes. A crash after resolving the wait but before queueing its parent still needs recovery; so do a hard process-crash
trial and safe recovery of an in-flight child worker. Cross-process Stop/wake races are not one atomic transaction with
every later action. Cooperative cancellation cannot undo an external request or kill an already-running synchronous
Python thread. Dynamic node input bindings and authenticated Agency Chrome/viewer and personal Persona journeys remain
unfinished. The 14-criterion goal remains active.

Follow-up verification: 177 native-engine, child-receipt/wait, control-plane and generated-tool checks passed in 219.766
seconds. The SQL fixture now also closes and reopens its file-backed store while the parent is suspended, rebuilds the
runtime, then reconciles and completes from the same saved child before testing explicit parent replay. This is
database/runtime reconstruction, not a hard process kill. After the public wait cancellation path was refined to cancel
its owned child too, 20 final child-wait/service checks passed in 23.022 seconds. They include an equipped agent's saved
tool transcript and original task budget, healthy checkpoint-writer deferral, repeated-wake idempotency and
changed-child owner refusal. A test-only provider-name mismatch was corrected before that final run. The suites overlap;
counts are not unique additive totals. Scoped diff checks passed. Existing Chrome was reused and still showed Agency
sign-in; no replacement browser/tab, authentication bypass or live personal import was performed. Full crash recovery
and the original live feature criteria remain unfinished.

### Recovering interrupted child-result handoffs (2026-10-07)

A regression reproduced the resolved-wait gap: after a terminal child was observed, a dispatch failure left the parent
paused and the next reconciliation could not find it. Native child waits now write a `child_wait_continuation`
intent before resolving the wait ledger. Its phases are `resolving`, `ready`
and `queued`. Startup/periodic reconciliation finds that intent and can finish the saved handoff without needing another
event or another child launch. A pending ledger remains on the normal child-observation path; a resolved ledger
continues from its saved phase. Generic input/event/sleep wait handoffs retain their existing implementation and are not
covered by this recovery guarantee.

Continuation phase changes compare the persisted parent status, identity, metadata and input with the observed snapshot
before changing only status, metadata and wait-resolution input. They preserve current worker/lease fields. Memory
performs one uninterrupted comparison/update; SQL uses one conditional UPDATE; Mongo uses one conditional document
update. No schema migration is required. SQL/memory are exercised; live Mongo behavior is not claimed verified. A ready
continuation becomes durably queued before dispatch. The control plane can retry dispatch of that still-queued record
without unconditionally rewriting its lifecycle, and the existing worker lease/queued check still owns execution.
Wait-woken and execution-resumed events identify the continuation for monitoring.

Stop/pause invalidate child continuation intent through the same conditional transition, including while the parent is
still waiting. A paused/cancelled parent cannot be revived by a stale ready or queued handoff. Reconciliation checks the
actual child receipt/result, ownership, caller deadline and source goal again before advancing. If that authority no
longer permits recovery it leaves the parent paused with a blocked-continuation receipt instead of retrying
automatically. Pause retains the previously documented child-cancellation rule.

Limits: this supersedes the specific resolved-child-wait/dispatch recovery gap, not the whole durability audit. These
operations are separate writes with a recoverable intent; external side effects are not guaranteed exactly once. Real
process-kill trials, interrupted in-flight child-worker recovery, general wait handoffs, durable Main chat recovery and
original authenticated feature/browser/ Persona trials remain outstanding. An event may be missing if a process dies
between its lifecycle write and event append. The 14-criterion goal stays active.

Initial verification: the dispatch-interruption regression failed before the intent implementation, then passed. After
correcting fault injection to patch methods on the slotted service class, 20 focused child-wait/CAS/SQL reconstruction
checks passed in 43.284 seconds. These cover interruptions before and after ledger resolution, ready/queued handoffs, a
pause racing ledger resolution, Stop after queued persistence, healthy-worker deferral and a finished worker handle that
must not hide pending recovery. SQL reconstruction reopens the store both before resolution and after queued
persistence, then completes from the same child's saved output. This is not a hard process-kill trial. A final
regression run after the control cleanup refinement is recorded below.

Remaining control audit: continuation transitions are conditional, but initial child-wait creation/checkpoint writes and
every engine-start/worker-lease action are not yet one conditional transaction. Existing SQL/Mongo lease acquisition
uses read/update logic; concurrent ownership needs an explicit atomic-claim trial and refinement before claiming
cross-process exclusive worker recovery. The handoff tests do not prove all those other Stop/start race windows safe.

Final verification after control cleanup: all 192 child-wait, continuation CAS, control-plane, native-engine,
workflow-setup, wait-service, child-receipt and goal-control checks passed in 208.154 seconds. This final run includes
the corrected fault-injection fixtures and verifies that pause/Stop clear both the continuation intent and stale
active-wait display metadata. Scoped diff checks passed. Counts overlap earlier runs and must not be added as unique
cases. No live personal workflow, authenticated main agent journey or real process kill was performed; database/runtime
reconstruction and synthetic failure injection are the evidence for this change. The full goal remains active.

### Atomic execution leases and isolated renewal (2026-10-07)

Concurrent database snapshots exposed a prerequisite for safe workflow recovery:
two SQL stores could both report acquiring the same unowned run. A separate fixture showed heartbeat overwriting a saved
Stop, metadata and preserved output because it merged a pre-control execution snapshot. Memory and SQL heartbeats also
reclaimed a released lease. These failures were reproduced before fixes.

SQL and Mongo acquisition now use one conditional database write that accepts an unowned execution, the same logical
owner, or a stale/missing heartbeat. Only lease fields and updated_at change. Release requires the current owner.
Renewal requires that exact owner too; it cannot acquire an unowned execution or replace a successor. SQL uses
conditional UPDATE; Mongo uses conditional document update with UTC ISO-string and legacy BSON-date expiry predicates.
Memory's existing uninterrupted claim remains, with the same owner-only renewal rule. Same-owner reentry is retained for
existing runtime handoff compatibility: worker IDs must identify distinct logical owners. These changes require no
schema migration.

A rejected/interrupted local lease claim previously left a completed task in the control plane's task map. Cleanup now
covers acquisition failure and rejection, releases only a lease that was acquired, and removes only its own task handle.
It does not delete a replacement handle installed during cleanup. A pair of control planes with distinct worker IDs
invoked a synthetic adapter once and cleared both handles after contention; this is dispatch/lease evidence, not an
actual user workflow or live isolated Docker-worker trial.

Verification includes memory and file-backed SQLite plus opt-in PostgreSQL tests against the locally running PostgreSQL
server. Each PostgreSQL case creates a unique agency_lease_trial_<uuid> schema with only its fixture tables; guarded
cleanup removes that exact schema, without accessing public application data. The seven initial PostgreSQL cases passed
in 3.156 seconds after eight memory/ SQLite cases passed in 16.765 seconds. A further PostgreSQL trial started two
distinct claimant OS processes, released both from a parent gate, and verified exactly one successful claim and the
matching saved owner; it passed in 1.896 seconds. This is cross-process lease contention, not a process-crash recovery
trial. No live Mongo server trial was performed.

This supersedes the earlier SQL/Mongo read/update lease-acquisition limitation. It does not complete safe in-flight
worker recovery: a lease claim alone is not a fencing token for every later runtime state write or external action. An
old worker that resumes after expiry still needs authority/lease-loss enforcement through the engine/tool path, and
initial wait creation/startup race windows and hard process-kill recovery remain in the audit. The original
authenticated main agent, Agency-owned Chrome/viewer, personal integration/Persona and workflow/ Operator/monitor criteria
remain unfinished. The full goal stays active.

Final verification: all 218 lease, continuation, native-engine, worker, workflow-setup, wait-service, child-receipt and
goal-control regression checks passed in 240.746 seconds. The subsequently finalized 16-case lease module, including the
two-process PostgreSQL case, passed in 21.537 seconds. These runs overlap; counts must not be added as unique cases. A
read-only PostgreSQL check found zero remaining agency_lease_trial schemas after the trials. Scoped diff checks passed.
No authentication, personal import, live user workflow or real process-crash recovery claim is made; the broader goal
remains active.

### Rejected workers and stale container observations (2026-10-13)

The worker bootstrap path could mark a shared execution failed without acquiring its lease: both an unsupported adapter
and an unsuccessful lock claim wrote failure state and events. A file-backed SQLite regression reproduced a rejected
claim corrupting another owner's running execution. Bootstrap rejection now reports its existing failure exit code and a
process-local log; it does not change the shared execution, partial output, metadata, owner or event history. The
container reconciler remains responsible for failures of the currently associated managed container, so genuine
bootstrap failures remain observable.

A second regression reproduced an old container watcher's exit notification failing an execution already associated with
a replacement container. Single-run reconciliation now ignores a supplied container observation if its ID differs from
the saved execution's current container ID. Periodic reconciliation still inspects the current container normally. No
new tool or permission is introduced:
these corrections protect the shared runtime used by all equipped agents.

These checks do not fence all runtime state writes, revalidate ownership inside an atomic lifecycle transaction, stop an
expired in-flight worker, or undo an external side effect. Those controls and real process-kill recovery remain open.
Live main agent verification is also incomplete: the current Codex browser inventory exposes no existing Chrome connection;
no replacement browser or authentication bypass was used. The broader harness objective remains unfinished.

Verification: both regression fixtures failed before their respective fixes. The worker/lease run completed 29 checks
successfully (nine opt-in PostgreSQL skips), and the reconciler/documentation group passed 17 checks. The subsequent
PostgreSQL-enabled lease run passed all 18 checks, including the new bootstrap case in both SQLite and PostgreSQL, and
separate-process claim contention. Its initial failure was a missing execution-event table in the isolated fixture; the
fixture now includes that table so absence of spurious events is verified. A read-only check found zero remaining
lease-trial schemas. Python compilation, scoped Pyflakes and whitespace checks pass. All 45 control-plane checks also
pass. Counts overlap and must not be added as unique cases. No live Docker-worker crash or authenticated feature journey
was performed.

### Cooperative lease-loss supervision (2026-10-13)

Local control-plane and isolated workers now use the same
`app/runtime/execution_lease.py` supervisor instead of independent heartbeat loops. Previously both loops ignored
heartbeat results and could continue executing after a different owner claimed the run. An isolated-worker regression
reproduced that behavior: takeover left the original adapter awaiting indefinitely.

The supervisor verifies ownership before calling the adapter, periodically during its work, and again before accepting a
result or adapter error. A missing run, foreign owner or failed renewal ends authority. It cancels and awaits the
cooperative adapter and heartbeat tasks; isolated workers return their existing infrastructure-failure exit code without
failing the successor or closing its browser sessions. Local dispatch cleans up its own task handle and releases only
its own lease. Timeout/error handlers also inspect current ownership before recording failure. These are shared runtime
safeguards, not new tools or grants.

Cancellation tests exposed another gap in the worker's active-timeout helper:
its initial asynchronous read preceded its cleanup block, leaving the adapter alive when cancellation arrived there.
That read and its initial yield now run inside the cleanup block, so lease-loss cancellation also reaches the adapter.

Limits: this is cooperative supervision, not an execution epoch or atomic fencing of every state write. A stale worker
may write before the next ownership check; read/check/write and startup races remain. Reuse of the same worker identity
is not distinguishable from legitimate same-owner reentry. A synchronous thread or an operation that suppresses
cancellation can continue; submitted external effects cannot be undone. Hard process-kill recovery and all live
authenticated product journeys remain unverified. The full harness objective is still in progress.

Verification fixtures cover initial rejection, loss during a short operation, renewal outage, external cancellation
cleanup, unchanged results/errors under a healthy lease, local SQL/PostgreSQL takeover and isolated-worker browser/state
preservation. The initial 94-check combined run passed 92 checks; two new local takeover fixtures timed out because
their five-second observation budget was shorter than the default ten-second heartbeat interval. Configuring those
fixtures with an explicit one-second heartbeat produced a passing nine-check focused run, including SQLite and
PostgreSQL takeover. A final nine-check supervisor/isolated-worker/timeout-cleanup run passed after accepting existing
Awaitables as well as coroutines. Eight documentation/hygiene checks, scoped Pyflakes and whitespace checks pass. A
read-only query found zero remaining lease-trial schemas. Counts overlap; the whole 94-check group was not rerun after
the final fixture and Awaitable refinements. No live Mongo, hard process kill, original Chrome pairing or authenticated
main agent journey was performed.

### Normal completion respects saved control state (2026-10-13)

The native engine now commits ordinary successful completion through
`complete_execution_if_running`. This is a conditional result-field update in SQL and Mongo, and an event-loop-atomic
update in memory. The persisted run must still be `running` with the worker ID captured when this engine call began. A
saved Stop, cancelling state, pause, durable wait or different worker rejects the commit. The engine then returns
current persisted state without emitting
`execution.completed` or invoking completion follow-ups. Metadata, lease fields, input and provenance are not replaced
by this final result write.

This closes the final-success-write race only. Other checkpoint, start and failure writes remain outside this fence;
they can still race with control or ownership changes. Worker IDs are not execution epochs and cannot distinguish
same-ID release/reacquisition. Stop does not undo completed tool effects. These limitations still prevent claiming full
stale-worker write isolation.

Tests interleave saved cancellation, pause and worker takeover immediately before engine completion and verify preserved
checkpoints, absent success events and absent completion follow-ups. Store tests exercise stopped/waiting state
rejection, worker mismatch, preservation of lease/control fields and a single winning result through independently
constructed SQL stores. Mongo uses the equivalent conditional update but has no live Mongo validation in this pass.

### Shared source inspection and tool invocation evidence (2026-10-13)

The existing `agency.repo.inspect` capability now returns query-centered code excerpts and accepts `excerpt_start_line`
for bounded follow-up reads. Focused files retain priority, while query matches beyond the file preview can now appear
in excerpts. This fixes an observed main agent verification failure where symbol locations were visible but the
implementation body was inaccessible. Read access still follows the existing repository allowlist; no shell or write
grant is added.

Native tool execution now retains one call ID across start events, API runtime scope, completion/failure events. The
saved invocation row has a separate unique ID and references its matching start event. A supplied call ID is preserved;
otherwise a UUID is generated once. Matching event IDs support later monitoring and evidence review without changing
execution permissions.

### Workflow inspection recovery signals (2026-10-13)

Main-agent workflow inspection distinguishes a missing workflow from a saved workflow hidden by visibility policy. A
hidden result retains `status=error` and adds `policy_code=workflow_hidden`, `resource_state=exists_but_not_visible` and
instructions to ask for authorized visibility review. It does not return the workflow definition or silently widen
access. A missing result instead uses
`workflow_not_found` and `not_found`. This avoids duplicate setup attempts caused by treating an access denial as failed
persistence. Approval of workflow creation is not approval to override an explicit visibility restriction.

### Workflow inspection and child recovery controls (2026-10-13)

Native workflow get/list now checks the stored source execution and linked goal before and after repository reads.
Stopped, paused, waiting, foreign, missing or mismatched sources return no definitions. Source identity is captured as
scalar values before awaiting a repository read, including for shared in-memory records. Target workflow visibility
policy is unchanged. These cooperative checks do not provide atomic fencing of every tool action.

Fixed graph tool nodes now use an execution/node/persistent-cycle call identity. Resuming a subworkflow after its human
wait reuses its existing child receipt instead of launching a duplicate child. Saved invocation rows retain separate
unique IDs for each attempt. The regression verifies one completed child and parent completion. The fixes were first
tested in an isolated copy, then applied after the live Chrome interruption trial ended; base source and patch hashes
were checked before application. The trial log records current-tree validation.

### Recovering a hidden workflow (2026-10-13)

An authorized human can open an existing workflow, choose Edit Workflow, expand Configuration & governance and review
Main agent access. The editor shows the effective visibility from either supported opt-in flag. Choosing Visible updates
both flags; choosing Hidden clears both so the older alias cannot retain access. The existing workflow autosave handles
the change. Other metadata and editing permission are preserved; becoming visible can enable existing execution and
monitoring paths, subject to their separate policies and approvals.

Any of the backend's five explicit main-agent denial flags disables the control and explains the restriction. The
control never clears these denials. No existing workflow is migrated automatically. The main agent's workflow_hidden recovery
message points to this control and warns about autosave, while still returning no hidden definition and advising against
duplication. This is a human access-review route, not permission for an agent to grant itself access.

### Operator event context reaches the model (2026-10-13)

Retained Operator evaluations now pass their saved evaluation ID into the shared simulation service. That service
re-reads the owned Operator and requires a running evaluation with the same summary before preparing model input. The
model receives a separate evaluation_context with the retained event type, trigger ID and type, request/evaluation IDs
and scheduled fire time, plus the saved Operator status. Sample summary text remains untrusted. Public preview payload
fields cannot supply this context; a direct preview has no retained envelope.

The rationale is an observed live deferral: event matching succeeded and the event type was stored, but the model saw
only a summary and reported the required event type missing. Structured routing facts resolve that information gap
without turning a model decision into permission. Existing reviewed dispatch-plan checks, run limits, owner/goal checks
and Stop/revision fencing still control execution. No old evaluation is rewritten or automatically replayed by this
change. The context is included in retained result metadata for later inspection.

### Editor saves preserve their source revision (2026-10-13)

The normal workflow PUT endpoint now uses WorkflowService.update_workflow_definition. A real editor change creates the
next revision through save_if_revision, preserving the source definition, publication state and version label. No-op
autosaves do not create a revision. If versioning.revision is supplied, it is the editor's base revision, not a
caller-selected new revision. A stale base or changed persisted definition returns HTTP 409 with reload guidance; a
different workflow ID or invalid revision type returns 422. Ownership checks remain before the conditional save.
Execution-replacement follow-ups run only after a successful save, using existing restart policy. Clients omitting a
base revision still cannot detect that their own partial patch was authored against older data; they receive protection
against changes after the endpoint's loaded snapshot.

SQL and in-memory repositories reuse their conditional save. Mongo now conditionally updates its current document and
then appends history; those two Mongo writes are not transactional, so a crash between them still needs reconciliation.
Live Mongo was not tested. Other direct metadata/save paths remain outside this editor contract and can still change a
definition without advancing its revision. This change does not reconstruct already-overwritten historical payloads or
establish global immutability across all mutation paths.

A rejected autosave now pauses automatic retries. The existing Save Changes action remains available for an explicit
retry; refresh is required for a stale revision. A UI regression reproduced three automatic attempts before this guard,
then verified one attempt across multiple debounce periods plus a user-initiated second attempt.

### Exact saved workflow revision inspection (2026-10-13)

The existing read-only, agent-assignable agency.workflow.get tool accepts optional revision: a positive integer
selecting that exact saved definition. Omit it for current state. Main chat, native workflow tools and the
contract-backed tool API share the historical reader. Successful historical output includes selected_revision,
current_revision and is_current alongside the saved workflow. This lets a monitor compare an execution's captured
workflow revision with a saved definition directly.

Historical reads require visibility on both the current workflow and the requested revision, recheck current access
after storage lookup, validate archive identity and definition, and retain workflow-source/goal Stop checks. Missing,
unavailable, hidden or invalid history returns a structured error/blocked result with no workflow definition. A request
never substitutes current state for missing history. These are cooperative checks, not transactional isolation against
every concurrent metadata writer. Existing overwritten payloads are not reconstructed by a read.

Contract version 1.1 adds only the optional input. Startup upgrades the recognized unmodified older builtin input schema
while retaining saved security, ownership metadata, names and descriptions. Customized schemas or implementations are
left unchanged for review. Existing inline/pinned workflow definitions may need a reviewed refresh before they can send
the new input. The capability remains on the same equipped tool ID; no separate main-agent-only tool or access grant
exists.
