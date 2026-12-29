# Unified Browser Capability

Agency exposes one `agency.browser.*` family for both web retrieval and interactive browsing. `agency.browser.open` uses
the operator-selected Playwright MCP or Patchright provider, extracts the loaded DOM, and either closes all resources or
returns an owner-scoped live `session_id`. Scrapling 0.4 is a bounded last resort and is not exposed as a tool choice.

## Choosing the lifecycle

- Use `keep_open=false` to read one page efficiently. The page, context, browser process, and temporary profile are
  closed before the result is returned.
- Use `keep_open=true` when the next step may scroll, click, type, take a screenshot, follow a link, repeat extraction,
  or require a human challenge handoff.
- Pass the returned `session_id` to every later browser action. Omitting it is accepted only when the owner has exactly
  one live session.
- Retained sessions expire after 15 idle minutes or 60 total minutes by default. Terminal executions close their
  sessions; durable human/approval waits preserve them until the TTL.

## Open and extraction inputs

`agency.browser.open` accepts:

- `url`: the explicit HTTP (S) navigation target;
- `goal`: an optional research or extraction goal;
- `extract_mode`: `auto`, `text`, `markdown`, `article`, `html`, or `none`;
- `keep_open`: whether to retain a controllable page;
- `session_id`: an existing owned session for another navigation;
- browser context options such as locale, timezone, viewport, device scale, mobile mode, user agent, storage state,
  tracing, and video;
- `proxy_binding`: an opaque Agency credential binding. Raw proxy credentials are never accepted as model-visible
  arguments;
- `runtime_policy`: optional per-open preferences for session TTLs, session limits, navigation timeout, retries, domain
  concurrency/pacing, and artifact retention.

The agent can use `runtime_policy` to match resources to the work—for example, a short one-page read can request one
attempt and a short timeout, while manual exploration can request a longer retained session. Environment values remain
the local operator defaults and ceilings: a request may reduce resource use, but cannot exceed capacity/retention caps
or lower the operator's minimum per-domain interval. Session creation fields do not rewrite an already retained session.

| Agent `runtime_policy` field                    | Local environment boundary                                    | Effective behavior                                                             |
|-------------------------------------------------|---------------------------------------------------------------|--------------------------------------------------------------------------------|
| `session_idle_ttl_seconds`                      | `BROWSER_SESSION_IDLE_TTL_SECONDS` and maximum TTL            | Per-session idle lifetime; may extend the default only within maximum lifetime |
| `session_maximum_ttl_seconds`                   | `BROWSER_SESSION_MAXIMUM_TTL_SECONDS`                         | Hard per-session lifetime cap                                                  |
| `max_sessions_per_owner` / `max_sessions_total` | `BROWSER_SESSION_MAX_PER_OWNER` / `BROWSER_SESSION_MAX_TOTAL` | Stricter admission limits for this new session                                 |
| `navigation_timeout_ms`                         | `BROWSER_NAVIGATION_TIMEOUT_MS`                               | Per-navigation timeout up to the local cap                                     |
| `retry_attempts`                                | `BROWSER_PATCHRIGHT_ATTEMPTS`                                 | Primary-provider attempts up to the local cap                                  |
| `domain_max_concurrency`                        | `BROWSER_DOMAIN_MAX_CONCURRENCY`                              | Per-domain concurrency up to the local cap                                     |
| `domain_min_interval_seconds`                   | `BROWSER_DOMAIN_MIN_INTERVAL_SECONDS`                         | Per-domain pacing no faster than the local floor                               |
| `artifact_retention_seconds`                    | `BROWSER_ARTIFACT_RETENTION_SECONDS`                          | Per-artifact retention up to the local cap                                     |

Infrastructure teardown, sidecar transport, health-check, and expiry-scan timeouts remain operator-only because changing
them inside one page request could destabilize shared runtime cleanup rather than improve that page's work.

The versioned `agency.browser.v1` response contains status, requested and final URLs, title, engine, extraction,
structured challenge data, timings, artifacts, and—only for a retained controllable page—`session_id` with
`interactive=true`. Extraction includes readable text, Markdown, canonical URL, article metadata, and absolute links as
applicable to the selected mode.

## Examples

Read an article without retaining a browser:

```json
{
  "url": "https://example.com/article",
  "goal": "Summarize the main claims and source links",
  "extract_mode": "article",
  "keep_open": false
}
```

Other page tools (all take an optional `session_id`; omit it when only one managed page is open):

- `agency.browser.screenshot` captures the viewport, or the whole scrollable page with `full_page_screenshot=true`,
  and saves a timestamped PNG under `img_directory` (default: `IMAGE_ASSET_DIR`, then `output/images`).
- `agency.browser.analyze-screenshot` takes `text` (your question about the current screenshot) and answers it from a
  fresh capture. Set `full_page_screenshot=false` to limit it to the viewport.
- `agency.browser.verify-content` takes `text` and compares it with the current page. It returns
  `Verification Score` (0-100) with reasoning; the score comes from the browser runtime, and `Challenge Detected` is
  always `false` in this tool's result.
- `agency.browser.select-option` takes an `instruction` describing the dropdown and option, optionally
  `sequence_number`. With the MCP provider you can instead pass a snapshot `target` and `value` (the option value;
  without a target, `value` is matched as the option label). Selecting is classified as a mutation.

Explore and refresh extraction:

1. Call `agency.browser.open` with `keep_open=true`.
2. Pass its `session_id` to `agency.browser.scroll`, `agency.browser.click`, or `agency.browser.type-text`.
3. Call `agency.browser.extract-screenshot` with the same `session_id`; despite the retained legacy tool ID, it now
   performs DOM extraction from the current page state.
4. Close with `agency.browser.close`.

For manual crawling, a human can request screenshots, use semantic click/type actions, or supply screenshot-relative
`x` and `y` coordinates to `agency.browser.click`. This operates the same retained page the agent uses, so no state,
cookies, proxy identity, or challenge clearance is lost between human and agent steps.

## Challenges and CAPTCHA handoff

Challenge results identify the kind, confidence, evidence indicators, HTTP status, final URL, engine, retryability,
terminal state, and whether human action is required. Recovery is bounded: normal Patchright load, a focused visible
checkbox attempt, fresh Patchright contexts, then Scrapling. There is no infinite retry loop.

Protection detection considers the loaded DOM and top-level response headers for Cloudflare, Akamai, Imperva, DataDome,
PerimeterX, Kasada, Queue-it, and AWS WAF signals. It discounts ordinary article prose that merely mentions those
services. A `429` or `Retry-After` response does not immediately retry: the domain is cooled down for the
publisher-supplied interval, bounded by `BROWSER_DOMAIN_MAX_COOLDOWN_SECONDS`.

The runtime records the newest main-document response after an interstitial resolves, so an initial challenge response
does not override a successfully loaded page. Confirmed 404s are terminal `missing_source` results, and Scrapling's
fallback navigation is bounded by the same Agency-owned wall-clock budget as other browser navigation.

Agency does not promise universal CAPTCHA solving. Visual puzzles, OTPs, account verification, and device confirmation
return `human_action_required`. When `keep_open=true`, the response contains the same live `session_id`, an owner-scoped
screenshot artifact, expiry time, instructions, and `agency.human.ask` as the pause/handoff tool. After the operator
finishes, navigate or extract with the same `session_id`. Unattended handoffs expire normally.

Adding a third-party CAPTCHA provider requires a separate approval, credential, privacy, and terms review. Crawling and
challenge interaction must be authorized and comply with target terms and applicable policy.

## Proxy configuration

`BROWSER_RUNTIME_PROXY_BINDINGS_JSON` maps opaque binding names to one proxy URL or a list representing a managed pool.
The environment value is a runtime secret and must come from Agency credential deployment, not a workflow prompt.
Bindings support HTTP, HTTPS, and SOCKS5 endpoints with optional authentication. Per-domain assignments remain sticky
for a bounded request count and TTL, rotate only after evidence of transport/block failure, and expire with domain
history. Results, events, health output, and logs expose neither endpoints nor credentials.

Direct mode is used when `proxy_binding` is absent or equals `direct` and operator policy permits it.

## Security boundaries

- Each navigation grants its explicit host plus trusted policy hosts; local origins additionally require exact operator
  grants. There is no wildcard local grant.
- URL policy rejects credentials in URLs and unapproved private/loopback destinations. Metadata, link-local, reserved,
  unresolved and unapproved DNS answers remain denied. The runtime rechecks redirects and every browser request,
  including frames, popups, and subresources.
- Downloads are disabled until an Agency malware-scanning sink is configured.
- Workers receive an execution-derived signing key, not the browser-runtime master key. One-time capabilities bind the
  operation, owner, audience, expiry, and approved hosts.
- Sessions and artifacts require matching execution/workspace/user/actor ownership. Session IDs are opaque and do not
  grant access by themselves.
- Authorization headers, cookies, passwords, form values, storage state, proxy secrets, and failure HTML are redacted or
  stored as owner-scoped artifacts rather than logged or returned directly.
- Browser mutations retain normal Agency approval policy.

## Deployment

The `browser-runtime` Compose service uses [its dedicated image](../docker/browser-runtime/Dockerfile) with Patchright
1.56.0, Playwright 1.56.0 (required internally by Scrapling), Scrapling 0.4, and the matching Chromium binary. Agency's
backend does not install Chromium. The browser image additionally includes a pinned Node runtime, Microsoft Playwright
MCP and its matching Chromium binary; Node and Python provider dependencies remain separate.

`./agency start` generates a random `BROWSER_RUNTIME_SIGNING_SECRET` of at least 32 characters when `.env` does not
already contain a valid one. It is a local trust key shared only by Agency and the browser runtime, not a third-party
API credential. Keep it distinct from `AGENCY_INTERNAL_API_KEY`; workers receive derived, execution-scoped keys rather
than the master secret. The maintained defaults are:

- idle/max session TTL: `900` / `3600` seconds;
- per-owner/total sessions: `3` / `8`;
- container memory/CPU/PID limits: `4g` / `4.0` / `512` with `1gb` shared memory;
- navigation timeout: `45000` ms;
- resource cleanup timeout: `5` seconds per engine resource;
- primary-provider attempts: `3` (`BROWSER_PATCHRIGHT_ATTEMPTS` remains the compatibility setting);
- Scrapling enabled: `true`;
- domain concurrency: `2`;
- artifact retention: `86400` seconds.

Kill switches are `BROWSER_UNIFIED_ENABLED`, `BROWSER_UNIFIED_EXTRACTION_ENABLED`,
`BROWSER_CHALLENGE_HANDLING_ENABLED`, and `BROWSER_SCRAPLING_ENABLED`. Select the primary provider with
`BROWSER_PROVIDER`; Patchright remains available as an operator-selected provider.
`BROWSER_IGNORE_HTTPS_ERRORS` exists only for explicitly approved local TLS-inspection environments and must remain
false otherwise. Headful mode additionally requires an operator-provided display server; container defaults are
headless.

Health at `/health` verifies exact package versions, the Chromium executable, runtime storage/free space, active session
count, and selected-provider/Scrapling availability. MCP health checks the pinned MCP/SDK packages, Node and its
Chromium installation; the opt-in self-test verifies actual tool execution.

Publish immutable browser-runtime image tags for local release candidates and set `BROWSER_RUNTIME_IMAGE` to the
approved tag. Rollback means restoring the preceding compatible image tag and restarting only `browser-runtime`; do not
roll back the database or unrelated Agency services. Use the independent Scrapling and challenge-handling kill switches
for a narrower rollback when Patchright browsing itself remains healthy.

Set `BROWSER_RUNTIME_RELEASE` to the deployment or Git revision and keep `BROWSER_RUNTIME_IMAGE` immutable. `/health`
reports both identifiers plus live container cgroup memory/PID gauges and portable runtime/Chromium process-tree
fallback gauges, making it possible to prove which release was exercised and compare resource use while a retained page
is active.

### Local release evidence

Use only targets explicitly approved for automation. For this local-only Agency installation, the maintained local
deployment is the validation and release target; no separate staging environment is assumed. Capture the incumbent
baseline before changing its image:

```bash
./.venv/bin/python scripts/browser_rollout_check.py capture \
  --label incumbent-2026-07-22 \
  --url https://approved-content.example/article \
  --challenge-url https://approved-challenge.example/test \
  --challenge-kind turnstile \
  --human-wait-seconds 300 \
  --output /tmp/browser-incumbent.json
```

The challenge command prints the retained session ID and handoff instructions to stderr. The operator completes the
verification through the Agency browser surface; the check then proves that extraction resumed on that same session and
that owner-scoped sessions were closed. It does not solve or bypass CAPTCHA automatically.

Deploy the candidate under an immutable image tag and unique `BROWSER_RUNTIME_RELEASE`, capture the same scenarios, then
gate it against the baseline:

```bash
python scripts/browser_rollout_check.py capture \
  --label candidate-2026-07-22 \
  --url https://approved-content.example/article \
  --challenge-url https://approved-challenge.example/test \
  --challenge-kind turnstile \
  --human-wait-seconds 300 \
  --output /tmp/browser-candidate.json

python scripts/browser_rollout_check.py compare \
  --baseline /tmp/browser-incumbent.json \
  --candidate /tmp/browser-candidate.json \
  --expected-release candidate-2026-07-22
```

The gate compares identical scenarios, success rate, mean wall latency, fallback/challenge rates, challenge recovery,
cleanup failures, container memory, and PIDs. Default tolerances allow at most a 2-point success-rate drop, 1.5x
latency/resource growth, and 10-point fallback/challenge-rate increases. Tighten them with the command flags when the
staging sample is large enough.

Exercise the candidate against a small approved local workload first. If the gate or live metrics fail, first use the
narrow `BROWSER_SCRAPLING_ENABLED=false` or `BROWSER_CHALLENGE_HANDLING_ENABLED=false` switches where appropriate. For a
full rollback, restore the incumbent immutable image/release, restart only `browser-runtime`, recapture the same
scenarios as `/tmp/browser-rollback.json`, and prove restoration:

```bash
python scripts/browser_rollout_check.py verify-rollback \
  --baseline /tmp/browser-incumbent.json \
  --rollback /tmp/browser-rollback.json \
  --expected-release incumbent-2026-07-22
```

Archive all three records and comparison output with the deployment. A successful command is the evidence required to
check the local comparison and rollback items; the existence of this harness alone is not rollout evidence.

For the one-time migration from the former in-process Playwright browser, `scripts/browser_incumbent_check.py` and
`docker/browser-runtime/Dockerfile.incumbent-validation` build an isolated historical checkout and emit the same rollout
record schema. This keeps the comparison reproducible without restoring legacy browser modules to the application.

## Troubleshooting

- `Browser runtime signing secret is not configured`: start through `./agency start` so the launcher generates and
  shares the local master secret. If Compose was started directly, run the launcher once or provide one 32+ character
  value in
  `.env`; isolated workers receive derived keys automatically.
- `host ... is not approved`: add the exact required origin through trusted workflow/domain policy. Do not use a global
  wildcard merely to permit third-party page assets.
- Chromium certificate errors: install the organization CA in the runtime image. Use the development-only HTTPS-ignore
  switch only for an approved local test.
- Patchright failures followed by Scrapling: inspect the structured `diagnostics.attempts`, challenge details, and
  owner-scoped screenshot/HTML artifacts.
- `interactive=false` with `keep_open=true`: this is an explicit failure; Scrapling content was retrieved but state
  handoff could not be verified. Retry or request human/operator action rather than treating it as a live session.
- Missing session: it expired, the execution ended, the browser crashed, or it belongs to another owner. Open a new one.

Deterministic tests use stored HTML and fake adapters. Opt-in live validation should target only approved domains and is
reported separately because anti-bot and network behavior are environmental.

Run the deterministic in-image integration matrix after building the runtime:

```bash
docker run --rm --shm-size=1gb agency-browser-runtime:latest \
  python -m app.browser_runtime.selftest
```

`make check-browser-runtime` builds the exact dedicated image and runs this matrix with the maintained container limits;
the PR smoke workflow runs the same target as an independent CI job.

It exercises normal HTML, JavaScript rendering, redirects, popup adoption, repeated navigation, automatic checkbox
challenge recovery, same-session human challenge completion, blocked downloads, wall-clock navigation timeout, trace
shutdown, three concurrent browser sessions, and profile cleanup against a process-local fixture server. The fixture's
loopback exception exists only in the self-test subclass and does not add a production private-network bypass.

For an environment-dependent check, start the runtime and pass one explicitly approved public URL:

```bash
python scripts/browser_live_check.py --url https://example.com
```

An approved challenge target can additionally use `--expect-challenge` and optional `--challenge-kind`. Never point the
live check at a target you are not authorized to access or automate.

## Managed Playwright MCP provider and local apps

Set `BROWSER_PROVIDER=playwright-mcp` (Docker Compose default) to use Microsoft Playwright MCP behind the same
`agency.browser.*` tools. Set it to `patchright`
to select the existing provider. Rebuild and recreate the browser runtime after changing the provider code/dependencies.
The MCP package and SDK are pinned in
`docker/browser-runtime/mcp/package-lock.json`; installing a Codex plugin does not configure Agency. The existing
general MCP transport remains separate.

Each retained Agency session owns a persistent stdio MCP connection and an isolated Chromium context. Initialization and
subsequent calls share that process until close, expiry or shutdown. Agency retains capability signing, owner checks,
approvals, pacing, retries, resource ceilings and artifact handling. Raw MCP run-code, file tools, browser attachment
endpoints and page-supplied WebMCP tools are not exposed to agents. Internal compatibility operations use fixed code
templates with JSON data; model inputs cannot supply executable code.

Use `agency.browser.inspect` with `mode=snapshot`, `console`, or `network` to obtain page controls or diagnostics. Use
observed snapshot references as `target`
for click/type/select, with explicit `value` for typing or dropdown option values. The existing
description/sequence/coordinate inputs still work. Snapshots are structural evidence, not a full accessibility audit or
visual layout verification. Network inspection returns request summaries, not unrestricted response bodies. Known
profile secrets and network query strings are redacted from diagnostics.

Local access requires an operator grant such as:

```dotenv
BROWSER_LOCAL_ALLOWED_ORIGINS=http://frontend:3000,http://host.docker.internal:3000
```

Grants name exact HTTP (S) origins, including port, without wildcards. The request must also have its session host
grant. Empty grants retain public-only behavior. Both the backend tool policy and runtime enforce the grant, and the MCP
browser asks Agency to validate each routed request, redirect, popup and WebSocket. Service workers are blocked to
prevent requests bypassing this route guard. Metadata, link-local and reserved IP destinations remain blocked even if
named. The runtime's `localhost` refers to its container; `frontend:3000` reaches the Compose frontend and
`host.docker.internal:3000` reaches a host development app. Add each necessary API/asset origin explicitly if a local
app uses other services. The frontend development server also needs `frontend` and `host.docker.internal`
in `NEXT_ALLOWED_DEV_ORIGINS`; Compose includes these defaults so Next.js does not reject its JavaScript chunks or
hot-reload socket from the managed browser.

Authentication is separate from local reachability. Login redirects retain an owned session with a human authentication
handoff; transient opens still close. Use approved sign-in or owner-provided `storage_state_path`. An isolated MCP
browser does not inherit a human's Chrome cookies or extension connection.

| Existing setting                                          | MCP behavior                                                                                   |
|-----------------------------------------------------------|------------------------------------------------------------------------------------------------|
| Headless / Chromium marker                                | Passed to Chromium launch; headed mode needs a display; other browser types remain unsupported |
| Viewport, mobile/touch, scale, user agent                 | Passed to the isolated context with the existing consistency checks                            |
| Locale / timezone                                         | Passed to context options                                                                      |
| HTTP authentication / storage state                       | Passed privately to context creation; transient config is owner-only and removed after reading |
| Extra headers                                             | Passed with the same forbidden-header filtering                                                |
| Proxy binding                                             | Resolved by Agency and passed to browser launch; never a model-visible raw proxy               |
| Trace off/on/retain-on-failure                            | Owner-scoped artifacts; clean runs discard failure-only traces                                 |
| Record video                                              | Collected on context close into the existing artifact store                                    |
| Extraction mode / goal                                    | Existing Agency DOM extraction and response format                                             |
| Session TTLs, limits, timeout, retries, pacing, retention | Enforced by the existing Agency orchestration limits                                           |
| Downloads                                                 | Continue to be blocked                                                                         |

Verification:

```bash
python -m unittest tests.test_playwright_mcp_browser tests.test_browser_runtime tests.test_browser_tool tests.test_tool_migration tests.main_agent_setup.test_service
# Opt-in live fixtures inside the built browser image; grants are temporary.
python -m app.browser_runtime.mcp_selftest
```

The live self-test checks local access, HTTP auth, mobile fingerprint, locale, timezone, cookies/local storage, legacy
and native snapshot actions, diagnostics, screenshots, owner isolation, popups, redirect denial, trace/video and
cleanup. The pure mapping test also covers proxy and headed settings; headed operation and an authenticated human
desktop Chrome connection are not verified by these tests.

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
