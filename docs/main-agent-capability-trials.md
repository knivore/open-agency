# Main Agent capability trials

Historical trial record. The [harness overview](agent-harness.md) describes current behavior and open boundaries;
earlier failures or pending steps below may have been superseded. Following the 2026-10-13 quality review, focused
verification and launcher fixes have resumed; broad feature expansion remains deferred. No personal source import or
full harness completion is claimed.

Use Agency's Main Agent chat as the primary execution surface for personal second-brain setup. External development
assistants should implement missing capabilities, not silently substitute their own account connectors or browser
sessions for Agency tools.

## Working loop

1. Give the Main Agent the user's scoped objective and constraints.
2. Observe actual tool calls, results, approvals, and final response in that chat.
3. Record the precise failure: unavailable tool, configuration, authentication, authorization, missing integration,
   model behavior, or response handling.
4. Fix the smallest relevant repository gap and run focused regression tests.
5. Retry through the same Main Agent conversation. Unit tests alone do not prove that the agent can discover and use a
   tool in the running product.
6. Report separately: implemented, tested in isolation, verified through chat, and awaiting user authentication/consent.

## Trial: personal second-brain setup

Observed 2026-09-27: Main Agent called connector capabilities, credential listing, tool listing, and credential
resolution. After four tool rounds it returned the user-message echo fallback instead of synthesizing the results.

Fix: reserve one additional model call without tools after the configured tool round limit. Ask for an evidence-based
final answer. If the provider still returns tool calls or empty content, report incomplete work explicitly; do not
execute additional tools or claim success. This adds at most one model call per exhausted turn, and retains existing
response auditing and token accounting.

## Setup handoff capability

`agency.connector.setup` (`start_connector_setup`) prepares an owner-scoped, approval-gated setup session. The owner
comes from the conversation, never a model argument. Inputs contain only provider and an optional name. Outputs contain
a pending installation identifier, expiry, and an Agency integrations path, not credentials or secret references.
Provider authentication, consent, and connection verification stay in Agency's secure setup UI.

The tool does not connect an account, import source material, or publish Persona. Missing OneCLI configuration and
unsupported provider flows remain real blockers. Pending-session inspection/resume, ingestion, and account-specific
synchronization must be assessed independently. Company browser access remains deferred.

## Live replay results

The same Main Agent conversation produced a substantive connector assessment on retry. It recognized
`start_connector_setup`, reported no active GitHub/Notion credentials, and identified missing pending-session
inspection. This verifies useful chat synthesis and tool discovery, not provider authorization or ingestion.

Added `agency.connector.installations` (`list_connector_installations`) in response to that observed gap. It reads only
the conversation owner's installations, optionally filters by canonical provider/alias, and returns pending status and
expiry without secret references or metadata. A session being listed is not proof that an account is connected.

Focused setup, owner-isolation, input rejection, and final-answer tests pass. The broader tool-contract suite reported
74 passes and four failures involving browser-policy denial and HTTP allowlisting under the deployed environment; that
suite is not a clean pass. No production policy was relaxed to make tests pass.

Live pending-session replay succeeded: Main Agent invoked
`list_connector_installations` and identified the existing GitHub setup session without creating another installation.
Provider authorization remains incomplete. Its suggested generic health check still needs capability-aware wording
because not every provider implements a health endpoint. This remains an observed guidance gap, not a verified
health-check capability.

## Deployment verification diagnostics

The next live trial corrected the unsupported GitHub health-check recommendation but still could not inspect local
verification configuration. Extended the existing
`list_connector_capabilities` tool with `deployment_verification`, which reports missing/unresolvable control-key
configuration and unsupported per-owner mapping. It does not return keys, secret references, resolver errors, or
deployment URLs. A locally valid configuration is explicitly `configured_unverified`: no network, OAuth app
configuration, or account authorization is checked by this diagnostic.

Eight focused OneCLI and capability-tool tests passed, including secret redaction, multi-user configuration, and
no-network checks. Provider authorization and Persona ingestion remain separate, unfinished capabilities.

Live replay succeeded: JARVIS called the enhanced capabilities tool and reported
`control_key_missing`, advised fixing local verification configuration first, explicitly left provider OAuth
configuration and authorization unverified, and did not recommend the unsupported GitHub health check. No setup session,
provider permission, or source import was created during this trial.

## Goal: complete feature setup from user requirements

Agency goal: 8903cc18-6571-425c-809e-5bbd11444b97, created through JARVIS on 2026-09-27. The goal record is not an
autonomous execution. Keep it open until feature journeys have evidence, not merely a generated plan.

Harness improvements to assess against the available coding harness:

- Translate a request into an outcome, constraints and observable completion tests.
- Reuse existing goals; choose a goal for multi-step work and keep simple actions lightweight.
- Preserve plans, findings and next steps across interruptions and approvals.
- Discover tools by capability, distinguishing installed tools from configured access.
- Ask focused questions while continuing independent authorized work.
- Validate inputs, scope actions to the user, and resume the correct tool after approval.
- Verify saved state and trial results; recover from errors without repeating side effects.
- Forward goal pause/cancel requests to linked executions and show partial failures.
- Separate user-facing progress from raw traces; keep evidence available for review.
- Use isolated code changes and regression tests when improving Agency itself.

Observed gaps in this trial:

1. Goal pause/cancel previously updated only the goal record. They now forward cooperative requests to active linked
   executions and store per-execution results. Resume does not silently restart executions. This does not undo submitted
   actions or guarantee immediate interruption inside an external provider call.
2. Persona factory APIs existed without matching main-agent setup tools. Added an owner-scoped Persona inspection,
   preparation and review family, including draft, deterministic distillation, item review, package synthesis, approval
   and publish. Publication requires an already approved version. Mutations use chat approvals.
3. Approved conversation connector actions used the generic execution path instead of the conversation-owner handler.
   The approval path now dispatches connector and Persona actions through their corresponding owner-scoped handlers.
4. The newly created goal has owner_actor null through the generic approved-goal runtime path. Investigate attribution
   before extending multi-user autonomy.

Remaining milestones:

- Persona draft journey verified through JARVIS: discovery, approval, creation and readback succeeded. Draft ID:
  1cc67e36-ed64-406c-bd6a-75c4adbd30e1. No content imported or published.
- Durable active plan version 1 saved through JARVIS; goal status is planning. Its tool result and final reply confirm
  persistence. Dedicated evidence attachment remains to be exercised.
- Exercise workflow construction, validation, trial run, monitoring and recovery.
- Audit operator setup independently; monitor routing is not proof of operator CRUD.
- Cover all Persona API operations and workflow-runtime Persona tool dispatch; this first family is a chat setup path,
  not complete API parity.
- Audit queue/start races, child-goal cancellation, generic status patches, schedules, and Chrome goal binding before
  claiming Stop covers all autonomous work.
- Verify Chrome extension control after the user installs and pairs it.
- Resolve connector deployment requirements and source import before claiming a personal second brain is populated.

Reference for harness concepts: the Codex manual fetched with the openai-docs skill, particularly its long-running work
guidance (outcome, constraints, verification and human steering), plus callable goal, planning, tool and execution
capabilities in this session. These are design references, not claims of internal implementation parity.

Validation for this milestone: 30 focused checks passed (18 existing goal API tests, 4 execution-control tests, 3
Persona journey tests, 2 approval dispatch tests, 1 Persona policy test, and 2 main-agent setup tests). This is not a
full-suite result.

Live follow-up gap: the frontend approval request reported ECONNRESET after the approved Persona action and readback had
succeeded. The approval service awaits the full follow-up model response before returning, exceeding the proxy lifetime.
Separate approval completion from assistant continuation, with observable failure and restart recovery, before claiming
reliable long-running approval resume.

The first live plan_goal call failed because the model used kind instead of action. JARVIS recovered by proposing the
corrected action field after reading the error. Plan and replan tool schemas now describe required steps and supported
actions; a regression test rejects kind-only and unknown-action plans. This additional test passed, bringing this
milestone to 31 focused checks.

Approval continuation fix: API approvals now return the saved tool result before the model follow-up, using the response
background task. Approval metadata tracks pending/running/completed/failed continuation. Model failure preserves
approval and tool result and reports continuation failure without replaying the action. Four targeted checks passed,
including both existing approval API tests. This removes model latency from the approval response; long tool execution
itself and durable recovery of an interrupted background task remain separate work.

Operator audit: the sibling frontend includes an Operators surface and client API for operators, standing orders,
bindings, triggers and simulation. No matching operator service/routes were found in this backend checkout. Monitor
routing tools therefore must not be presented as full Operator setup support.

Live approval verification: JARVIS attached factual Persona/plan evidence to goal 8903cc18-6571-425c-809e-5bbd11444b97.
Approval 88171a9d-a19a-49e9-97d0-d83318ce1fee returned HTTP 200 immediately after the tool result, while the model
continuation remained active. The UI showed attach_goal_evidence ok without the previous proxy timeout. Continuation
output and subsequent workflow/monitor inspection should be checked on the next pass.

Read-only monitor trial completed through JARVIS: global monitor configured and enabled with an active tick,
conversation-only routing, zero monitored workflows, and all four existing workflows opted out. This verifies
configuration inspection, not operational detection/repair. JARVIS initially conflated monitor governance with
standalone Operators; a follow-up correctly distinguished them. Running OpenAPI confirms no /operators routes, despite
the sibling frontend contract. The evidence-approval continuation finished normally without a proxy error.

Next live trial submitted: create a manual-only Personal Second Brain Review workflow from supplied notes, returning a
source-referenced draft with uncertainty markers; no connectors, memory writes, Persona publication, schedules or
sending. Inspect existing matches, use normal proposal approval, then read back assignments and readiness. This trial is
still pending and is not evidence of workflow creation.

Workflow creation trial: JARVIS checked inventory, proposed, and received approval for Personal Second Brain Review,
workflow-c0c5fc3c-8a3a-43bc-ad72-60ddba852a27. The reviewed proposal has one agent, one task, zero tools and a
manual-only remit. Approval completed and enabled the run control. Full readback/run remain pending. Observed gap:
workflow approvals did not resume the assistant, leaving requested verification undone. Extended background continuation
to saved workflow approvals; a focused regression test verifies persistence returns before model continuation and that
continuation is scheduled. Test passed. No workflow run has been started.

Workflow readback through get_workflow succeeded: revision 1/version 1.0.0, unpublished; one Notes Review Agent and
Summarize Notes With One Agent task, notes input and review_draft output, no tools/handoffs, agent memory and graph
context disabled. Agent model is assigned; task model inherits, runtime adapter unset. Manual-only and no-schedule
fields are metadata, not yet proven enforcement. Summary reports standard monitoring enabled for this new workflow;
actual events and execution remain unverified. Next trial: synthetic notes, controlled execution, output and
monitor-event inspection, followed by pause/cancel testing.

Controlled native execution completed through JARVIS: run 11872af7-b441-45b7-8fa1-af0b912c188e produced review_draft
with N1/N2/N3 citations and explicitly marked N3's tentative date as uncertain. Inputs were synthetic notes only.
Monitoring-event inspection remains pending. Observed stop-control gap: chat run_workflow accepted goal_id in its schema
but dropped it in direct and approval launch paths. Both now pass it to runtime, link the execution on the goal before
queuing, and reject launch for paused or terminal goals. A regression test verified persisted association and
paused-goal rejection. Atomic cancellation/start races remain to be covered.

Follow-up readback failed at model selection: JARVIS claimed the native response envelope prevented Agency tool calls.
The Codex adapter system prompt broadly prohibited tool execution while also instructing tool_call selection. Clarified
that Agency tools are requested via envelopes and only direct Codex/MCP tool use is excluded. Both existing adapter
tool-call/final-response parser checks passed. Live replay is still required; this prompt change is not proof of
remediation.

Live replay succeeded after adapter clarification: JARVIS called both monitoring events and goal readback. Standard
monitoring recorded completed_execution/info for run 11872af7-b441-45b7-8fa1-af0b912c188e at 2026-09-28T07:15:
41.451063Z. Goal execution_ids remained empty, confirming the pre-fix linkage omission. Future linked execution and
stop-control live trials remain necessary; no retroactive association was claimed or created.

Goal-link live trial launched run f2ac2eab-034f-446b-8582-9b166b3f6306 with explicit goal_id, but JARVIS stopped after
queueing and needed a verification prompt. get_execution then returned not found. Root cause: chat launch attributed
created_by to the main-agent profile, while chat read/control requires the conversation owner's user ID. Fixed launch
attribution and approved execution control dispatch. Tests verify owned readback, cross-owner denial, paused-goal launch
rejection, goal association, and successful approved cancellation. Two focused tests passed. Historical run ownership
was not silently migrated.

Live ownership/link replay succeeded: run e56105e6-579b-474e-b796-081dcdba47e5 completed; JARVIS get_execution succeeded
and returned the parent goal ID. A separate get_goal call confirmed execution_ids contains this run and prior
f2ac2eab-034f-446b-8582-9b166b3f6306. Goal monitor reports missing evidence, which correctly leaves the broad goal
incomplete. JARVIS required another prompt for independent goal readback after seeing running status; continuation
across execution completion still needs improvement. Live pause/cancel trials pending.

## Browser viewing and reusable capability creation (user extension, 2026-09-28)

User explicitly added: visible in-app browser sessions, reading/navigating existing Chrome when appropriate, and
identifying capability gaps then using approved command/coding tools to build, test and register reusable Agency tools.
JARVIS inspected this through chat and identified the missing user-visible managed browser surface. Managed browser
runtime and personal Chrome bridge are distinct; Chrome pairing remains unverified. No frontend browser viewer was
found.

Implementation sequence remains part of the active goal:

- Owner-authenticated browser session inventory, screenshot/view access and stop.
- Visible session panel with current page/state, provenance and user stop controls; do not label a static screenshot as
  a live interactive browser.
- Verified existing-Chrome pairing and tab access, with user-controlled grants.
- Capability-gap flow: inspect existing tools/packages, define contract, implement using approved code/command tools,
  execute representative tests, review/publish, assign to the intended agent, run and verify; retain version/evidence
  for recovery.

Implemented source validation in generated package inspection: syntax errors, unfinished scaffold markers, function
names and SHA-256 fingerprints, without importing/executing source. Explicit runtime_tests_verified=false prevents
confusing static success with a working tool. Added main-agent guidance covering these stages and browser distinctions.
All four generated-tool workspace tests passed, including two new source-inspection tests. Browser viewer and full live
tool-authoring trial are still unfinished; no new tools were published or permissions granted.

## Browser viewer foundation (2026-09-28)

Added execution-owner/admin-only browser session list, no-store PNG snapshot and close endpoints. Added a Browser tab in
the frontend run detail with refreshable snapshots and session close controls; explicitly distinguishes closing a
session from cancelling the run. Browser API ownership and response tests pass. Generated package inspection now reports
static source validation and explicitly does not claim runtime tests. Frontend typecheck reports existing unrelated
errors and a read-only incremental-cache error; none names the new browser panel. Rendered verification remains
incomplete: the existing frontend process did not pick up the new tab; restarting it returned the browser to sign-in.
Requires user sign-in before live session/image/close verification. This is not an interactive embedded browser or
verified Chrome session bridge.

## General goal status updates (2026-09-28)

Moved execution pause/cancel dispatch into the common update_goal status-writing path so generic patches cannot silently
leave linked runs active. Dedicated pause/cancel methods share this path without duplicate requests; metadata-only
report writes do not recurse. Seven goal execution-control/schema tests pass, including direct status updates and
metadata-only writes. Cooperative cancellation and broader child-goal/scheduling races still require validation.

## Operator backend foundation (2026-09-28)

Confirmed no Operator domain/service/routes existed despite the frontend expecting operator setup, triggers,
evaluations, goals, and control endpoints. Added strict operator/standing-order/resource-binding contracts,
owner/workspace-scoped draft service, SQL aggregate storage with optimistic revision checks, and an additive Alembic
migration (not applied yet). Four tests cover draft-only creation, owner/workspace isolation, immutable
lifecycle/identity fields, instruction versioning, SQL readback through a new repository instance, and rejected stale
writes. These modules are not yet wired to ApiContext, API routes or JARVIS tools. Activation, evaluation, trigger
dispatch, bindings, and stop propagation remain to implement; no operator is represented as live. Next: wire
persistence/context and owner-authenticated setup routes, then expose those same services through Agency tool dispatch
and verify with JARVIS.

## Operator API wiring (2026-09-28)

Wired the operator repository into production, worker and test ApiContexts. Registered authenticated
owner/workspace-scoped create/list/summary/get/draft-patch/standing-order endpoints and read/write token scopes. Five
operator tests pass including API lifecycle and cross-owner rejection. Applied additive migration
20260928_0001_operators successfully to local PostgreSQL. API activation/evaluation/control and JARVIS tool registration
remain incomplete. Backend hot reload failed with its ASGI module lookup error; restarted the container to load the
wiring.

Startup investigation correction: the new router initially assumed an explicit ApiContext, while production route
construction passes None. Added the standard default-context resolution; application factory now loads and live OpenAPI
confirms all four operator setup paths. This was an implementation wiring defect, not merely a reload problem.

## Operator JARVIS tool wiring (2026-09-28)

Added agency.operator.inspect and agency.operator.prepare to the system catalog and both main-agent setup/refresh paths,
under independent can_manage_operators policy. Inspect supports owner/workspace-scoped list/get; approval-required
prepare supports create/update_draft/standing_order. Direct chat and approved dispatch use the conversation owner and
shared OperatorService. Eleven tests pass across Operator setup/policy, Persona regressions, and the actual approval
dispatch plus chat-handler readback. Runtime logs show application startup complete. This is test-verified wiring; no
live JARVIS Operator conversation has run yet. Operator scheduling, evaluations, bindings, activation and stop
propagation remain outstanding.

## Operator resource bindings (2026-09-28)

Added grant/revoke and capability inspection to API and JARVIS setup tools. Checks existing records and ownership for
supported catalog resources, checks connector ownership, and requires an owned published Persona version. Duplicate
grants are idempotent; changing an existing grant policy requires revocation first. Capability inspection rechecks
access and explicitly reports runtime_verified=false. Unsupported host/channel/isolation binding validation is rejected.
Eight operator tests pass, including ownership changing after a grant and unsupported resource rejection. Runtime
enforcement on actual dispatch, operator activation/scheduling and live JARVIS verification remain unfinished.

## Operator cooperative controls (2026-09-28)

Added owned goal linkage and pause/stop API and JARVIS controls. Stop persists operator state and clears next evaluation
before forwarding requests to linked goals/runs; transferred/unowned goals are excluded. Reports partial failures
without runtime details. Repeated Stop retries cancellation for already-cancelled goals whose runs may remain active.
Paused/stopped operators reject new links. The dedicated pause/stop tool requires no extra approval and cannot
activate/resume work. Ten existing operator tests and one new chat-control test pass. Browser still shows sign-in.
Trigger dispatcher, activation/evaluation/resume, complete Operator UI contract, and live JARVIS testing remain
incomplete.

## Goal ownership through chat (2026-09-28)

Direct and approved JARVIS goal calls now pass the conversation owner to the runtime executor. Lists are owner-filtered;
get/mutation rejects foreign or unowned goals. Parent goals and execution links are checked; generic chat patches cannot
transfer ownership. Workflow launch validates goal ownership before creating an execution and rejects abandoned goals.
Three conversation tests pass for approved ownership attribution, foreign read/list exclusion, owned launch/pause, and
foreign launch rejection. Historical null-owner goals, including the earlier live setup goal, are not automatically
claimed; their creation approval provenance must be checked before repair. Other generic runtime/API ownership paths
still need auditing; this change only proves the conversation path.

## Legacy setup goal ownership repair (2026-09-28)

Verified approval 89ec19d7-d2ad-491c-a56f-9710b3f160fd was approved by conversation b8dd4a91-6801-448d-84bd-1c949d7021c3
owner. Its tool_call_id and arguments exactly match tool-call message ae4974dd-63ce-463b-a1ec-c7085a2ffd58; matching
result b7b73ea7-3fa8-49b6-b2f5-e921febe740c returns goal 8903cc18-6571-425c-809e-5bbd11444b97. Repaired only that null
owner using a conditional SQL update and recorded provenance under metadata. Readback confirms planning status, evidence
and execution links preserved. The owner-scoped goal tool handler now returns status=ok for the live record. This is
backend-handler verification, not a resumed live JARVIS chat; sign-in remains required.

## Completion audit checkpoint (2026-09-28)

The full user objective remains **not achieved**. Passing component tests do not substitute for completion through
JARVIS.

| Requirement                         | Current evidence                                                     | Remaining proof/work                                                                     |
|-------------------------------------|----------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| Durable goal from user requirements | Live JARVIS goal, versioned plan, persisted evidence and linked runs | Automatic appropriate goal selection and continuation through completion                 |
| User stop/pause                     | Goal and Operator control tests, existing run cancel UI              | Live interruption, child work and launch/scheduler race handling                         |
| Persona setup                       | Live draft plus tested review/publish tool journey                   | Authorized real source ingestion and end-to-end live review                              |
| Workflow setup                      | Live saved workflow and three synthetic runs                         | Broader feature coverage and durable completion follow-up                                |
| Monitor                             | Live completed-run finding                                           | User-requested monitor setup and full operator handoff                                   |
| Operator                            | Persisted draft APIs and chat tools, binding and control tests       | Live chat, evaluation, activation, triggers, scheduling, resume and complete UI contract |
| Managed browser visibility          | Owner-scoped snapshot API and new run Browser tab                    | Rendered panel/session/image/close proof after sign-in, interactive viewing              |
| Existing Chrome                     | Extension/broker source and tests                                    | Explicit pairing, real tab discovery/navigation and human interruption                   |
| Build missing tools                 | Existing package authoring path and new static validation            | Live implement/test/register/assign/use cycle and runtime evidence                       |
| Personal accounts                   | Setup/readiness tools and provider mappings                          | User authentication, missing OneCLI configuration, actual synchronization                |
| Harness reliability                 | Approval continuation and ownership corrections                      | Restart-durable continuation, broader runtime ownership consistency                      |

Company-hosted tools remain deferred as requested. Existing Chrome/session access and account authorization must not be
represented as connected merely because the code exists.

Combined regression checkpoint: 87 tests passed in 74.5 seconds across test_operator_setup, test_goal_execution_control,
test_browser_view_api, test_persona_tools and the complete conversations.test_workflow_proposals module. No failures in
that selected scope. This does not establish full repository, browser UI, or live account integration correctness.

## Workflow setup-tool dispatch (2026-09-28)

Added workflow-tool adapter dispatch for Persona, Operator, and goal families to their shared owner-scoped services.
Identity comes from the persisted execution created_by, with a workflow-ID consistency check; missing execution or owner
blocks dispatch. Two adapter tests pass covering all three creation families and rejected missing/foreign workflow
contexts. This proves adapter functionality, not a full workflow approval/run UI journey. Calling native runtime
assignment/approval checks remain outside this adapter. A signed-in JARVIS workflow trial is still required.

## Nested workflow attribution and stop check (2026-09-28)

Both generic and system workflow launch paths now use a common child launcher: persisted parent attribution, inherited
owner/goal, goal execution linkage, and pre/post-creation parent/goal state checks. A child is cancelled rather than
started if a stop is observed after creation. Four workflow setup/child-launch tests pass, including a simulated
cancellation arriving during child creation. This closes that tested window, not all distributed launch races. Direct
parent-run cancellation without a goal still needs descendant propagation, and a stop arriving after the last check
requires runtime start/control enforcement. No live nested JARVIS workflow has been verified.

## Direct run cancellation reaches descendants (2026-09-28)

Control-plane cancellation now traverses persisted parent_execution_id links for same-owner children/grandchildren,
including under a terminal parent. Visited IDs bound traversal; child failures do not skip siblings or deeper
descendants. Per-parent metadata reports requested/failed descendants. Two new tests pass. Full execution-control-plane
module: 42 passed, 1 failure and 1 error (isolated-worker timeout expected 90 vs 180; missing REQUESTS_CA_BUNDLE). Both
failures reproduced unchanged when loading the HEAD version of control_plane.py in a separate test process, so they are
not introduced by this cancellation patch; related worker configuration still needs separate investigation. No
production files were reverted for that comparison. Pause propagation and concurrent late-start guarantees remain
unverified.

## Isolated-worker configuration follow-up (2026-09-28)

Investigated the two control-plane regression failures. Worker CA environment generation checked the proxy URL scheme
while readiness required CA variables whenever a bundle was configured. Removed that scheme condition: a configured CA
is passed for destination TLS even with an HTTP proxy. Certificate verification remains enabled. The timeout failure
came from the host settings baseline of 180 seconds versus the test assuming 15; member-maxima resolution correctly
preserves a higher baseline. Pinned the test baseline to 15 rather than changing production timeout semantics to satisfy
it. Both previously failing tests now pass.

## Operator decision simulation (2026-09-28)

Added model-backed dry-run simulation via API and approval-gated JARVIS prepare tool. Requires saved standing
instructions and a selected accessible model profile. Model receives purpose, instructions, policies, accessible binding
IDs and owned linked goals, with sample signal isolated as untrusted data. Strict decision validation rejects unbound
workflows/unlinked goals and incomplete dispatch choices. Response matches the frontend simulation contract, exposes
numeric token usage when provided, and explicitly says no operational action, no saved evaluation, and no activation
proof. One test verifies model invocation, no execution launch/persistence, and rejection of an unbound workflow. Full
budget enforcement and runtime scheduling/activation remain to implement; simulation is not evidence that those controls
exist.

## Simulation allowance checks (2026-09-28)

Simulation validates positive token/runtime settings, obtains the selected provider input-token estimate, rejects an
exhausted allowance before generation, and caps requested output tokens. Generation has a response deadline; timeout
explicitly does not prove a synchronous provider request has stopped. Reports estimated input, requested output limit,
allowance, deadline and cost_limit_verified=false. Extended simulation test passes for capped output, oversized-input
rejection without generation, and asynchronous timeout. Token estimation is not exact billing enforcement; cost caps and
full operator runtime budgets remain incomplete.

## Responsibility proposal and atomic draft creation (2026-09-28)

Added /operators/proposals/from-responsibility and JARVIS propose action. Deterministic proposal preserves the supplied
responsibility, defaults to shadow mode, and asks for review rather than inventing success criteria/resources. Creation
now accepts the frontend combined standing_order/resource_bindings payload, validates every resource before a single
aggregate save, and rejects lifecycle/identity injection. Proposal is ephemeral; creation is durable. New tests cover
saving the generated proposal and no partial record after an invalid binding. Full frontend save flow still calls a
missing heartbeat-trigger endpoint after draft creation; implement it before claiming screen setup works end-to-end.

## Durable Operator trigger setup (2026-09-28)

Added validated trigger contracts and aggregate persistence, owner-scoped list/create API, and JARVIS list/create
actions. Heartbeat intervals, timezone names, HH:MM active windows, aware one-off timestamps, and existing scheduler
cron parsing are validated. Firing timestamps are server-owned; identical retries reuse the stored trigger. Draft/paused
setup records keep next_fire_at empty and do not schedule work. Two new trigger tests pass; the existing API test was
extended and passed with actual POST/GET trigger requests. Activation, scheduling, event ingestion and calendar
edge-case dispatch still remain unimplemented; saved enabled=true does not mean an active schedule.

## JARVIS browser session continuity (2026-09-28)

Found that direct/approved generic chat tool calls generated a fresh conversation-tool execution ID for every
invocation. Managed browser ownership derives from that ID, so a later browser action could not reuse the earlier owned
session. Browser tools now receive a stable conversation-browser-{conversation_id} scope in all three chat dispatch
paths; other generic tools retain per-call IDs. An approved open/close dispatch test passes, proving equal scopes within
the conversation and a different scope for another conversation. This does not establish live browser interaction or a
conversation viewer. The existing run viewer only covers persisted workflow executions; a conversation-owner
viewing/control endpoint and chat panel remain needed.

### Conversation browser viewing checkpoint

Added owner-only conversation browser list, screenshot and close endpoints, using the same stable conversation scope as
JARVIS browser tool calls. Private PNG responses disable caching. Added a collapsible View browser panel to full chat,
reusing the run snapshot panel with separate query scopes and remounting on conversation changes. Closing the panel
revokes its image URL; closing a session is explicitly distinct from stopping agent work.

Validation: conversation and run browser API suites: 5 tests passed. The browser now shows the signed-in account again,
so live JARVIS and rendered chat panel checks can resume. No actual managed browser screenshot or chat session closure
has yet been verified through the UI. This is a refreshable snapshot viewer, not an interactive embedded browser.

### Live assistant goal-picker crash

Opening the assistant for the browser trial raised `Cannot read properties of undefined (reading id)` in
AssistantContextMenu: the frontend GoalOperatorSummary requires `goal`, while `_operator_goal_card` supplied only
flattened properties. Added the full goal record plus status_label, autonomy and stale, preserving existing summary
properties. Extended the operator-view API regression test; it passes. Reloading the actual assistant now renders JARVIS
and the existing second-brain conversation without the crash. Browser trial has been submitted through JARVIS.

### Managed browser tool exposure gap

JARVIS correctly reported no open_browser tool in its current available tools during the live trial. Setup only selected
computer-use MCP tools, overlooking built-in agency.browser tools. Setup now registers canonical managed browser
definitions and grants them when enable_computer_use is enabled; existing-agent reconciliation checks these grants, and
disabling computer use removes prior managed browser grants. Regression test covers initial setup, repair and policy
disable; passed. Retrying through JARVIS after the repair. Frontend restart exposed the View browser button in the live
conversation.

### Live browser runtime false challenge

After schema refresh JARVIS successfully called open_browser with keep_open, but reported Example Domain with session_id
null: the runtime falsely classified HTTP 200 cf-ray/server:cloudflare headers as a challenge because the page lacked
article markup. Browser engine launch itself succeeded. Changed classifier to require blocked status, challenge title,
or explicit mitigation headers rather than absent article markup. Eight challenge tests pass; rebuilt and recreated the
browser runtime after health reported zero active sessions/pages. Full main-agent setup suite: 13 passed, including
saved-schema reconciliation without approval-policy weakening. End-to-end retry pending.

### Verified JARVIS browser open, view and user close

Live conversation b8dd4a91-6801-448d-84bd-1c949d7021c3, 2026-09-28 16:50 Singapore: JARVIS called open_browser
for https://example.com with keep_open=true. Actual tool result status ok; title Example Domain; engine patchright;
interactive true; challenge none; session brs_a2YvTGyCAMugQdaDRdqFA6Tsg_-ckp9l. Refresh sessions showed this page in the
conversation viewer; View page displayed its real screenshot. Evidence: agency-chat-browser-live.png in the Codex
visualization directory. Pressing Close session removed it and the viewer showed no open browser sessions. This verifies
managed session opening through JARVIS, owner-scoped viewing and UI closure. It does not prove interactive embedded
controls, Chrome pairing, agent interruption, or all-feature automation.

### Generated package chat dispatch

The catalog advertises agency.tool.workspace.list, but the chat tool-management handler only implemented
list/get/propose tool definitions, causing the observed Unknown tool-management error. Added the generated package
listing branch using GeneratedToolWorkspaceService and preserving optional package_id filtering. Regression test passed.
Scaffold/publish chat dispatch and the full implement-test-register-use journey remain incomplete.

Live verification at 16:54 Singapore: JARVIS called list_generated_tool_packages successfully through chat. Returned one
package sample-generated-tool, registered_tools empty, published_tool_count 0, scaffolded. JARVIS accurately reported
static_checks_passed but code_executed=false and runtime_tests_verified=false. Screenshot
agency-generated-package-inspection.png captures the result. The earlier unknown-tool failure is resolved for package
inspection; no code was executed or published.

### Generated package mutation dispatch

Added chat dispatch for agency.tool.workspace.scaffold and publish. Both request a tool-execution approval before
invoking the existing workspace service; the accepted-approval path resolves the conversation profile again and rejects
disabled tool management. Inputs are validated against the tool contract. Results do not claim runtime test
verification. Two regression tests verify the service is not called before approval and is called after acceptance, for
scaffold and registration respectively. These use mocked service operations and prove routing/approval behavior, not
actual package creation or successful generated-code execution. Live scaffold and full implementation-test-register-use
trial remain to be performed.

### Shared equipable generated-tool operations

User requirement: all harness capabilities must be registry tools assignable to other agents/workflows/Operators; JARVIS
should retain broad policy-authorized access and improve workflows by creating reusable capabilities. Extracted
generated package list/scaffold/publish into generated_tool_tools.py, shared by chat dispatch and WorkflowToolExecutor.
Workflow calls require a persisted owned execution with matching workflow identity. Catalog scaffold/publish tools now
explicitly require approval; runtime assignment/approval enforcement remains outside the shared operation handler.
Generated tool publication adds agent_assignable. Eight routing/regression tests passed, covering workflow setup
families and chat generated operations; mutation service calls are mocked in these routing tests. Live cross-agent
execution, automatic JARVIS assignment after publication, and improvement-loop orchestration remain incomplete.

### Harness architecture documentation

Added docs/agent-harness.md and linked it from the development guide. It records the shared-tool requirement,
authorization/approval boundaries, intended improvement loop, browser/session rationale, stop semantics, Operator
limits, and evidence standards. Added a shared-handler comment explaining why validation belongs there and authorization
remains in callers. This documentation does not claim completion of the remaining automation work.

### Live scaffold and development persistence gap

JARVIS created note_evidence_check through approved scaffold tool at 17:02 Singapore (approval
5761a6df-ac2b-4871-a8d9-dbddeadb69a7), returning /app/generated_tools/note_evidence_check and accurately reporting no
implementation/testing/publication. The subsequent coding request failed because Uvicorn observed the generated Python
files and entered reload shutdown. Inspection also found no generated-tools persistence mount. Preserved the new package
to the repository with byte comparison, added its bind mount, excluded the generated root from reload, and recreated the
local backend using the current dev entrypoint. Actual Uvicorn FileFilter checks exclude package code and nested tests
while retaining app source; package manifest survives recreation. Implementation request remains unexecuted in the
composer and can be retried after health readiness.

### Agency implements and tests its package

At 17:11 Singapore, JARVIS completed note_evidence_check implementation, README and unittest tests through approved
run_command calls. Initial pytest proposal was rejected because the backend lacks pytest; no dependency was installed.
Its first unittest run failed with a generated-source escaping error. JARVIS reported that accurately but needed an
additional prompt to issue the repair instead of describing it. The corrected command returned exit_code 0, four tests
passed (valid strings, blank/whitespace values, wrong note type, wrong source-reference type). Code is pure and checks
presence only, not truth or source support. Generated file changes no longer restarted the backend. Package remains
unpublished and unassigned. Remaining orchestration gap: proactive repair/continuation should not depend on repeated
user nudges.

### Registration and tool-loop wording

JARVIS registered generated.note_evidence_check through the approved publish tool at 17:12 Singapore. Input/output
schemas and pure read-only settings were supplied in the approval; no agent assignment yet. A follow-up request to read
back and assign the tool stalled in prose, citing a one-tool-per-turn limit without making a call. This repeats the
earlier repair stall. Updated Codex adapter contract wording: one envelope per model response, successive calls within
the same user request, request the next actual tool rather than describe it, do not invent pending approval, and repair
recoverable failures within scope. Two adapter contract/parser tests pass. This is a prompt correction, not proof of
autonomous continuation; live retry remains necessary.

### Additive agent tool proposals and documentation tracking

Live follow-ups successfully read generated.note_evidence_check and JARVIS's agent record, but JARVIS again stalled and
declined to reproduce all 134 existing tool grants. The earlier adapter prompt change therefore does not establish
autonomous continuation. Added patch.add_tool_ids to chat agent-update proposals and a shared pure expansion helper. It
preserves existing grants, removes duplicates and rejects simultaneous replacement/addition. The focused regression
passes; live assignment and execution remain pending. The architecture guide records the remaining validation and
concurrency limitations rather than implying completion.

The repository ignores most new docs by default. Added an explicit exception for docs/agent-harness.md so this linked
architecture/rationale guide is included in source control along with implementation changes. Future changes must update
the relevant guide and this evidence log where live behavior is exercised.

### Live additive assignment and missing approval continuation

At 17:24 Singapore, JARVIS issued propose_agent_update with add_tool_ids for its own agent. The approval diff showed
only tool_ids changing from 134 to 135. Approval 2b9c26da-7b96-40ba-aa9c-0fb3c5499116 was accepted through the UI at 17:

25. No automatic follow-up was started: code inspection confirmed the HTTP approval path only scheduled setup
    continuation for workflow mutations. Extended that branch to saved agent and tool-definition mutations. Three
    focused tests pass, including real agent persistence before background continuation, existing workflow behavior, and
    provider failure without replaying the action. This correction is not retroactive to the already accepted approval;
    live registered-tool execution and a new approval continuation trial remain pending.

### Verified generated tool use through JARVIS

At 17:27 Singapore, after a follow-up request, JARVIS called the registered check_note_evidence tool with synthetic
Cedar inputs. The expanded tool-result card identifies generated.note_evidence_check and returns has_note=true,
has_source_reference=true, ready_for_review=true. Screenshot:
agency-generated-tool-executed.png in the Codex visualization directory. This proves the
scaffold/implement/test/register/equip/execute journey can succeed through Agency chat with guidance and approvals. It
does not prove unattended completion, the new approval-continuation fix live, or another workflow agent's execution. The
checker only measures presence; no factual verification occurred.

### Workflow reuse trial: overbroad automatic tool matching

At 17:28-17:31 Singapore, JARVIS inspected the draft review workflow, stalled once after readback with an unsupported
reset explanation, then proposed a workflow-local grant through propose_workflow_update. Its summary claimed only the
evidence checker, but the expanded payload also assigned file writing and browser typing, changed task grants, and
requested repository write permission. Rejected this proposal through Agency before application. The builder's automatic
enrichment had rescanned unchanged task text, including prohibitions, on update. Restricted update enrichment to
new/changed tasks; unchanged tasks (including empty grants) and metadata are preserved. The new regression passes after
fixing its required test-fixture fields; the other 13 builder tests passed in the suite. Live retry is pending. The
original workflow has not received the rejected grants.

### Verified cross-agent generated capability reuse

The corrected proposal at 17:36 Singapore contained only the registered checker, no file/browser grants and no
repository-write permission. It was approved at 17:37, producing workflow revision 2. Approval continuation ran but only
described next steps. The old conversation continued to make unsupported tool-mode claims.

A fresh Agency conversation (display ID 381c9b37), retaining the same goal and workflow IDs, made four successive real
calls: get_workflow, run_workflow, get_execution and list_execution_approvals. Run 7906e293-94d8-4c2f-a43b-ed8cbac2787c
completed on workflow v2 at 17:40. JARVIS then inspected the result and execution events on request. Expanded raw
records show event sequence 9 tool.call.started and sequence 10 tool.call.completed for generated.note_evidence_check,
workflow-local agent workflow-c0c5fc3c-8a3a-43bc-ad72-60ddba852a27-agent-2, matching tool-call ID
tool-call-0a20f80f-870b-4181-9ca1-e8670f847a9d. Result: all three presence booleans true, tool_success=true, latency
39.47ms. The model's review draft also includes that result. This is actual workflow-agent execution, not just a grant
or model claim. Screenshot agency-workflow-generated-tool-verified.png records the report.

Fresh-context success suggests accumulated conversation context contributes to stalls; it does not establish sole
causality. Automatic durable continuation, long-history recovery and stop propagation still need work. Full builder
suite rerun after fixture repair: 14 tests passed.

### Goal control owner boundary

Inspection found goal pause/cancel forwarded by goal/link identity without checking execution.created_by. Added matching
non-empty owner checks and a skipped-unowned count with partial_failure status. Tests exercise both pause and cancel
with a foreign direct goal link, foreign legacy link, ownerless legacy link and valid owned run. Full focused suite:
eight passed. Live disposable goal-stop trial remains pending; this does not claim active-process interruption is
verified.

### Live disposable goal cancellation: interruption not proved

JARVIS created disposable goal ad4786fe-0293-4bcd-bd6b-eb55d42a1d93 through approved create_goal, automatically launched
synthetic Willow execution 54eb5a3f-c2cb-4f37-900c-f47b6e7a450b, and requested cancel_goal. The catalog gates
cancel_goal behind another approval. Execution completed at 2026-09-28T09:46:50.086632Z while that approval was pending;
cancellation was accepted at 09:47:07.722006Z. JARVIS read back the execution and accurately reported goal=cancelled,
execution=completed, requested_execution_ids=[], cancelled=false. The original setup goal was not cancelled. Screenshot
agency-goal-stop-trial.png.

This proves goal lifecycle recording and continued tool use after goal approvals; it does not prove interruption of
active work. A user-requested stop should not need an additional agent approval round. The existing goal pause/cancel
catalog policy and legacy saved tool policies need a deliberate solution preserving owner checks; no approval policy was
changed in this trial. UI stop controls and active process termination remain to be exercised separately.

### Immediate owned-goal stop capability

Added registry tool agency.goal.stop to avoid the second approval that delayed the previous stop trial. It uses the
shared owner-scoped goal handler in chat/workflows and explicit owner/policy checks in API tool dispatch. Retry does not
resume work; foreign/ownerless control is denied. Existing cancel approval policy is unchanged. Seven shared setup tests
pass. Live interruption retry pending.

### Verified immediate stop of a started goal-linked run

JARVIS created goal 90a800bb-4ea8-4865-bbd8-83852f31330c (Immediate stop trial)
after normal creation approval, then continued without another user message:
run_workflow, stop_goal, get_execution. No stop approval was requested. Execution 7c3cdfad-4b65-4e5d-9661-c1044ae151d4
started at 2026-09-28T09:52:57.500330Z and was recorded cancelled at 09:53:16.396506Z. Expanded get_execution result
verifies matching goal/owner, status=cancelled, state.cancelled=true, final_output=null, node_outputs={}, and
completed_node_ids=[]. The stop result listed that run among requested controls with no failures. The main setup goal
was untouched. Screenshot:
agency-immediate-stop-verified.png.

This proves immediate stop reached a started native workflow through Agency chat and prevented a completed node result
in this trial. It does not prove rollback, termination of every external subprocess/provider request, distributed race
elimination, or cancellation across all runtime adapters.

### Operator creation payload gap

At 17:55 Singapore JARVIS inspected personal-workspace Operators, then proposed creation using lifecycle, constraints,
model_profile_id and standing_instructions. Those fields do not match the strict service contract. Rejected the approval
before execution. The registry payload description was too vague and chat asked for approval before checking whether
creation was valid.

Expanded contract guidance; extracted non-persisting OperatorService.preview_create and invoked it before chat creation
approval. Validation errors return to the model for repair. Seventeen focused Operator and conversation tests pass,
including invalid-then-valid model calls producing one approval and zero premature drafts. Live retry remains pending.
No background Operator is activated.

### Live Operator draft saved; simulation input repair

JARVIS saved Second Brain Review Steward, ID 12f3f8d8-2a4c-42a8-b814-de49acc1185a, in workspace personal after approval
at 18:00 Singapore. It read back the draft with standing instructions, model profile and the review workflow binding.
First simulation supplied signal.notes and failed because the service requires payload_summary. Its autonomous retry
guessed sample_signal_summary; rejected that malformed proposal before execution.

Added an action-specific simulation schema, exact payload_summary guidance and service error, and schema validation
before Operator approvals. Regression verifies invalid simulation returns to the model, then one corrected approval is
created. Creation repair regression still passes. Live simulation retry remains pending; the saved Operator is a draft,
not activated or scheduled.

### Correct simulation input reaches model estimation guard

The corrected payload_summary simulation was approved at 18:04 Singapore. Expanded prepare_operator tool output returned
status=error with
"Model did not provide a usable input token estimate". This verifies that the input-contract repair reached the bounded
simulation path, but does not establish a successful model decision preview. JARVIS proposed the identical simulation
again; another approval would not repair the estimator contract. The saved draft remains intact. Investigate the model
adapter estimate before another live retry; do not remove the budget guard merely to make this trial pass.

### Operator model preview verified after optional-count repair

At 18:10 Singapore, the pending identical simulation retry was approved through Agency chat after the fix. Expanded
prepare_operator output returned mode=dry_run, persisted=false, authoritative=false, placement.execution=none and
authoritative_result.action=none. The candidate decision proposed run_workflow with the bound Personal Second Brain
Review workflow and asked it to flag missing owner, deadline and supporting evidence, using only the supplied synthetic
Birch notes. comparison.action_performed=false; activation_verified=false.

This verifies a model-backed decision preview through the shared Operator tool, not workflow dispatch, scheduled
evaluation or background activation. Estimate metadata identifies the local harness method and
provider_output_limit_verified=false. The generic result redactor hides numeric token-estimate keys, which limits budget
visibility in the UI and should be corrected separately without exposing secrets. Sixteen Operator tests passed before
this live retry. Screenshot:
agency-operator-preview-verified.png.

### Retained Operator evaluation and autonomous readback

At 18:14-18:15 Singapore, JARVIS used prepare_operator action=evaluate with request_id=birch-retained-trial-1 and
synthetic Birch notes. After approval it called inspect_operator action=evaluations without another user nudge. Expanded
inspection output confirmed evaluation 7919b7e6-cd09-41b3-816a-c92012b11689, status=completed, standing-order version
32b19367-8140-4b20-b02e-339489d00186, started 2026-09-28T10:14:57.976646Z and completed 10:15:16.160547Z. The retained
candidate proposed the bound review workflow; authoritative action remained none. This proves persisted decision
inspection through Agency chat, not scheduled activation or dispatch. Seventeen Operator tests passed, including a SQL
persistence/readback and concurrent Stop trial. Screenshot:
agency-operator-retained-evaluation.png.

### Retained decision dispatch implementation, live trial pending

Added approval-required prepare_operator action=dispatch_evaluation, routing an owned retained decision through
ExecutionService and a linked goal. Focused test passes for missing bindings, unrelated goals, owner propagation,
duplicate reuse, changed retry input, and Stop during creation (created run cancelled; queue not called). This is
implementation/test evidence only. The next live trial must create a separate synthetic review goal through JARVIS, link
it to the draft Operator, approve exact workflow input for evaluation 7919b7e6-cd09-41b3-816a-c92012b11689, and inspect
the actual execution. Do not use the main setup goal or claim background activation.

### Operator dispatch live verified

At 18:20-18:22 Singapore, JARVIS created trial goal 6dbde3ea-6610-4094-ac66-960170b978df, linked it to the existing
draft Operator, and dispatched evaluation 7919b7e6-cd09-41b3-816a-c92012b11689 with the explicitly approved synthetic
notes input. It continued after each of three approvals without further user prompts, inspected the execution until
completion, then read the retained evaluation.

Expanded execution output verified run 4ae27d4f-862d-422c-8190-8ef129dbdea7, trigger_type=operator, native runtime,
matching owner/goal/Operator/evaluation, workflow revision v2, started 2026-09-28T10:21:44.740484Z and completed 10:22:
13.068404Z with error=null. The review_draft cited synthetic:birch and flagged missing owner, deadline and supporting
evidence. Expanded evaluation readback confirmed execution_id, dispatch_goal_id, exact dispatch_input and
dispatch_status=queued. That field records dispatch acceptance, not the current execution lifecycle; get_execution is
authoritative for completion.

This proves one approved retained-decision dispatch and subsequent result inspection through Agency. It does not prove
automatic scheduled activation, provider-wide cancellation, or recovery of interrupted preparing reservations.
Screenshot: agency-operator-dispatch-verified.png.

### Monitoring inspection and goal evidence repair

JARVIS inspected workflow configuration, monitoring events, execution and runtime governance at 18:23-18:25 Singapore.
It found monitoring enabled at standard level, but improvement-proposal creation/routing disabled. This is configured
policy, not proven missing tool access. It identified goal_missing_evidence for the trial's five criteria despite the
verified completed run.

With one follow-up directing evidence closure, it read the goal, attached five criterion-linked records, evaluated them,
and completed trial goal 6dbde3ea-6610-4094-ac66-960170b978df after approvals. The completion result recorded
completed_at=2026-09-28T10:29:03.649026Z. The main setup goal was not targeted. This verifies the existing
evidence/closure tools; autonomous closure needed a prompt in this trial. Added explicit planning-contract guidance
afterward; its future unprompted compliance remains unverified. Monitoring policy was unchanged. Screenshot:
agency-goal-evidence-completed.png.

### Workflow improvement proposal saved through JARVIS

At 18:30-18:32 Singapore, JARVIS listed existing proposals, created proposal-5992b18a1a2b (Add criterion-linked evidence
follow-up for goal-linked runs), and read it back. Expanded proposal-list result contained the persisted proposal. It is
a draft for workflow revision 2, referencing execution 4ae27d4f-862d-422c-8190-8ef129dbdea7, trial goal
6dbde3ea-6610-4094-ac66-960170b978df and finding 88ce912b-e4b7-445c-bdc3-5de1a1662b61. No proposed workflow behavior was
applied. This proves explicitly requested proposal creation works even though automatic monitor-generated proposal
creation is disabled. Screenshot:
agency-improvement-proposal-verified.png.

Separately fixed the observed chat redaction of numerical token accounting:
known non-negative integer metrics and the boolean verification flag are visible; credential fields, wrong-type values
and explicit tool redaction rules remain redacted. Focused regression passed. New-result browser readback remains
pending; historical redacted messages are not rewritten.

### Budget readback exposed layered redaction

At 18:46 Singapore JARVIS read the existing evaluation without rerunning it and reported input estimate 959, requested
output allowance 3041, total allowance 4000, local-estimator method, and both verification flags false. However, the
expanded stored tool-result card still showed redacted metrics. Do not claim end-to-end display verification from the
model's summary alone.

Added matching typed metric handling to ConversationWorkspace.tsx; its focused redaction-card test passes, including
retaining credential/string redaction. The stored card remains redacted after hot reload, indicating another upstream
persistence/observability redaction layer or already-redacted stored content. Next inspect
app/observability/redaction.py and the message persistence path, then verify a genuinely new readback. Do not
reconstruct historical secrets.

### Budget display verified after full reload

Read-only inspection of stored message 725b3550-e9ec-4c8a-8b75-366a97c72a37 confirmed budget metrics were persisted as
numbers and booleans, not redacted. No observability/persistence change was required. After reloading the idle browser
page and activating the latest result details with Enter, the expanded tool result showed input_token_estimate=959,
requested_output_token_limit=3041, total_token_allowance=4000, total_token_limit_verified=false and
provider_output_limit_verified=false. The earlier hot-reload observation did not verify the current display code. The
backend and frontend fixes are now verified against a fresh Agency readback; old stored redactions were not
reconstructed. Screenshot: agency-budget-metrics-verified.png.

### Generated tool publication rejects unfinished scaffolds

Implemented a shared source-readiness gate before publication imports or registry writes. Published definitions retain
source hashes/static validation, explicitly not runtime-test verification. The successful publication test now replaces
the scaffold with a small implementation. The rejection test verifies no import and no saved definition. Corrected its
initial async test class and slotted-instance mock errors; the final run executes all five tests successfully. Live
publication through JARVIS remains to be verified; do not claim a full test-evidence gate.

### Publication retry exposed malformed command JSON

At 18:54 Singapore, JARVIS inspected the existing generated package and registered tool, then failed before a test
command was issued: Codex CLI returned invalid arguments for Agency tool run_command. No test or publication occurred in
that attempt. Added one bounded adapter regeneration for malformed argument JSON, shared by sync/async paths, with two
passing regression tests. Next retry the existing note_evidence_check tests/publication through JARVIS and inspect
source validation metadata. Preserve its existing permissions and assignments.

### Publication verification: tests pass, continuation fails

At 18:56-18:59 Singapore, retry reached run_command approval. JARVIS first chose pytest, which was not installed, then
inspected the existing unittest-based tests. It stopped claiming the tool interface changed. A follow-up supplied the
built-in unittest command; the approved Agency run completed all four package tests. JARVIS again stopped with an
unsupported tool-interface-reset claim instead of republishing. No new publication occurred. This repeats the
long-conversation continuation symptom; prioritize actual prompt/history/tool-loop recovery rather than describing
publication as verified or installing unnecessary dependencies. The bounded JSON regeneration change permits retry but
this trial does not prove that its internal retry branch was exercised.

### Context accounting undercount corrected

Code inspection after repeated premature continuation exits found
_estimate_history_tokens counted plain_text only, ignoring serialized tool payloads. Corrected history and model-message
estimates to include tool results/arguments. Two focused tests pass, including a large-result compaction-threshold case.
No live claim that continuation is repaired: context-pack configuration and model behavior still require investigation,
and publication retry remains pending.

### Existing compaction generator and configuration inspected

Read-only inspection confirmed an automatic deterministic handoff generator in
`_ensure_context_pack_for_prompt`; it is not missing. Runtime context-pack support is enabled, but automatic creation,
prompt injection and history compaction are disabled. The trial chat contains 170 messages and approximately 87,351
estimated history tokens. No configuration changed. Existing-pack freshness needs review because generation skips when a
pack already exists. Long-chat continuation and same-definition tool publication remain unverified; this is not causal
proof.

### Context-pack coverage repair

Implemented provenance-bounded history trimming and stale-pack refresh. Raw messages beyond the recorded pack boundary
remain visible; missing provenance keeps the full history. Tool-call/result boundaries and unresolved calls are
retained. Five boundary tests plus two accounting tests and three existing conversation integration tests passed. No
live setting was enabled and no publication was retried in this step. This is a verified range-safety fix, not proof
that the long-chat continuation symptom is resolved.

### Injected-pack consistency verified in tests

History removal now consumes the same pack snapshots used to build the prompt, rather than looking them up again. Turns
without injected packs preserve history. Seven boundary/injection tests pass; existing-pack and auto-created-pack
conversation tests also pass. No runtime setting or account access changed, and this step does not establish live
approval-continuation recovery.

### Tool-result evidence preserved for handoff

Tool-result transcript conversion now reads the stored payload instead of the short display label. Deterministic handoff
rendering includes bounded recent outcomes with source message IDs and a historical-evidence qualifier. Two new focused
tests and all 29 existing conversation-compaction tests passed. This improves continuation context but remains lossy;
source records must be consulted before repeating actions or claiming completion. Runtime compaction flags remain
unchanged and live continuation has not yet been retried.

### Live publication retry after context repairs (19:13-19:14 Singapore)

The previous chat was terminal. Backend reload was waiting on open connections, so the idle backend was restarted and
startup completed before the retry. Through the existing JARVIS chat, requested same-definition republication and
readback of
`generated.note_evidence_check`, preserving schemas, security, tags and grants. JARVIS successfully called `get_tool`,
then returned final without publication. It claimed control shifted to a "one-tool Agency envelope" after inspection. No
tool failure was reported. The adapter's current contract explicitly permits one tool per model response and continuing
calls within the same user request. This is evidence of premature model termination despite that instruction; it is not
evidence that the publication tool is unavailable. Compaction flags were still disabled, so this retry does not exercise
the new context-pack fixes. Screenshot: `agency-publication-continuation-gap.png` in the Codex visualization workspace.
Publication and source-validation readback remain pending. Avoid claiming the tested context fixes resolve this live
behavior or blindly replaying completed tools; recovery must preserve completed actions and user stop control.

### Continuation contract placement change

After inspecting the live envelope-related premature final, added an explicit current-turn reminder after the
potentially large CLI tool catalog. It preserves approval and cancellation and forbids replaying completed mutations.
All three argument-repair/contract tests passed. No new live publication result yet; do not claim this prompt adjustment
fixes premature termination without that evidence.

### Publication continuation succeeds; SQL metadata loss discovered

At 19:17-19:18 Singapore, JARVIS requested publication, obtained local trial approval, and automatically called get_tool
and list_generated_tool_packages. This verifies continuation for this trial after the contract-placement change; it does
not establish reliable recovery in every long conversation. Initial submission during backend startup failed and
remained in the composer; it was resubmitted after startup completed.

Publication succeeded, but get_tool returned empty framework_hints.metadata and tags. Package inspection separately
reported static_checks_passed and hashes; that does not prove catalog persistence. Tracing SQLToolRepository confirmed
it omitted those fields. Added a migration and corrected mapping, with one database round-trip test passing for
create/update/fresh reads. Backend restart applies the migration; post-fix live republication/readback remains pending.
Screenshot:
agency-publication-readback-metadata-gap.png in the Codex visualization workspace.

### SQL provenance verified through JARVIS (19:39 Singapore)

After migration, JARVIS republished generated.note_evidence_check using the same callable, schemas, description and
security. Local trial approval was granted; JARVIS automatically called get_tool and returned a verified summary.
Expanded get_tool output contained framework_hints.metadata.generated_tool.source_validation, status
static_checks_passed, no findings, and source hashes:

- __init__.py: b5c9d67df50509405e599b2cb1e61fad7c8566bcf29030b7949179c76e0522f9
- tools.py: 3836f7b63491e49d6ff82c5c76dd2ba27e0aeb677d4a0551d4c00312b576c8de

The saved definition also retained display_name and the three generated-tool catalog tags. code_executed and
runtime_tests_verified correctly remained false; the previous four passing unittests are separate evidence. No
additional grants or assignments were requested. This verifies live SQL provenance persistence and this
approval-to-readback continuation, not general long-chat reliability. Screenshot: agency-tool-provenance-verified.png in
the visualization workspace. The broader setup goal remains incomplete.

### Scheduler goal-stop gap repaired in tests

Inspection found existing goal continuation in WorkflowScheduler but no goal status guard. Added rejection of
paused/terminal goals before creation, current state reload before linking, and a pre-queue check with cancellation of a
newly created run when Stop wins. Four focused tests passed, including a pause during creation and the existing
create/continue paths. No live schedule trial yet; distributed race and ownership coverage remain incomplete. The
broader goal cannot be declared complete on these tests alone.

### Owner-bound schedule cancellation tested

The earlier scheduler guard left a control gap: executions were attributed to
`scheduler`, whereas goal Stop accepts only executions owned by the goal's actor. Managed schedule create/update now
binds the authenticated actor and checks linked goal ownership; bound scheduled executions inherit that actor. A test
created a bound goal and schedule, triggered a run, cancelled the goal, and saw that execution in
requested_execution_ids with no skipped-unowned count. A second test rejected foreign goal binding and management. All
23 scheduler tests passed. This is code/test verification; no live schedule run through JARVIS yet.

### Live owner-bound scheduled Stop: failure then verified repair

First synthetic trial: JARVIS created child goal 337b6e5b-a92c-4988-b3f7-a57d3d5ce50d and disabled manual schedule
52aa3c53-3ab6-4b47-993f-cf5f8b8e0eaa. It recovered from an invalid
`trigger` object field, created the schedule, triggered execution 726f57bd-4184-405a-bd8e-637b7a76f9f0 and stopped the
goal. Stop reported partial_failure, requested_execution_ids=[], skipped_unowned_count=1. A direct readback showed the
run was created_by=scheduler and ultimately completed. The root cause was generic shared tool routing dropping the
conversation actor.

After actor propagation through ToolRegistry/ToolExecutionContext and the workflow tool adapter, a fresh JARVIS trial
created goal 30de95ac-2da7-4a45-b568-d080b912b86d and disabled schedule 14ff0804-163c-4d19-91b2-a03a0b006084. The saved
schedule recorded schedule_owner_actor=50ca7a93-a745-4ba4-adbd-4158d0c10b19. JARVIS triggered it once and immediately
stopped the goal. Stop recorded requested_execution_ids=[66568b07-0001-4aaf-b657-a0c90cb54f54], failed_execution_ids=[],
skipped_unowned_count=0. Expanded get_execution returned status cancelled, state.cancelled=true, created_by equal to the
goal owner, matching goal_id and schedule_id, and no final workflow output. This is live verification of the repaired
Stop path, with synthetic local input and no external sends or account use. Screenshot:
agency-scheduled-stop-owner-verified.png in the visualization workspace. The broader main setup goal remains
planning/incomplete.

### Schedule ownership on reads and user events (2026-09-28)

Following the successful live scheduled Stop trial, inspection found that schedule list/get still returned all users'
records and the authenticated event endpoint fanned out to every matching schedule. Authenticated HTTP and shared tool
reads now expose only schedules whose verified `schedule_owner_actor`
matches the caller. Ownerless legacy schedules are hidden from user reads and cannot be claimed through patch. User
event dispatch filters to owned schedules and rechecks ownership at fire time; internal scheduler dispatch remains
global. A route test creates two users' matching event schedules plus an ownerless legacy schedule, verifies reads and
foreign/legacy mutations are denied, and verifies each user's event fires only their own schedule. The shared tool test
verifies list/get isolation. Four focused tests passed. Live JARVIS verification of this new read/event boundary is
still pending; the earlier successful scheduled Stop trial covers owner propagation and cancellation, not isolation.

### JARVIS schedule-read follow-through gap (2026-09-28)

A live request through the Agency chat asked JARVIS to list visible schedules and get both owner-bound schedule
14ff0804-163c-4d19-91b2-a03a0b006084 and legacy ownerless schedule 52aa3c53-3ab6-4b47-993f-cf5f8b8e0eaa. The first turn
merely acknowledged the request. A follow-up explicit instruction made JARVIS call agency.schedule.list; the result
showed one visible schedule, 14ff0804-163c-4d19-91b2-a03a0b006084, with owner 50ca7a93-a745-4ba4-adbd-4158d0c10b19.
JARVIS then ended the turn and truthfully reported it had not made either get call. Thus list visibility was
live-verified, direct get isolation was only test-verified, and multi-step follow-through failed in this trial despite
remaining tool budget.

The main-agent planning contract now requires each requested available tool action and readback before a final reply
while budget remains, and forbids a mere acknowledgement as final. This prompt-level repair remains to be retested live;
it is not a durable turn resumption engine. The backend reload was stuck on an open connection during the first request,
requiring a local service restart before JARVIS could process the retry. That first failed request did not verify any
tool behavior.

### Live JARVIS schedule readback after follow-through instruction (2026-09-28)

After the instruction change and backend restart, a new Agency chat turn asked for both pending get_schedule calls
before replying. JARVIS called agency.schedule.get for 14ff0804-163c-4d19-91b2-a03a0b006084 and returned the saved
disabled manual schedule, workflow binding, owner 50ca7a93-a745-4ba4-adbd-4158d0c10b19, and last execution
66568b07-0001-4aaf-b657-a0c90cb54f54. It then called get_schedule for legacy ownerless
52aa3c53-3ab6-4b47-993f-cf5f8b8e0eaa, which returned status=error, "Schedule ... was not found." JARVIS reported those
separately. Together with the earlier list result, this live-verifies user-facing read isolation for one owned and one
ownerless schedule and demonstrates both requested calls completed in that turn. Screenshot:
agency-schedule-ownership-read-verified.png in the visualization workspace.

This is one successful prompt-level follow-through trial, not proof the model will always finish arbitrary multi-step
tasks. The broader setup goal remains open, and event-dispatch cross-owner isolation is currently test-verified only.

### Generic chat tool identity regression caught by main-agent suite (2026-09-28)

The broader main-agent conversation suite exposed an unbound local variable in one generic direct-reply tool path after
actor propagation was added. This caused safe non-Agency tools such as the test echo tool to return an error instead of
their output. The path now loads the saved conversation into a dedicated `tool_conversation` variable before every
generic call and passes its authenticated owner to ToolRegistry. Both directly affected tests pass again. This
illustrates why shared harness identity changes need the full chat suite in addition to schedule-focused tests.

The full 69-test main-agent conversation run after the identity fix had one remaining assertion failure: a computer-use
test expected the complete main-agent tool list to contain only its old system families. The harness has since added
other equipable families (including browser and setup tools), so the test now asserts its baseline system tools are
present and that the exact computer-use grants are the two visible test tools. That targeted test passes. The full
69-test suite has not been rerun after this assertion-only repair; the prior run had no other failures.

### Fresh-chat Operator audit and event activation path (2026-09-28)

A new Agency chat inspected the existing personal Operator and setup goal through JARVIS. JARVIS read the Operator and
its evaluation history, reported status=draft, no active or future firing time, no triggers, and one completed shadow
evaluation. It correctly distinguished the completed preview decision from an activated monitor or dispatched workflow.
It also read the saved setup goal as planning. This live check exposed the missing activation path rather than an agent
prompt failure.

Added a bounded event activation service, owner-scoped API routes and shared Operator tools. The activation preflight
rejects unlinked or stopped goals, missing model/standing order, non-event triggers and unsupported auto-dispatch. An
authenticated named event retains one decision with source trigger identity and idempotent retry; Stop blocks further
events. No timer or workflow auto dispatch is claimed. Two focused event tests pass, including tool routing, preflight
rejection, retry reuse, retained-result truthfulness and Stop. Live JARVIS event delivery is still pending.

### Live synthetic event Operator trial (2026-09-28)

In fresh Agency chat fae86992-3d54-4e03-9e53-8a5617b17e03, JARVIS created child goal
16280322-cb2e-4444-a5bf-5879a2db78ce and disposable Operator 418ce513-bcc7-4374-b093-aebaca287716. It linked that goal,
configured event trigger 786e67e6-2e20-42ed-ae32-5cce2eb7abe0, activated the bounded event path, delivered
synthetic-event-trial-1, inspected completed evaluation 14ba892e-886a-4a39-9a89-9bd8dd97d5ea, then stopped the Operator.
The retained result reports persisted=true, activation_verified=true, mode=retained_evaluation, decision=no_action,
dispatch_status=not_requested, execution_id=null and workflow_dispatched=false. Stop control requested cancellation of
the linked trial goal and reported no failures. JARVIS attached trial evidence to that goal. No personal content or
external account was used. Screenshot: agency-event-operator-trial-verified.png in the visualization workspace.

The first create_trigger request placed event_type both in metadata and at top level; the service rejected the extra
field after an approval. JARVIS repaired its request itself. The equipable tool schema now documents and validates the
accepted trigger shape before approval. This test also exposed interaction cost: creating a goal, draft Operator,
linkage, trigger, activation and evidence required six separate approval decisions. A future bounded transactional setup
tool could collapse these while retaining review and Stop. Event delivery succeeded because JARVIS explicitly invoked
the shared event tool; no background event source is yet attached.

### Timed Operator worker implementation (2026-10-03)

Reinspection confirmed clock triggers remained configuration only. Added the shared activate_timed action, HTTP
activation route, persisted next deadlines and a lifecycle-managed Operator worker under the workflow scheduler switch.
Timer reservation and trigger advancement share the SQL aggregate compare-and-swap; tests force two workers to read the
same revision and verify one provider call. Other tests verify restart readback, one-shot consumption, Stop during
evaluation, missed heartbeat coalescing, linked-goal pause and unsupported pacing rejection. Active event and manual
evaluation also recheck linked goal and owner/resource access, closing the stale-grant gap observed during worker
implementation.

The combined Operator suites passed 29 tests after adding the timed HTTP route, busy-event and cron regressions;
workflow scheduler plus shared setup-tool suites passed 33 tests. Timer chat verification is pending: the in-app browser
currently displays the Agency sign-in screen, and renewed sign-in has been requested. No user Operator or account has
been activated by this change. This supplies autonomous decision wakeups, not automatic workflow execution or full
second-brain ingestion. See the harness guide for explicit remaining limits.

Timed activation tests now exercise the equipable prepare_operator tool rather than only the service. A separate cron
test verifies UTC deadline persistence and advancement after a missed firing. Event last_fire_at and reservation now
share one CAS; a rejected busy delivery leaves the running decision unchanged.

### Read-only activation preflight (2026-10-03)

Inspection exposed a usability gap: resource health alone did not tell JARVIS whether activation would succeed before
requesting human approval. Added the shared readiness inspection action and owner-scoped HTTP route. Readiness and
activation use the same validators; timer deadline proposals are detached and never saved. The two Operator suites
passed 32 tests, including readiness nonmutation, foreign-owner rejection and Stop invalidating a prior ready result.
The shared workflow tool executor also exercises readiness so this capability is available to equipped workflow agents.
Live verification still awaits Agency sign-in; no credentials were bypassed and no personal Operator was activated.

The shared workflow setup suite plus SQL readiness regression passed all 10 tests. Backend reload completed
successfully; live readiness/timer chat trials remain unverified because the local browser session is at sign-in.

The broader main-agent conversation regression suite passed all 69 tests after the readiness/catalog changes. The
materialized tool schema accepts readiness with an Operator ID and rejects it without one. These are code/runtime
contract checks, not a substitute for the pending live JARVIS trial.

### Explicit Operator resume (2026-10-03)

The control audit found that paused Operators had no resumable path. Added an approval-required prepare action and
authenticated HTTP endpoint, with shared activation validators and readiness inspection for paused records. Stop remains
terminal. Resume requires runnable linked goals and never resumes their runs. Heartbeat/cron cadence restarts from now;
expired one-shots are rejected. Tests exercise the shared prepare tool and owner isolation, paused-goal blocking,
preserved activation timestamps, fresh deadlines and Stop rejection. Live chat verification is still pending local
sign-in.

Validation: all 44 Operator/shared-workflow tests passed, followed by three additional regressions for a Stop racing
validated resume (SQL revision conflict), foreign-owner/never-activated HTTP rejection, and approval/schema enforcement.
The backend reloaded successfully and health returned 200. These checks verify the implemented resume contract; they do
not prove live JARVIS behavior.

### Fixed-plan automatic continuation (2026-10-03)

The next audit found that timer/event decisions could not autonomously reach a workflow. Added opt-in fixed-plan
continuation through the existing dispatch service. Activation/resume requires the exact plan in its approval payload
and stores a server-owned grant. Decisions may select only that workflow and goal; model-proposed input is ignored. A
lifetime max_runs allowance counts durable reservations, including failed attempts. Default Operators stay
evaluation-only.

SQL tests exercise timer wake -> retained decision -> fixed-input queue, exhausted allowance, restart continuation, Stop
during create, decision/goal mismatch and missing or changed approval plan. The normal execution service is mocked in
these contract tests; a queued real workflow and successful actions still need live verification through JARVIS. Sign-in
is pending and no personal Operator or account was activated.

Validation: all 51 Operator/shared-tool tests passed. Two additional checks then passed: real ExecutionService creation
preserves owner, goal linkage, approved input and evaluation trigger identity (mocked only at the worker queue
boundary); two simultaneous SQL dispatch claims reserve the allowance once. A transient syntax error in a concurrently
edited integration registry prevented those two checks initially; it was corrected by the concurrent work before the
rerun. Backend startup completed successfully. Live chat/action completion is unverified.

### Actual runtime dispatch trials (2026-10-03)

Two tests passed through the actual workflow runtime after timer-triggered automatic continuation. One finished with the
deterministic expected output and execution.completed event. The approval-required workflow waited without a completed
tool-call event, then Operator Stop cancelled its run and linked goal. Creation, queueing, worker execution and
cancellation were not mocked. The Operator decision and workflow model are synthetic clients; this proves runtime
integration, not real model decisions or the interactive JARVIS setup journey. The first run exposed incorrect expected
output/event spelling in the test; those assertions were corrected to the existing client's output and domain enum.
Agency's browser remains at sign-in, so live chat verification is still pending.

### Generated capability inspection and static publication (2026-10-03)

The parity audit found package details available in the service but absent from the equipable listing tool. Detailed
read-only inspection now returns README, manifest, file inventory and validation through the shared workflow tool path.
Publication's callable check now uses the syntax tree rather than executing module imports, and rejects definitions
outside the selected package. Tests exercise async functions with a top-level exception (registration does not run it),
absent/nonfunction callables, cross-package modules, and README inspection through the workflow executor. Runtime tool
behavior, version pinning and live JARVIS setup still require separate verification; sign-in is pending.

Validation: 17 generated-workspace/shared-tool tests passed on the initial run; the remaining new publication test
failed because its fixture supplied an empty input schema. After using the required object schema, that test passed as
well. The runtime-code exception fixture confirms registration checks declarations without importing the module.
Detailed package inspection remains read-only.

### Generated capability source versions (2026-10-03)

The execution audit found ordinary Python import caching could reuse old authored code after republication. Added
registered-source verification and immutable-byte version namespaces to the shared Python executor. All 17 generated
version, workspace/publication and ordinary tool-registry tests passed. Tests verify changed source is rejected,
republished equal-size/equal-timestamp code runs the new version, an old async call imports its old relative helper
after an upgrade, added files require republication, and legacy definitions need provenance. This covers package Python
source, not installed dependencies, external imports or data. Live JARVIS tool creation/upgrade verification still
awaits local sign-in.

After updating scaffold guidance and rejecting unsupported nested entrypoint modules at publication, all 22
generated-workspace, source-version and shared workflow setup tests passed. The running backend's watcher is waiting for
existing connections to close before reload; it was not force-restarted because other work may be using those
connections. Subprocess tests use the current source, while live loaded-server/JARVIS verification remains pending.

### Equipped generated-tool runtime testing (2026-10-03)

The next audit found a tool-testing HTTP service without an equipped-agent tool, and ownerless test records. Added the
approval-required shared generated-tool case action and authenticated test owner recording. Cases run real registered
source, retain owned goal/parent-linked execution evidence and compare explicit expected output plus output schema.
Testing does not rewrite the registry or claim general correctness. Stop/deadline handling discards late results and
prevents later cases. Python imports and synchronous calls now run off the event loop; cancellation does not kill their
threads or undo side effects.

The initial broad compatibility run passed 21 tests. The four new case tests initially had an incomplete Execution
fixture; after specifying its required runtime adapter, all four passed. They verify owned evidence without definition
rewrite, assertion failure/foreign-goal rejection, Goal Stop and deadline batching. All 69 main-agent conversation
regressions passed. Live JARVIS setup/approval still awaits local sign-in and the backend's connection-draining reload.

The final six case-testing and real native Operator/workflow checks passed after preserving the latest execution
metadata on completion/cancellation. Existing control requests are not overwritten by the old test record. Source
versions and ordinary tool API compatibility also passed during this turn; the broader 69-test main-agent suite passed.
Cross-worker stop races remain part of the overall harness control audit, not a claim proven by these in-memory
execution store integration tests.

## 2026-10-03 — Recover a backend reload held by an open connection

Observed Docker backend `running unhealthy`, an internal `/health` request timing out, and Uvicorn logs at
`Waiting for connections to close` after a requested source reload. Process inspection confirmed a live sleeping spawned
worker, not a missing process. A read-only database query found no executions in running, pending, waiting_for_approval
or paused states. This was affirmative shutdown-state and execution evidence, not a restart based solely on elapsed
observation time.

Added `BACKEND_GRACEFUL_SHUTDOWN_SECONDS` (default 30; 1–300) to the Docker entrypoint, compose environment and example
environment. Both reload and regular server commands pass the deadline. Validation runs before dependencies/migrations.
The first launcher test exposed huge numeric values passing POSIX comparisons; length validation fixed that. An isolated
real Uvicorn test holds an ASGI stream open, terminates the server, and confirms its one-second drain cancels the
pending request and exits. Uvicorn may re-raise SIGTERM after cleanup, so the test accepts that exit status as well as
zero, while requiring the timeout evidence.

Validation: 17 checks passed across backend entrypoint, tunnel preference and Windows frontend fallback. A wider initial
18-check run had two existing identity boundary errors: tests look for `ensure_internal_api_key`, absent from the
current Unix and Windows launchers. Those failures are unresolved and are not represented as passing. No identity
configuration was changed by this drain fix.

Recovered the already draining backend with a container restart after the active execution check. Confirmed Docker
healthy, `/health` HTTP 200, and PID 1 arguments containing a 30-second drain deadline. This deadline bounds
connection/task drain; it does not bound ASGI lifespan cleanup or terminate external side effects.

The Agency browser still displays its sign-in screen. Timed Operator, automatic dispatch, resume and generated-tool case
testing remain pending live JARVIS verification; prior runtime tests are not a substitute for that product evidence. The
overall harness goal remains active.

## 2026-10-03 — Validate and fence agent capability assignment

Inspection found the shared additive patch preserved existing grants but allowed new unregistered IDs, and approved full
agent definitions used unconditional save. Added reusable new-grant registry validation to proposal and approval,
retained the reviewed baseline in approval payloads, and added `save_if_definition` to the in-memory catalog and SQL
agent repository. SQL performs one conditional UPDATE matching every persisted field, including grant lists and
metadata. A stale preflight keeps the approval pending. A race after acceptance retains approved status with
`agent_mutation_status=conflict`, raises an actionable error and does not overwrite the winning edit. Proposals without
a baseline require fresh review.

The initial 71-check run passed 69 and had two new fixture permission errors:
the test actor was operator-1 while the conversation owner was user-1. Corrected the fixtures without changing
permission checks. The final five focused tests passed: missing/deleted registry grants; stale proposal; post-acceptance
race; positive approved agent persistence with continuation; and SQL competing writes plus disabled-agent protection.
Backend remained healthy after source reload.

This improves the existing registered `agency.agent.propose-update` chat path. It does not establish workflow-agent
proposal parity or atomic workflow embedding synchronization, and registry deletion can still race the final cross-table
write. Runtime testing of a generated capability remains a separate approved operation. Live assignment through JARVIS
awaits local sign-in; the harness goal stays active.

## 2026-10-03 — Workflow agent improvement proposals reach owner review

The contract runtime already implemented agent proposal creation, but workflow calls had no reliable inherited approval
conversation. Added a workflow adapter bridge for the existing equippable `agency.agent.propose-update` tool and an
optional `conversation_id` schema field. It derives the owner from the saved run, checks the equipped requester against
the persisted workflow, verifies the review chat owner/policy and run/goal state, then creates an assistant-origin
review request with requester and execution provenance. The bridge shares the existing proposal/approval service and
conditional agent write. It applies no patch itself.

The first test fixture omitted WorkflowDefinition.entrypoint; three setup errors were corrected. The next 14-check
adapter/setup run passed. After adding a Stop recheck following profile lookup, seven focused adapter/chat/SQL checks
passed. An additional positive adapter-to-approval check passed after extending it to prove an actual additive tool
grant, with instructions preserved. These are service/adapter tests, not evidence that a provider-driven workflow
performed the journey. There is no atomic transaction spanning Stop and conversation inserts, and no new chat is created
automatically when a run lacks an owned destination. Live JARVIS verification is still waiting for local sign-in.

## 2026-10-03 — Recover unstarted approval continuations

Inspection confirmed that pending follow-up metadata was durable but no startup worker consumed it, and HTTP background
callers had no atomic claim. Added pending queries and conditional continuation transitions to the SQL and in-memory
approval repositories, shared claims in the conversation follow-up, and a configurable application recovery loop. Both
worker and background paths check chat/source-run/ linked-goal controls before generation. They never replay the
approved mutation or reclaim uncertain running work. Shutdown cancellation retains interrupted status.

The initial seven-check run had one new fixture error: ConversationStatus does not include closed. Corrected the fixture
to archived. Eight continuation/chat checks then passed, including a fresh SQL repository, competing claims, retained
provider failure, approved agent continuation and workflow continuation. SQL was exercised with SQLite. A read-only live
check found the backend healthy and 35 completed continuation records, with no pending/running records; this is not
proof of a live restart recovery journey. The new lifespan check separately verifies that application startup starts the
recovery worker and shutdown cancels it.

Remaining limits: mutation and pending-marker persistence are not one transaction; running work after a hard crash is
not automatically reclaimed; claims coordinate one approval, not all simultaneous chat activity; pre-generation control
checks are not a global transaction with subsequent model/tool actions. Live JARVIS restart verification awaits local
sign-in. The overall goal remains active.

## 2026-10-03 — Reuse signed-in Chrome for live JARVIS inspection

At the user's instruction, selected the existing Chrome Agency workflows tab instead of the unauthenticated in-app
browser. The page displayed the signed-in user, and navigation to Assistant reopened the existing setup-goal
conversation. Submitted a read-only request through JARVIS for goal, Operator readiness and Agency's desktop Chrome
pairing status. The UI retained Get Goal, Inspect Operator and Desktop Chrome tool calls/results and a completed
assistant turn.

Live readiness evidence: goal 8903cc18-6571-425c-809e-5bbd11444b97 remains planning; Operator
12f3f8d8-2a4c-42a8-b814-de49acc1185a remains draft with no triggers and null activation timestamp. Both event/timed
readiness modes report false with the linked-goal ownership/runnability blocker. No activation, dispatch or account
connection was requested. This verifies the new readiness tool through JARVIS, not the timed activation or
automatic-dispatch journeys.

Agency's own desktop_browser status reported not_paired, browser desktop_chrome, requires_extension true and
pending_action null. Codex's Chrome control is a separate extension session; it does not prove Agency can control the
same tabs. The sign-in blocker for JARVIS is resolved. Agency extension pairing, timed trial, generated-case testing and
further feature journeys remain outstanding.

Screenshot: C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-jarvis-readiness.jpg

The code audit also observed SQLAgentRepository lacks graph_context serialization and AgentORM has no corresponding
field. No graph-context persistence fix was applied during this live turn; inspect runtime overrides and add persistence
coverage before claiming agent context settings survive SQL reloads.

## 2026-10-03 — Existing signed-in Chrome: generated-capability SQL repair and retry

Used the user's already authenticated Chrome Agency tab, not a new browser login. JARVIS inspected `note_evidence_check`
and its registered source hashes, created owned child goal `6e64bf52-bcde-4c18-9d24-f466aafba949` beneath setup goal
`8903cc18-6571-425c-809e-5bbd11444b97`, and continued after its scoped approval to prepare the two-case
`agency.tool.workspace.test` request. This verifies normal approved-action continuation, not recovery after a crash.

The first approved trial failed before runtime because PostgreSQL rejected the nonexistent `workflow_id=tool-test`
foreign key. Its attempted ID
`tool-test-66d1e344-0da0-4e8d-9e04-b63082e73549` was not retained and is not counted as an execution or a passed
assertion. Codex corrected standalone evidence to use
`workflow_id=null`, preserved the foreign key for actual workflow references, and applied migration
`20261003_0002_tool_executions` to the local PostgreSQL database. No artificial workflow or workflow dispatch was
introduced.

Checks: five generated-case tests passed, including a new SQL foreign-key test that runs two cases, reloads goal-linked
records/events, and rejects a nonexistent non-null workflow ID. A further 25 execution repository/API visibility/run
summary and tool registry API tests passed. Total: 30 regression checks passed.

JARVIS retried the exact cases with a fresh scoped approval and a ten-second response deadline, then read both owned
execution records and the child goal:

- `tool-test-aa8eaee0-699c-4fcf-a6f9-02bd0cebe844`: completed, case 0 passed; synthetic Maple note plus `[V1]` returned
  all three presence/review booleans true.
- `tool-test-57a16320-b426-43a9-a573-63c2df496e47`: completed, case 1 passed; same note with a single-space reference
  returned `has_note=true`,
  `has_source_reference=false`, `ready_for_review=false`.

Goal readback retained both IDs; records retained null workflow IDs, owner, source version hashes and case-specific
output/schema assertions. No source rewrite, republish, tool assignment, personal import, account connection, Memory
write, Persona publication, workflow dispatch or existing Operator mutation occurred. Passing two supplied cases is not
general tool correctness or safety evidence. The child goal remains planning; the overall setup goal remains unfinished.

Screenshot of JARVIS's visible result:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-generated-tool-trial.jpg`. Agency's own desktop
Chrome bridge still needs pairing (`not_paired`); Codex's ability to reuse this Chrome tab does not establish Agency's
browser access.

## 2026-10-03 — Persisted knowledge settings and synthetic Persona draft

Repository audit confirmed SQLAgentRepository omitted AgentDefinition.graph_context on write/read. Added
`agents.graph_context_json` with full create/save/update/read serialization; the approval compare-and-write includes the
new column. Migration
`20261003_0003_graph_context` fills old rows with frozen disabled defaults and does not recover lost settings or infer
new permissions. Main-agent setup reconciliation can still apply its already configured profile policy explicitly.

Checks: 10 SQL approval/workflow proposal/Persona tests and 63 main-agent setup/ graph context tests passed (73 total).
The first PostgreSQL migration attempt rolled back because SQLAlchemy text parsed compact JSON colon tokens as binds;
changed the default to a SQLAlchemy literal and successfully applied the migration. Current database revision is
`20261003_0003_graph_context`.

Through the same authenticated Chrome chat, JARVIS listed owned Personas, proposed a scoped draft creation, executed it
after review and read it back. The new Persona
`c122cca2-1d4c-4e7c-a4c3-55c1c43151a6` is named `Maple Harness Trial`, is draft, has null current_version_id and null
published_agent_id, and is explicitly marked as a synthetic capability fixture rather than the user's personal second
brain. No Memory/source import, tool grant, publication, connector setup or workflow execution was performed. JARVIS
also read the main agent's graph_context through
`agency.agent.get`: enabled/auto retrieval/subagent steering true; coding resume false; budget balanced; intent handoff;
memories true; events/raw graph false. This is live persisted readback, not proof of every retrieval behavior.

Concurrent repository changes triggered backend reload during the final summary. Logs confirmed old worker 9077 exited
and worker 9204 started; the latest approval follow-up remained `running`. No approved action was replayed or worker
restarted on an observation timeout. Sent a new read-only JARVIS request to inspect the exact existing draft and
summarize the remaining Persona tool journey. This does not prove crash-safe continuation recovery; stale running claims
remain an open gate.

Further audit found graph_context is omitted from the partial agent patch allowlist in ConversationService (a full
AgentDefinition payload can carry it). Add supported partial editing and meaningful approval tests before describing
natural-language knowledge configuration as complete. The harness completion table now preserves the full user scope and
separates observed paths from unfinished end-to-end gates.

The read-only continuation completed through Chrome: JARVIS inspected the exact existing draft and main agent
`34645056-a19b-401f-83c2-f83e6f429551`, confirmed no versions or publication, and reported the retained graph settings
above. It identified available distill/review/synthesize/approve/publish actions and workflow proposal/update as the
next use path, explicitly stating it had not executed those steps or completed production second-brain setup.
Screenshot:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-persona-knowledge-readback.jpg`. The obsolete
approval continuation claim was not changed or replayed.

## 2026-10-03 — Partial knowledge edits and workflow-local agent proposal parity

Added partial graph_context edits to the shared `agency.agent.propose-update` tool. Omitted settings persist; custom
config replaces only when explicitly supplied. Generated review summaries show changed settings. The canonical path
passed an approval apply test preserving privacy/disabled state, config, instructions and existing tool grants; invalid
nested values are rejected. An initial fixture mock attempted to patch a slotted service instance and errored; patched
the class, then both new tests passed. The full conversation proposal suite passed 73 tests before the subsequent
workflow-local extension.

The live Chrome JARVIS trial inspected the existing synthetic review workflow
`workflow-c0c5fc3c-8a3a-43bc-ad72-60ddba852a27` (revision 2), but its Notes Review Agent
`workflow-c0c5fc3c-8a3a-43bc-ad72-60ddba852a27-agent-2` has no canonical row. JARVIS correctly did not invent one.
Extended the same equippable tool with explicit workflow_id to create a normal reviewed workflow-local agent change. New
path requires owner, visible/mutable workflow and editing policy; original definition and source identity are retained,
new grants revalidated, stopped source work blocked, and one next revision written via expected-definition/revision
fencing. No canonical promotion or workflow execution occurs.

Three focused embedded-agent tests passed after making fixture editing permission explicit (the default test profile had
editing disabled). They cover successful reviewed next revision, stale/foreign workflow rejection, policy denial and
source Stop. An equipped worker used the same adapter to request an embedded update; its source Stop then prevented
owner approval (passed). Final eight focused chat/ worker tests passed after fixing blocked result status/reason
propagation. No fixture failure was treated as product success.

Live retry found actual main-agent profile `can_update_workflows=false`; the workflow itself is owned and mutable. The
initial chat wrapper hid that reason as
"Agent update proposal failed." Fixed it to retain blocked status and actionable policy reason. Requested user choice to
enable reviewed editing or leave it restricted; no policy change made while that choice is pending. The live workflow
revision remains 2; this is not a verified applied workflow-local edit. A final one-call JARVIS verification checks the
surfaced reason without fallback/bypass.

The harness guide documents behavior, review fences and canonical/embedded separation. Remaining work includes live
applied inline edit when authorized, Persona source/review/publication/use, full feature parity, desktop Chrome pairing,
and complete durable pursuit/recovery. Overall goal remains active.

Final live verification completed: JARVIS made one proposal call, received
`status=blocked` with "Main-agent policy disables workflow editing; enable reviewed editing before requesting a
workflow-local agent update.", and stopped without retry, alternate path, approval or mutation. Screenshot:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-workflow-edit-policy.jpg`. This proves clear
policy reporting and preservation, not applied workflow editing.

## 2026-10-03 — Live Persona source evidence repair

Continued via JARVIS in the existing signed-in Chrome tab while the separate workflow-editing policy decision remains
pending. The synthetic Persona is
`c122cca2-1d4c-4e7c-a4c3-55c1c43151a6` (Maple Harness Trial). JARVIS inspected it, created one non-sensitive
conversation-scoped fixture Memory
`a89a4404-16ac-4461-b18c-8d7568b83b1b`, tagged `synthetic_fixture` and
`maple_harness_trial`, explicitly stating it is fictional test material and not a user preference. No personal sources
or accounts were imported.

After reviewed distillation, first run `20ebab18-255e-439d-9ddf-bd5b45ce5d61`
retained source link `bec470d5-c7f0-43ca-8382-670f75d72293` and candidate
`ba8355ac-7174-4cda-b000-58c03145ec58`, but review readback reported no source quote and low classification confidence.
No candidate approval, synthesis or publication occurred. Audit confirmed deterministic extraction lacked literal source
evidence.

Added literal excerpt/span/hash and selected-Memory content hash to deterministic candidates. Exact matches tolerate
whitespace normalization but preserve the actual source quote. Unsupported candidates get no invented quote or
verification and remain reviewable. Review metadata retains explicit text-match scope and memory-relative span
coordinates. Existing document hash remains distinct. Checks: seven pipeline/Persona-tool tests passed with
quote/span/hash/immutability, unsupported-candidate and shared-tool review checks; five focused factory API tests passed
covering publication, rich extraction, document intelligence, hybrid review and fallback. Total focused verification: 12
checks. No full Persona suite claim.

JARVIS prepared a fresh distillation using only the same fixture Memory and, after scoped approval, inspected new run
`53d50895-84a9-417e-8288-75ce0090783c`, candidate
`b2a41ae7-ec09-4730-b0ac-9c288e36c01d`. The exact fixture quote was retained with span `{start:0,end:157}`, hash
`23380c7570375832b4b76d059cba1415d8f52dc1ca08dc4b2bb6cff46027151e`, exact_memory_text match and explicit scope "Text
match in selected Memory; not factual or external-source verification". Candidate still needs_review with
low_classification_confidence. Old run remains unapproved audit evidence. JARVIS distinguished text match from factual
verification and stopped before review/synthesis/publication, tool grants, connector setup or workflow dispatch.
Screenshot:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-persona-source-evidence.jpg`.

Independent audit found frontend handleEndPendingTurn clears only local pending state, and no direct backend turn Stop
control was found. This is documented as an unresolved user requirement; Goal/Operator controls do not prove assistant
turn interruption. Frontend testing/React skill sources were read for that future implementation, but no frontend change
was made in this step. Persona publication and actual use also remain unverified. Overall harness goal remains active.

## 2026-10-03: real assistant-turn Stop in existing Chrome

Used the user's existing authenticated Chrome tab (ID 2116626012), preserving the account/session. No new browser/login
was created. Implemented the owned turn Stop endpoint, primary-key durable marker, local cancellation plus cross-process
polling, shared equippable `agency.conversation.stop`, pending-approval/follow-up fences and an immediate composer
button. The old End turn controls now request backend Stop.

Two read-only catalog trial turns completed because the frontend dev service had not refreshed its cached module after
Windows-mounted file edits. This was not a successful Stop test and was not counted as one. A same-tab reload alone did
not fix the stale bundle. The read-only turns were observed completed before restarting only the frontend service; no
active backend turn was restarted. The mounted frontend source is read-only inside its own container, so a touch attempt
failed without modifying anything. Refreshing the service loaded the current controls.

Trial 3 original user message: `1c571e25-7a83-41f0-a0c2-4e4dd85dd967` in conversation
`fae86992-3d54-4e03-9e53-8a5617b17e03`. Chrome showed Stop assistant turn while the model request was running. Clicking
it showed Requesting Stop, then Activity Cancelled and JARVIS: "Stopped this assistant turn. Completed actions are
retained."
The Stop acknowledgement returned focus to the composer. PostgreSQL readback confirmed immutable marker
`turn-stop:b12651c5036dcd074344e5d259894f17b5612fdbad0a186a` and assistant message
`33de0434-22fd-4c7d-adfd-5f5f55ac1342` with `assistant_turn_status=cancelled` and matching turn ID. No new late
assistant response was present in the later readback.

Screenshot:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-assistant-stop.jpg`. Browser page identity and
nonblank chat passed, with no visible framework error overlay after refresh. Console retains one earlier
approval-refresh timeout from 12:36 UTC, before this Stop trial; no new console failure was observed during Stop.
Windows desktop Chrome was verified; other browsers/mobile viewport were not.

Checks: 14 initial control/recovery checks passed, 82 main-agent/workflow-agent/ control regression checks passed, then
the expanded 11-control-check suite passed. The totals overlap and are not a claim of 107 distinct tests. Frontend
TypeScript checking passed and both repository whitespace/diff checks passed. Scope includes shared adapter ownership,
active continuation Stop, pending approval denial, durable SQL readback, new-turn isolation and shutdown distinction.
Goal remains active; Persona publication/use, owned Chrome bridge pairing, account imports and broader setup journeys
remain unfinished. In-flight external effects are not undone.

After Stop, a new read-only JARVIS turn successfully inspected
`agency.conversation.stop` with `get_tool`. It confirmed catalog availability,
`agent_assignable`, mutation status and no additional approval requirement; it did not execute the tool or change any
configuration. This proves the next chat turn was not blocked by the previous turn's durable Stop marker. Separately,
the shared workflow-tool adapter test used a persisted execution owner despite a spoofed actor argument and saved the
same Stop fence.

Final refinement checks the durable Stop immediately before publishing a final non-streamed reply and saving the final
assistant message. After this change, 11 control checks plus three selected direct/async/approved-tool conversation
regressions passed (14 checks). No additional live mutation was performed.

## 2026-10-03: synthetic Persona publication/use and interrupted goal recovery

Continued in authenticated Chrome tab 2116626012 and the existing JARVIS chat. JARVIS performed separately reviewed
approve_item, synthesize, approve_run and publish actions for Maple Harness Trial Persona
c122cca2-1d4c-4e7c-a4c3-55c1c43151a6. Published version 4293e12a-cdc6-4b33-8744-af08013c4bbf (1.0.0) has no tool grants
or default workflow. PostgreSQL confirmed the published current version and retained the older unapproved run. This
fixture is private and synthetic, not personal-source ingestion or a completed second brain.

A live @maple-harness-trial handoff advised requesting missing source references before approving a fictional outline.
Saved reply 585fced2-e5de-46c0-87c6-0d1f1f7ee646 records the published version, approved candidate and source Memory.
Runtime provenance records package plus one approved semantic Persona memory, graph context disabled and no raw-source
fallback. Screenshots: chrome-persona-published.jpg and chrome-persona-invocation.jpg under the existing agency-harness
proof directory.

Direct Persona handoffs now require the persisted conversation owner to own the Persona before any private
version/package is loaded. The regression exposed the missing check before the fix; synchronous/asynchronous owned
invocation still passes. No live foreign private package was disclosed during the guarded test.

Two premature model replies claimed an unavailable interface or an absent fresh get_goal result without a current tool
attempt. A bounded corrective inspection now uses the existing round budget, checks Stop and preserves
permissions/refusals and observed errors. Deterministic tests verify the corrective branch; the live Persona retry using
tools does not establish that this branch naturally fired. The final backend main-agent/Persona/control suite passed 89
tests. The focused 15-test run overlaps this suite. Initial failures exposed unknown-tool attempt counting and a missing
owned-user fixture; both were corrected before the pass.

Goal reconciliation called get_goal successfully but unrelated browser-runtime source changes triggered backend reloads
during the turn. Inspection confirmed the original worker was absent. JARVIS's goal remains planning with one evidence
record; no goal mutation or new approval was persisted. Stop was requested through the existing Chrome control for
origin e3f17ff1-d131-44a0-a5c9-c871d82dc04c. Reserved marker turn-stop:23c7afee0ce2a5f36e7e68f808644c0678da34fa607cf156
was persisted, but the vanished worker could not append a final reply. The frontend previously restored a ghost pending
turn on reload. A shared pending-state helper now recognizes only the correctly scoped persisted Stop marker. Four
frontend regression tests and TypeScript checking pass. The frontend service was refreshed to load Windows-mounted
source changes; the backend was not manually restarted. Physical child-process termination and general
interrupted-running-task recovery remain unverified.

Live recovery verification after frontend refresh: reloaded the same authenticated Chrome tab, selected the saved setup
chat from history, and observed the persisted Stop note with no pending/waiting/Stop controls. Filling the composer
enabled Send; the draft was cleared without submission, so no interrupted mutation was replayed. Saved
chrome-stop-reload-recovery.jpg. Desktop page identity and nonblank rendering passed, with no visible framework error
overlay. Console retains an approval-refresh timeout at 13:47 UTC before the refreshed-interface check; no new error was
observed during this recovery verification. Other browser/mobile layouts were not tested. Scoped whitespace checks
passed in both repositories. The broad goal remains active.

## 2026-10-03: Agency-owned Chrome assessment and bounded next-check continuation

Previous goal turn classified as progress: persisted code/docs plus tests and live Stop recovery evidence. Continued in
the same Chrome tab and setup conversation. JARVIS called get_goal and reported planning/incomplete, then described the
next read-only desktop_browser status check without executing it. A separately steered call performed status and
returned not_paired/desktop_chrome/requires_extension true/pending_action null. It did not pair, enumerate/read private
tabs, navigate, connect accounts or change access. This establishes the current Agency bridge blocker, separate from
Codex's authenticated Chrome access.

The main reply loop now gives one bounded continuation for an explicit named next read-only inspection using a supplied,
not-yet-attempted tool. It preserves plan-only requests, uses the existing tool-call path and shares the one-repair
allowance and round budget with unsupported-interface/missing-result corrections. New regressions cover preliminary
read -> unperformed next check -> actual read, plan-only requests and no replay of an attempted read. Six focused tests
passed before the final no-replay refinement; broader final regressions and live retry are tracked below. The first test
invocation used the wrong unittest class name and collected no valid tests; it was corrected, not counted as
verification.

A live retry then said "I should have called desktop_browser" without calling it. The recognition now includes that
explicit admission only for an explicitly read-only latest user request and only for an unattempted supplied tool. The
broader main-agent/Persona/Stop suite passed 92 tests before the admission refinement. The final focused suite passed 15
tests after it, including all 11 turn-control checks and the four new continuation cases. Counts overlap; do not sum as
distinct coverage. Scoped diff checks passed.

Final live two-check retest origin 74379244-0091-43a5-9476-a22d1f47da51 called get_goal but was interrupted by an
unrelated app/tools/implementations/browser.py reload. Backend logs ended worker 4861 and started 5546; process
inspection confirmed the old worker was absent. An orphaned Node helper existed, so physical child termination was not
claimed. Stop through Agency persisted the control request and released the composer. Screenshot
chrome-browser-assessment-stop.jpg. This retest is interrupted/unverified, not a green result; the saved parent still
had planning status, six original criteria and one evidence record before the subsequent requested append. No backend
restart was initiated to resolve observation waiting.

JARVIS prepared attach_goal_evidence with two stable capability_assessment records. Their exact arguments were reviewed
in Chrome and approved through the scoped pending-approval control. PostgreSQL confirmed three evidence records total:
the original persona draft record plus chrome-bridge-status-20261003 and maple-published-use-20261003. Original six
criteria and planning status remained. Saved assistant confirmation ee35d9ca-9e7e-422f-915c-35f2c21b1ef2 and screenshot
chrome-goal-capability-evidence.jpg. Neither record asserts the personal second brain or authenticated Agency browser
reuse is complete.

The broader reconciliation request returned "Stopped as requested" despite being a new turn. Inspection found historical
reserved Stop notices were replayed as system instructions. They are now excluded from model history while persisted
control enforcement/UI records remain intact. A real-marker/new-turn regression and all Stop controls passed (13 focused
tests). The next live turn called get_goal, but stopped before preparing review because it considered update_goal a
silent mutation. Historical Stop replay was a plausible contributor, not a proven sole cause. The full
main-agent/Persona/Stop suite then passed 94 tests before the final approval-description clarification.

Approval-gated model-facing tool descriptions now explain that direct-chat requests prepare human review and do not
execute until approval; stored descriptions and security are unchanged. Two final focused tests passed, including a real
goal patch request that persisted approval without changing the goal. The final live goal reconciliation retry is
recorded separately below. No new tool or access grant was created by these loop/history/description changes.

Final goal reconciliation retry submitted a concrete update_goal approval after the description clarification. Reviewed
arguments changed only objective and success_criteria, retained all original six criteria and appended the eight full
harness criteria. Approved through Chrome. SQL readback confirmed planning, 14 criteria, three evidence records, and
exact preservation of original criteria, evidence, owner, constraints and metadata/history against the saved pre-update
baseline. JARVIS confirmed the saved result. Screenshot chrome-goal-full-scope.jpg. This proves the reviewed goal-record
update, not autonomous pursuit or feature completion. No background dispatch/account/permission/browser pairing change
occurred.

Inspection found GoalEvaluator ignored the criterion_refs field used by JARVIS's records. It now recognizes that alias
and prevents an explicitly referenced record from satisfying unrelated same-kind criteria. Legacy kind-only matching
remains. Five new evidence-scoping regressions plus goal API/control/startup checks passed (36 tests). Non-persisted
evaluation of the actual SQL goal reported insufficient:
matched capability_assessment, persona_plan, goal_setup, safety_constraints; missing workflow_setup, monitor_setup and
all eight new criteria. Evidence matching is not independent truth verification. The live Agency evaluation is recorded
below.

Live non-persisting evaluation: JARVIS prepared evaluate_goal with persist=false and evidence=[] through normal
approval. The first approve request failed during a separate workflow_reviews.py reload; SQL confirmed approval
4837ebd2-f819-4fc3- bb47-da76788e69b1 was still pending, with no evaluation result. The same pending request was retried
once after inspecting its UI and database state, not blindly or by creating a new request. It became approved and saved
tool result 93edaf38-d1c4-483a-96b3-9375569a7db4: sufficient=false, missing_evidence, ten missing criteria. Final
response 565a3e99-28f3-458e-a3d2-3bcbf153c4a7 reported the same 14-criterion/3-record result and kept the goal
incomplete. Screenshot chrome-goal-missing-evidence.jpg.

Desktop Chrome page identity/nonblank rendering and final interaction passed. No framework error overlay was visible.
Console retains the first approval-request server error at 14:29:52 UTC, explained by the observed reload; the later
successful retry is backed by SQL tool/approval records. Other browsers/mobile layouts were not tested. Documentation
and selected changed-file whitespace checks passed. The broad goal remains active, with actual Agency Chrome pairing,
personal-source setup, workflow/monitor/Operator journeys, reusable tool-growth gates, autonomous pursuit and complete
feature parity still unfinished or unverified.

## 2026-10-03: existing Chrome, helper reloads and explicit workflow grants

The harness trial continues in the user's already signed-in Chrome tab (localhost Assistant); no fresh browser or login
was created. Codex reusing Chrome is not evidence that Agency's own unpaired browser bridge can reuse it.

A live read-only Operator assessment triggered the bounded deferral correction and then two actual `inspect_operator`
calls. Helper-script edits interrupted the worker before its final assessment, so this is partial evidence, not a
completed assessment. Stop fenced the orphaned turn after authoritative worker-loss verification. Uvicorn's installed
watcher adds the working directory even with `--reload-dir /app/app`; its Python filter therefore watched helper
scripts. The launcher now excludes existing non-application trees and root helper Python files while retaining
application reloads. All five launcher tests passed, including a real isolated watcher test that preserves the worker
for helper edits and reloads for application edits. After checking runtime quiescence, an idle backend restart loaded
this policy. The runtime arguments contained the exclusions; editing a visible owned helper during the live readiness
call retained worker PID 63 without reload. The owned probe was removed after checking its exact contents. This does not
solve interrupted-running-turn recovery or physical model subprocess termination.

A new focused conversation in the same Chrome tab retained the full parent goal. Agency's actual readiness result found
the old Operator draft, its linked goal not runnable, no trigger and no approved dispatch plan. The old workflow also
explicitly prohibits scheduled use, so neither it nor its completed goal was reactivated for the new trial.

Agency prepared a new synthetic one-shot workflow proposal. Reviewing its full payload exposed a concrete grant
expansion: the task had no tools and its agent explicitly had only `generated.note_evidence_check`, but automatic
keyword planning added `agency.file.write-text` and `agency.connector.onboarding.advance` from prohibited-action text.
It also added a repository write permission request. The proposal was rejected without applying it. Complete workflow
definitions now preserve their explicit task and agent grants instead of undergoing implicit tool enrichment.
Natural-language construction retains tool planning; schema repair, reference validation, owner checks and human review
remain in place. A regression exercises the actual proposal/review/persistence path with an intentionally empty grant
and prohibited action verbs. Further live verification is required before claiming the replacement proposal or timed
dispatch succeeds.

Live replacement verification: in conversation `c20d62cb-84ae-43e8-a6f5-217c52c70fd5`, origin
`a055bafa-1984-48ef-b3f0-77935ca2a1d0`, Agency produced replacement
`workflow-synthetic-one-shot-operator-evidence-trial-v2`. The UI showed approval `dc1baa60-b165-479d-b01b-a2e0275bea12`
granted; Codex did not click this approval. SQL-backed repository readback confirmed revision 1, task tool_ids empty,
embedded agent/tool definitions containing only `generated.note_evidence_check`, memory and all graph flags disabled, no
tool_planning and no repo_write_permission. Provenance records the same conversation/origin/approval and authenticated
owner. This verifies the explicit grant fix on a live persisted proposal, not timer dispatch. The full workflow-proposal
module passed 78 tests; the builder module passed 14 tests, plus the new grant regression passed in the focused run.
Scoped whitespace checks passed. Screenshot:
`C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-workflow-grants-corrected.jpg`.

Remaining observed reporting gap: assistant reply `46d86580-2c35-47b1-bace-b2399a686a43` acknowledged the approved
request but said “I did not persist” even though approval had saved the workflow. The persisted repository/provenance is
authoritative. Approval-continuation reporting should describe the actual post-review outcome. No fresh Operator, child
goal or timer was created in this step; the old manual workflow and draft Operator remain untouched. Parent harness goal
remains incomplete.

## 2026-10-03: browser/local-app setup and reviewed improvement rollout

Authenticated Chrome rendered Browser & local apps at `/integrations/local-access`. Creating a Chrome pairing code
displayed a masked temporary code without claiming connection; Stop removed it and revoked unused broker codes. Both
transports remain unpaired. The Windows companion is open for local window selection and pairing. Five actual disposable
Windows fixture checks passed (selection isolation, protected fields, text/readback, Invoke/readback, revocation). This
does not prove personal-app access or human approval interactions.

Main Agent Monitor visibly shows the real Hourly World Monitor repair awaiting human approval
`2201578c-c950-4569-a7c7-5123c4fb49d9`. Its source run produced an incomplete brief and repeated 401 delivery failures
with missing bound authentication. No workflow revision was applied, no repair run was launched, and no delivery
occurred. Six optional-memory-blocked reviews recovered; final queue is 44 completed, 54 missing historical revisions
and six model failures. Existing terminal/issue/webhook review hooks and 60-second reconciliation remain enabled.
Editing is enabled with mutation approval required. See `local-access-and-improvement.md` for the operating procedure.

The live main-agent trial successfully reported both local transports as unpaired, but read tools initially rejected
scheduled runs. Persisted owner/admin read access now matches the existing run API while mutation ownership remains
unchanged. The next live trial read run evidence but exceeded the provider's 1,048,576-character input limit. Run-tool
replay now bounds excerpts and marks omissions explicitly; full records are retained. Four access/evidence regressions
and the existing chat failure diagnosis test pass. A subsequent browser retry stalled, so the final model diagnosis
after the bounding change is not verified.

Relevant backend checks passed across focused runs (139 distinct checks including the final evidence regression), the
frontend pairing test passed, and final frontend type checking passed with incremental output disabled for the read-only
container mount. Desktop screenshot shows the setup page, and a Monitor screenshot confirms monitoring/approval counts
but exposed long approval text overflowing the page. Approval text/grid wrapping was adjusted. Browser control recovered
for the final Monitor screenshot: long titles wrap, no horizontal page overflow at 2048x1055, the actual proposed repair
and 44/54/6 queue counts are visible, and a recent live monitor tick is shown. Final console error/warning checks are
empty. Mobile/other browsers, authenticated Agency browser actions, personal app pairing, credential correction and the
approved repair/validation cycle remain unverified.

## 2026-10-03 continuation: save receipts and visibility gap

The previous turn made verified progress (live saved replacement plus grant regression). Investigation of the inaccurate
post-approval reply found that acceptance was appended before mutation, but persistence lacked a compact model-visible
outcome. Successful workflow/tool/agent mutations now append a separate backend receipt with identity, revision and
approval ID, without copying definition instructions or credentials. Two actual proposal/approval tests verify
persistence reaches the model prompt and failed saves emit no persisted receipt. Those and the six continuation recovery
tests passed (8 tests); the then-current complete workflow proposal module passed 79 tests. This is deterministic prompt
grounding evidence; live post-approval reporting remains unverified.

JARVIS was then asked through the same existing Chrome tab to inspect the saved v2 workflow and prepare a fresh owned
bounded child goal. Conversation `c20d62cb-84ae-43e8-a6f5-217c52c70fd5`, origin `aced0484-a580-49f2-ad78-56ea0fcb9ef2`:
actual `get_workflow` failed (`391f2c63-3a0c-4ea3-b5a6-9d7dd4490779`) because v2 omitted visibility metadata. JARVIS
subsequently called list_workflows and prepared a create_goal approval (`8f10f2ed-204a-46e3-8c3a-bae8a3f4da3a` is the
approval-request message, not the approval ID). Codex did not approve that request. New workflow creation proposals now
default main-agent visibility only when both visibility keys are absent, before review. A proposal/persistence
regression passed for missing visibility and explicitly false visibility, and confirms no editing grant is added.
Existing v2 remains unchanged/hidden; do not bypass policy or silently retrofit it. A fresh reviewed proposal or
authorized existing-workflow policy change is needed for the live timer trial.

Chrome continued listing the same tab 2116626012 at localhost Assistant, but DOM controls repeatedly timed out and a
screenshot timed out/reset the CUA kernel. No new browser/login was created and no backend restart was attempted to
address this observation failure. The pending child-goal request must be checked through the restored tab before
advancing. No fresh Operator/timer/automatic dispatch has been verified yet. The full parent goal remains incomplete.

Final validation for this continuation: the updated workflow proposal module (80 tests) plus continuation recovery
module (6 tests) passed together, 86 tests total. The model planning contract now explicitly distinguishes accepted
approval from a persistence receipt and requires resource inspection before success claims/retries when a receipt is
missing. Scoped whitespace checks passed. Current readback still shows parent planning, 14 criteria, 3 evidence records;
v2 remains revision 1 with both visibility keys absent. Pending child-goal approval ID is
`093031f0-946d-41a9-9d26-bc3665bc65cc`; its reviewed constraints retain the inspection blocker and fixed fictional
input. No approval bypass was used. Rebinding the same Chrome tab after the CUA reset also timed out. A human request to
foreground the existing tab/check the extension is pending; backend-only tests continued without opening another
browser.

## 2026-10-03: reusable generated-tool batch verification

The prior turn made verified progress in approval receipts and proposal visibility. The existing Chrome tab remained
listed, but binding its controls again timed out. No new browser/login or timeout-driven backend restart was used.
Independent harness work continued while the pending reconnect question remained unanswered.

Inspection found that test executions retained source-specific individual case results, but there was no shared
read-only tool for an equipped agent to establish whether a complete batch passed for the current source and execution
contract. `agency.tool.workspace.verify` now exposes this check through the standard YAML tool registry, main-agent
management dispatch and shared workflow adapter. Testing retains complete batch provenance on owned goal-linked
execution records. Inspection validates all members, source hashes and the current contract, without running code or
exposing case data. Historical legacy per-case records remain unverified as a complete batch and need reviewed
retesting. Assignment gates/automatic adoption remain incomplete.

The documented total test runtime previously applied separately to each case. Testing now computes one batch deadline
and gives each case only its remaining budget. Tests cover untested tools, changed source/schema, one pass in a failed
batch, missing batch members, foreign ownership, no package import, total deadline, shared chat/workflow caller
ownership and fresh SQL-repository readback. Runtime checks do not prove general correctness or safety, pin
dependencies/data, grant permissions or provide physical synchronous-thread termination. Live JARVIS use of the new
inspector remains unverified while Chrome is unavailable.

Validation: 23 relevant generated-tool tests passed across the case, immutable-source-version and workspace modules (the
final changed case module passed all 12, including malformed-member rejection). Tests cover shared chat handler
ownership and workflow adapter dispatch, not a live language-model/tool turn. Scoped whitespace checks passed. A
read-only SQL-backed runtime repository check confirmed `agency.tool.workspace.verify` exists and main agent
`34645056-a19b-401f-83c2-f83e6f429551` already contains that tool ID. No direct mutation/approval API was used to equip
it for this check. This confirms catalog/main-agent adoption, not live JARVIS invocation or completed capability-growth
gates. README, scaffold instructions and harness documentation now describe the verification step and limitations.

Main-agent setup compatibility tests also passed (13 tests), bringing this continuation to 36 relevant passing tests.
The pending Chrome reconnect request and live JARVIS/Operator trial remain open; the full harness goal remains active
and incomplete.

## 2026-10-03: reviewed generated-capability adoption gates

The previous turn made verified progress in shared batch inspection and main-agent tool availability. Current inspection
found agent grant validation checked registry existence only, so untested generated packages could be added to agents
after registration. Agent proposals now require `tool_test_goal_id` and owned current complete passing batch evidence
for new generated Python grants, revalidated before approval. Existing grants remain editable/removable. A concrete
proposal/approval regression verifies untested adoption is blocked, passing tests permit preparation without mutation,
source changes during review block approval while retaining the old grants, and restoring the tested source permits the
same pending reviewed patch.

The same check now covers workflow creation/update and workflow-local agent edits. It compares individual recipients,
validates new or changed embedded generated contracts against registered tested definitions, and retains originally new
generated IDs in review metadata for rechecking even if another editor adds the IDs in the meantime. No gate bypass or
direct live approval was used. This does not verify generic execution gates after republishing, automatic adoption,
every alternate mutation surface, or a live model-driven growth journey.

Binding the same signed-in Chrome tab again timed out. The pending browser reconnect question remains unanswered. No new
browser/login, timer/Operator activation, private import or timeout-driven backend restart occurred. The parent goal
remains incomplete.

## 2026-10-04: reference cleanup and documentation checks

Removed 21 uncalled private helpers and their orphaned request parsers/regexes from conversations, connector
installation, Persona distillation, MCP descriptor adaptation and path-policy wrappers. These were checked against
application, test, script and companion references; registered/decorated entrypoints and active policy checks remain.
Removed unused imports and an unused Azure provider request parameter. The replacement MCP path still requires
approval/redaction for every remote descriptor. Current tool dispatch and owner boundaries remain covered by regression
checks.

The pairing page now uses its existing timer effect for expiry rather than reading the clock during rendering. Frontend
lint and `check:unused` passed. The first full frontend run had 952 passes and three failures: a renamed Stop
button/mock, a broad content selector matching API examples, and a real-file inventory timeout. Updated assertions
retain the Stop request check and exact content label; only the file inventory case has a 15-second timeout. All 125
tests in the affected four modules passed on the final focused rerun. This is aggregate coverage, not a second full
955-test green run.

All 680 Python/application/test/script/companion sources parsed. The conservative unused-import/private-reference scans
have no remaining candidates. This is not proof that dynamic/public APIs have no dead code. Markdown parsing checked 99
existing tracked/new guide files across both repositories, with no missing local link destinations. The local-access
guide now has an explicit ignore exception, so a clean checkout can retain it. READMEs and development guidance now
describe actual UI routes, human pairing/approval limits, repeatable checks and test-process auth isolation. The
supervision diagnostic omits review bodies and raw error text.

Desktop Chrome at 2048x1055 rendered the signed-in setup page without a framework error overlay or console
errors/warnings; both transports still show not paired. No extension/native pairing or workflow repair approval was
performed in this cleanup. Screenshot: `cleanup-local-access.png` in the current Codex visualization artifact directory.
Mobile/other browsers and the full approved repair cycle remain unverified.

The process-isolated backend run completed 246 checks: 238 passed and eight MCP checks failed. Discovery referenced
missing command/environment allowlist properties; provider defaults also masked the seed's exact package pins. Added the
missing settings with empty operator grants, aligned the research defaults and example environment with existing pinned
seed versions, and made the platform fixture check macOS, Windows and Linux explicitly. npm registry metadata verified
both package versions exist. Existing local environment overrides were preserved. The focused MCP rerun passed all 25
checks, including the eight repaired cases and two new configuration regressions. Together with the earlier passing
cases, this covers 248 backend checks across the aggregate runs; a second complete backend suite was not run. Approval,
exact-package-pin and environment-provenance requirements remain enforced. Development guidance now explains explicit
MCP runner/key allowlists and upgrading existing unversioned overrides.

## 2026-10-07: resume and source Stop parity

The previous goal turn made no implementation progress: the goal was paused, and the existing signed-in Chrome tab timed
out when accessed. On resume the backend is healthy and the exact existing Chrome tab again times out; no fresh browser
session, login, direct live approval, or personal import was attempted. This is a live browser-control blocker, not
evidence that Agency itself reused Chrome successfully.

Inspection found a parity gap: workflow-local agent updates already checked their originating execution before approval,
but canonical agent updates could survive a source Stop. The canonical approval validator now uses the shared
continuation check before accepting/applying a proposal. The regression prepares a real shared-tool proposal, cancels
its source execution, and requires approval to fail while the target remains unchanged and the proposal remains pending.
The focused adoption and workflow proposal regression suite is being checked on the resumed worktree; results will be
recorded after completion. The full harness goal remains incomplete, including live chat verification, browser pairing,
autonomous pursuit, and the one-shot Operator trial.

The resumed review also found an inline replacement gap: keeping a generated tool grant unchanged while replacing its
inline target with a non-generated target skipped the changed-contract check. Detection now considers the previous and
registered implementation as well as the proposed target. A regression checks both an existing inline generated
definition and an existing registry-only grant; both reject the replacement even when passing evidence exists for the
original contract.

Canonical review now checks continuation again after asynchronous evidence/repository validation. An additional
regression cancels the source during that validation and requires the review to remain pending with no target mutation.
This narrows the observed validation-time cancellation window; it is not a transactional guarantee against a Stop racing
the eventual database commit.

Validation on the final changed adoption/Stop paths: 26 tests passed across generated-tool cases (17), workflow-agent
proposals (7), and assignment compare-and-swap (2). These include the new inline replacement and
cancellation-during-validation regressions. Scoped whitespace checks passed. The separately started 104-test aggregate
also passed, including all 80 workflow proposal tests; it began before the two final regression additions. The 26-test
rerun above verifies the final changed adoption/Stop paths. A second aggregate run was not needed because those later
edits were confined to the covered helper and canonical validator. These are backend regression results, not live
JARVIS/browser proof.

## 2026-10-07: workflow proposal tools available to equipped workflow agents

The previous goal turn made concrete progress: final generated-adoption and canonical Stop regressions passed. The next
audit found a product gap directly contrary to shared harness capabilities: workflow create/update proposal tools were
tagged equippable but their workflow executor always returned `requires_conversation_context`. A new bridge resolves a
saved owned source, verifies the requesting agent carries the specific tool, and routes the proposal to the owner's
existing open Agency chat. It uses the existing draft/repair/policy/evidence/review service and never applies changes
from the workflow tool call.

Source identity is persisted with the initial approval request and the requesting workflow agent is retained. Source
execution and goal are rechecked after potentially long drafting, after approval preflight, and before workflow
application. Tests cover real create/update reviews and saves, policy denial, another owner's/archived/missing chats,
unequipped callers, wrong/stopped sources, Stop during drafting, Stop after proposal and after acceptance, and goal
pause before approval. Initial fixtures used an invalid `closed` chat state, a repair stub with the wrong signature, and
a no-change update; those fixtures were corrected to archived chat, the actual repair signature, and a concrete
description edit. Production validation was not weakened.

Existing Chrome tab 2116626012 in Chrome 3 again timed out on this turn; no new login/session or direct live mutation
was used. This adapter implementation is not live proof that JARVIS or an Operator completed workflow setup. Full
harness scope remains active and incomplete.

Validation: all 51 selected checks passed on the changed worktree: workflow proposal bridge (8), workflow agent
proposals (7), generated-tool cases (17), approval continuations (6), existing shared setup tools (11), and direct
standalone CLI/runtime proposal context checks (2). Create/update bridge tests exercise the real service approval and
persistence paths; the draft-time Stop test substitutes repair to inject cancellation. Scoped whitespace checks passed.
No live model/browser verification or broader full-suite pass is claimed for this turn. README, tool input schemas,
harness guidance and this trial record were updated.

## 2026-10-07: command Stop reaches owned subprocesses

The preceding goal turn made progress by enabling reviewed workflow proposals for equipped agents with 51 selected
passing checks. The next audit found `ShellCommandToolExecutor` used blocking `subprocess.run` directly inside the async
tool registry. The event loop could not process a user Stop while a command was running. The registry now selects an
asynchronous shell executor with the same policy/input/output boundaries. Source execution/goal controls are read before
launch, polled during execution and rechecked before returning output. Cancellation and timeout clean up owned process
groups/trees and retain cancellation for the caller. Process handles are recovered when cancellation races spawn, and
repeated cancellation waits for cleanup.

Initial Linux verification passed 13 checks (six new real-process cases and seven existing migration cases). A native
Windows import of the full shell executor was unavailable because the host Python lacks Pydantic. No dependencies were
installed. Process ownership/cleanup was factored into a shared standard-library helper; the native Windows smoke test
then passed against real parent/child Python processes, checking the child was absent from task inventory and did not
produce its delayed file write. This proves that helper on this host, not the full native Windows app path. Two further
regressions exercise repeated cancellation and the real conversation Stop service with a running shell command. The
final broader focused run passed all 32 checks: eight real-process cancellation cases, seven migration execution cases,
eleven durable conversation Stop cases, and six registry/API cases. The native Windows smoke test separately passed one
check. Scoped whitespace checks passed. No full repository suite or live browser trial is claimed.

The exact existing Chrome tab still timed out during this turn, so no live JARVIS/Chrome claim is made. No new
browser/login, direct live approval or account import was performed. Physical cleanup after hard reload/crash,
escaped/detached children, generated synchronous Python threads, generic running-turn recovery and the full harness
journey remain incomplete. The explicit synchronous CLI/contract command path remains synchronous.

## 2026-10-07: goal automation inspection instead of plan-only progress claims

The preceding goal turn improved physical shell Stop with 32 backend checks plus a native Windows cleanup check. The
next goal-to-execution audit found the shared goal-get tool returned a goal definition but no aggregate view of its
actual execution and Operator configuration. The optional `include_automation` flag now reads that owned configuration
through the existing equippable tool, reports missing setup and uncertain work, and explicitly refuses to treat stored
status as worker liveness or completion proof. Model guidance asks JARVIS to inspect this before claiming automatic
pursuit, then use reviewed workflow/Operator setup and actual execution/evaluation evidence.

Initial eight tests had one test-route error: the fixture called generic tool management rather than the actual shared
Persona/Operator/goal dispatcher. It was corrected to use the real dispatcher; production routing was not changed to
satisfy that fixture. Further cases cover changed grant input, disabled timer scheduler, foreign Operator links, and
paused execution records that require inspection rather than duplicate setup. The broader goal/setup regression run
passed all 41 checks: twelve automation inspection cases, eleven shared workflow setup cases and eighteen goal API
cases. Scoped whitespace checks passed.

A read-only SQL-backed check of the real full-scope Agency goal `8903cc18-6571-425c-809e-5bbd11444b97` returned
`planning`, `automation_not_configured`, two owned historical execution records, zero active execution records and zero
linked Operators. `pursuit_configured`, `background_activity_verified`, `completion_verified` and `persisted` were
false. This identifies the next live setup gap; it does not prove JARVIS invoked the new flag or authorize pending
reviews. No live mutation/approval API was used. The exact existing Chrome tab again timed out, with no new
browser/login opened. The full goal remains incomplete.

A second read-only SQL-backed catalog check confirmed `agency.goal.get` is registered with `include_automation` in its
input schema and the main agent already has the tool equipped. This confirms persisted catalog availability, not a live
JARVIS invocation. README, tool schema, model guidance and harness documentation were updated.

## 2026-10-07: complete Operator setup in one reviewed draft

The preceding goal turn made progress with shared automation inspection and 41 passing checks, and the real parent goal
remains in planning without an Operator. The next audit found create already accepted standing orders and resource
bindings, but goal links and triggers required separately reviewed setup calls. Create/preview now accept those fields
in the same inactive aggregate. Every link/trigger is validated before one repository create; malformed or inaccessible
items cannot leave partial setup. The existing equippable tool, owner-scoped handler, approval gate and separate
exact-plan activation are retained. Model guidance now prefers preparing a complete draft before readiness/activation
review.

Regressions cover nonpersisting preview, shared-tool save, exact activation plan requirements,
malformed/foreign/duplicate goal and trigger rejection, one actual chat review retaining the full payload, changed goal
ownership before approval, conversation Stop before approval and SQL restart readback at revision one. They do not run a
live model continuation or claim automatic dispatch. The combined run passed all 63 checks: seven complete-draft
regressions, 24 existing Operator setup checks, 21 scheduler checks and eleven shared setup-tool checks. Scoped
whitespace checks passed. README, harness guidance, tool schema and model guidance were updated.

A read-only SQL catalog check confirmed the registered approval-required Operator tool contains both complete-draft
fields. A focused refresh of existing Chrome 3 tabs confirmed the same assistant tab is still listed; acquiring that
exact tab again timed out. No new session/login was opened, no pending live review was approved, and no live Operator
was created or activated. Live JARVIS verification and the full-scope goal remain incomplete.

## 2026-10-07: reviewed Operator through actual workflow runtime

The preceding turn confirmed the same signed-in Chrome assistant tab exists but control timed out again; no new
browser/login or live review was used. Independent backend verification remained possible. Existing scheduler tests
replaced execution creation/queueing, so two cross-service regressions now connect actual chat draft/activation reviews,
the one-shot timer, the Operator model decision, fixed-plan dispatch, real execution creation/linking, native workflow
runtime and an equipped tool. The fake model attempts a different input; the approved fixed input is retained. Duplicate
scheduler polling creates only one run. The completion case asserts exactly one successful echo-tool event/output from
the equipped agent and a completed workflow while the goal remains incomplete. The Stop case holds the workflow model,
calls the shared Operator control tool, and checks cancelled goal/run, no late tool event/output and no new run.

Initial fixture failures counted the conversation audit record as a workflow worker; the fixture now scopes
inspection/cleanup to its actual workflow ID. No runtime behavior was changed to satisfy that fixture. Tests disable
auxiliary browser cleanup and use only synthetic local data; dispatch, execution creation and native execution are not
mocked. The final combined run passed all 54 checks: two runtime journeys, seven complete-draft regressions, 21
scheduler checks and 24 Operator setup checks. Exact tool-event/output assertions passed. Scoped whitespace checks
passed. This is backend integration evidence, not live JARVIS/Chrome verification, wall-clock scheduler-service proof or
personal account setup. Full objective remains incomplete.

## 2026-10-07: shared paired-desktop execution route

The preceding turn made concrete progress with 54 passing reviewed Operator/runtime checks. The next source audit found
both desktop tools already registered as agent-assignable but implemented only by main chat; workflow calls fell through
to unsupported API-runtime dispatch. Main chat and workflow execution now share `run_desktop_tool`. Workflow ownership
comes from the matching persisted run, never the actor hint. Missing/mismatched/foreign/stopped sources cannot pair or
dispatch; an owned Stop remains available. Pending calls poll persisted run/goal permission, and source pause/Stop or
chat cancellation latches the owner connection off. Inspection failures clear pending commands. Existing local pairing,
allowed sites/apps and mutation review are retained.

Tests use fresh in-memory brokers and fictional commands, without connecting Chrome or the Windows companion. Initial
fixture errors omitted Execution.runtime_adapter_id and searched CLI builtins for connector-only definitions; those
fixtures were corrected to use the actual connector family. No production behavior was relaxed. The final expanded run
passed all 48 checks: eight shared-desktop regressions, eighteen existing desktop broker/route checks, eleven
conversation Stop checks and eleven shared setup-tool checks. The chat fixture was also corrected to call the actual
connector dispatcher, without mocking profile resolution. Scoped whitespace checks passed. This is shared backend
dispatch/control evidence, not live desktop pairing, local UI action or in-app viewer proof. The broader goal remains
incomplete; no live review was approved or external account imported.

## 2026-10-07: local review revocation and page binding

The preceding turn progressed with shared desktop dispatch and 48 passing backend tests. The same existing Chrome
assistant tab again timed out; no new browser/login was opened. Source audit found popup approval could execute a
delivered command before the next polling tick noticed broker Stop. It also found click/type execution used the current
tab URL rather than the URL captured for human review, allowing a same-origin navigation to change the action's page.
Token-scoped `/authorize` checks now reject missing, wrong-owner, undelivered, stopped, expired or completed commands
without replay or renewal. Chrome checks before dispatch and binds reviewed click/type to the captured URL. Windows
companion command execution also performs a fresh check and fails before local execution on revocation/connection
errors.

The extension's eleven tests passed, including new revocation-before-poll, offline-check, changed-reviewed-URL and
allowed-unchanged-page cases. All 32 backend/client regressions passed: six fresh-authorization cases, eight
shared-desktop cases and eighteen existing browser/app broker-route cases. Scoped whitespace checks passed.
Documentation records mandatory client reload/restart and the remaining check-to-action race; these changes cannot undo
an already dispatched action or prove unchanged DOM at the same URL. They do not prove live pairing or desktop
execution. Full goal remains incomplete.

## 2026-10-07: connector family parity beyond desktop

The preceding goal turn progressed with fresh local authorization, 32 backend/client checks and eleven extension checks.
The next viewing audit confirmed the managed-browser owner screenshot route exists, while personal Chrome exposes
text/element observations and has no screenshot/view route. No screenshot parity is claimed. The shared-tool audit found
remaining connector discovery/setup/health tools had the same unsupported workflow fall-through previously fixed for
desktop tools. All registered connector family tools now route through one owner-scoped dispatcher. Main chat resolves
its owner and delegates to the same handler used by workflow calls. Workflow identity comes from the matching persisted
execution, with a runnable owned goal check; no fake conversation, credential grant or provider consent is synthesized.
Desktop continuous Stop controls are preserved.

New tests cover owner-only installation summaries, same capabilities/result as chat, approval-required pending setup
delegation, stopped/mismatched source rejection before setup, paused/foreign goal rejection, existing
onboarding/credential discovery, and unavailable application context. Live JARVIS/personal Chrome and account import
remain gates. All 41 selected checks passed: seven new connector-parity cases, fourteen onboarding cases, eight
shared-desktop cases, eleven shared setup-tool cases and one actual conversation/tool-routing credential-redaction
regression. The older onboarding fixture was changed from a partial execution mock to a saved execution; mismatched
sources now return the shared blocked result. Source checks were not relaxed. Scoped whitespace checks passed.

## 2026-10-07: personal Chrome human snapshot preview

The preceding turn progressed with connector parity and 41 passing checks. The known missing personal Chrome
screenshot/view route was implemented as a human preview: shared desktop screenshot action, local extension
review/temporary activeTab permission, active-tab and reviewed-URL checks, bounded JPEG result handling, owner-only
ephemeral image storage/routes, and Local Access tab selection/preview UI. Raw pixels are removed before tool
output/history; only the latest image is retained, with two-minute expiry/Stop/replacement/restart revocation. Agent
model vision is explicitly not implemented or claimed. Chrome API capture is not atomically pinned across tab switches;
documented before/after checks cannot detect a transient switch-and-return.

Official Chrome activeTab/captureVisibleTab documentation was checked. Fifteen extension tests and four frontend
component tests passed; the first 45-case backend regression run and frontend full typecheck passed. Scoped ESLint
initially flagged synchronous state resets in an effect; the viewer now uses a keyed connection-session boundary to
unmount stale state/invalidate requests, pending final rerun. Backend TTL cleanup was strengthened with
scheduled/pruning removal after the initial run, also pending final focused checks.

Browser acquisition on the already-open Local Access tab `2116626135` succeeded, unlike prior Assistant-tab timeouts.
The cached page showed signed-in UI and `not_paired` connections, but deliberate refresh redirected to
`/login?callbackUrl=%2Fintegrations%2Flocal-access&status=unauthorized`. Current authentication is therefore not
verified. No new browser/account/login was created; the user was asked to sign in within that same tab. Screenshot
proof: `C:/Users/chink/.codex/visualizations/2026/10/03/agency-harness/chrome-local-access-login-20261007.png`. The
rendered viewer and actual capture remain blocked by sign-in/pairing; no screenshot is presented as viewer success. Full
goal remains incomplete.

Final validation: all 46 selected backend regressions, fifteen extension tests and five frontend component tests passed.
Full frontend typecheck and scoped ESLint passed without warnings after replacing effect-based resets with a keyed
connection session. Snapshot expiry/removal, owner-scoped no-store image access, strict tab-ID/body handling, and late
response discard are covered. Both frontend request layers now allow 70 seconds around the broker's 60-second local
review window; the component test expectation was corrected to include that explicit timeout. Scoped backend/frontend
whitespace checks passed. Rendered viewer identity/content/overlay/console/screenshot/interaction checks remain
unverified behind the sign-in screen; the saved login screenshot is blocker evidence only. No Playwright/new-browser
fallback or credential workaround was used.

### 2026-10-07 — reviewed snapshot image input

Added shared equippable snapshot inspect/analyze tools, separate from human capture. Synthetic tests exercise actual
compatible/Azure API-key message serializers with a mocked SDK transport, no-pixel inspection, owner/expiry/Stop gates,
changed model/destination review invalidation, rejected text/Azure OAuth adapters, sanitized configuration failures and
late-result discard. The real conversation approval path creates a pending request without sending pixels and rechecks
capture revocation on apply. No personal images or live provider requests were used. The existing Chrome profile remains
selected; Assistant control timed out and the reachable Local Access tab showed Agency sign-in. No replacement
browser/account was opened. Live pairing, image transfer/understanding and full goal completion remain unverified.

### 2026-10-07 — local harness discovery and synthetic chat journey

Closed a model-selection/discovery gap: shared connector capabilities now return owner-scoped Chrome/Windows status and
safe declared vision profile candidates, without SDK resolution/provider calls. Main-agent instructions describe
existing-tab reuse and the capture/inspect/review/analyze path, without automatic reconnect after Stop. Six new
readiness tests cover isolation, secret exclusion, no pairing/commands/provider resolution, catalog failure and
unsupported routing. The 23-test readiness/shared-connector/vision set passed; one additional synthetic
real-conversation discovery→inspection→approval→mocked image execution journey passed. Live JARVIS/Chrome/provider proof
is still pending, as is the broader goal. No account imports or live image requests were performed.

### 2026-10-07 — native workflow connector boundary

A native runtime test reproduced rejection of the image tool before approval: connector-tagged Agency control-plane
tools incorrectly required an external connector binding. Exempted only registered Agency connector IDs with the owned
connector implementation target; ordinary connector tools retain binding checks. Canonical connector definitions now
resolve directly by ID and supersede stale embedded/catalog copies. A real native equipped-agent journey with synthetic
images/mocked API transport passes durable approval suspension, engine recreation, approved continuation and exactly one
image request. An additional execution grant check rejects tool calls outside effective task/agent equipment rather than
relying on model advertisement. Final validation: 71 native-engine/vision tests passed, followed by three additional
task-equipment and real Operator-to-workflow execution/Stop tests (74 selected tests total). Ordinary connector binding
enforcement, aliases/ambiguity and stale built-in security regressions remain green. Scoped whitespace checks passed.
The existing Chrome Local Access tab was rechecked and still showed Agency sign-in; no replacement browser or credential
workaround was used. Live Chrome/JARVIS/provider verification remains pending and the full goal remains active.

### 2026-10-07 — turn-scoped UI recovery

Inspection found that any later assistant/approval could release a pending turn and that manual result checks suggested
resending based only on missing completion. Scoped modern replies, approvals and pending activity to their
turn/conversation; removed timestamp-only approval inference; retained exact-origin legacy handling. Changed
pending/recovery wording to waiting/unverified and removed restart/replay inference. Main-agent instructions now require
saved action/approval/resource readback before continuing unknown work. All 49 selected frontend utility/component
tests, full typecheck, scoped ESLint and whitespace checks passed. Component tests exercise late older
replies/approvals, current approval handoff, recovery wording and Stop. One old activity fixture was corrected to the
server's actual turn:origin identity. The existing Chrome tab was rechecked and still showed Agency sign-in, so rendered
Assistant identity/blank/overlay/console/screenshot/interaction verification remains blocked. No new browser/login,
token extraction or Playwright fallback was used. Generic main-chat hard-crash worker recovery remains unimplemented;
this is not proof of live liveness or automatic safe replay.

### 2026-10-07 — shared feature setup respects source Stop

The audit found shared Persona/goal/Operator workflow dispatch checked ownership but not source lifecycle or linked-goal
status. A new test failed all 15 combinations of three setup families across
cancelled/cancelling/paused/completed/failed sources before the fix. Added the existing owned/runnable source-goal
preflight before handler dispatch, with explicit narrowing-control exceptions and unchanged ownership/approval gates.
Added paused/terminal/missing/foreign goal checks and an actual native durable Persona approval test that verifies a
goal paused during review cannot create a Persona or resume the goal. Final validation: the setup-tool, Operator runtime
journey and vision suites exercised 35 selected tests. Thirty-four passed in the combined run; the remaining goal-state
fixture incorrectly retained a terminal completed_at when switching to an active case. Clearing that fixture-only
timestamp made the failed test pass on its focused rerun. No runtime change was needed for that fixture correction. All
35 selected cases are now verified passing across those runs. Scoped whitespace checks passed. Live JARVIS/browser setup
remains pending and the full goal remains active.

### 2026-10-07 — generated workspace and trial Stop boundaries

Reproduced a cancelled source workflow creating a scaffold before the fix. Added owned runnable-source/goal preflight
for all generated workspace operations. Tool trials now continuously check child/test-goal and parent/source-goal state,
cancel cooperative work and discard late output; ownerless parents cannot authorize direct tests. Forty-two selected
generated-case, shared-setup and tool-registry API tests passed together; two focused tests passed for the final
ownerless-parent boundary and a real held Python thread whose result arrives after Stop. The thread is released by the
fixture after proving the trial returns first; physical thread termination is not claimed. Workspace commits remain
preflight fenced rather than atomic with Stop.

Reused Chrome browser 3 and discovered the user's existing Agency assistant tab 2116626012 through the user-tab
inventory. Claiming the tab succeeded, but its DOM observation timed out on Chrome control and the documented screenshot
alternative also timed out. No replacement tab, browser or login was created. The separate Local Access tab still
advertises the previously observed sign-in URL; the existing assistant's current authenticated state cannot be
established from its URL alone. Live JARVIS verification remains pending, and the broad goal stays active.

### 2026-10-07 — generated runtime uses current owned case evidence

The previous turn progressed with Stop fencing, two additional passing cases and documentation. This turn reproduced
ordinary shared-runtime execution of an untested generated tool. Added a composed registry gate matching the dispatched
definition to the registered source/contract and requiring complete current owned passing batch evidence. Workflow
callers resolve the saved source owner and runnable goal; actor hints cannot borrow another owner's evidence. Only an
exact persisted running ToolService case trial can execute before evidence exists. The verifier's returned fingerprint
must equal the dispatched fingerprint, preventing a concurrently changed contract from satisfying the old call.

The equipped native-agent journey uses the actual engine and Python tool with only the model replaced by a deterministic
fixture. Its first run fails without evidence; after case testing it completes and records the exact synthetic output;
after republish the next run fails without new tests. The final combined run passed all 56 tests across generated
cases/source versions, registry API and shared feature setup. An intermediate four-case run passed three and exposed a
fixture missing required nullable workflow_id; the corrected fixture passes in the final run. Scoped whitespace checks
passed. Removed only the known blocked_package scaffold left by the earlier failing Stop reproduction after verifying
its path and exact fixture inventory/content.

Documented the compatibility change, evidence lookup cost, dispatch race limits, direct-loader scope and remaining work
to permanently bind equipment and pending approvals to reviewed revisions. Updated main-agent instructions to
inspect/test current definitions rather than relabel runtime calls as tests. No new browser/session was opened; live
JARVIS verification remains pending on the previously observed existing-Chrome control blocker. The full goal remains
active.

### 2026-10-07 — generated execution approvals bind the reviewed revision

The preceding turn progressed with current owned runtime evidence and 56 passing checks. Reproduced a pending chat tool
approval executing republished, retested replacement code under its older review. New chat reviews retain a generated
source/contract digest; acceptance and dispatch both recheck it. Legacy generated reviews require fresh review, and
changing to an ordinary target cannot escape the check.

Native workflow review metadata retains the same digest. Pending review checks run even when replacement code removes
the approval requirement. Durable decision consumption compares the current revision with both continuation metadata and
the saved review row, preventing a continuation from relabeling an older human review. Matching revisions still resume
across manager recreation. Stale native continuations fail before tool dispatch and need a fresh reviewed run. Existing
equipment revision pins remain a separate unfinished requirement.

All 143 combined regressions passed across generated cases/source versions, registry API, shared setup, approval
manager, native execution and desktop vision. After the final saved-review-row strengthening, eleven focused checks and
three native approval reruns passed. The file-backed SQLite test closes/reopens connections twice and verifies that
changed code needs a new decision and that the matching new decision remains consumable after reopening. No process
restart, live provider, personal import or live Chrome/JARVIS action is claimed. One intermediate fixture used payload
instead of request_payload for a saved approval row; correcting it required no runtime relaxation. Updated README,
harness/local-access documentation and main-agent guidance. Scoped whitespace checks passed. The broad goal remains
active.

### 2026-10-07 — recipient assignment pins and actual direct tool-node execution

The preceding turn progressed with revision-bound execution approvals and 143 broad plus fourteen focused passing
checks. Reproduced a saved agent grant executing a republished and retested replacement. Added server-normalized
per-recipient generated pins, owned evidence and reviewed revision checks at proposal/acceptance/application, and
runtime enforcement using Main's actual agent and native execution-snapshot recipients. Agent refresh with an unchanged
tool ID now creates a concrete reviewed metadata update; legacy unpinned assignments need reviewed migration. Added
pending canonical/catalog workflow review rejection, forged metadata/no-refresh checks, task-vs-agent independence and
actual canonical review/refresh with persisted SQL pins after connection reopening.

An intermediate real engine test exposed native tool nodes being skipped and reporting completed with no call. Added
actual fixed-argument tool-node execution through the shared harness, output checkpoints/routing/terminal tracking,
ordinary approval resume, and cooperative source Stop/goal-pause/deadline checks. The regression now asserts exact
output and one completion event. The two-node approval test recreates the engine and verifies the completed first node
is not replayed. A read-only live owned catalog audit found zero native workflows with tool nodes; no live workflow was
dispatched or migrated.

All 159 combined regressions passed. Five focused direct-node cases passed after the final preflight refinement. Six
final cases passed for SQL review/refresh/reopen, configured node arguments and four existing main-chat journeys.
Updated README, harness/local-access documentation, main-agent guidance and implementation comments. Scope remains
synthetic backend verification; direct-node dynamic bindings, other graph-node audits, generic process-crash recovery,
real Chrome/provider use and the full live feature audit remain unfinished. The broad goal stays active.

### Existing Chrome session and signed-out API recovery (2026-10-07)

Codex reused the owner's original Chrome assistant tab (2116626012), without creating a replacement browser or tab. The
cached JARVIS screen was visible, but conversation history and uploaded files could not load. Submitting a new read-only
harness check crashed `conversationDisplayTitle`: `conversation.id`
was undefined. Source inspection and regression fixtures identified a matching failure path: the authentication proxy
treated `/backend/conversations` as a page, redirecting signed-out API requests to the HTML sign-in page, and the API
client accepted successful HTML as typed conversation state. These fixtures reproduced both defects before the fix; the
original live response body was not captured, so this causal diagnosis is an inference from code and behavior.

The frontend proxy now treats the exact `/backend` path and `/backend/` subtree as protected APIs: signed-out requests
receive 401 rather than a page redirect. The existing first-install public endpoints remain public. The API client now
rejects successful non-JSON bodies for JSON requests, without exposing the body; explicit text/raw responses and valid
JSON without a content-type remain supported. This does not restore authentication or bypass sign-in.

Validation: 53 API/proxy/conversation workspace tests, scoped ESLint and TypeScript (`--noEmit --incremental false`,
avoiding the read-only frontend cache) passed. Reloading the same Chrome tab displayed the normal sign-in page with no
crash overlay. That proves page recovery, not authenticated JARVIS execution: the read-only goal/browser check was not
accepted as a verified agent turn. The owner must sign in again in the retained original tab. No personal data import,
pairing, operator activation, workflow dispatch or approval was performed. Screenshot evidence:
`C:/Users/chink/.codex/visualizations/2026/10/07/agency-existing-chrome-signin.jpg`. The broader harness goal and live
feature verification remain incomplete.

### Native agent nodes and trigger routing (2026-10-07)

See the [shared harness reference](agent-harness.md#native-agent-nodes-and-trigger-routing-2026-10-07) for behavior,
rationale, verification evidence and remaining limits.

### Shared child-workflow tool controls and completion (2026-10-07)

See the [shared harness reference](agent-harness.md#shared-child-workflow-tool-controls-and-completion-2026-10-07) for
behavior, rationale, verification evidence and remaining limits.

### Native subworkflow graph nodes (2026-10-07)

See the [shared harness reference](agent-harness.md#native-subworkflow-graph-nodes-2026-10-07) for behavior, rationale,
verification evidence and remaining limits.

### Child-workflow control-plane dispatch (2026-10-07)

See the [shared harness reference](agent-harness.md#child-workflow-control-plane-dispatch-2026-10-07) for behavior,
rationale, verification evidence and remaining limits.

### Native child launch receipts and explicit parent replay (2026-10-07)

See the [shared harness reference](agent-harness.md#native-child-launch-receipts-and-explicit-parent-replay-2026-10-07)
for behavior, rationale, verification evidence and remaining limits.

### Durable native child-result waits (2026-10-07)

See the [shared harness reference](agent-harness.md#durable-native-child-result-waits-2026-10-07) for behavior,
rationale, verification evidence and remaining limits.

### Recovering interrupted child-result handoffs (2026-10-07)

See the [shared harness reference](agent-harness.md#recovering-interrupted-child-result-handoffs-2026-10-07) for
behavior, rationale, verification evidence and remaining limits.

### Atomic execution leases and isolated renewal (2026-10-07)

See the [shared harness reference](agent-harness.md#atomic-execution-leases-and-isolated-renewal-2026-10-07) for
behavior, rationale, verification evidence and remaining limits.

## 2026-10-13: live improvement-cycle readiness

Read-only inspection confirmed monitoring and model reviews enabled at 60-second intervals, with main-agent workflow
edits enabled and mutation approval required. The durable queue had 49 completed reviews, 54 `needs_review` and seven
`dead_letter` jobs. Completed reviews are not verified repairs. Four executions reported `running`; this inspection did
not establish their liveness or alter them.

The Hourly World Monitor repair `2201578c-c950-4569-a7c7-5123c4fb49d9` remains pending in conversation
`main-agent-profile-monitor`. Its recorded baseline and current workflow revision both equal 1, with expected
replacement revision 2. This baseline match does not replace the approval-time revision check. Validation requires
repairing bound delivery credentials/gateway configuration outside task prompts, confirming research structure/evidence
checks, no HTTP delivery for an invalid brief, successful chunks of at most 1600 characters without resends, and
matching final/research output. Rollback restores revision 1.

The selected local-access readiness, Chrome broker, native-app broker and workflow review modules passed 47 tests using
process-local test authentication. This is backend regression evidence, not actual extension/native pairing or a live
repair. Codex's browser inventory currently has no connected Chrome surface. Reconnect the Browser plugin to the
existing Chrome profile and sign in to Agency. Then use
`/integrations/local-access` for Agency's separate extension/native pairing and
`/operations/main-agent-monitor` for the Human Attention Inbox and pending repair. Only select the sites/apps intended
for Agency access. No alternate browser, authentication bypass, pairing grant, approval, review retry or external
delivery was performed. The full live improvement cycle remains unverified.

### Rejected workers and stale container observations (2026-10-13)

See the [shared harness reference](agent-harness.md#rejected-workers-and-stale-container-observations-2026-10-13)
for the reproduced failures, implementation rationale, verification and limits.

### Cooperative lease-loss supervision (2026-10-13)

See the [shared harness reference](agent-harness.md#cooperative-lease-loss-supervision-2026-10-13)
for the shared worker supervisor, reproduced cancellation gap and remaining atomic-fencing and live-verification limits.

### Chrome reconnect, approval diff and simpler setup proposal (2026-10-13)

After the owner reported ready, Codex reconnected to the existing Chrome profile and original Agency tab. Agency was
signed in. Its own Chrome/native connections both reported not paired; Codex access does not grant Agency access.
Prepared one masked five-minute Chrome code and left Local Access open for the human to choose sites and pair. No
pairing token was extracted, site permission granted, app selected, approval accepted or external workflow delivery
retried.

Live Monitor showed nine pending proposals, including Code Teacher and Hourly World Monitor proposals created today. Its
then-current queue showed 54 needing review, 51 completed, eight exhausted and one queued job. Counts changed during
inspection, showing continued review activity; they do not establish repair success. Main Agent Monitor chat exposed the
real pending proposal and task-level diff. That diff incorrectly reported removal of top-level `monitoring` and
`runtime_governance`: Workflow GET enriches responses with these computed operator views, whereas saved
definitions/proposals omit them. Canonical/proposed definition keys matched. Added comparison normalization for these
two top-level views only; persisted metadata policy edits still appear. The regression failed before the fix on the
false monitoring-removal row, then all 40 conversation tests, scoped ESLint and full TypeScript/unused checks passed.
The frontend service alone was restarted after it retained stale source output; backend workers and pairing state were
not restarted. After refresh, actual Chrome DOM contained zero false-removal rows and the real research task instruction
row. No console errors/warnings or framework crash overlay appeared at the observed 2560x1215 viewport. Mobile remains
untested. Evidence: `agency-review-diff-before-20261013.png`,
`agency-review-diff-fixed-20261013.png`, and `agency-pairing-ready-20261013.png` in this chat's visualization artifact
directory. Setup and review tabs remain human handoffs; the full self-improvement cycle remains unverified.

The owner's request for simpler setup led to a proposed Connect flow, not an implemented or published extension:
one-time Web Store install, direct authenticated page-to-extension pairing handoff and explicit site selection; a
packaged Windows companion with a Connect/selected-window flow for native access. Keep Stop revocation and owner/scoped
short-lived sessions. Existing managed browser checks can use their own provider without granting access to personal
Chrome. OneCLI covers service credentials, not browser/native consent. Official Chrome documentation supports
webpage-to-extension messaging and registered native messaging; Web Store publishing and native packaging/signing remain
release work. No silent installation or durable access expansion is proposed as part of this inspection.

### Seamless Connect implementation (2026-10-13)

Implemented primary Connect Chrome/apps actions with no displayed/copied pairing code. Chrome 0.3.0 adds an exact local
setup-page content bridge and extension consent tab. Web messages can only prepare setup; exact top-level sender/path
checks deny command/state/pair APIs to content scripts. Site permission remains inside the local human click, followed
by one-use owner pairing; Stop/generation fences invalidate stale requests. Normal request codes never appear in URLs or
browser persistent storage. A published official Web Store URL is optional frontend configuration; no listing has been
published.

The Windows GUI now accepts bounded setup offers through a setup-only 127.0.0.1:18765 listener, with exact Host/Origin,
JSON/body limits, expiring one-use challenge and one pending queue entry. The challenge is anti-replay, not local
process identity verification. GUI-thread handling clears window selection and waits for an explicit Connect selected
apps click. Stop clears offers, selections and commands. Native execution still uses the prior outgoing scoped backend
client. An authenticated single-file PowerShell installer embeds the fixed seven companion files, prepares pinned
dependencies under the current user's LocalAppData and registers an argument-ignoring agency-connect://open launcher. No
admin/startup service, signed executable or silent install is added. Legacy ZIP/code recovery remains available. Local
readiness advice now points main/workflow agents to the same Connect flows and human selection limits.

20 extension tests, 29 selected backend tests and 11 frontend tests passed, along with full TypeScript/unused checks and
scoped ESLint. The initial backend GUI-method test import failed because the container lacks Tk shared libraries;
isolated fake widgets/Tk constants now allow the same consent-method cases there, while host Python also passed them.
Live authenticated Chrome downloaded the installer; its PowerShell parser reported no errors and the embedded seven
files matched current source bytes. No installer execution, registry write, site grant or app selection was performed
for this verification.

Desktop Chrome at 2560x1215 displayed the new primary controls, first-install and manual fallback disclosures, and
missing-extension/companion recovery messages. The page never claimed connected during these missing-component checks.
No captured console errors/warnings or framework crash overlay appeared. Actual installed extension/companion connection
and mobile layout are still unverified. The user was asked to install/update the concrete components once for the final
real-device test; automatic handoff tests are not proof of a live human-approved connection or of the broader
self-improvement cycle.

Final Connect handoff evidence: `agency-connect-setup-20261013.png` captures the new primary controls and expanded
first-install instructions. DOM inspection reported 2560x1215 with no horizontal document overflow. Authenticated
installer was downloaded to the owner's Downloads folder and syntax/archive checked without execution. The six readiness
tests passed again after final shared-agent advice updates. Total distinct selected checks remain 60 (20 extension, 29
backend, 11 frontend); this is not a full repository suite. Native selection-method tests use fake widgets; the actual
installer, extension installation, native GUI consent and human-approved pairing remain pending. The setup tab is
preserved for that handoff. No pending workflow repair was approved.

## Signed-in Chrome read-only verification (2026-10-13)

A new tab in the user's existing Chrome profile opened Agency at
`http://localhost:3000/assistant` with the existing authenticated session. Codex submitted a read-only request through
the existing full harness conversation; it did not substitute its browser connection for Agency's own browser tool.

JARVIS called `get_goal` successfully for parent goal
`8903cc18-6571-425c-809e-5bbd11444b97` and reported persisted status `planning`,
`completion_verified=false`, `automation_not_configured`, no linked Operators and no active executions. Existing
evidence is not a completed criteria evaluation. JARVIS then called `desktop_browser` status: the result was
`not_paired`,
`requires_extension=true`, `pending_action=null`. Agency could not list localhost tabs through its own bridge. Codex's
connected Chrome session does not establish Agency extension pairing. No pairing permission, account authorization,
pending approval, workflow execution or schedule was changed by this trial.

Launcher identity bootstrap is now covered by temporary-file tests, as described
in [the development follow-up](development.md#launcher-identity-bootstrap-follow-up-2026-10-13). This does not establish
live Chrome pairing or personal second-brain completion.

## Main-agent source inspection and final completion control (2026-10-13)

A fresh read-only JARVIS conversation initially failed to inspect the completion implementation: `inspect_repo` returned
match locations but only file headers. The shared tool was fixed to center excerpts around query hits and support
bounded follow-up offsets. The same conversation then returned `engine.py` lines 963–1022 and `state.py` lines
1582–1641. JARVIS correctly described the conditional
`running`/worker-ID completion write, rejected-commit readback, suppressed success events/follow-ups, and the limitation
that other runtime writes are not fenced. This proves live source inspection through Agency's tool, not a live Stop race
or complete autonomous goal execution.

The completion/control/repository/catalog/documentation group passed 184 tests with opt-in PostgreSQL trials enabled in
isolated schemas. After the final tool invocation record-ID adjustment, 76
native-engine/repository/documentation/hygiene checks passed. These groups overlap and are not a full-suite result. The
earlier intermediate failures included a missing test fixture argument and an invocation correlation assertion that
exposed a real runtime defect; neither was skipped.

Normal success now has an atomic conditional commit. The remaining checkpoint, start and failure writes still need
fencing work. Chrome extension installation and explicit site approval remain pending. The full parent harness objective
and personal source import remain incomplete.

### Guided computer connections and consent-tab correction (2026-10-13)

Captured the existing Integrations and local-access screens. The audit found a header-only entry, concealed install
recovery, repeated missing-extension errors, and diagnostics shown before any connection. Added a This computer summary
using the owner-authorized local-access query, visible Install → Approve → Connect progress, inline release/developer
installation choices, version detection/recheck, target-specific errors, and backend-unavailable retry.
Missing/incompatible Chrome cannot create a code or enable Connect; Windows loopback remains user initiated. Browser
diagnostics are available after connection. Code-free human scope approval, Stop, eight-hour lifetime, and manual
recovery remain unchanged.

Chrome 0.3.2 loads its setup-only bridge on Agency origin pages to support app navigation, but checks the exact setup
path on every message. A real user report also exposed an incorrect sender assumption: Chrome's packaged consent page
has sender.tab. The worker now verifies the exact packaged UI URL and extension ID before treating the sender as
trusted. Other extension IDs, webpage tabs, unexpected extension pages and nested frames remain rejected. Clients handle
missing responses; an uncertain approval cannot report success or retry itself.

Verification: 24 Chrome Node tests; 19 selected frontend setup/summary/transport tests; 49 existing Integrations
workspace tests; 24 backend local-access/broker/ readiness tests passed (116 distinct checks). Full frontend unused/type
checks and scoped lint passed. The backend tests use unittest from the mounted workspace; pytest is not installed in
that container. Desktop Chrome at 2560×1215 rendered both routes with no captured console warnings/errors or framework
overlay, and no horizontal overflow. Verified the catalog link reaches setup, missing-extension recovery, and live
detection of 0.3.1 before the consent-tab patch. No site grants, native window selection, installer execution or
workflow repair approval occurred. The updated 0.3.2 worker needs the user's Chrome reload for live consent validation;
that result remains pending. Mobile and a clean consumer installation are untested.

Screenshots in the Codex visualization folder: device-integrations-before.png, device-connect-before.png,
device-integrations-guided.png, device-connect-guided.png. Consumer distribution remains release work: owned Web Store
publication and a self-contained signed Windows installer/update channel. Optional release URLs are supported in the
frontend; no store listing or signed binary is fabricated. See the local-access guide for release and future
remembered-device consent boundaries.

## Saved-workflow visibility and Chrome approval follow-up (2026-10-13)

JARVIS's live `get_workflow` call for
`workflow-synthetic-one-shot-operator-evidence-trial-v2` again returned an access error. The signed-in workflow page
displayed the saved synthetic definition with one agent, one task and only the note-evidence checker. This is
saved-but-hidden state, not proof of failed creation. Main-agent inspection now returns
`policy_code=workflow_hidden`, `resource_state=exists_but_not_visible` and recovery instructions to seek authorized
visibility review rather than recreate the workflow. Missing workflows instead return `workflow_not_found`/`not_found`.
The definition, metadata and grants remain withheld on denial; no visibility or mutation permission is changed by this
diagnostic.

After the user reported pairing, Agency's own `desktop_browser` status still returned `not_paired`, and it correctly did
not list tabs. The setup page then detected extension 0.3.1 and opened its site-approval screen. Multiple approval tabs
existed; the current offer reached Awaiting approval. Browser security policy prevents Codex from inspecting
`chrome-extension:` pages, so exact-site consent remains a human step. A subsequent development-backend reload
invalidated that offer. Finish backend edits before preparing the next connection request; pairing is deliberately
ephemeral and restart-revoked. Do not report live Chrome control until JARVIS itself verifies connected status and
allowed tabs.

The general setup goal remains incomplete. Existing synthetic workflow visibility needs authorized review, and the
browser trial needs a fresh approved connection.

The workflow inspection follow-up passed 89 conversation/workflow-proposal bridge tests, plus nine documentation/hygiene
checks. Scoped Pyflakes and whitespace checks pass; one now-unused tool-name import was removed. These checks do not
prove a live Operator dispatch or change the saved workflow's visibility.

Live installation follow-up: the owner reported an older displayed version and then an organization-blocked download.
The frontend was restarted and its mounted transport minimum verified as 0.3.2; a fresh Chrome setup page displayed the
0.3.2 download and blocked Connect for an incompatible extension. The earlier prepared Downloads folder is no longer
present, so it could not be updated. No installed copy location was established. Installation/download attempts stopped
after the organization block report. Added organization-managed installation guidance and versioned Chrome download
naming; the seven setup tests and component lint passed again. The exact blocked artifact/message and live 0.3.2 consent
verification remain pending. The recorded 116 distinct checks remain the total; reruns do not increase that count.

Live JARVIS readback after reload confirmed `workflow_hidden`,
`exists_but_not_visible` and the new recovery instruction. The setup page meanwhile requires extension 0.3.2; it had
previously detected the installed 0.3.1. The user was asked to reload the unpacked extension or install the current
downloaded version, then approve only localhost for the first trial. Keep backend code unchanged until that connection
has been verified through Agency's own tools; further development reloads revoke pairing. No live tab listing is yet
verified.

Download-policy follow-up: the owner confirmed both the Chrome ZIP and Windows installer were blocked. Read-only checks
found no configured DownloadRestrictions value in the standard HKCU/HKLM Google Chrome or Microsoft Edge policy keys,
and no SaveZoneInformation value in the Windows Attachments policy keys. This does not exclude cloud-managed browser
settings, in-app browser restrictions, security software or another policy source. The browser showing the message and
the exact message remain unconfirmed. No settings were changed and neither blocked download was retried through another
route.

## Isolated pending fixes while Chrome approval is outstanding (2026-10-13)

The live capability audit found the actual JARVIS agent ID
`34645056-a19b-401f-83c2-f83e6f429551`; the literal test-fixture ID `main-agent`
is not a live agent. Its saved tool list and visible registry include Persona, goal, workflow, Operator, monitor/repair,
connector, desktop browser, repo/command, generated workspace/testing/publication tools and
`generated.note_evidence_check`. This is equipment/registry evidence only, not proof of complete setup journeys.

A synthetic in-memory source with status cancelled still received `status=ok`
and a workflow definition from the native equipped `agency.workflow.get` path. The shared native workflow get/list path
lacks the runnable-source/goal checks used by other setup families. Target workflow visibility is a separate parity
review item; the pending fix described here narrows source lifecycle access only.

Changes were prepared and tested in `/tmp/agency-workflow-read-control-bcjo062x`, not applied to the running
application. The get/list fix checks saved execution owner, workflow and runnable linked goal before and after
repository reads. Six new regression tests failed with 27 assertions before the fix and pass after it. They cover
terminal/pause/wait states, valid active sources, missing/unowned/ mismatched sources, invalid linked goals, Stop during
reads and missing context.

The broader run found an existing child-wait recovery failure in the current workspace: after the child approval, the
parent remained waiting and launched a second child. Reverting the final-success guard in the isolated copy did not fix
it. Fixed graph nodes need stable logical call identities across human-wait resumes; a fresh observational ID changes
the launch receipt key. The isolated fix derives the call identity from execution, node and persistent-cycle identity.
The existing journey then completes with exactly one child and the expected synthetic output. New executions/cycles
remain distinct; saved invocation rows still have unique record IDs.

Final isolated validation passed 200 workflow inspection/setup, tool-contract, native-engine and child-wait checks;
scoped Pyflakes also passes. The unapplied patch and source-hash manifest are saved under
`.data/review-patches/workflow-inspection-and-child-resume-20261013.*`.
`git apply --check` succeeds against the inspected current tree. Apply/recheck only after the Chrome trial or after
explicitly ending that trial, since applying backend code would revoke pairing through development reload. These
isolated passes do not make the current running tree green or claim a live browser trial.

The pending patch was strengthened to capture scalar source identity before the read; an in-memory owner change cannot
authorize itself by mutating the same object reference. The added get/list owner-change cases initially failed and now
pass. Six final source-control tests pass after this refinement; the earlier 200-check group preceded that small
identity-capture adjustment. The patch hash and manifest were refreshed, and the unchanged live source hashes still
match.

### Windows PowerShell command handoff (2026-10-13)

The owner reported Chrome connected and requested easy copy/paste commands for Windows after download. Added a visible
read-only command and copy button next to the developer installer, normal-user/Python prerequisite instructions,
filename and download-location recovery, and local window-selection next steps. The command runs only the downloaded
exact file and preserves execution policies and origin metadata. No alternate download or policy bypass is offered. Two
clipboard cases (success and permission denial) plus seven existing setup cases passed; full frontend unused/type checks
and scoped lint passed. Both command and installer passed the PowerShell parser without execution. In live desktop
Chrome the copy button changed to Command copied with its paste instruction, and no console warnings/errors were
captured. The same owner status showed Chrome Connected and Windows Not connected, independently confirming the reported
Chrome pairing. No installer or native action was executed by Codex. Windows installation and approved window pairing
remain the next user steps.

## Live Agency Chrome connection, reading and navigation (2026-10-13)

The setup page reached Connected after the extension update/approval. Through Agency's own chat, JARVIS called
`desktop_browser` status and received connected, then tabs and received allowed localhost Agency tabs. A separate FAQ
tab was opened in that same signed-in Chrome profile. JARVIS discovered its tab ID
`2116626584` through a fresh tabs call, read it and reported the actual heading Frequently asked questions and the
visible Set up integrations link.

JARVIS then navigated that exact existing tab to
`http://localhost:3000/integrations`. The navigate result was navigation_started; a subsequent Agency read confirmed the
final URL and heading Integrations. Codex's independent tab URL observation matched. No settings, grants, account
connections, screenshot capture or Stop action was performed in this trial. This proves Agency's paired Chrome
discovery/read/same-tab navigation on the approved localhost site. It does not prove screenshots/viewer/vision, actual
interruption, private-site authorization, personal import or full goal pursuit.

JARVIS prepared the normal partial-evidence attachment to the existing full harness goal using marker
`chrome-localhost-read-navigation-20261013`. After reviewing the payload and its six saved tool-call receipts, Codex
approved it. JARVIS confirmed the attachment. A scoped read-only check of that exact saved goal found one matching
evidence record with six source receipts; its status remained planning. The evidence explicitly leaves
screenshot/viewer/vision, real interruption, private-site access, personal imports and full autonomous pursuit
unverified. No full completion criterion was marked complete. The isolated source-control/child-resume patch remains
unapplied so this live connection is not revoked by a development reload.

## Pending capture interruption and workflow fix application (2026-10-13)

JARVIS refreshed Chrome tabs and requested a screenshot of the observed local Browser & local apps tab `2116626589`.
While its desktop tool was executing and the extension required local capture approval, Codex clicked the chat's Stop
assistant turn control. The conversation persisted both Stop requested and Stopped this assistant turn messages. The
setup page independently changed from Connected to Stopped. This verifies live chat interruption of this pending capture
and revocation of this browser connection. It does not prove cancelling an already completed browser action, workflow
interruption in every state, or successful screenshot/vision/viewer operation. No image was obtained or sent to a vision
provider. The tool-call card initially showed Executing after the terminal chat messages, then settled to No result.
Neither label proves the task runs; the terminal Stop messages and independent connection status establish this trial
outcome.

A frontend development refresh briefly cleared the selected conversation. The existing persisted conversation was
reopened from history, without resubmitting the request. After Stop was verified, the previously isolated workflow
source inspection and child-resume fixes were applied. Both live source SHA-256 values and the saved patch SHA-256 still
matched the review manifest; git apply --check passed before application. The prior unapplied statements above describe
the earlier trial state. The fixes are now in the working tree.

Current-tree validation after application: all 200 tests passed in 83.101s across workflow inspection source control,
workflow setup tools, tool contract runtime, native engine and child-workflow waits. This includes final source-owner
changes during reads and the existing human-wait child integration regression. This is a focused group, not a new green
full-suite claim; installer requirements and other previously recorded limits remain open.

### Native pairing repeat-click and empty-code correction (2026-10-13)

The owner reported HTTP 402 in the companion. Backend access logs instead showed POST /desktop-apps/companion/pair 200,
four successful polls, Stop 200, then repeated pair 422 responses; no companion 402 appeared in the inspected period.
Source review found that repeating Connect after success stopped the session and posted its cleared code. Trying Connect
before selecting a window also cleared the pending offer, making the next attempt invalid. Corrected both paths:
preserve incomplete offers, validate codes before mutation/network, ignore repeat Connect while paired, disable the
Connect button after success, and restore it on Stop. HTTP errors now retain exact status/operation with safe recovery
text and exclude response bodies/codes. Unknown 402 is tested without inventing billing semantics.

28 selected backend/companion consent/client/authorization tests passed, including new repeat-click, missing-selection,
empty-code and HTTP-error cases. Python compilation and scoped whitespace checks passed. GUI consent tests use fake
widgets; no new native GUI/runtime pairing is claimed. Read-only checks confirmed the installed app.py/client.py differ
from corrected workspace source and a companion process is listening on 18765. No installed files/process were changed,
no blocked downloads were retried, and no device protections were changed. The owner was given the
fresh-request/single-click recovery steps; live success and installation of the fixed build remain pending.

Post-application JARVIS verification used Agency's own tools. Its first repo argument `agency` was rejected with the two
valid names, and it recovered using
`open-agency`. Successful inspect_repo receipts
`tool-call-a29cff0e-2767-445c-83d7-fc219bb21dd3` and
`tool-call-85853c11-3f5a-430c-9f87-6e1ff337b8d0` supported its final explanation of the workflow pre/post checks and
stable execution/node/cycle identity. This is live agent-led code inspection, not a live workflow run or durable-resume
trial. Its browser status receipt `tool-call-f97c53cd-9963-4013-bee1-c22679b007a9` returned not_paired with
pending_action null after the development reload. No automatic reconnect or screenshot replay occurred, and the parent
goal was unchanged.

## Human workflow visibility recovery (2026-10-13)

JARVIS audited the saved harness goal and existing synthetic v2 workflow through get_goal/get_workflow. The goal remains
planning, automation_not_configured, with no Operators or nonterminal executions. It identified
assess_monitor_operator_setup as a saved next step and correctly distinguished workflow_hidden / exists_but_not_visible
from failed creation. A scoped read-only current-version check confirmed v2 revision 1 has no visibility opt-in flags;
this is an older workflow, not evidence the current new-proposal visibility default fails.

Added Main agent access to the workflow metadata editor, reusing its normal autosave and metadata update path. Both
visibility aliases change together so Hidden revokes the older alias too. Editing permission and unrelated metadata are
retained. All five explicit backend denial flags disable the control. The backend hidden-workflow diagnostic now points
to Edit Workflow > Configuration & governance > Main agent access and explains autosave and denial precedence. No new
credential, tool, access-bypass API or agent self-grant was introduced.

Validation: 12 metadata-editor tests pass, including permission retention, alias revocation and each explicit denial;
scoped ESLint and full TypeScript checking pass. All 81 conversation workflow-proposal tests pass. Browser QA on desktop
Chrome used the existing signed-in localhost site: saved workflow -> Edit Workflow -> expand configuration -> observe
Hidden and help -> Cancel Edit. The page rendered meaningful content without framework overlay or relevant console
warnings/errors. The development frontend required a restart before the new component appeared; backend pairing was
already ended by the prior trial. Screenshot: C:
/Users/chink/AppData/Local/Temp/agency-workflow-access-control-20261013.jpg. After the UI trial, a second scoped
database read still found revision 1 with no visibility flags. No live access grant/save or mobile viewport was tested.

JARVIS then called get_workflow again and read back the new recovery instruction through the actual tool result,
including Main agent access, workflow autosave, explicit-denial precedence and the instruction not to recreate the
workflow. The result remained workflow_hidden / exists_but_not_visible. No approval or setting change was created. This
verifies agent-facing recovery guidance, not successful access enablement or Operator activation.

## Live synthetic workflow visibility and Operator preparation (2026-10-13)

Codex used the normal signed-in workflow editor to set Main agent access to Visible on the owned fictional v2 trial
workflow. The UI reported Autosaved. This low-sensitivity trial contains only supplied fictional notes and the
generated.note_evidence_check agent tool; task tool_ids remain empty. Stored visibility flags are now true, with
mutable_by_main_agent still absent. No private-source, connector, shell, filesystem or delivery grants were added.
JARVIS get_workflow then succeeded (`tool-call-8fe65d9f-11b7-43e6-a242-cba2ec7e693e`). It inspected the full parent
goal, listed goals and Operators in personal, and identified existing owned runnable child
6b8e37eb-e968-4ba9-a4f0-ec9fe2b133b1. It did not duplicate that child, reuse a terminal goal or reactivate old
Operators. The new focused conversation is 0773e1b2 (the development refresh had cleared the previous tab selection); it
retains the same full parent goal explicitly.

An additional audit concern surfaced: after the editor save, SQL still contains only workflow version 1 and its
definition includes the new visibility flags. The generic workflow update endpoint delegates directly to
repository.update, while SQL save can replace an existing version definition if revision is unchanged. This trial does
not prove immutable historical definitions or preservation of the original revision-1 payload. That mutation/revision
behavior needs a separate regression and fix; the current one-shot trial makes no intervening workflow edits.

Installed-companion follow-up: the owner confirmed the exact error was HTTP 422. New logs again showed a successful pair
with multiple polls followed by Stop and pair 422. The running installed app still contained the old handler. Applied
the already-tested two-file source correction to the existing user-local installation, with a backup under
OpenAgency/Companion/backups/pairing-fix-20261013-130337. Compiled those installed files with its private runtime,
verified both SHA-256 hashes match workspace source, and restarted only the process verified by the 18765 listener, -m
desktop_companion.app command and installation path. New PID 18092 is listening on 127.0.0.1:18765. No downloaded
artifact, browser policy, execution policy, registry setting, other app process or selected-window grant was changed by
this local source update. Fresh window selection is required for new pairing. Live confirmation remains pending.

JARVIS prepared and, after payload review in Agency, saved inactive Operator 39e9f396-885c-4e09-9c5a-23bb08add2db,
Fictional Notes One-Shot Harness Trial. Readback retained only the v2 workflow binding, existing child goal, fixed notes
and max_runs=1. Event readiness passed, timed readiness correctly failed because no timer exists. Separate
activate_event approval retained the exact plan and saved an active event-only Operator with a dispatch grant; no run
occurred merely from activation. A browser timeout during the first approval attempt was resolved by checking the saved
draft state and reopening the same pending approval, not creating a replacement.

First live event request fictional-notes-harness-live-20261013-1 produced retained evaluation
8affe073-84be-4ffc-bdaa-d76690024dfd, completed/defer, no execution or dispatch. JARVIS read back that result. The model
said required event_type was missing even though the saved evaluation contained fictional_notes_harness_trial. Source
inspection confirmed evaluate forwarded only payload_summary to simulate.

The shared service now derives routing context from a saved running evaluation, not caller-supplied preview fields. Four
regressions cover event-to-model context, preview forgery, missing evaluation and completed/changed-signal reuse. After
normal activation fixtures were corrected, the pre-fix event test failed on the missing envelope; the missing-ID case
failed on the absent internal parameter. All 58 Operator setup/scheduler/complete-draft/runtime-journey/context tests
pass in 33.971s with the normal test identity environment. An initial run using the live identity configuration had two
expected HTTP trust failures; no identity policy was relaxed to pass tests. Scoped Pyflakes and whitespace checks pass.
The first live evaluation is unchanged. One new post-fix synthetic event with request ID
fictional-notes-harness-live-20261013-2 was explicitly requested through JARVIS, retaining the same plan and one-run
cap; its live outcome is still pending.

The post-fix event completed retained evaluation 5749f1c6-286d-4136-a2fb-5307916af822 with candidate run_workflow,
automatic dispatch and linked native execution a1bddead-e056-4f8e-bbe9-3be5fa3a0152. JARVIS's own get_execution readback
confirmed successful completion and final_output.review_draft with cited Atlas/Maple notes and uncertain-claim review
flags. SQL independently found exactly one execution under this trial child, completed with no error. Its notes exactly
match the approved notes; the execution framework additionally injected the same fixed goal_id. Therefore whole
input-object equality is not claimed. The first retained defer record is unchanged. No tool invocation event was
recorded for this run, so this proves the Operator-to-workflow path but not use of the optional generated checker in
this particular execution.

The trial Operator was then explicitly asked through JARVIS to Stop, including its linked child goal, while preserving
the completed run/evaluations and leaving the full parent goal unchanged. JARVIS confirmed the Operator stopped; fresh
goal reads and a scoped SQL check confirmed child cancelled, parent planning, completed run retained, two evaluations
retained and no future evaluation time.

Parent goal evidence marker operator-live-event-fixed-input-completion-stop-20261013 was prepared by JARVIS, reviewed
and approved through Agency. A scoped saved-goal readback confirmed exactly one matching evidence item, scope
synthetic_operator_trial_only, with 17 source tool receipts. Those IDs were checked against this conversation's saved
calls. The parent remains planning; no full criterion was marked complete. This closes the first live event-driven
fixed-input Operator dispatch trial only. Timer/restart/private-account/general-autonomy and actual optional checker
invocation remain separate gates.

The owner still reported an error after the local source update. Subsequent inspection found the installed source had
reverted at 13:05:47 and its client no longer had the guard. Both installer downloads were decoded without execution:
the original Install-AgencyConnect.ps1 (12:06) embedded old code; the newer Install-AgencyConnect (1).ps1 (13:05)
embedded all seven current verified source files. The earlier copied command always named the original file, causing a
repeat install to restore old code. Corrected the frontend command to choose the newest exact basename/Chrome-numbered
match and print its path. Nine clipboard/ setup tests and component lint passed again. PowerShell parser accepted the
new command; the selector picked the correct numbered download on the actual machine.

Verified the newer installer archive against all seven workspace source files, stopped only the verified installed
companion listener/process, and executed that already-downloaded corrected installer under unchanged PowerShell policy.
Pinned dependencies were already satisfied; the per-user launcher was registered and the companion opened successfully.
Installed-runtime import now confirms the pairing guard exists. Replaced the original downloaded installer with the
verified newer copy after retaining its previous contents under Companion/backups/installer-repair- 20261013-131405, so
the previous clipboard command cannot restore the old artifact. No browser download, policy bypass or administrator
elevation occurred.

Computer Use inspected the single returned Agency Desktop Companion window, without selecting apps or clicking approval.
It showed stopped/ready after install, then Agency requested a connection after the browser sent a fresh offer. The
owner must select windows; native pairing on the corrected build is pending final confirmation. A prior browser
screenshot showed Connected on the temporary local patch before the old installer was rerun; that screenshot alone is
not final proof of a stable corrected installation. Chrome is presently shown Not connected in the same setup page; this
run did not grant/reconnect its sites.

Final corrected-build confirmation: the owner reported Connected. The setup UI then showed Windows apps Connected /
Approved / Agency confirmed this connection, and the backend continued successful companion poll responses. Native
Computer Use observed the single companion window; its Tk accessibility tree did not provide useful status labels, so
screenshot observations were used. No app selection, access approval, click/type action or private app-content read was
performed by Codex. Final browser evidence: windows-companion-fixed-connected.png in the Codex visualization folder.
Windows connection is established on the corrected installation. Chrome's same-page status remains Not connected and
requires its ordinary site-approval reconnect if needed.

Native-capture limitation: a final capture requested for the returned companion handle unexpectedly showed the
foreground chat surface instead of the companion. Rejected that capture as evidence and stopped native inspection; no
inputs were sent to that surface. The final native Connect-button disabled state was not visually verified. User
confirmation, owner setup Connected status, sustained backend polls, installed-source verification and the regression
tests support the connection/fix conclusion. Only the browser status screenshot is retained as final handoff evidence.

## Workflow editor revision history and rejected-save control (2026-10-13)

Five new pre-fix checks failed (four assertions and one missing service-method error), covering revision/history
retention, stale editor data, identity changes, competing saves and independent SQL reload. The editor PUT endpoint now
builds a new revision and uses the existing conditional repository save with the full source definition. A changed base
rejects with 409; no-op and ownership semantics are preserved. A Mongo conditional implementation was added for
repository parity, with its separate current/history write limitation documented and no live Mongo claim. The new tests
also cover a same-revision metadata race and Mongo conflict rejection without history writes/upsert.

All 38 workflow API, editor revision and Persona-reference tests pass in 35.993s. The publication test now expects
create r1 -> editor save r2 -> publish r3 ->
unpublish r4 and checks both original/edited descriptions, instead of assuming an editor save overwrites r1. The UI
failed-save regression reproduced three calls when one was intended. After adding the error guard, 79
workspace/metadata-editor tests pass; scoped frontend ESLint and full TypeScript checking pass. Scoped backend Pyflakes
passes.

JARVIS independently used get_workflow to capture the live fixture at published revision 1 and inspected the new service
code through inspect_repo. It explicitly distinguished that inspection from actual editor-save/history proof. A
fingerprint of the current SQL definition was saved before the forthcoming UI save to compare retained history without
printing the entire payload.

Live editor validation then changed the retained fictional workflow description and received Autosaved at 1:35 PM
(Asia/Singapore). SQL found revisions [1, 2], current revision 2, the changed description and the same sole
notes-checker grant. The canonical JSON fingerprint of stored revision 1 matched the pre-save record exactly. The
current published source is therefore retained by this editor path; this does not reconstruct any definition overwritten
before this fix.

Rendered QA used the signed-in Chrome localhost workflow page: read-only view ->
Edit Workflow -> expand configuration -> change Description -> observe Autosaved -> Cancel Edit. The page showed
meaningful content and no framework overlay; console warnings/errors were empty. The first page load stayed at its
loading state after development refresh and resolved after a normal reload. One browser observation timed out;
re-reading the same tab recovered without repeating the save. No mobile viewport or live concurrent second-editor
conflict was tested; concurrency and failed-autosave behavior have the focused regression evidence.

JARVIS's post-save get_workflow readback (tool-call-b3b2d418-a7f0-4eee-af50-6ea29abac1a3) confirmed current revision 2
and the added description sentence. Its get_execution readback (tool-call-940b92a3-23b9-4909-a002-4d98cb042be6)
confirmed the retained run remains completed, workflow_version_id ends in :v1, metadata.workflow_revision is 1 and
workflow_snapshot retains revision 1 with the pre-save description. JARVIS explicitly separated its own read evidence
from Codex's scoped stored-history fingerprint comparison. The current harness has no dedicated historical workflow read
tool, so tool-level revision-history inspection remains a capability gap. Other same-revision metadata writers remain a
separate migration/audit task; this editor fix does not establish global workflow-history immutability.

Partial parent-goal evidence workflow-editor-save-history-20261013 was prepared by JARVIS and approved through Agency. A
scoped goal read confirmed one record with the editor/rejected-autosave-only scope and parent still planning. Four cited
source receipts were matched to this saved conversation. No criterion or goal was completed. A final Mongo filter
refinement compares expected values literally (including metadata with $ keys); its focused revision tests were rerun
afterward.

## Shared saved-workflow revision tool (2026-10-13)

The previous editor trial exposed that JARVIS could read current state and an execution snapshot but could not directly
inspect the stored historical workflow. agency.workflow.get now accepts optional revision, with one shared history
reader for conversation, native workflow and contract runtime entry points. It validates the selected archive's
workflow/revision identity, checks current and historical visibility, rechecks current access after the archive await
and leaves native source/goal Stop checks in place. Explicit unavailable/missing/invalid/hidden results return no
definition and never substitute current state. Default current inspection retains its existing behavior. The read tool
ID and equip tags remain unchanged. Contract 1.1 exposes the optional input and parameter responsibility.

Eight initial checks failed before implementation (16 assertions, four errors). The first chat/native implementation
passed 14 focused history/source-control checks. A narrow startup upgrade was then added because existing core tool rows
otherwise retain the old schema: it matches only the recognized previous builtin input/implementation, adds the optional
input and preserves saved policy/metadata. Customized schemas and implementations stay unchanged. All 205
schema/migration, contract-runtime, conversation proposal, history and source-control checks passed in 130.278s at that
stage.

Inspection of the generic contract runtime found another handler still ignored the new input. Extending the same
regressions to that entry point reproduced two failures and three errors across ten tests. The contract handler now
calls the same history reader, retaining policy handling and structured result conventions; the final broad group passed
all 205 tests in 78.954s with all three entry paths covered.

Initial live JARVIS verification used get_tool to confirm optional revision and get_workflow revision=1 to read
selected_revision=1, current_revision=2 and is_current=false with the original description. It reused prior current/run
readbacks for comparison, clearly labeling prior observations; those are not new fresh reads. No alternate SQL path,
workflow edit, execution or activation was used for this new history read.

JARVIS checked the parent goal and found no shared-workflow-history-inspection-20261013 marker, but initially ended
without preparing evidence, describing an available tool it had not called as a blocker. One explicit follow-up then
produced an attach_goal_evidence approval review. After reviewing the scoped payload, Codex approved the routine
evidence attachment. Agency returned success, and a scoped goal read confirmed exactly one matching evidence record,
parent status planning and no completed_at. The record separates live receipts from Codex-reported tests and retains
the unverified limits above. This trial therefore demonstrates reviewed evidence persistence, not reliable autonomous
completion of every requested step; the premature end required steering and remains a harness-quality observation.

## JARVIS continuation and cleanup review (2026-10-13)

The saved history-evidence trial ended after get_goal, stating that the available consolidated goal-review tool had not
yet been called. Inspection found two gaps: the missing-result correction was disabled by any preliminary tool attempt,
and its name matching did not recognize consolidated aliases. Four new regression methods reproduced three assertion
failures (individual/grouped review and plan-only scope) plus a timeout because the corrective Stop test never reached
its expected model call. These were pre-fix behavioral failures, not missing setup fixtures.

The existing conversation helper now covers these cases using authorized action bindings, original attempted IDs and
model call names. The separate next-inspection helper was folded into it, so all recognized deferrals share one bounded
correction. Plan-only scope applies to every branch; aliases containing an attempted operation are excluded. Stop is
checked before each model round as well as before correction and tool dispatch. Reviews remain approval-gated; no
mutation is performed by the correction itself. No new runtime module or retry system was introduced.

One cleanup pass checked 657 changed Python files with Pyflakes: zero unused-import/undefined-name warnings. A static
reference scan of 446 changed app modules found nine top-level function candidates. Repository-wide source, tests,
configuration, documentation and registration searches confirmed five unused internal entry points: the optional-module
system-tool wrapper, generic item-visibility wrapper, single-event SSE formatter, sandbox branch-name builder and
sandbox diff wrapper. They were removed along with the now-orphaned private git runner and related imports/type variable.
The active batch SSE formatter, repository allowlist check and module visibility paths remain in use. Mongo, CrewAI,
legacy OAuth and standalone file-reader candidates were retained: static references alone cannot rule out external or
persisted dynamic callers. This is one bounded cleanup pass, not proof that the entire repository has no dead code.

Startup workflow schema reconciliation was moved into existing agent_tools beside its canonical definitions; the
shared workflow_inspection module now contains only the historical reader used by three entry paths. Keeping that
reader shared avoids the chat/native/contract divergence reproduced in the preceding trial. It is not an unused module.
Before this final cleanup, all 157 conversation, turn-control, consolidation, approval, history and migration tests
passed in 70.346s. Final validation and live single-request results follow below.

Final combined validation ran 311 tests in 118.325s: OK with two optional-module skips. This includes conversation,
turn-control, consolidation, approval recovery, history migration, contract runtime, SSE/graph routes, streaming models
and documentation/hygiene. An earlier broad command included a nonexistent test module name; that loader-only failure
was corrected before this final run. Scoped Pyflakes and whitespace checks pass after cleanup.

The live Stop-control trial cancelled the active model wait through Stop assistant turn. The durable origin was
b4da6e96-4523-4ad8-8fe7-2d1b3a4cdb60; Agency showed Activity Cancelled and Stopped this assistant turn, with no new
review or evidence write. A subsequent request in that long conversation read the goal, then failed at the provider
input limit: 1,063,245 characters against the returned 1,048,576 limit. This is a failed long-context trial, not a
continuation success. The provider exception echoed the entire input into the saved assistant error; unrelated delivery
forms also appeared. No delivery target was saved. The historical error was retained.

A focused provider regression reproduced oversized and ordinary CLI failures echoing fictional prompt text. Failed CLI
requests now emit a bounded message without stdout/stderr; oversized input reports new-conversation/compaction recovery.
Both error cases and existing provider/argument-repair tests pass: 23 tests in 0.310s. This prevents new diagnostic prompt
echoes; it does not retroactively rewrite old messages or implement automatic context compaction. Live continuation
validation uses a fresh conversation to isolate the corrected tool loop from this input limit.

The fresh conversation 16a9e85c-767f-468c-a84c-7fa87062fe0c completed the requested journey with exactly one user-text
message. get_goal checked the marker (tool-call-f306d5b1-33e4-4dfd-aa71-cddcc353a3ad), get_workflow read saved r1
(tool-call-b574e6b7-7bd0-4d81-ade3-98c47cdbe60b) and current r2
(tool-call-a6e319b7-9e26-4cbf-95ea-ef0e90ea143a), and JARVIS prepared the concrete evidence review. Codex reviewed and
approved that routine metadata attachment. attach_goal_evidence succeeded
(tool-call-13e508cf-f66c-4d80-9331-9a851ba64b6f); JARVIS then called get_goal itself
(tool-call-a982547e-2aad-4c56-bc79-6f8a897909e1) and reported completion without a follow-up instruction. Scoped saved
record checks confirmed one jarvis-single-request-review-20261013 evidence entry, matching tool readback, parent still
planning and no completed_at. Approval was the ordinary human-review boundary, not a corrective prompt.

This is a passed single-request setup/evidence journey and a separate passed live Stop trial. Deterministic regression
tests establish recovery from the observed premature wording; the natural live journey does not independently prove
that the corrective branch fired. It also does not establish reliable completion of every feature or unlimited context.
The existing conversation core remains large and would benefit from a separately scoped decomposition; this pass
consolidated the overlapping correction helpers without introducing another control framework. The full repository
suite and previously documented installer failures were not resolved by these focused checks.

## Long-chat request budgeting and full-suite repair (2026-10-13)

A fresh baseline full run executed 2,442 tests in 1,191.643s and failed four installer checks, with 20 existing skips.
The failures were mutable Homebrew bootstrap and missing immutable checkout enforcement across Linux, macOS and Windows.
Installers now require trusted full commit hashes, fetch and verify the requested commit object, use detached checkouts,
check native Git exit codes and refuse dirty targets. macOS gives manual Homebrew setup instructions. Local Git fixtures
select an older pinned revision while the source HEAD is newer and prove dirty files are preserved. Seven installer
tests passed on Linux with the PowerShell execution fixture skipped; that fixture also passed natively on Windows.

A provider regression reproduced a 1,182,740-byte wrapped request exceeding its configured 16,000-byte test budget.
The shared governance fitter now bounds the actual UTF-8 CLI wire input, including tool definitions, with explicit
excerpts of eligible completed assistant/tool records. It retains user/system instructions, pending decisions, errors,
unmatched calls and call/result identities. Four bounded passes fail before dispatch when protected content cannot fit.
Original messages are not mutated and omitted evidence is never presented as complete. Context-health estimates now
include tool arguments and schemas. Request audits/activity expose counts only; Stop is checked after preparation.

Pure transcript replay and bounded execution evidence were extracted from the conversation core into
`app/services/conversations/transcript.py`; callers use those shared functions directly, without compatibility wrappers.
Duplicate model token/window/status helpers were removed in favor of the existing governance implementation. Legacy
oversized prompt-echo errors are projected safely for UI/events while their original database records remain intact;
normal long reports are unaffected. This is a bounded refactor, not a replacement conversation framework.

The initial 43-test budget/provider/history/access/Stop group passed. The wider 170-test conversation command exposed
only a missing main-agent setup in the new legacy-display fixture (reported twice because the method and its module
were both selected). After correcting that fixture, the display, documentation and installer group passed 15 tests,
with the Linux PowerShell skip. Scoped Pyflakes and whitespace checks pass. Final full-suite and live existing-chat
verification are recorded below after completion.

The original conversation 0773e1b2-e24c-4e04-91e6-f4e386dacbaf opened with the legacy error displayed safely; a scoped
database read confirmed its 1,064,167-byte original record was retained. Live Stop cancelled origin
5e046a76-50e7-4c73-8d63-dd84c40687d8 after input fitting while the model request was pending, with no tool call in that
turn. A later request fitted the same long history and called get_goal, but incorrectly treated the earlier assistant
Stop acknowledgement as a current interruption. Extending the real persisted-Stop regression to include that cancelled
assistant acknowledgement reproduced the leak. Transcript replay now excludes both control records, retains tool
receipts and explicitly scopes historical Stop in harness guidance.

One retry after browser reload landed in a fresh conversation 48c597e4-bf67-49f5-afdd-c33cc3991dd6. It was stopped after
two reads, with no review or write, and is not counted as long-chat validation. Explicitly selecting the original history
entry restored its 236k-token estimate. The next long-chat request loaded 115 saved messages, fitted input, read the goal
and both workflow revisions, then ended with the natural admission that it had not yet attached evidence. This was
another failed completion trial. The four-round full-agent default left insufficient room, and the correction recognized
tool names but not that evidence-review wording. A regression reproduced the three-read premature end. The full-agent
default is now eight rounds; explicit router budgets remain unchanged. The existing one-shot correction also recognizes
an explicitly requested, unattempted approval-gated evidence review in that wording, excluding plan-only/prohibited
reviews and attempted writes. Both new tests pass. No inferred write, new retry service or additional runtime module was
introduced.

Before this final live-discovered continuation fix, a full run on a temporary Linux filesystem snapshot passed 2,452
tests in 827.874s, with 21 skips. The copied backend/frontend source inventory and original tracked-path inventory were
preserved; runtime/test/installer hashes matched the working source after the run. The extra skip is the Windows
PowerShell execution fixture already passed natively. A new full run includes the final continuation fix and its two
regressions; its result and the final live journey follow below.

The next full snapshot run passed 2,454 tests in 766.523s, with 21 skips. The final live Stop trial again cancelled a
pending long-chat model request, after fitting 123 saved messages. However a subsequent new request still produced a
false current-turn Stop claim without any tool call. Filtering official old acknowledgements and static guidance were
insufficient: earlier ordinary assistant claims also remained in history. This failed trial is retained rather than
counted as completion. The historical-Stop regression was extended with the observed false claim and failed before the
fix. Direct transcripts now identify the active turn/latest user request after history, and the existing single
correction can reject a false current-turn Stop claim after a fresh runtime check. Explicit user control requests and
attempted writes are excluded. The Stop-during-correction regression now exercises this exact branch and proves saved
Stop prevents a review. All three focused control tests pass. This adds no control service and never treats a model
statement as authority to override a durable Stop marker.

The 2,455-test full run passed in 807.601s, with 21 skips, after two old positional assertions were updated to check
the exact latest user text rather than assume it must follow all system context. The frontend full suite also passed:
180 files / 1,034 tests in 70.59s. Another live attempt fired the one correction and read the completed execution, then
repeated the stale Stop claim. A scoped pure-transcript check found three ordinary assistant control refusals still
being replayed, despite the official control markers being excluded. Regressions reproduced this historical prose leak
and the runtime notice appearing before the CLI's large tool catalog. Historical control refusals with turn identity
are now excluded from provider replay; completed tool receipts and all saved records remain. The shared Stop-claim
pattern is used by replay and correction. The CLI moves the active runtime notice to its final contract tail after the
catalog, without duplicating it. Both regressions pass. Final validation below uses these changes.

The reviewed journey then passed in the original long conversation. Origin 5e746f1c-8554-4069-bde4-53155d727281 prepared
approval edc0c39f-277f-4a49-8b01-95572e529efc using real saved inspection receipts from earlier turns, rather than claiming
fresh reads. Codex approved the routine partial synthetic evidence payload. attach_goal_evidence succeeded with receipt
tool-call-55a17d2e-0ead-482f-acf5-15b8800dcf66. JARVIS automatically called get_goal with receipt
tool-call-5b8a05c1-efa3-43a9-b91e-34da9df3a27f, then reported completion without a follow-up instruction. A scoped saved
record check confirmed exactly one long-chat-budget-recovery-20261013 entry, parent planning and no completed_at.

A separate fresh-four-read request was answered using the prior task, without fresh tools, so it failed acceptance.
The CLI prompt's final boundary carried the latest message ID, but flattened transcript entries did not carry those
IDs. The final contract now quotes the exact latest user request as user-priority data, subject to all system/policy
constraints, after the catalog. Its full size is measured by the budget guard. The provider regression checks that
binding and preserves a tool call/result whose name equals the system notice name; only system notices can be moved.
The combined provider/argument-repair/current-Stop group passed 26 tests. The existing scoped group passed 183 tests
before this final provider refinement. Fresh-read acceptance and final suite results follow below.

The next fresh-read attempt recognized the new task but claimed its call was final-only. Its expanded activity showed
85 supplied tools, not a final-only call. That wording now shares the existing unsupported-interface correction and
historical-refusal exclusion. A subsequent draft claimed the current turn had ended before requesting reads; that is
also an unsupported control claim while the runtime is processing the turn. A scoped diagnostic found no matching
directive in the saved agent instructions or composed instructions and no conversation-scoped Memory records. This is
not proof that all model confusion has one cause.

The existing single correction now marks one CLI response as requiring a tool request. Its schema permits only
tool_call and a nonempty advertised tool name; Agency still owns all validation, authorization, approval and Stop.
After the tool result, the ordinary final/tool-call schema returns. A provider regression verifies both phases.
No per-step retry framework, inferred tool arguments or extra dispatch budget was added. The 184-test scoped group
passes. A preceding full run passed 2,455 tests in 796.860s with 21 skips; final validation includes the corrective
contract and its new test.

The corrective-contract trial hit a development-restart request failure before its user message was saved. Scoped
records confirmed there was no submitted turn; it was retried after application startup completed. That accepted turn
performed one fresh get_goal, then labelled three real older receipts as fresh. This was a failed acceptance trial,
despite its fluent completion claim. Current-request receipt validation now rejects older/fabricated display IDs and
checks explicitly requested fresh-read quantities against distinct successful safe read-only calls. Canonical tool ID
and sorted arguments identify distinct reads. Same-request pre-approval receipts remain valid after approval.

A freshness correction can renew only after strictly new successful read progress; writes, failures and repeated
arguments cannot renew it, and the absolute round cap is unchanged. Exhaustion/no progress returns a grounded
incomplete-evidence response instead of the invalid draft. Two regressions first failed by publishing stale claims,
then passed after this guard. The repeated-read case proves it cannot manufacture more retries. Control exclusions
also cover explicit Stop, plan-only and prohibited fresh reads. The 186-test scoped group and four final fresh/control
checks pass. The preceding full run passed 2,456 tests in 782.079s with 21 skips; the final run includes this provenance
guard and its two new tests.

Final live acceptance passed in the original conversation 0773e1b2-e24c-4e04-91e6-f4e386dacbaf. Origin
c986f539-9bd7-48be-a9fb-6d03c57b03e7 loaded 150 saved messages and fitted the provider request. From exactly one user
message, JARVIS performed these four fresh successful reads and completed the comparison without follow-up:

- get_goal: tool-call-4643281e-876f-4a63-9ca3-d1714a299f05.
- get_workflow revision 1: tool-call-a6251b4e-5592-444d-8b85-0dfea6c78ec2.
- get_workflow current state: tool-call-478b7c57-c80a-4b71-8690-df7989165f1c.
- get_execution: tool-call-ce6bdb36-1dfa-4eb2-930b-0a35588ec1d8.

Scoped saved-record checks confirmed all four statuses ok, the exact requested targets/revision arguments, exactly one
user-text message through completion and exact equality between final cited receipts and this turn's actual calls.
JARVIS correctly compared saved r1, current r2 and the execution's captured r1 snapshot. The source goal remained
planning with one long-chat-budget-recovery-20261013 marker and no completed_at. Automatic freshness corrections ran
inside the existing eight-round budget; no manual steering or new tool implementation was used for these reads.

The final live Stop trial, origin 7e0bcbfa-5cc0-437a-a1e0-1fc1d8a475c8, loaded 160 messages and fitted input before its
model wait. Stop assistant turn cancelled it. Both the Stop marker and cancelled reply were saved, with zero tool calls
in that turn. Earlier successful reads/evidence were retained. Desktop Chrome screenshots show fresh completion and
the subsequent cancelled turn. The page remained nonblank with no framework overlay. Console errors were confined to
development-restart timeouts at 16:52 and an unsaved request failure at 20:34; none occurred during the final stable-code
acceptance turns. This is bounded localhost synthetic validation, not private-source setup or general autonomy proof.

Final backend validation passed 2,458 tests in 826.778s: OK with 21 skips. The original 20 environment/optional skips
remain; the added PowerShell fixture skips in Linux and passed natively on Windows. Hash comparison found no
non-document backend source changes since the tested snapshot. Final documentation/hygiene checks passed nine tests,
and scoped Pyflakes plus whitespace checks passed.

Frontend source changed after its earlier 1,034-test run. A working-tree refresh ended without a usable final report
while four files changed during the run, so it was not accepted as sign-off. A fixed copy of the current frontend source,
using its installed dependencies and excluding local environment files, then passed all 184 files / 1,054 tests in
46.98s. No frontend code was changed by this pass to conceal that interrupted/mixed-version result. The immutable
source snapshots and dated results separate verification from concurrent working-tree activity.

After additional frontend refinements, the chat/profile focused checks passed 59 tests. Refreshing the fixed source
copy and rerunning the entire frontend suite again passed all 184 files / 1,054 tests in 44.50s. The last source write
to that copy preceded test startup; later copy work only hashed unchanged files. No test ran against an actively
changing test input. Backend runtime/test/installer source remained identical to its passing full-suite snapshot.
