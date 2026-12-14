# Local access and verified workflow improvement

## Connect a signed-in browser

Open **Integrations → This computer → Set up browser & apps** (`/integrations/local-access`) and click **Connect
Chrome**. With Agency Desktop Browser 0.3.2 or newer installed, Agency transfers a five-minute owner-bound request
directly to an extension approval tab. Choose exact allowed site origins and click **Allow selected sites & connect**.
The page shows connected only after the backend confirms the paired extension. No pairing code appears in the normal
Connect flow or in a URL.

The extension needs installing once. If the deployment has a published listing, set
`NEXT_PUBLIC_AGENCY_CHROME_STORE_URL` to its official Chrome Web Store detail URL and rebuild/restart the frontend as
appropriate. The setup page then links to the listing. No listing is published by this change. Until release, use the
visible developer extension download, extract it, enable Developer mode in Chrome Extensions, and Load unpacked from
`extensions/agency-chrome`. Disable an older extracted copy first. Reloading an old folder does not update its files.
Refresh the Agency setup page after installing/updating so the setup bridge loads. Manual code pairing remains available
for recovery.

The content script loads on the local Agency origins to support in-app navigation. Every message checks that the current
page is exactly the top-level setup page on
`http://localhost:3000` or `http://127.0.0.1:3000`. It exposes connection preparation only, not browser commands or
session tokens. Codes stay in extension session memory until approval, cancellation or expiry; Stop invalidates pending
offers. Sign-in and allowed-site selection belong to the human. Codex's connection does not grant Agency access. Pairing
never exports cookies into managed MCP sessions. Managed browser launch settings remain in the managed provider;
existing Chrome uses its current browser settings and selected site permissions.

When Agency checks a Chrome or desktop connection, the status includes the Local Access path and the next step
for that state. A read attempted while disconnected returns the same setup instructions and does not send a command
to the device. After approving the connection, return to the same conversation and ask Agency to continue.

For a snapshot question, choose a vision-capable model in the existing visual review flow. A local Ollama
profile can analyze the reviewed image when its model is installed on this machine and the profile enables vision.
The same owner, image, and destination checks apply before sending the image. Each capture still requires the
extension's approval and each analysis still requires tool review.

## Connect native Windows and macOS apps

Click **Connect apps** to find a running desktop companion and hand off the connection request automatically. The
companion opens its local approval screen with all window selections cleared. Select exactly the open windows Agency may
access, then click **Connect selected apps**. Until then, no native connection is created. Each subsequent click/text
change still requires local approval.

For Windows first install, use the visible **Download developer installer**
(`Install-AgencyConnect.ps1`) action, then use **Copy PowerShell command** as
[described below](#copyable-windows-installation-command). Python 3 with the `py`
launcher and access to the dependency registry are required. The installer places fixed companion files and a private
dependency environment under
`%LOCALAPPDATA%\OpenAgency\Companion`, registers a per-user `agency-connect://open`
launcher, and opens the companion. It requires no administrator rights and creates no startup service. Windows/browser
trust prompts remain human actions. No signed executable installer is shipped by this change. **Open companion &
connect**
launches an installed companion and waits for it before offering setup; a declined launch or local-network permission
produces recovery instructions. Manual ZIP/code setup remains available.

### macOS installation and permission

Setup detects macOS after hydration and selects its instructions. **Install for**
can be changed explicitly to download for another computer. The shared native connection is labeled **Local apps**;
connected status includes the companion's reported platform. This is descriptive metadata, not hardware attestation.

On a Mac running Agency locally, download `Install-AgencyConnect.command` and use **Copy Terminal command**. The command
selects the newest exact matching local download, including Chrome numbered copies, prints its path, and runs that file.
It does not fetch an installer or change Gatekeeper/quarantine/privacy settings. The developer installer requires Python
3.10+ with Tk (the python.org distribution)
and access to PyPI. It creates a private environment under
`~/Library/Application Support/OpenAgency/Companion` and a developer launcher at
`~/Applications/Open Agency Companion.app`. Open that app and use **Check companion & connect** on subsequent visits.
The Windows URL launcher remains Windows-only.

macOS Accessibility permission is required. The companion's **Request Accessibility permission** button invokes Apple's
normal permission flow; the human enables the companion/Python process shown in **System Settings → Privacy & Security →
Accessibility**, then refreshes open apps. The installer never grants permission. Choose windows locally and approve
each click/text change in the shared companion. No AppleScript, arbitrary shell, global keyboard input, screen capture,
or Screen Recording permission is used by the Mac control adapter. Secure text fields and children are excluded; missing
protection metadata and unsupported AX controls require manual handling. Permission revocation, process replacement,
closed windows, expired observations, and Stop block subsequent actions. Permission loss clears selected scope; after
restoring permission, Stop and select windows again.

`NEXT_PUBLIC_AGENCY_MACOS_COMPANION_INSTALLER_URL` may point to an HTTPS signed, notarized release when one exists. The
present developer bundle is unsigned and uses the installed Python runtime. Native installation, TCC behavior, Finder
launch, Apple Silicon/Intel compatibility, and real app actions remain unverified until a Mac trial. Injected
Accessibility fixtures and installer syntax/inventory checks are not substitutes for that trial. Production distribution
still needs a bundled runtime, signing/notarization, and clean install/upgrade tests on macOS.

A setup-only HTTP listener binds `127.0.0.1:18765` while the companion is open. It accepts exact local Agency
origins/Host, JSON requests, a one-use 30-second challenge and a bounded queue. It cannot execute desktop commands, list
apps, return session tokens or serve files. Local window consent stays on the GUI thread; an offer alone grants no
access. The challenge prevents request replay; it is not a code-signing or local-process identity check. Desktop
commands still use the outgoing loopback backend connection at port 8000, without redirects or ambient proxies.

Selection binds executable path, PID, process creation time and window identity; replacement processes/windows require
fresh selection. Stop clears selection, queued offers and pending commands. Reconnecting requires a new Connect request
and local window approval. Companion exit shuts down the setup listener.

`desktop_apps` is equippable to main and workflow agents and resolves the owner from the execution/conversation, never a
model-supplied user ID. It supports status, pair, stop, windows, read, invoke and set_value. Mutations require local
human approval in the companion. Ordinary edit values are readable; password controls are omitted. Windows typing uses
the UI Automation Value pattern; macOS typing uses a settable Accessibility AXValue attribute. Both treat text
literally. There is no arbitrary shell, app-launch, global-shortcut or raw coordinate API. Unsupported native
accessibility controls need manual handling. UAC/elevated apps, screenshots and apps without accessible controls are not
verified by this rollout.

Default observations expire after 30 seconds; a new read replaces that window's references. Changes consume the observed
reference and invalidate prior references. Results are bounded to the companion API's response budget. The app's
existing settings remain in effect. Viewport/proxy/browser authentication options do not apply to native apps. Companion
max_elements and observation_ttl are adapter limits.

The owner setup API uses `apps` for native control; `windows` remains a legacy alias for existing callers. Windows and
Mac use the same native broker, so pairing a new native companion replaces that owner's previous native connection.
Multiple simultaneous computers per owner are not supported. Companions connect only to a loopback Agency backend;
remote deployments need an approved origin/identity design.

Both connections use separate, owner-bound one-time pairing codes (five minutes)
and in-memory eight-hour sessions. Browser/backend restart revokes Chrome pairing; companion exit or connection loss
latches native control off. Stop also revokes unused codes. Pairing credentials are never general Agency API
credentials. The broker currently requires a single backend worker/sticky process; it is not a distributed pairing
implementation.

## Improvement cycle and human approval

Workflow completion, issues and webhook feedback enqueue durable model reviews. The existing monitor/review worker
reconciles every configured interval (60 seconds in this installation), including downtime and old terminal events.
Inspection uses run events, artifacts and the captured workflow revision. The main orchestration workflow remains exempt
from self-monitoring unless explicitly enabled.

Review results and recovery instructions are visible in **Monitor → Workflow learning & repair**. Pending changes appear
in **Human Attention Inbox** and the associated **Main Agent Monitor** chat. Workflow monitoring also retains evidence.
The authorized conversation owner reviews the actual task diff, validation and rollback plan. Approval applies through
the existing revision fence; a subsequent comparable execution and output review establish validation. A completed
review is not a verified fix.

Optional memory policy failures do not block repair proposals. Sensitive lessons remain unsaved until separately
confirmed; ordinary lessons are observed until validated against post-change evidence. Distinct task diffs have distinct
approval identities; identical diffs on the same baseline reuse a pending approval.

Old runs missing revision provenance remain `needs_review`; do not substitute the current definition or blindly retry.
Restore the actual historical snapshot/version or obtain a new approved run. Exhausted model failures support a manual
retry after correcting the cause. The UI explicitly distinguishes these recovery paths.

## Maintenance checks

From the running backend container, use
`docker exec -w /workspace/open-agency open-agency-backend python -m scripts.agency_supervision_status`
for a read-only count/status report. It excludes run inputs, review bodies and raw error strings. Detailed evidence and
human approvals remain in Monitor and the associated conversation. Current counts are operational snapshots, not fixed
targets.

For frontend cleanup, run `npm run check:unused` and `npm test` from the frontend environment. The unused-symbol check
also performs a full TypeScript check. Disabling incremental output permits type checking when Docker mounts the
checkout read-only. Existing backend regression tests verify conversation routing, persisted access, connector
installation, MCP approval/redaction and Persona distillation. Python reference searches must include tests, tool
catalogs and dynamic registration; a function's absence from a simple import graph alone does not establish dead code.

## Runtime architecture and verification history

The [agent harness reference](agent-harness.md) documents desktop-tool scope, fresh authorization, snapshot analysis,
generated-tool revision fencing, child workflow execution, and recovery.
The [dated capability trial log](main-agent-capability-trials.md)
records earlier unavailable/unpaired states, monitoring queue snapshots, and live validation. Those observations are
historical and do not establish current status; use the owner-authorized setup page and read-only supervision report
above.

Approval comparisons exclude computed top-level monitoring and runtime-governance views while retaining policy changes
in workflow metadata. Revision and human approval checks still apply.

## Guided setup and release distribution

Integrations shows a **This computer** card using the same owner-authorized status cache as setup. It distinguishes
connected, offline, stopped, not connected and unavailable status; it does not infer installation from connection state.
Setup shows Install once → Approve access → Connect automatically, with target-specific errors and first-install
recovery in view. The Chrome bridge is probed without pairing on arrival/focus. Windows loopback is probed only after
the human clicks Connect/Open companion, because that may trigger a local-network permission prompt. Only a backend
heartbeat marks a connection as Connected. Missing or incompatible extensions cannot receive a pairing code. Frontend
installation controls do not execute downloads or grant site/window permissions.

The consumer release requires two distribution deliverables:

1. Publish the extension through an owned Chrome Web Store developer account, with its permission/privacy disclosures
   and a stable extension identity. Set
   `NEXT_PUBLIC_AGENCY_CHROME_STORE_URL` to the resulting listing. Chrome owns installation confirmation and extension
   updates. Developer mode is a local development fallback, not consumer onboarding.
2. Build and sign a self-contained Windows companion installer containing its Python runtime and pinned dependencies,
   register the existing fixed launch protocol, provide uninstall, and test clean install/upgrade/recovery. Publish the
   verified artifact over HTTPS, then configure
   `NEXT_PUBLIC_AGENCY_COMPANION_INSTALLER_URL`. Until then the UI explicitly calls the PowerShell/Python route a
   developer installer. Use MSIX/App Installer or an equivalent signed release channel for authenticated updates and
   repair; never load an arbitrary executable URL from a workflow or agent recommendation.

For macOS, build a self-contained signed/notarized companion and publish its verified HTTPS artifact through
`NEXT_PUBLIC_AGENCY_MACOS_COMPANION_INSTALLER_URL`. The source adapter uses PyObjC's ApplicationServices bindings; see
[PyObjC API notes](https://pyobjc.readthedocs.io/en/latest/apinotes/ApplicationServices.html)
and
Apple's [Accessibility permission API](https://developer.apple.com/documentation/applicationservices/1459186-axisprocesstrustedwithoptions).

The intended consumer journey is: choose Chrome/apps → confirm the platform's installation prompt once → approve
selected sites/windows → Agency completes pairing and verifies readiness. A webpage-level Agree button cannot install a
Chrome extension or native app silently. OneCLI can manage integration credentials but cannot replace Chrome/OS
installation and permission boundaries. Chrome's extension alone also cannot control native applications.

Optional future Remember this computer consent requires an explicit design for approved scope, durable device identity,
token rotation, expiry and owner-visible revocation. The present eight-hour/restart session limit is unchanged; this UI
work does not add persistent trust or unattended reconnection. Automatic investigation still follows existing
tool/action approvals and workflow repair reviews.

Official distribution references:

- Chrome: https://developer.chrome.com/docs/extensions/how-to/distribute
- Windows: https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/choose-distribution-path
- Windows update/repair: https://learn.microsoft.com/en-us/windows/msix/app-installer/auto-update-and-repair--overview

Chrome 0.3.2 also recognizes the packaged approval page when Chrome includes
`sender.tab` in its runtime message. Trust is checked against the browser-supplied extension ID and exact packaged UI
URL; webpage and nested-frame senders cannot inspect/approve offers. Approval and popup clients reject empty responses
with recovery guidance. A lost approval response cannot claim success or retry pairing automatically. Refresh/update the
extension and start a fresh request to recover. The extension and companion still target the local Agency
origins/backend. Cloud distribution requires an explicit approved-origin and backend-identity design; publishing
artifacts alone does not add arbitrary remote Agency deployments.

## Organization-managed installation

If downloads or extension installation are blocked by organization policy, do not substitute a shell download, renamed
artifact, alternate browser, registry policy edit, or warning bypass. Determine the blocked artifact and exact message
first. Have the device administrator approve and deploy the release through an authorized software catalog. Chrome
supports administrator-managed extension deployment; Windows supports signed MSIX line-of-business deployments through
Intune. These methods require the organization's authorization and properly prepared release artifacts, not a user-level
Agree button. The setup UI exposes this route under Download blocked by your organization? No request is sent to an
administrator. This deployment still lacks a published Chrome listing and signed Windows/macOS packages. After approved
installation, the ordinary Connect flow and local scope approval apply. A later successful installation does not
establish that an organization policy has changed; inspect the current blocking message if it recurs.

## Copyable Windows installation command

After downloading `Install-AgencyConnect.ps1`, the Windows setup card displays a read-only PowerShell command and **Copy
PowerShell command**. Open PowerShell as the normal user and paste it. The command finds the newest file matching
`Install-AgencyConnect.ps1` or Chrome's numbered duplicates such as `Install-AgencyConnect (1).ps1` in the user's
default Downloads folder, prints its path, and invokes that file without changing execution policy, removing origin
metadata, fetching code, or requesting administrator rights. A custom download location needs a path edit. Close the
existing companion before updating so the new process loads the installed files. Python 3 with the `py` launcher is
required by this developer installer. Clipboard denial leaves the command selectable for manual copying. Successful
installation opens the companion; click Connect apps in Agency and select allowed windows there. A script blocked by
policy needs an approved signed package rather than a bypass flag. The existing signed-installer release link, when
configured, replaces this developer-script section.

## Recovering a Windows pairing error

The companion now keeps an unused offer when no window was selected, validates its code before sending, and ignores a
repeated Connect click while already paired. Connect selected apps is disabled after success and enabled by Stop. HTTP
failures show the status/operation and safe recovery guidance without printing validation bodies that might contain a
code. A real 402 remains labeled 402; the client does not infer a payment requirement.

To recover from an old companion's empty/expired-code error, click Connect apps in Agency for a new request, select an
allowed window first, then click Connect selected apps once. Repeating the click in the old build can stop a healthy
connection and try to reuse an already-cleared code. Close the companion and install the latest downloaded installer to
receive the correction; updating files does not replace the code already loaded by a running Python process. Use the
existing approved download/install path. The change does not relax site, window, action, credential, or device-policy
approvals.

Installer artifacts embed their source archive at download time. Previously downloaded scripts do not acquire later
fixes and can replace newer installed source. Use the newest matching download shown by the copy command; confirm the
printed path before running it.
