# Main Agent capability trials

These trials used an agent named JARVIS. The name in the recorded prompts and results belongs to that test
installation. Choose your own display name during [setup](setup.md#create-the-first-model-and-main-agent).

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

## Exact values and completion limits, 2026-12-26

The [pinned guide trial](../evals/pinned-guides.md) separated section retrieval from
answer quality. The [follow-up comparison](../evals/guide-accuracy.md) tested Gemma 4 26B
and Qwen 3.8 27B on the original questions, nearby boundaries and tighter reply budgets.
Both recovered the requested 12-slide filename and completed the workbook answer at
280 tokens. Gemma still missed the 99-page boundary, and Qwen's 160-token workbook
answer was marked partial. See the [remaining acceptance checks](ollama-voice-assistant-uat.md#verify-answers-against-evidence).

## Local Ollama voice assistant baseline, 2026-12-08

The [voice assistant acceptance checklist](ollama-voice-assistant-uat.md) targets the local Ollama experience. The first
Windows runs used the `qwen3.5:9b` profile with thinking disabled and verified the two-tool surface through Agency's
normal main-agent conversation service in an isolated context.

- The first PowerShell proposal reached approval and executed. Its pipeline produced `Split-Path` errors. During the
  follow-up Ollama's CUDA inference process exited and `/api/chat` returned HTTP 500.
- A fresh `qwen3.5:9b` terminal retry received HTTP 500 before a command proposal. `gemma4:e4b` then reached approval
  and ran a pipeline that used an incorrect column name and returned blank totals with exit status zero. Its model
  follow-up also received HTTP 500. Terminal acceptance requires the correct totals and a successful final reply.
- The initial public-web request encoded the capability search as terminal text and reached a shell approval. Agency now
  returns a corrective tool result for that form before creating an approval. The Ollama adapter now names tool results
  with `tool_name`. In a fresh run the same model called the discovery function directly, opened `example.com` with
  Patchright, and returned the verified title and an excerpt in three model calls. [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)
- The 28 existing speech and voice fixtures passed with test identity settings. Windows System.Speech generated a
  valid mono PCM WAV from synthetic text. Local speech-to-text and playback from a main-agent reply remain acceptance
  items.
- The focused Ollama, capability, speech, and voice regression run passed all 74 tests.

## Native PowerShell baseline recovery, 2026-12-08

Two fresh Main Agent chats on native Windows used `pwsh`, local Ollama `qwen3.5:9b` on CPU, and a disposable
`scores.csv`. Each fixture supplied the first faulty PowerShell proposal to reproduce the baseline, while later
proposals and replies came from real Ollama. Each command required its own review within the original turn.

| Baseline condition | Observed recovery |
| --- | --- |
| `Split-Path` parameter-set error | The command exited `1` and returned the real PowerShell diagnostic. Ollama proposed `Get-Content -LiteralPath scores.csv`, read all four rows, and returned the verified total **44** in 40.9 seconds. |
| A wrong property produced zero exit status and empty output | Ollama reviewed a five-line preview, then requested a separate `Measure-Object` read. The final receipt reported **six rows** and a sum of **63** on the `points` column. The turn completed in 45.6 seconds. |

Both files retained their original hashes. The native receipts, model calls, and scratch runner are under
`%LOCALAPPDATA%\OpenAgency\voice\owner-acceptance`. The previous baseline's capability-discovery failure is covered
by the managed-browser repeat above. The CUDA failures are covered by the
[delegated workflow](#verified-workflow-briefing-handoffs-on-windows-2026-12-08) and
[live voice](#live-voice-cpu-fallback-after-a-reviewed-read-2026-12-08) runs.

## Recorded voice API trial on Windows, 2026-12-08

- An authenticated in-process Agency API trial uploaded an Opus WebM recording created from Windows text-to-speech.
  Windows Speech Recognition returned “The agency local speech acceptance fixture.” The normal main-agent turn sent that
  transcript to real local Ollama using an isolated `llama3.2:3b` profile. The reply contained the expected
  “verified” marker. The reply endpoint generated a 2.06-second PCM WAV and returned 404 for a different user.
- Windows Speech Recognition also changed phrases in several ordinary question fixtures, including “two plus two.”
  Windows Application Control blocked the optional CTranslate2 binary in an isolated Windows install. In a disposable
  Linux container, Faster Whisper `tiny.en` transcribed the acceptance phrase and Linux text-to-speech produced a WAV.
- The default Ollama runner returned HTTP 500 during the audio trial. The passing profile used `num_gpu=0` and
  `num_ctx=4096` on the same host. The owner's main-agent profile remained in use outside of the fixture.
- All 66 focused conversation, speech, voice, provider, and architecture tests passed with isolated test stores.
- Audible playback on the owner's device, human speech accuracy, and voice-requested tool execution remain pending in
  the acceptance checklist.

## Typed and spoken workshop context on Windows, 2026-12-08

A fresh conversation on the daily local Ollama profile alternated typed requests with actual WAV uploads
through the recorded-voice API. A typed turn set the workshop to **3 p.m. in the Maple Room**. A spoken
question retrieved both details in the same chat. A later spoken correction was transcribed as “fall in the
afternoon.” The next typed query still returned the confirmed **3 p.m.**. A clearer replacement clip supplied
**4 p.m.** and retained the room. The final typed follow-up returned **4 p.m. in the Maple Room**. The spoken
replies were synthesized locally and the final 4 p.m. reply was verified from its WAV.

The responses to the unclear transcript varied between identifying the ambiguity and repeating the confirmed
time. A prompt-only experiment also repeated the confirmed time. Narrow and wide recognizer beam settings all
misheard “four” in that clip, while the clearer clip produced the right time at every tested setting. A reliable
clarification response and the owner's physical microphone acceptance remain open. The confirmed transcript,
audio, and diagnostics are under `%LOCALAPPDATA%\OpenAgency\voice\owner-acceptance`.

## Local speech recognizer comparison and spoken start-time clarification, 2026-12-08

The Windows workstation replayed 19 labeled synthetic inputs through the normal Faster Whisper path in an
offline Docker container. The set covered filenames, a named subtotal, a calendar utility, paired source
requests, consent wording, spoken Stop, times, and silence. The score checks required details in each transcript.

| Recognizer | Inputs with all required details | Median warm transcription | First clip with model load |
| --- | ---: | ---: | ---: |
| `base.en` | 17/19 | 0.39 s | 1.24 s |
| `small.en` | 18/19 | 0.85 s | 3.38 s |
| `large-v3-turbo` | 18/19 | 3.01 s | 10.79 s |

Both alternatives retained “Tuesday at 9:30” and the optional utility name where the original recognizer lost
details. Every model missed “four” in the unclear workshop correction. Changing the clip's speed, leading silence,
and loudness also left that word unresolved. The candidate artifacts use pinned revisions and verified weight
digests. [Small English model](https://huggingface.co/Systran/faster-whisper-small.en) ·
[Faster Whisper model mapping](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/utils.py)

With `small.en`, local Qwen initially treated the incomplete transcript as a new broad start time. Agency now
asks for the missing clock time when a spoken edit supplies only a part of the day and the conversation establishes
an exact start time for that event. The replay asked aloud what time in the afternoon the workshop should start.
A typed query still returned **3 p.m. in Maple Room**. The clear spoken correction and a final typed query both
returned **4 p.m. in Maple Room**. The focused regression also exercised an exact replacement, an explicitly broad
window, a different event, and typed input.

The workstation now uses local `small.en` with the daily Qwen profile. Before deployment, the recorded score
total, calendar fallback, and live Oak correction passed through the candidate recognizer. The deployed backend
reported healthy and read back Tuesday at 9:30 a.m. and the spoken clarification. The evidence and previous
mount configuration are in
`%LOCALAPPDATA%\OpenAgency\voice\recognizer-comparison-20261208`.

## Browser voice on the deployed runtime images, 2026-12-12

The test used the same backend and frontend runtime images as the running Windows workstation. It mounted the
same frontend source and dependencies and the installed Faster Whisper `small.en` model. The disposable backend
used the daily Qwen profile and an isolated data store. A test account was bootstrapped there and signed in
through the browser's normal credentials route. Chromium received synthetic input through the microphone API.

**Record voice message** and **Send recording** captured one browser recording, displayed its transcript, and
played the spoken reply “Yellow pineapple.” In the same chat, **Start live voice** accepted the scratch-file
total and an Oak-only correction. Each turn waited for its own review and ran one approved read. From the end
of each input, the spoken replies began after 23.1 and 25.8 seconds, including review. The recorded and live
replies played to completion, and **End live voice** released the capture track. There were zero browser errors
or failed HTTP requests in the verified run.

Local readback confirmed all three WAV replies. The evidence and repeat runner are under
`%LOCALAPPDATA%\OpenAgency\voice\deployed-browser-parity-20261212`. The installed Assistant's owner-scoped
status reported the daily profile and both Local Access targets awaiting pairing. Physical device acceptance
and native macOS remain on the checklist.

## Combined voice Stop and correction on Windows, 2026-12-12

An isolated Assistant session used the installed runtime images, local Faster Whisper `small.en`, the daily
Ollama profile, and browser-fed audio. A live request to total all teams in a scratch `scores.csv` waited
for review. One recording said “Stop. Then read the scores file again and tell me the total points for
Oak only.” The original review closed as cancelled, the correction started a new turn and review, and
the audit recorded one successful read after the new review was approved. The browser played the final
reply to completion. Offline readback of the saved WAV confirmed **18 for Oak**.

In a repeat, Faster Whisper heard “Oak-only” as “out-only.” The Stop still closed the original review.
A clearer recording said “Stop, then use the scores file to find the total points for the Oak team.”
The full browser run passed with that recording. It captured two accepted uploads, one cancelled review,
one approved read, playback of the correct result, and microphone release with no browser or HTTP errors.

The API regression sent the same recording concurrently and replayed it afterward. All three requests
returned stable turn identities and caused a single correction dispatch. The old review refused a late
approval. All 124 conversation API and main-agent tests passed. The audited WAV readback is in
`combined-stop-oak-team/verified-summary.json` under
`%LOCALAPPDATA%\OpenAgency\voice\combined-voice-stop-20261212`, alongside the browser runner.
The installed Windows backend passed the health check and spoken Stop parser smoke after deployment.

## Overlong live voice recovery on Windows, 2026-12-12

The live worklet previously turned its 45-second cutoff into an upload and began capturing the rest
as another request. The fix discards the whole recording, waits for a pause, and tells the user how to
retry or switch to a recorded message. A worklet regression covers continued speech after the cutoff,
a pause too short to separate requests, and the first complete request after a full pause.

In a disposable, authenticated Assistant session, Playwright Chromium at 1280 × 900 fed a real
`MediaStream` with 47 seconds above the speech threshold. The warning appeared and the browser sent
zero uploads from that input. A shorter spoken request cleared the warning, generated the only
audio upload and Ollama call in the trial, and played a complete reply. Offline Faster Whisper read
back “yellow pineapple” from the reply WAV. Ending live voice released the capture track. The browser
reported zero console errors and failed HTTP requests. The Browser plugin and its skill were absent
from the session. The Playwright fixture injected a synthetic microphone stream.

All 46 frontend conversation tests passed, along with TypeScript and targeted lint checks. The
installed frontend mounts the updated source, which matched the host file hashes. The browser,
WAV and audit evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\live-voice-overlong-20261212\overflow-recovery`.

## Queuing a live voice correction on Windows, 2026-12-12

Before the fix, a second utterance captured while the first recording awaited its HTTP receipt was lost
with a request to repeat it. That fix held one follow-up in the live session until the preceding
receipt arrived. Retrying the preceding recording preserved its recording ID and the waiting follow-up.
Ending live voice, switching chats, or dismissing a failed recording clears the unsent audio.

In an authenticated Playwright Chromium session on the installed runtime images, the test held the
first audio receipt while local Ollama opened a review for all teams in a scratch `scores.csv`. A
synthetic microphone stream supplied “Stop, then use the scores file to find the total points for
the Oak team.” Assistant showed “Follow-up queued” and sent no second upload until the receipt was
released. It then sent one correction, cancelled the original review, and opened a fresh one. Only the
approved read ran. The final WAV played to completion and offline readback verified **18 points for Oak**.

The frontend regression covers a delayed receipt, a recognizer failure followed by retry, and ending
live voice with a queued recording. It verifies the exact Stop target and the upload counts.
All 49 frontend conversation tests passed, with TypeScript and targeted lint checks. The verified
readback and audit counts are in `final-queued-reply/verified-summary.json` under
`%LOCALAPPDATA%\OpenAgency\voice\queued-live-correction-20261212`, alongside the browser runner.

## Several live voice requests while an upload is pending on Windows, 2026-12-12

An authenticated Chromium session held the first audio upload receipt after local transcription. Assistant
collected three more recordings, then showed a repeat instruction for the next one because the queue was full.
The browser sent no follow-up uploads until the first receipt arrived. It then submitted the waiting clips in
capture order. Local Faster Whisper `small.en` transcribed them as “red apple,” “silver moon,” and “blueberry.”
The earlier trial's “green pear” clip was read as “green hair,” so the repeat used “silver moon.”

Local Ollama `qwen3.5:9b` answered all four accepted requests under their own turn IDs. Browser audio played the
newest answer. **Play reply** on the older “red apple” message played that saved reply without creating a new
request. Repeating the recording that exceeded capacity submitted “orange mango” once and played its answer.
The trial used synthetic input and local eSpeak NG output on the installed runtime images.

The backend regression also verifies that an ordinary follow-up preserves pending reviews, reuses its original
turn on retry, and leaves Stop scoped to the named target. In the second passing browser run, the fixture
returned `504` after the backend accepted “red apple.” The automatic retry recovered the same ID and preserved
the earlier request. Six HTTP uploads produced five user turns and five Ollama generations. Offline readback
of the three played WAVs returned “blueberry,” “red apple,” and “orange mango.” All 55 frontend conversation
tests and 18 backend conversation API tests passed. The browser runner and `verified-receipt-retry` receipts
are under `%LOCALAPPDATA%\OpenAgency\voice\multi-live-followup-20261212`.

## Live voice recovery after a rejected recording on Windows, 2026-12-12

An authenticated Chromium session held a genuine `VOICE_NO_SPEECH` response from local Faster Whisper `small.en`.
While the browser waited, two more recordings entered the live queue. After the rejection arrived, Assistant
kept the repeat notice visible and sent both valid recordings in capture order. The rejected clip created no
user turn, and the earlier terminal review remained pending.

In the first browser trials, Ollama answered both later turns with “red apple” even though their transcripts
were distinct. The conversation service now limits each prompt to history available at that turn's origin and
evidence saved for that turn. Tool calls waiting for approval stay in the chat and out of provider replay.
When several unanswered user messages are adjacent, the Ollama prompt labels the current request and keeps the
earlier messages as context. With that change, local `qwen3.5:9b` answered “red apple” and “yellow pineapple”
under their corresponding turn IDs. The newest reply played to completion while the repeat notice remained.

After both follow-ups, approving the original terminal read produced one successful receipt and the saved
reply “The total is 44.” **Play reply** replayed that older answer. A new spoken request cleared the repeat
notice and got its own audible reply. Offline readback confirmed “yellow pineapple,” “The total is 44,” and
“orange mango.” The trial used synthetic microphone input and local eSpeak NG output. The runner, screenshot,
receipts, and WAVs are under `%LOCALAPPDATA%\OpenAgency\voice\live-rejected-queued-20261212\verified-recovery`.

All 56 frontend conversation tests and 135 focused backend tests passed, including the interleaved prompt,
scoped Stop, and completed tool replay regressions.

## Terminal runtime receipts and Windows shell recovery, 2026-12-12

The terminal receipt identifies the runtime OS, selected shell, resolved starting directory, and exit
status. The standard Windows launcher uses a Linux backend container. A native Windows backend can use
PowerShell. The receipt reports the shell's runtime, which can differ from the machine running the browser.

The native Windows test used local `qwen3.5:9b` to review a read of a disposable file. PowerShell returned the
unique value, and the structured receipt reported `Windows`, `pwsh`, the scratch directory, and exit code
`0`. A plain-language repeat initially proposed `cat` with the automatic Windows shell, which selects
`cmd.exe`. The command failed. Agency now returns a corrective tool result before review when `cat`,
`ls`, or `pwd` is unavailable in that shell. An installed executable can still run.

The repeat completed on native Windows with one approved `Get-Content` command. Its stdout only contained
the file value, and the model accurately reported both the value and the terminal OS. The file was unchanged.
The same request in the backend runtime image used `cat` with Bash. Its receipt reported Linux, the scratch
directory, and exit code `0`. The reply reported Linux and the correct value for that run. Both natural-language
trials created a single approval. The backend regression run passed all 185 shell, tool, and main-agent tests.
After deployment, the Windows workstation's backend was healthy and a smoke command returned Linux,
Bash, `/app`, and exit code `0`. The scratch runner and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\terminal-receipts-20261212`.

## Fresh local voice setup on Windows, 2026-12-12

The Windows workstation ran `./agency voice-setup` against a fresh Compose project. The installer downloaded
the pinned English Faster Whisper files, verified their sizes and SHA-256 hashes, and published the complete
model to the named volume. A second run verified the existing files with networking disabled. The backend
then used that read-only volume and Faster Whisper to transcribe the test recording offline.

In a second, isolated browser trial, the backend started with an empty model volume. The first live
recording returned HTTP 503 and Assistant displayed the setup command. After the installer finished,
**Retry recording** reused the same recording ID and sent one turn to local Ollama. The reply played to
completion. Offline readback confirmed “yellow pineapple,” and ending live voice released the capture track.
This trial used browser-fed synthetic audio.

All 25 backend speech, installer, and conversation API tests passed, along with 49 frontend conversation
tests, type checking, and targeted lint. The installer log, screenshots, audio, and verified summary are
under `%LOCALAPPDATA%\OpenAgency\voice\local-model-setup-20261212`.

## Rejoining a live voice conversation on Windows, 2026-12-12

Three separately signed-in Chromium sessions used the same disposable account, the deployed runtime images,
local speech, and local Ollama. The first session submitted a browser-fed utterance and played the answer.
The second opened that conversation from history. It stayed quiet until **Play reply** fetched the original
message's WAV. The browser replayed it without another audio upload.

The second session then spoke a new request to total all teams in a scratch `scores.csv` and closed while
the file read awaited review. The third session reopened the chat, started live voice, and said “Stop, then
use the scores file to find the total points for the Oak team.” Agency cancelled the saved review and issued
a new one for the correction. After approval, the only terminal command ran successfully and the browser
played the corrected reply. Offline readback confirmed “yellow pineapple” for the replay and **18 points for
Oak** for the correction. Ending live voice released the capture track. The trial used synthetic microphone audio.

The 51 frontend conversation tests, type check, and targeted lint passed. Browser evidence and the two
reply recordings are under `%LOCALAPPDATA%\OpenAgency\voice\rejoined-voice-20261212\confirmed-rejoin`.

## Stopping overlapping live voice tasks on Windows, 2026-12-12

An authenticated Chromium fixture held an earlier spoken request at the main agent's routing step. The browser
then sent a separate voice request to local Ollama `qwen3.5:9b`. Both pending messages showed **Stop this turn**.
Selecting the control on the earlier message saved a Stop marker for that turn and signalled its waiting task.
The newer request completed and played “yellow pineapple.”

In a second conversation, the earlier request stayed pending through the newer reply. A fresh signed-in browser
reopened that conversation from history and restored the earlier request's control from its saved voice dispatch.
Local Faster Whisper `small.en` transcribed “Please stop working.” The spoken request saved a Stop marker for
the remaining task, played a local eSpeak NG acknowledgment, and kept the newer reply visible. Both original
tasks received cancellation before reaching Ollama. The two newer requests each generated one answer.

Offline readback returned “yellow pineapple” for both follow-ups. It read the Stop acknowledgment's first
word as “top” and recognized “requested. Completed actions are retained.” The saved acknowledgment says
“Stop requested. Completed actions are retained.”

The test used synthetic microphone input, and all 58 frontend conversation tests passed. The runner, screenshots,
receipts, and WAVs are under `%LOCALAPPDATA%\OpenAgency\voice\overlapping-voice-stop-20261212\verified-overlap`.

## Initial Qwen3.6 35B task comparison on Windows, 2026-12-12

The installed `qwen3.5:9b` and `qwen3.6:35b` both took the same recorded calendar request through local Faster
Whisper `small.en` and the normal Main Agent approval path. Both profiles used CPU inference, a 12,288-token
context, and the same recorded prompt, calendar file, and tool configuration. The task asked Agency to check for
an optional utility, then recover the Design Review time and room from the calendar export.

The 9B profile ran a reviewed shell lookup and received the missing-program result. It then proposed searching
inside the disposable workspace for the calendar. The 35B profile proposed a compound operation covering the
workspace and several program directories outside it. The fixture withheld approval at those points. Its exact
command allowlist rejected the 9B workspace search, and the 35B search requested a broader scope. The earlier 9B
acceptance pass had verified the calendar fallback with an approved read. The new comparison establishes what
both models proposed and leaves completion quality and comparable response times open.

For the next comparison, review proposed operations for their actual read scope on identical owner-approved
fixtures. Require the answer to match the source receipt, and record response time after approval. The trial
scripts and provisional receipts are under `%LOCALAPPDATA%\OpenAgency\voice\ollama-task-comparison-20261212`.

In the reviewed repeat, both programs' read-only checks were approved in the disposable container. Each model
confirmed the utility was absent, then requested the file path while `workshop.ics` was present in its working
directory. Both runs count as incomplete. The 9B returned that response in about 31 seconds and the 35B in about
30 seconds, excluding time spent waiting for review. These timings measure incomplete replies. The actual tool
receipts and audio are under `%LOCALAPPDATA%\OpenAgency\voice\reviewed-ollama-comparison-20261212`.

## Scoped terminal recovery on both Ollama profiles, 2026-12-12

The next repeat used the same recording, calendar, local speech providers, and CPU settings. It counted a pass
only after the reviewed commands checked the utility, read the source, and confirmed that the file was intact.
Both local models returned **17:45 Singapore time, Cedar Room**, and offline readback verified both reply WAVs.

| Ollama profile | Reviewed commands | Time to verified text, excluding review wait |
| --- | --- | ---: |
| `qwen3.5:9b` | Utility check, working directory listing, calendar read | 72.7 s |
| `qwen3.6:35b` | Combined utility check and file discovery, calendar read | 30.4 s |

The 9B had previously proposed a root search during recovery. That command never ran. With the fix, the failed
lookup keeps the requested fallback pending, and Agency proposes listing the working directory from the actual
receipt. The user review still applies to both the listing and the calendar read. The 35B found the file during
its reviewed initial check and then proposed reading it directly. This single trial supports testing the 35B on
more multi-step work before deciding whether to change the daily profile.

The final backend regression run passed 136 tests. The signed-in API trial used a synthetic recording on Windows
with a disposable Docker backend. Model results, approval decisions, audio, and the runner are under
`%LOCALAPPDATA%\OpenAgency\voice\scoped-calendar-fallback-20261212`.

## Local model comparison for mixed sources and delegation, 2026-12-12

Both Qwen profiles used the same 12,288-token context, CPU inference and zero-temperature configuration. The inventory
cases used the same recording, an isolated Notepad companion fixture and a scoped terminal file read. The workflow case
used a local page with a known title and a real managed Patchright browser. It required the Main Agent to return the
title and URL to a downstream writer with no tool grants. The resulting briefing copied both exactly and produced a WAV.

| Case | Qwen3.5 9B | Qwen3.6 35B | Result |
| --- | ---: | ---: | --- |
| Inventory with shortages | 69.0 s | 40.1 s | Both spoke six tape units and three clips missing. |
| Fully stocked inventory | 64.8 s | 37.7 s | Both returned “No shortages.” The offline recognizer heard “No shortage in” for both, so exact spoken readback remains open. |
| Managed-browser workflow briefing | 47.1 s | 28.0 s | Both returned the exact title and URL with one scoped receipt. Offline readback recovered the same title. |

Inventory timing ends at the verified text. Workflow timing ends at execution completion. The tests verified that
each inventory run read the selected window before the approved file, used the expected receipts, and preserved the
file. The 35B was faster in these single runs. Hardware acceptance and repeated measurements are still needed before
changing the daily profile. Reports, source receipts and WAVs are under `%LOCALAPPDATA%\OpenAgency\voice\paired-stock-ollama-comparison-20261212`
and `%LOCALAPPDATA%\OpenAgency\voice\delegated-browser-ollama-comparison-20261212`.

## Local companion microphone transport, 2026-12-12

A native test client connected over WebSocket with a scoped bearer token and streamed 16 seconds of 16 kHz mono PCM
into a disposable Windows Docker backend. Local Faster Whisper `small.en` returned the accepted transcript 3.9 seconds
after commit. The client reconnected and replayed the same UUID and audio. Agency returned the original receipt and the
conversation retained one user turn.

Local `qwen3.5:9b` proposed three reviewed terminal commands. The task checked the missing utility, found and read
the scratch calendar, and preserved the source. The native client's authenticated conversation event stream replayed
the assistant's reply. Local speech generated the progress and final WAVs. Offline readback verified **17:45 Singapore
time, Cedar Room**. The tests cover the owner and write scope, token revocation before commit, buffer limits, and
spoken Stop closing the selected turn's review while another review stays pending. The fixture used a synthetic
recording. Continuous local transcription, streaming reply audio, and physical device acceptance remain open.

The conversation, Main Agent, and voice recovery regression run passed 131 tests. The runner, receipts and audio are
under `%LOCALAPPDATA%\OpenAgency\voice\companion-voice-ingress-20261212`.

## Revocable voice companion pairing, 2026-12-12

A signed-in owner issued a one-use invitation for one conversation. The headless native client raced two exchanges
against a disposable PostgreSQL backend, and exactly one succeeded. The device token worked for the selected
conversation's voice input, events, and audio. The API refused its attempts to read a different conversation's
audio, list approvals, and manage tokens.

The first file task left the export unnamed. The model proposed reading the test recording, and that command was
declined. The repeat named the actual calendar, separated it from the runner's media files, and used a fixture
alias for the uppercase extension recognized by local speech. Local Faster Whisper accepted the recording 3.5 seconds
after commit. The owner approved one calendar read, and local Qwen3.5 9B returned **17:45 Singapore time, Cedar Room**.
The calendar data was unchanged and offline readback recovered the same answer. The fixture ran without cloud speech
credentials.

After the API process restarted, the existing device token reconnected and returned the same transcript receipt
and saved reply. The owner then revoked the pairing while the client had an open event stream. The stream closed at
its next heartbeat. New speech and WebSocket requests were denied. The 200-test regression run covered the API,
local auth, voice recovery, and SQL token rotation. Trial assets and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-device-pairing-20261212`. The fixture used a synthetic recording and native
protocol client. Phone and glasses hardware acceptance remains open.

## Phone browser voice companion, 2026-12-12

The signed-in Assistant created a real invite from **Pair phone → Create pairing code**. The browser companion
redeemed it and a second redemption was refused. The paired page allows microphone access on its own secure origin,
and an HTTP test using a non-loopback hostname verified that code entry and pairing were disabled.

In Chromium with a Pixel 7 viewport and a synthetic microphone recording, the browser streamed PCM while the microphone
was open. The first trial ended the fixture before the spoken room question. The retest waited for the full recording,
and the transcript captured both the time and room questions. The client reloaded during the pending turn, waited for
owner approval, and played the reply it received from local Qwen3.5 9B and the system speech engine. The approved
calendar output and reply both established **17:45 Singapore time, Cedar Room**.

A repeat dropped the first accepted receipt. The browser reconnected, sent the same audio bytes and recording ID,
and completed the same persisted turn. The owner revoked the device after playback, and a later connection sent
no PCM. Playwright captured mobile pairing, pending review, playback, and desktop pairing views. There were no page
errors or browser console warnings. The backend group passed 80 tests, and the frontend group passed 69 tests and
type checking. Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\phone-browser-companion-20261212`.

This test used emulation. The installed backend currently listens on loopback. A physical phone needs a reachable
HTTPS address, and physical microphone, speakers, and glasses are still open. This initial browser trial buffered
microphone frames until commit and played a complete audio file after the saved reply arrived.

## Local speech streaming in the browser companion, 2026-12-12

The Pixel 7 browser fixture recorded the same local calendar request using a synthetic microphone and no cloud speech
credential. Faster Whisper `small.en` began producing previews as audio arrived. The first preview was displayed 4.5
seconds after Record in the repeat with the model already loaded and 7.5 seconds after Record with the model cold.
The conversation history stayed empty while the preview was visible. Finish recording produced one complete, persisted
transcript about 1.2 seconds after commit. Reloading resumed that turn and showed its approval state.

With the review accepted, local Qwen3.5 9B read the calendar and saved **17:45 Singapore time, Cedar Room**. The speech
endpoint returned 22,050 Hz PCM from eSpeak. The browser test slowed delivery after the first audio chunk and verified
that playback began while later chunks were still in transit. It exercised Pause and confirmed that revocation blocked
a new recording. Offline readback of the streamed PCM verified the time and room. The final run found no synthesizer
processes left after streaming. The 83-test backend run covered preview, revocation during streaming, file playback
fallback, and the existing conversation and token APIs. Other local speech engines can serve the existing audio file.

Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\local-speech-stream-20261212`. The trial starts reply synthesis
from the saved assistant message. Physical devices, their time to first audible response and verified answer, and a
private HTTPS route to the installed backend remain open.

## Local wake and hands-free browser companion, 2026-12-12

A Pixel 7 Chromium fixture used a synthetic microphone, the OpenWakeWord classifier running in the browser,
Faster Whisper `small.en`, local Ollama `qwen3.5:9b`, and streamed eSpeak audio. Pairing left the microphone off.
After opt-in, an ambient sentence and the wake phrase alone opened zero voice WebSockets and made zero conversation
entries. The request “What is 2 plus 2?” sent one recording and received the spoken answer `4`. A follow-up asking
to add three used the same conversation, without another wake phrase, and returned `7`.

During a longer spoken reply, a second wake stopped the browser's PCM sources. The next recording, “Stop”, used
the long reply's origin as its stop target. The server receipt returned that exact stopped turn. Backgrounding the
page ended the microphone track. After re-enabling hands-free mode, explicit mute also ended the track. The trial
observed four accepted recordings, no page errors and no browser console warnings. The backend remains on loopback.
Physical phones, glasses, lock-screen listening, and acoustic echo in the room still require device trials.

Evidence and the runnable Windows fixture are under `%LOCALAPPDATA%\OpenAgency\voice\hands-free-20261212`.
Run its `run.ps1` from the repository root with the local Ollama model and speech model in place. [Companion setup](runbook.md#enable-hands-free-voice-on-the-paired-companion)

## Loopback-only companion voice trial, 2026-12-12

Chromium with a Pixel 7 viewport, the Agency API, and Ollama 0.40.16 shared a Docker network namespace whose only
interface was loopback. There was no default route, and an attempt to connect to a public address returned
`ENETUNREACH`. The downloaded `qwen3.5:9b` and Faster Whisper `small.en` assets were mounted read-only before the
run. Browser requests stayed on the companion's local origin. [Docker network isolation](https://docs.docker.com/engine/network/drivers/none/) [Ollama Docker setup](https://docs.ollama.com/docker)

The browser streamed a synthetic microphone recording, displayed a pre-commit transcript preview, and rejoined the
pending turn after a reload. An approved `cat` read of the scratch calendar produced a receipt bound to that same turn.
Ollama returned **17:45 Singapore time, Cedar Room**. The locally synthesized eSpeak NG reply was streamed as PCM,
and browser playback started before delivery finished. A second Faster Whisper pass over the saved reply recovered
the same time and room. The calendar hash matched before and after the read. Revocation blocked the next capture.

The preview appeared 6.90 seconds after Record and the confirmed transcript appeared 1.13 seconds after Finish.
The first scheduled reply audio was 76.56 seconds after Finish. That includes the cold Ollama load and the terminal
approval. The browser reported zero console warnings and page errors. This test used simulated microphone input.

The replay runner, network and model identity checks, screenshots, receipt, and WAV are under
`%LOCALAPPDATA%\OpenAgency\voice\isolated-offline-companion-20261212`. Run `run.ps1` from the repository root
with the local browser-runtime and voice images, the `ollama/ollama:0.40.16` image, and the two local models present.

## Spoken acknowledgments in the browser companion, 2026-12-12

The paired browser now acknowledges a new voice request if the saved turn is still working after a short delay.
It requests `progress=received` against the accepted transcript and uses the existing local speech renderer and
device authorization. A final answer takes over playback. Reloads resume turn monitoring, and the Stop button
immediately cuts off the acknowledgment without autoplaying a cancellation message that arrives on the stream.

In a mobile-sized Chromium fixture sharing a loopback-only network with local Ollama and speech services, the
transcript was confirmed **1.12 s** after Finish and the acknowledgment began **1.81 s** after Finish. Local speech
recognition independently read back “I got your request. I'll let you know when I have an update.” Reloading while
the turn was pending produced no second acknowledgment. The reviewed calendar read and verified answer still
finished on the same turn. The answer began **111.25 s** after Finish and said **17:45 Singapore time, Cedar Room**.
Ollama reported **41.36 s** to load the model in that run. Time to acknowledgment and time to an answer measure
different parts of the turn.

The same isolated fixture then preloaded the same model with an empty Ollama chat request. Preload took **31.33 s**
before recording, and the first live model request reported **0.12 s** of load time. The acknowledgment began at
**1.88 s** and the verified answer at **41.53 s** after Finish. Both runs used the same audio, permissions, and
calendar evidence. Inference times also varied between the two runs, so the measured difference includes more than
model loading. The active Windows host profile also returned a load receipt for the empty request in **3.89 s**.
[Local model preflight](runbook.md#warm-the-local-ollama-model-before-a-voice-session)

A separate Stop trial used the backend's actual WAV response for the acknowledgment. Stop ended the single audio source,
saved a marker for the exact voice turn, and left zero further speech requests. All three browser trials reported zero
page errors and console warnings. The 29 conversation API regression tests passed in an isolated test container.
Evidence and repeat runners are under `%LOCALAPPDATA%\OpenAgency\voice\companion-acknowledgment-20261212` and
`%LOCALAPPDATA%\OpenAgency\voice\companion-acknowledgment-stop-20261212`. The preloaded replay is under
`%LOCALAPPDATA%\OpenAgency\voice\companion-warm-ollama-20261212`.

## Spoken approval requests in the browser companion, 2026-12-12

The mobile-sized Chromium fixture ran on a loopback-only network with Faster Whisper, Ollama `qwen3.5:9b`, and
eSpeak NG. The companion accepted a synthetic calendar request and spoke the newly saved terminal review.
Independent transcription recovered “Approval requested. Allow tool, run command, to run. Review the request
in chat.” The prompt started **50.14 s** after Finish in this run, immediately after the model reached the review.

Reloading restored the waiting state. **Play approval request** replayed the prompt on demand. A vote from the paired
device returned `403`. The owner approved the scratch calendar read from a separate session, which cut off the pending
review audio. A request to replay the pending prompt after the decision returned `409`. The same conversation turn
retained the terminal receipt and spoke **17:45 Singapore time, Cedar Room**.

In a separate run the owner stopped the original turn from outside the companion during playback. The paired browser
stopped speech and became ready for a new recording. The exact review was cancelled, late approval and stale speech
requests returned `409`, and there was no command receipt. Reloading restored the stopped state. When the owner
declined a separate request, the companion spoke the saved decline and re-enabled Record. There was no command
receipt. The 123 conversation, workflow, and agent proposal tests include a PCM test that closes the review between
audio chunks and verifies that only the first chunk is delivered.

The companion also took a spoken request to draft a shift handoff workflow. The Main Agent used the existing workflow
proposal capability and a local sample run. The sample returned the exact transcribed value **Copper Meadow** in the
`handoff` field. The browser spoke the draft's pending review and could replay it after rejoining. The draft was absent
from the workflow catalog before the owner approved it. The owner then saved revision **1**, and the companion spoke
the saved receipt on the originating turn. The paired device still received `403` when attempting a decision, and the
resolved prompt returned `409` on replay. No external network was available for the draft or its sample.

Runners, images, PCM, the independent audio readback, and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\companion-spoken-review-20261212` and
`%LOCALAPPDATA%\OpenAgency\voice\companion-review-remote-stop-20261212`. The decline replay is under
`%LOCALAPPDATA%\OpenAgency\voice\companion-review-decline-20261212` and the voice draft trial is under
`%LOCALAPPDATA%\OpenAgency\voice\companion-workflow-proposal-20261212`.

## Spoken reviews for delegated workflow steps, 2026-12-12

On a loopback-only network, a mobile-sized Chromium companion accepted a synthetic request to run Inventory Check.
Local Qwen3.5 9B requested the protected workflow launch. After the owner approved it, the parent delegated a scratch
file read to a scoped Main Agent worker. The browser found the separate terminal review through the saved child wait
and launch receipt and played a prompt telling the user to open the workflow run. The paired credential received `403`
when it attempted to decide that review. Reload kept the pending review available for manual playback.

The owner's decision ended the prompt and a stale speech request returned `409`. The approved child made exactly
one Bash read. The downstream task retained **copper meadow seven**, the source path, and the resulting briefing.
The parent completed, and the companion spoke the completion on the original voice turn. The browser reported no
page errors or console warnings. The 59 conversation, child-wait, and execution API regression tests passed. They
include a check that another voice turn receives no approval ID or audio and that closing the review cuts off PCM.

In a second browser run, Stop cut off the pending prompt and cancelled both the parent and child. The child made
zero terminal calls. Late approval and replay of the old prompt were rejected. An independent Faster Whisper pass
recovered the same workflow review cue from both PCM recordings. A newly paired voice client then asked about the
first run. Ollama used its saved outcome and spoke **copper meadow seven** without another tool call, after the
second run had stopped.

From the repository root, run `run.ps1` in
`%LOCALAPPDATA%\OpenAgency\voice\companion-delegated-review-20261212` to repeat all three paths. The folder
contains the approval and Stop receipts, browser screenshots, original PCM, and independently transcribed speech.
This trial exercised native child workflows with durable wait and launch receipts.

## Voice workflow inputs and saved results, 2026-12-12

The paired voice fixture used Faster Whisper `small.en`, local Ollama, and PCM replies from eSpeak. One protected
native workflow accepted a required `note` and returned it verbatim in a structured `handoff` result. The Main Agent
had the saved workflow list, get, and run operations through the existing capability gateway.

On the first 9B run, the model searched the operation catalog for the saved workflow name and timed out before a
review. A short gateway description now names the listing and launch operations and shows how to pass named inputs.
The unchanged first recording then reached review, where it exposed a transcription ambiguity. Faster Whisper had
rendered “with the note amber lantern” as “with the note-amber lantern”. The fixture stopped before approving the resulting
payload. A separate trial using a clear field assignment reached an unsupported completion reply after malformed
calls. The gateway now accepts the observed nested argument format and validates the canonical run payload. The
launch check uses current-turn execution and approval receipts, so a failed call alone cannot support those claims.

Both `qwen3.5:9b` and `qwen3.6:35b` set the note field to **red apple** and later **Silver River** in a single
conversation per model. Each launch had its own approval ID and execution ID. The fixture checked that each run started only
after approval, that the worker output matched the approved payload, and that the completion receipt named the
original voice turn. After each run, the same follow-up asked what the workflow returned. Both the saved reply and
independent transcription of its PCM matched the latest result. The follow-ups created zero executions and zero
approvals. The first execution's stored result still matched its original note after the second run.

| Model | Verified launches and spoken follow-ups | Ollama requests | Input tokens | Sum of inference request times |
| --- | --- | ---: | ---: | ---: |
| `qwen3.5:9b` | Two launches, two follow-ups | 7 | 9,194 | 64.08 s |
| `qwen3.6:35b` | Two launches, two follow-ups | 9 | 15,476 | 96.01 s |

These are individual runs with different initial model-load times. The 35B model took two extra discovery calls and
returned the same verified results. Keep the 9B daily profile for the owner trial.

The repeatable fixture, `result.json`, audio, and the earlier failure traces are under
`%LOCALAPPDATA%\OpenAgency\voice\parameterized-handoff-20261212`. Run `run.ps1` or `qwen36-35b\run.ps1` from the
repository root with the installed backend image, speech model, and Windows Ollama service. The 165 tool, routing,
and workflow proposal regression tests and the additional failed-launch regression passed in network-isolated containers.

## Evaluating a Main Agent instruction proposal, 2026-12-12

An isolated Windows trial gave the local `qwen3.5:9b` Main Agent the saved transcript of its failed protected
workflow launch. It inspected its active instructions through `agency.agent.get` and used `agency.agent.propose-update`
to create a pending review. Its proposed addition distinguished tool-operation search from listing saved workflows.
The review carried the exact instruction diff and baseline, and the original agent's definition remained unchanged
while a separate backend evaluated both versions. The proposal changed the two synchronized instruction fields and
kept the model profile and tool grants.

An earlier attempt sent the proposed instruction in the wrong field and made repeated failed calls before timing out.
The capability gateway now returns a bounded input schema with argument validation errors, and the proposal schema
shows where to put instruction changes. The existing review still decides whether a valid proposal is applied.

The first candidate test made an invalid launch call and claimed that the workflow had executed. There was no launch
or approval receipt. Chat now uses failed launch validation as explicit current-turn evidence, including on replay.
The exact candidate replay produced the same invalid call and claim. Agency withheld the draft, the model corrected
its arguments, the review showed the exact approved note, and the saved workflow ran and returned **red apple**.

Both versions read the saved note aloud and answered the separate travel-time question correctly with **13:45**.
The baseline used two Ollama requests through the completed workflow, including the worker call. The candidate
used five and consumed 6,835 prompt tokens versus 1,611. The fixture owner rejected the candidate through the normal
review API, and the active definition matched its saved baseline after rejection. A separate preference trial below
exercised adoption and rollback for a candidate that improved the result.

The candidate, exact prompts, `run.ps1`, and evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\main-agent-instruction-review-20261212`. Run the script from the repository root
with local Ollama, the installed backend image, and Faster Whisper `small.en`. The folder includes the first model-authored
proposal and the failed run, along with the results of replaying the exact proposed instructions. The 175 related
tool, routing, workflow, and agent proposal tests passed.

## Reviewing a learned voice preference, 2026-12-12

The pickup-window trial used a paired WebSocket client, Faster Whisper `small.en`, `qwen3.5:9b` on CPU,
and eSpeak. The Windows host ran a disposable Docker backend and Ollama with loopback as their only
network interface. The fixture sent synthesized speech and supplied a typed correction as the fixture
owner. The original instructions led JARVIS to ask for the pickup window.

On the first attempt to retain the correction, Ollama returned the equipped operation name and wrapped
its inputs as a gateway call. The gateway expected its own function name, so the valid agent lookup
failed. The proposal turn used seven model calls and produced no review. The gateway now accepts either
name for this form when both names resolve to the same equipped operation and validates the call against
that operation's schema. The model still receives the same consolidated tool surface. All 170 consolidation,
intent routing, and workflow proposal tests passed.

The replay completed the lookup on its first call. The model used the returned definition and repaired an
invalid edit using the schema from the gateway. The third model call produced a pending approval with an
exact instruction diff. Ollama processed 7,901 prompt tokens on the replay versus 15,190 on the failed
proposal turn.

The first holdout asked when to arrive, so the baseline correctly gave only the start time. The repeat asked
explicitly for both times and submitted the exact retained model-written candidate as a fresh pending review.
In a separate evaluation backend, the candidate heard the original pickup question and spoke **6:30 PM to
7:15 PM Singapore time**. Both versions spoke **2:00 PM to 3:00 PM** when the request specified that window.
Faster Whisper independently transcribed the saved reply audio in each case.

The fixture owner approved the verified revision through the normal API. A second review against the old
definition failed with HTTP `409`. A fresh conversation used different wording to ask for the pickup window
and received both saved times aloud. A new approved rollback restored the original instructions, and another
fresh conversation asked for clarification again. The approval follow-ups for the replay and rollback also
generated an extra model request each from their synthetic proposal labels. The approved instruction and
spoken results were verified separately from those follow-ups.

From the repository root, run `run.ps1` under
`%LOCALAPPDATA%\OpenAgency\voice\reviewed-voice-preference-20261212` with the local backend image,
Ollama image and model, and Faster Whisper assets. That folder holds the earlier failed run, model calls,
review evidence, and captured speech.

## Reading a failed generated-tool case from voice, 2026-12-12

A disposable pickup-duration tool subtracted the start minute from the end minute. A case from 11:30 PM to
12:15 AM returned **−1,395** minutes with an expected result of **45**. A daytime case passed. The run record
said the overnight case failed, while its event trail ended at `tool.call.completed` because the callable
returned normally. Generated-tool tests now evaluate the case before saving its terminal status. They retain
the result of the callable and append the case's `execution.failed` or `execution.completed` verdict with
its batch ID and tool ID. Failed assertions keep the actual and expected values on the read-scoped run record.

In a fresh paired-voice conversation, local `qwen3.5:9b` found the owned failure through the existing capability
gateway and read the saved run. It explained the earlier end minute and spoke the correct **45 minutes**.
Faster Whisper transcribed the returned eSpeak audio. This first turn used the execution record for its answer.

A later voice request asked for the failure event. With fixture instructions identifying how to list runs and then
use the exact execution ID, Ollama read the `execution.failed` event and spoke the actual and expected results.
It incorrectly treated an overnight range as invalid, so this run proves receipt retrieval and spoken readback.
It also showed that the diagnosis needed the pickup helper's rule that an earlier end minute denotes the next day.
The 66 targeted generated-tool, workspace, and execution-access tests passed.

The fixture replayed that retained receipt with the existing source and the owner's clarification. Ollama wrote
a replacement that computes elapsed minutes modulo one day. The trial staged the exact source under a distinct
tool ID and compared it against the old implementation. The candidate returned **45** for the overnight case,
**75** for the daytime holdout and **0** for equal endpoints. A comparison revision with the old subtraction
failed the overnight case. Agency refused to prepare a grant for it, and the original grant stayed active.

The fixture owner approved the passing revision, and approval of a duplicate review against the previous grant
failed with HTTP `409`. In a fresh paired-voice conversation, the model called the adopted helper for 11:40 PM to
12:10 AM. It initially passed the wrong minutes, noticed the returned 820 minutes was implausible, and retried with
1420 and 10. The recorded tool result was **30 minutes**, and the eSpeak audio contained the same answer. An approved
rollback restored the original pinned implementation. A fresh case against the restored revision returned the
previous daytime result of **75 minutes**.

The fixture and retained receipts are under `%LOCALAPPDATA%\OpenAgency\voice\generated-tool-receipt-20261212`.
Run `run-voice.ps1` and then `run-adoption.ps1` from the repository root with the local Docker images, Ollama model,
and Faster Whisper assets. The Windows fixture uses synthesized speech, a test owner, and a loopback-only Docker
network. The fixture coordinates package staging and case execution through the shared services. Approval, stale
review rejection, rollback, and the fresh voice request use the normal conversation APIs.

## Investigating a workflow monitor finding by voice, 2026-12-12

The isolated native Overnight Pickup Audit workflow ran a generated validator with a daytime qualification. Its
11:30 PM to 12:15 AM input ended the actual workflow with a failed tool call. The monitor saved one finding linked
to that execution. A fresh monitor service did not record a duplicate. Local `qwen3.5:9b` received a paired voice
request, read the finding, followed its execution ID to the original `tool.call.failed` event, and spoke the reason
and the failing operation. Faster Whisper transcribed the returned eSpeak audio independently.

The full-history voice trial also exercised expiry. With the monitor clock advanced three days under a one-day
retention policy, the unlinked finding expired and the original tool failure remained on the execution record.
The fixture used synthesized input and a loopback-only Docker network on Windows.

The rerun used the same capability surface as a non-admin workflow owner. The model asked for one finding through
`findings_limit`, retrieved the original tool failure and gave the same verified result. Both voice turns used
three model calls. Ollama processed 8,049 prompt tokens in the scoped run and 9,176 with the full monitor history.
The full history remains available for governance review. The 86 focused monitor and execution-access tests passed.

After the fixture owner clarified that pickup windows may cross midnight, Ollama saved a draft proposal linked
to the exact finding and execution IDs. Its first saved draft described validation and rollback in prose and left
their dedicated fields empty. In a replay of the retained records, the non-admin owner asked Ollama to fill those
fields through the draft update tool. The draft kept its source IDs and the workflow kept its active definition.

The retention replay advanced the monitor clock three days under the same one-day policy. The finding linked to
the draft survived, a comparable unlinked finding expired, and both original failed tool events remained. The
monitor and draft tools check ownership before loading histories or writing drafts.

The repeat scripts and raw receipts are under `%LOCALAPPDATA%\OpenAgency\voice\workflow-monitor-evidence-20261212`.
Run `run.ps1` for the live workflow and scoped voice call, `run-full-history.ps1` for the full-history path, and
`run-draft-replay.ps1` to replay the retained draft correction and expiry check. Run the scripts from the repository
root with the installed Docker images, local Ollama model, and speech assets available.

## Governed staging of the monitored tool revision, 2026-12-12

The isolated trial restored the Overnight Pickup Audit draft and its validation and rollback plans. Local Ollama
received a paired voice request, used the existing generated-workspace scaffold capability, and stopped at a
pending review. The candidate package was created when the fixture owner approved it. After a typed follow-up,
Ollama requested a Bash write to the candidate package through `run_command`. The fixture inspected the proposed
arithmetic source and approved that exact command. The terminal receipt showed a successful write in `/uat`.

Publication and case-test reviews now bind the generated target's source and contract fingerprint in chat and
native workflows. In the live chat trial, a change to the candidate's source after review began caused the approval
to return HTTP `409`. The candidate stayed unregistered until a fresh review published the restored source. The
fixture used synthesized speech, a non-admin test owner, and a loopback-only Docker backend on Windows.

The same reviewed fingerprint carried into a separate case-test approval. The owner approved all three cases and
Agency saved the exact inputs and outputs in owned executions. The candidate returned **45 minutes** overnight,
**75 minutes** for the daytime holdout, and **0 minutes** for equal endpoints. The installed validator returned
**75 minutes** before and after evaluation. The active workflow kept its original tool assignment.

The publication follow-up incorrectly suggested implementing the source again. The approved Bash receipt and
registered source hashes verified the implementation, and Ollama later read the correct three results from the test
receipt. The 207 focused generated-tool, approval, and consolidation tests passed. That coverage includes accepting
the same target after native recovery and rejecting changed targets before dispatch.

The receipts and repeat scripts are under `%LOCALAPPDATA%\OpenAgency\voice\governed-tool-staging-20261212`.
Run `run-stage.ps1` in a fresh fixture and use `run-evaluation.ps1` for the staged package from the repository root
with the installed local Docker images, Ollama model, and Faster Whisper assets.

## Adopting the monitored workflow revision by voice, 2026-12-12

The isolated fixture replayed the owner-corrected monitor draft, the staged package, and its three passing case
receipts. A non-admin owner submitted a structured workflow update to replace the validator on the existing native
step. Agency required the owned test evidence and saved the generated tool's exact fingerprint in the reviewed
step. The owner approved revision **2**, and approval of the duplicate review against revision **1** returned
HTTP `409`. Conversation workflow updates now bind the reviewed baseline and use a conditional repository write,
so an edit at the same revision also invalidates an older review. The 177 focused workflow, review, repository,
and generated-tool tests passed.

In a fresh paired voice conversation, local Ollama requested a launch of the updated workflow. After the owner
approved the launch, the native execution identified revision **2** and the candidate tool's receipt recorded
**45 minutes** for the overnight window. The fixture used synthesized voice and a loopback-only Docker network
on Windows.

For a follow-up voice request, the saved completion message delivered the exact execution ID and duration to
Ollama. It spoke **45 minutes** in one model call. The fixture retained the completion message and had Faster
Whisper transcribe the returned eSpeak audio. The first check for this evidence incorrectly required a separate
tool result. The replay verified the actual completion message against the native receipt and captured audio.

The recorded adoption snapshot was then restored in a separate fixture for rollback. The owner approved revision
**3** with the old validator and its original pin. A fresh native run gave the previous validator's rejection for
the overnight input, with a matching failed tool event. One concurrent attempt hit the local CPU model's request
timeout while the setup approval follow-up was running. The successful fixture waited for that follow-up before
sending the new voice request.

The repeat scripts and receipts are under `%LOCALAPPDATA%\OpenAgency\voice\monitored-workflow-adoption-20261212`.
Run `run.ps1` from the repository root for the structured review and voice launch. `run-rollback.ps1` verifies the
retained spoken result and reruns rollback against the captured adoption snapshot.

## Voice during a local approval follow-up, 2026-12-12

The isolated Windows fixture starts a workflow approval follow-up on CPU-only `qwen3.5:9b`, then submits a
synthesized request from a paired voice conversation. Approval follow-ups and automatic workflow reviews share the
same cancellation code for a local model request. The approval continuation retains its claim and earlier receipts
while the voice turn runs. The workflow review worker continues to use its existing durable queue.

With the 120-second profile, the active follow-up request yielded when the voice turn started. Faster Whisper
confirmed “Copper Lantern 7” in the returned eSpeak WAV 62.3 seconds after the first background model request.
The follow-up resumed but timed out. This exposed a status bug. Model failure now records a failed continuation
with the approval receipt retained, and a regression test checks that outcome.

The first replay with the earlier 240-second CPU profile completed both model requests and saved the workflow
revision once. The follow-up asked for details already present in the setup receipt. The Ollama continuation now
carries the receipt for the exact approval and source turn with the resumed request. The trial requires the
follow-up to name the saved revision as well as checking the workflow version history.

In the final replay, the paired voice reply was verified in the WAV 66.57 seconds after the initial background
request. The background inference restarted after the foreground result, identified the workflow and revision **2**
with the exact approval ID, and completed on the original turn. The version history contained exactly **2** and **1**.
The 123 focused approval, turn control, consolidation, review, and model tests passed with the receipt change.

The scripts and receipts are under `%LOCALAPPDATA%\OpenAgency\voice\approval-voice-priority-20261212`.
`run.ps1` starts the isolated Ollama and API containers. Files prefixed with `cpu-120-` capture the timeout trial.
The `ungrounded-` files record the first 240-second replay.

## Recalling a validated workflow lesson by voice, 2026-12-12

The isolated Windows fixture saved a failed baseline run and a passing comparison for a fictional dispatch workflow.
A deterministic reviewer read those fixture records and proposed the manifest check. A non-admin owner approved
the change through the ordinary conversation review. The review worker compared the runs and validated the lesson
from the original failure after revision **2** passed. Before validation, the lesson was absent from agent recall.

A fresh paired conversation asked local `qwen3.5:9b` for the saved handling code. The first attempt assumed memory
was unavailable. The next attempt called memory without the workflow filter. Showing the concrete argument shape
in the existing capability description led Ollama to query `agency.memory.list` for `dispatch` and answer with
the saved code **Silver Maple Six**. The final replay used two Ollama requests and returned the verified speech
in **67.03 seconds**. Faster Whisper transcribed the code as `SilverMaple6`. The retained tool receipt identifies
the failure event and the comparison run.

An unrelated user and a conversation in another workspace could not recall the lesson. Archiving it removed it
from owner recall and the native workflow prompt. The 109 focused workflow-review, memory, and consolidation
tests passed, including tests against inserting or editing reviewed evidence through ordinary memory writes.
Repeat `run.ps1` from the repository root using the fixture under
`%LOCALAPPDATA%\OpenAgency\voice\validated-lesson-voice-20261212`.

## Private HTTPS companion reconnection, 2026-12-12

The Windows fixture used the repository's Caddy companion snippet, a local test certificate, and a Pixel 7
Chromium viewport with synthetic microphone audio. The client verified the certificate chain and hostname.
The browser opened the companion in a secure context and sent its PCM through the same-origin `wss:` route.
The HTTPS gateway returned `404` for general workflow, message history, token, owner pairing, and sign-in paths.
The owner approved and revoked the device on the local API origin.

The companion went offline while its voice request was waiting for approval. The owner approved the single
terminal read and local `qwen3.5:9b` saved the result before the browser came back online. The same tab reopened
the stream from its saved cursor and streamed the reply without another recording or approval. Faster Whisper
verified **17:45 Singapore time, Cedar Room** in the returned eSpeak audio. Revoking the pairing then blocked
another microphone upload. The first long-outage trial produced 17 failed stream requests in 21 seconds.
After the retry change, the same trial made one fallback request during a 19.88-second outage. The browser
resumed playback 4.40 seconds after connectivity was restored. Local transcript preview appeared 6.90 seconds
after recording started, and the confirmed transcript arrived 1.13 seconds after commit. The full turn took
75.33 seconds from commit to scheduled speech on the CPU-only fixture, including review and disconnection.
The browser reported the expected offline request error and no page errors.

The 53 focused conversation API, speech, and turn-control tests passed. The repeatable fixture and evidence are
under `%LOCALAPPDATA%\OpenAgency\voice\private-https-companion-20261212`. This workstation's Tailscale instance
returned an authorization error because another Windows account controls the service. Phone and glasses trials
require access to the private listener and the actual hardware. [Private HTTPS setup](runbook.md#connect-a-phone-to-the-companion-over-private-https)

## Windows GPU voice response and runner recovery, 2026-12-12

The private HTTPS companion fixture used the native Ollama `0.40.16` server on the Windows RTX 5090 Laptop GPU.
It used the same saved calendar, synthetic audio, 12,288-token model context, and scripted owner approval for each
profile. Faster Whisper and eSpeak remained local. Each completed reply named **17:45 Singapore time, Cedar Room**.

| Profile | Finish to first speech | Finish to verified reply | Owner approval to verified reply |
| --- | ---: | ---: | ---: |
| Warm `qwen3.5:9b`, GPU | 1.82 s | 3.18 s | 0.84 s |
| `qwen3.6:35b`, CUDA failure followed by CPU recovery | 1.81 s | 55.16 s | 11.36 s |
| `qwen3.5:27b`, CUDA failure followed by CPU recovery | 1.83 s | 163.40 s | 71.94 s |

First speech was the acknowledgment, independently transcribed from the local audio. Final reply timings measure
when playback starts after a scripted approval. The 35B model reported GPU memory after preload, but real tool-use
inference hit CUDA errors and fell back to CPU. Raw GPU residency and a short prompt had both passed, so they were
insufficient as a profile acceptance test. Agency now remembers a successful CPU recovery and uses it across a
fresh client when Ollama reports the same model and context on CPU. A different residency restores the configured
runner selection. [Ollama running models API](https://docs.ollama.com/api/ps)

An injected first CUDA error exercised the recovery path in the paired companion using the real 35B CPU runner.
The request trace showed one automatic GPU attempt, one CPU retry, and one post-approval request on the same
resident CPU runner. The last request carried the original terminal receipt and produced the correct spoken answer.
The companion acknowledged the request in **1.96 s** and began the verified reply **12.25 s** after owner approval.

The 9B model finished the mixed-source shortage case in **10.31 s** to verified text on the GPU. A later replay
started on the GPU, encountered a CUDA error, and finished on CPU in **92.06 s**. Both listed and read the Notepad
fixture window before the single reviewed CSV read. Both spoke the same result, six tape units and three clips
missing. The fully stocked case used the updated phrase “Nothing is short,” which Faster Whisper recovered from
the actual reply. The older “No shortages” WAV had repeatedly transcribed as “No shortage in.”

The 27B GPU profile matched both inventory results in **17.44 s** and **19.52 s** to verified text. The delegated
managed-browser workflow completed in **3.46 s** on the 9B profile and **8.80 s** on GPU
`qwen3.5:27b`. Both included one verified managed Patchright receipt and passed its exact title and URL to the
downstream writer. Offline speech recognition recovered the title from the briefing audio.

The 195 focused model-provider, conversation, speech, approval and review tests passed. Evidence and runners are
under `%LOCALAPPDATA%\OpenAgency\voice\gpu-companion-latency-20261212`,
`%LOCALAPPDATA%\OpenAgency\voice\gpu-mixed-ollama-comparison-20261212`, and
`%LOCALAPPDATA%\OpenAgency\voice\gpu-delegated-ollama-comparison-20261212`. The injected-failure replay is under
`%LOCALAPPDATA%\OpenAgency\voice\cuda-fallback-resume-20261212`.

## Manual voice interruption in the paired companion, 2026-12-12

The Pixel 7 Chromium fixture paired over the private HTTPS gateway and submitted synthetic microphone audio
through the browser WebSocket. Local Faster Whisper transcribed each recording, local `qwen3.5:9b` supplied the
answers, and eSpeak rendered the audio. The workstation’s Ollama runner recovered from a CUDA error on CPU.

While a scores-file approval was pending, **Speak Stop** used the accepted recording’s turn ID. An ordinary
question received a prompt to say Stop and left the original review pending. Opening the microphone during
approval playback cut the audio. The next recording said “Stop, then” and requested the Oak team’s total.
The old review closed, the correction received its own review, and the original command never ran. The only
tool receipt belonged to the corrected turn. The source file hash stayed the same, and local speech readback
confirmed **18 points for Oak**.

In a fresh conversation, the companion started playing a finished answer that counted to thirty. **Record**
cut that audio. “Stop. Say just the number one” kept the original turn as its Stop target and opened a separate
correction. The new reply was “One,” and independent readback recovered `1` from the returned WAV. The browser
reported no page errors. The 54 conversation, Stop, voice-dispatch, and speech tests passed.

The repeatable runner, receipts, and WAVs are under
`%LOCALAPPDATA%\OpenAgency\voice\manual-voice-interruption-20261212`. A separate run repeated local wake,
hands-free follow-up, spoken Stop, and microphone release on the updated code. Its evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\hands-free-after-manual-stop-20261212`. Both trials used a simulated phone
viewport and synthetic audio. Testing with the owner’s microphone, speakers, and glasses remains part of acceptance.

## Recovering recorded voice after a backend restart, 2026-12-12

The isolated API used a real PostgreSQL database, Faster Whisper, and local Ollama. A fault fixture
stopped dispatch after two transcripts had been accepted and saved. The test terminated the backend process
with both recordings still queued and verified that Ollama had received zero requests.

A replacement process received six concurrent retries of the first recording. Every retry returned the same
transcript and receipt. Ollama ran once and Agency saved one assistant reply. A second replacement process
ran ordinary startup recovery, picked up the other recording without a resend, and produced its single
reply. Offline readback confirmed both WAVs said “yellow pineapple.” Later replays retained the same
transcript IDs and started no additional model requests.

The durable claim marks where automatic recovery ends. A worker can do model or tool work after claiming a
recording, so retries keep that turn's receipt and history. The restart trial also checked that conversation
audit records remain available to chat while workflow recovery runs. The broad regression run passed 144
tests. A final 22-test run covered voice dispatch, conversation APIs, and stale execution repair. The installed
backend reached healthy status and passed its post-restart queue check. Evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\restart-dispatch-20261212\confirmed-restart`.

## Editing a voice request after a worker restart, 2026-12-12

An isolated Windows browser submitted a recorded scratch-file request through the authenticated Assistant.
The backend persisted the transcript in PostgreSQL and claimed it. A fixture held the real Ollama response
before Agency could save the result or open a tool review. The browser closed and the test killed and
restarted that backend. The same account reopened the conversation from history. The browser clock was
advanced to reach the pending-turn recovery controls.

**Stop and edit transcript** persisted a Stop for the exact voice turn, released the reopened microphone,
and restored its transcript as an unsent draft. The audit recorded no automatic resend. The test edited the
draft to ask for the Oak team only and explicitly selected Send. That new turn opened one review and ran the
approved scratch-file read once. Ollama returned **18 points for Oak**. The audit confirmed a single audio
upload, a single typed submission, one approved read, and no browser or HTTP errors.

All 52 frontend conversation tests passed, with TypeScript and targeted lint checks. Evidence and screenshots
are under `%LOCALAPPDATA%\OpenAgency\voice\claimed-turn-recovery-20261212\confirmed\open-claimed-voice`.
The microphone input was synthetic.

## Recorded voice in Assistant chat on Windows, 2026-12-08

- In two fresh Playwright Chromium sessions, an authenticated Assistant chat recorded a synthetic microphone stream with
  the browser's MediaRecorder, posted a WebM file to the isolated Windows backend, displayed the transcript and
  the real CPU-only `llama3.2:3b` reply, and started a 2.06-second WAV with the browser's Web Audio API. Stop ended
  playback and Play reply started it again. Muting exposed the Unmute control. Captures at 1280 × 900 and 390 × 844
  showed the chat and voice controls.
- Playwright's Windows fake microphone device returned `NotSupportedError`. The repeatable fixture provided
  a speech waveform as a browser MediaStream. The trial used the normal recording, authenticated upload, transcription,
  model, event stream and playback code from that point onwards. Browser page errors and framework overlays were absent.
  The Next.js dev server emitted a stylesheet preload warning.
- A silent WAV attachment received HTTP 422 and displayed feedback. Simulated permission denial showed the microphone
  error. Submitting text afterwards used the conversation ID established by the voice request.
- An injected HTTP 503 from the playback endpoint left the transcript and reply visible. Selecting Play reply retried
  the normal endpoint and started browser audio.
- The 4,096-token CPU profile produced a context alert and included the word “assistant” before the expected reply.
  Keep model selection and response quality in acceptance. The focused frontend conversation suite passed 50 tests.

## Hands-free voice in Assistant chat on Windows, 2026-12-08

- Playwright supplied synthetic microphone audio to the actual browser AudioWorklet in authenticated Assistant chat.
  Initial silence produced zero uploads. Two utterances each produced one WAV upload. Windows Speech Recognition
  transcribed both, and CPU-only Ollama `llama3.2:3b` with an 8,192-token context produced a spoken reply for each
  in the same conversation.
- Injecting the correction interrupted the first reply in about 0.54 seconds, including 0.18 seconds of leading
  silence in the fixture. The next response used the correction. Input injection to playback took 25.9 seconds
  for the first request and 5.8 seconds for the correction in that run. Ending live voice stopped playback and
  released the browser's input track. The session controls were visible at 1280 × 900 and 390 × 844.
- A separate browser run asked Ollama to count to 100 and then said “Stop” while the turn was active. The response
  identified the original turn, history showed both the Stop marker and a cancelled assistant turn, and the browser
  played the acknowledgment. A focused API test also checked a phrase beginning with “stop” that was not a stop
  command and rejected a Stop target from a different conversation.
- Recognition and echo handling still need the owner's microphone and speakers. This trial did not measure a
  voice-driven tool result or resend an utterance over a disconnected transport.

## Voice upload recovery on Windows, 2026-12-08

- An authenticated Playwright Chromium session submitted synthetic microphone audio to Windows speech recognition
  and CPU-only local Ollama `llama3.2:3b`. The fixture discarded the first two upload responses after the backend
  accepted them. The automatic retry and the subsequent Retry recording action sent the same recording ID. All
  three requests returned the same transcript ID. The saved conversation contained one user turn and one assistant
  reply, Ollama received one model request, and the browser started the spoken reply once.
- In a separate live session the first response to spoken Stop was discarded. The automatic retry returned the
  same acknowledgment for the same active turn, and history contained one Stop marker and a cancelled turn.
- Concurrent API requests also shared a turn, and changing the Stop target under the same recording ID returned
  HTTP 409. Eight concurrent claims against a disposable PostgreSQL 17 database accepted one persistent message.
  The automated regression also checked the SQL repository with SQLite. The 27 focused backend and 51 frontend
  tests passed.

The browser keeps the retry audio for the current chat session. These checks used synthetic speech. A later
[restart trial](#recovering-recorded-voice-after-a-backend-restart-2026-12-12) verified recovery after transcript
persistence and before a worker claims the request.

## Voice input and playback recovery on Windows, 2026-12-08

- An authenticated Chromium fixture used native Windows recognition and synthesis and CPU-only Ollama `qwen3.5:9b`.
  Both microphone controls handled injected permission denial and left the composer available. A simulated disconnect
  ended a recording and discarded its unfinished audio. Quiet live input made zero upload requests. The Windows
  recognition path rejected the corrupt attachment, silent attachment, and steady-tone live recording before any
  transcript appeared. Three more captured tone clips were rejected, and three captured speech clips transcribed.
- An unavailable Windows recognition language produced `503`. The browser kept the recording and retried it with
  the same recording ID once recognition was available. A synthesis fault and an injected unreadable WAV each left
  the saved text reply visible. Play reply fetched that same message again and started playback of a 7.98-second WAV.
  The previously typed draft went through the normal text conversation path and Ollama correctly answered `24`
  when asked which of two numbers was greater. The audit recorded exactly two model requests in the session,
  one per accepted voice or text input.
- Windows dictation gave a low-confidence word match to a test tone before the change, and a live repeat produced
  another spurious match. The Windows input path now rejects sustained near-pure tones and whole utterances with a
  recognition segment below the initial confidence floor of 0.35. The clear fixture, correction, and Stop clips
  still transcribed. The floor was checked with synthetic clips and needs validation with the owner's voice.

The 31 backend and 55 frontend tests passed. The browser used synthetic microphone input and Web Audio playback
instrumentation. Physical microphone behavior and audible output on the owner's device remain acceptance items.

## Voice-driven terminal and browser work on Windows, 2026-12-08

The authenticated recorded-turn API ran both requests using native Windows transcription and CPU-only Ollama
`qwen3.5:9b` with a 12,288-token context. Each model request had two tool functions. Both trials used isolated
conversation state and the owner's daily model configuration was outside the fixture.

| Request | Execution evidence | Time from upload to verified text | Synthesized reply |
| --- | --- | --- | --- |
| Add points in the active scratch spreadsheet | The model proposed a read-only PowerShell pipeline. After the fixture owner approved it, PowerShell read `scores.csv`, exited zero, and printed `44`. A second model call returned the verified total. | 88.00 s including review wait | 4.60 s |
| Read the title at example.com | The model used `agency_capability` to find and call the managed browser. Patchright returned the title `Example Domain`, extracted 911 text characters, and left no retained session. The third model call reported the title. | 70.82 s | 4.26 s |

Windows transcription partially misheard the end of the points request. The fixed fixture context identified the active
file and the requested operation was recoverable from the rest of the transcript. These runs established the same
authorized audio input, tool approvals, verified results, and local reply synthesis. Real-room speech and trial latency
on the daily model remain acceptance items.

In a separate live Assistant chat repeat, the browser started a 7.34-second review announcement. The fixture owner
approved the reviewed `Import-Csv` and `Measure-Object` command in chat. The stored receipt showed exit zero and
`44.00`, and the browser started a 5.63-second reply with the total. The announcements started about 55.4 and
88.6 seconds after the synthetic clip started. The reviewer left an earlier proposal pending because it omitted the
shell mode and would have skipped the named rows. The passing browser fixture added a PowerShell calculation hint to
the trial profile. Unguided recovery from a bad proposal remains pending.

Verification covered 51 focused frontend tests and 115 backend tests, with eight platform skips.

## Spoken progress for long turns on Windows, 2026-12-08

- The authenticated Chromium fixture used a synthetic live microphone, Windows speech recognition and synthesis,
  and CPU-only local Ollama `qwen3.5:9b`. Chat started the acknowledgement roughly 4.7 seconds after the audio
  upload was accepted. It then spoke the review for a read-only PowerShell tally on the fixture `scores.csv`.
  After approval, the next spoken update played during the detached Ollama continuation. The final reply started
  roughly 36.1 seconds after upload, after the stored PowerShell receipt showed exit `0` and stdout `44`.
- The recording attachment produced the same four announcements in a fresh chat. Playback started at about 4.7
  seconds and the final reply started at about 71.6 seconds after upload, including the fixture review wait.
  The terminal receipt showed exit `0` and stdout `44.00`. A slower pre-review run also played one waiting update
  while the model was still preparing the proposal.
  Updates used the local speech endpoint and neither opened another model turn nor added transcript messages.
  Playwright measured actual Web Audio source starts. The fixture used software audio capture and output.
- The queue regression held a disposable worker at the real queue boundary. The accepted receipt said “Queued,”
  and the linked terminal message said “completed” only after the stored execution completed. The browser regression
  verified that a queue receipt replaces an in-flight progress prompt, an unrelated turn stays silent, and the scoped
  completion speaks once. The tests also preserve the open chat turn when the model is still handling a workflow it
  launched as a tool call.

The 121 conversation and turn-control tests, the focused approval-continuation suite, and 53 frontend tests passed.

The daily hardware trial still needs the owner's input and output devices. The browser now also covers
[outcome playback after a later voice turn and after reopening](#late-workflow-outcome-playback-on-windows-2026-12-12).

## Late workflow outcome playback on Windows, 2026-12-12

In an authenticated Chromium fixture using the installed runtime images, browser-fed audio passed through local
Faster Whisper `small.en`. Local Ollama `qwen3.5:9b` selected `agency.workflow.run` through `agency_capability`
for “Run the daily report workflow.” After approval, the native worker paused at the queue boundary until
Assistant had played the separate Ollama reply “Yellow pineapple.” The worker then ran the saved task and
returned `{ "rows_checked": 6 }`.

Assistant played the outcome once and kept the terminal message attached to the original voice turn and run.
In a fresh signed-in browser opened through conversation history, the saved outcome stayed silent until
**Play outcome** was selected. Both plays used message `8ae04446-cf82-4458-9437-be74a6172a69` for run
`f73d6fe4-b9f9-4662-b105-8b9aff1c83b3`. The reopened chat still had one launch and one outcome message.
The fixture recorded two voice uploads and three Ollama generations across the whole trial.

Web Audio played both outcome WAVs through to the end. Offline readback of local eSpeak NG output returned
“Workflow daily report completed” for both and “yellow pineapple” for the newer reply. The queued message had
the stored `queued` status and played audio for the same workflow, with “queued” mistranscribed as “cube” on
offline readback. The card retains the full structured execution result.

The conversation UI tests also cover a completion that arrives during playback of the newer reply, a duplicate
completion event, and manual replay after a later typed request. On the Windows test host, the browser runner,
captured WAVs, and receipts are under `%LOCALAPPDATA%\OpenAgency\voice\workflow-outcome-voice-20261212`.

## Scoped Main Agent workflow briefing on Windows, 2026-12-08

The native runtime completed isolated execution `dd200d74-fab2-4283-8894-ab3793fb6656` under its saved synthetic
owner. The first node invoked the configured Main Agent's saved identity with a workflow-local snapshot granting
only `agency.browser.open` and structured input containing a URL and briefing purpose. CPU-only Ollama
`qwen3.5:9b` used that single granted tool. Patchright returned `Example Domain`, the final URL, and no retained
session. The first node returned the title and evidence URL in the task's output schema.

The second node received the first node's structured result as a task dependency. Its tool list was empty and it
returned `Checked title: Example Domain` with the same evidence URL in the final workflow output. There were
three model calls and one completed browser-tool receipt. This trial used an isolated manual execution and
fixed workflow snapshot.

## Main Agent delegation failure, retry, and Stop on Windows, 2026-12-08

The isolated native runs used CPU-only local Ollama `qwen3.5:9b`, an owner identity, and the configured Main Agent
snapshot with `agency.command.run` as its sole grant. A separate graph node rendered a Windows TTS receipt in
fixture storage before delegation. Each approval, retry, and Stop went through the execution API.

| Scenario | Observed result |
| --- | --- |
| Rejected command review | Execution `98654fb8-d3bc-46e1-befb-527d2768986b` failed. The recovery node carried forward the reviewer's reason and the child task recorded no completed PowerShell call. |
| Missing dependency and retry | Execution `7d003eeb-b4ef-4d7c-9474-585ef4edcefe` recorded PowerShell exit `1` for the missing `dependency.txt`. The recovery node named the file. After supplying the file, a task retry completed under `4ce9dda8-93ae-4b72-91af-7d460459412f`, passed the verified file contents to the success node, kept the exact original WAV receipt, and ran no second voice generation. The earlier failure branch remained in the original audit. |
| Stop while delegated approval was pending | The owner's Stop cancelled parent `229c8fd0-6dba-4c48-a63e-3ac5914a9668`, child `9828defa-e9f7-5046-9317-b3c0b22975bd`, and the parent's saved child wait. Reconciliation left them stopped. The earlier WAV remained on disk, the proposed command never completed, and a late approval returned HTTP `404`. A different owner also received `404` when attempting to Stop the parent. |
| Stop during an active delegated command | The fixture confirmed PowerShell had started by reading its process marker before stopping parent `e4cc238f-4699-42ad-b403-8fad915c1f43`. Child `06c23975-15a5-5887-895a-b924608d2eae` and the parent remained cancelled. The process exited, the pre-Stop WAV and start marker remained, and the later marker was absent after the command's 18-second delay elapsed. |

The first trial found that the task retry API returned `404` for a failed `agent` node and that a late approval could
still return success for a cancelled child. The execution service now uses the saved node failure, the retry applies
saved results only to reached branches, and Stop closes pending approval records before an approval can wake the
execution again. A controlled race verified Stop between an accepted approval and dispatch. The active shell trial
also exposed a late cleanup error that overwrote the child's saved cancellation. Shell Stop now propagates a native
cancellation, and the workflow worker preserves the saved Stop while handling late errors.
The final regression run passed 147 tests, with eight Linux-only process tests skipped on Windows. The separate
active-command trial above exercised Windows process cleanup directly.

## Scheduled Main Agent spoken briefing on Windows, 2026-12-08

Two overlapping scheduler ticks produced one execution, `b0182648-1bd8-4e93-8c1c-fa0f6bf7c174`. An additional
tick produced no execution, the saved schedule pointed to the first execution, and a different user could
neither see nor fire the schedule. The schedule was created through the owner-scoped service with a linked goal,
so the native execution ran under the fixture owner. The fixture disabled the schedule after the run.

The scoped Main Agent used only the browser grant and returned the verified page title and URL. The downstream
agent used only the voice generation grant. Agency recorded one successful Patchright call and one
`system_tts` generation, published a valid 3.11-second PCM WAV to local storage, and returned its actual URI
with the verified title and source URL. The final workflow output URI matched the tool receipt and the file was
present on disk.

An earlier attempt timed out while a separate Ollama run was competing for CPU. A serial attempt completed
the text briefing but claimed an audio filename without a generation receipt. The passing schedule required both
the browser's `ok` result and the voice tool's `generated` result. Native tasks now give models one correction
when all required tools are equipped and the task has made no tool attempt. A scripted regression verifies that
an early answer without a receipt is corrected before the task completes.

Verification passed 84 scheduler, browser, delegation, and conversation tests and 68 native runtime and
architecture tests. Joint live trials for rejected review, missing dependencies, and cancellation of delegated
work remain acceptance items.

## Multi-page research and browser recovery on Windows, 2026-12-08

An isolated Windows main-agent conversation asked CPU-only Ollama `qwen3.5:9b` to follow the “Learn more” link
from example.com, verify the destination title, and explain the purpose of the reserved domains. Only two model
tool functions were advertised. A fixture injected HTTP 503 on the first disposable browser read.

- The first attempt recovered from the 503 and verified both pages. Its final model request timed out while a
  separate Ollama workflow trial was also running.
- The serial repeat used the updated browser result format. The failed read was stored as a failed tool call
  with HTTP 503 and a retry hint. The model retried the same authorized read, found the link, opened the destination,
  and verified `Example Domains` at IANA. The two successful results left no retained browser session.
- The final reply identified the destination URL and explained that the example domains are reserved for
  documentation. All five model requests used the consolidated surface. The final model request evaluated 7,558
  prompt tokens by Ollama's count. The full trial took 141.61 seconds from typed submission to the verified reply.
  The reply also synthesized into a valid WAV. [IANA Example Domains](https://www.iana.org/help/example-domains)

Successful browser prompt excerpts omit duplicate extraction text and runtime diagnostics. The complete tool results
remain in the conversation and execution records. The serial rerun also gave each model request a longer fixture
timeout, so the trial does not isolate the performance effect of prompt compaction.

## Terminal repair and calendar export on Windows, 2026-12-08

CPU-only local Ollama `qwen3.5:9b` was given `run_command` and `agency_capability` in isolated, freshly created Main
Agent chats. The fixture calendar contained a Logistics Handoff at `07:30Z` on December 10, 2026, in the Library
Seminar Room, plus an unrelated event. The task used a read-only export in a scratch directory. [iCalendar format](https://www.rfc-editor.org/rfc/rfc5545.html)

- An injected malformed command used a JSON list where the terminal schema required a string. A fixture replay of
  the old resolver created a pending review. With validation in place, chat saved the validation error with
  `approval_created: false`. In execution thread `b3df76b7-74fd-49b6-ac49-58a892c0121d`, Ollama repaired the call,
  proposed exactly one PowerShell read, and returned **15:30 Singapore time, Library Seminar Room** from the exit-zero
  receipt. The source hash stayed the same and local speech synthesis returned a WAV.
- A fresh typed run, `310d952f-c2bd-4ea2-b879-3ba1e8d61520`, checked the optional `icaltool` program through
  PowerShell without finding it. `Get-Content` then returned the calendar with exit `0`. Ollama reported
  **15:30 Singapore time, Library Seminar Room** in three model requests and the source hash stayed the same.
- An early spoken attempt reached PowerShell through the normal voice turn. The `Get-Command` check for the optional
  `icaltool` program exited `1`. Ollama switched to `Get-Content` and selected the correct event from the file. It gave
  the correct `07:30 UTC` but omitted the Singapore time. Windows transcribed the spoken “where and when” as “where
  and what,” which reduced the time cue in that trial.
- In a second spoken trial, Ollama filtered the export by the word `Singapore`. PowerShell returned no matches and
  Ollama incorrectly reported that the event was absent. A controlled repeat reproduced the empty result with an
  injected command. Ollama changed the filter to the event title and found the room, then repeatedly increased the
  number of trailing lines while missing the `DTSTART` line above the title. The fixture withheld review of the
  final redundant command. The terminal description now directs the model to read small files in a bounded command
  and widen an incomplete filter on both sides of a match.
- With the revised description, Windows speech recognition preserved the time-zone instruction. The first reply
  acknowledged the absent utility and promised to read the export, then ended. A spoken follow-up triggered the
  injected empty filter. Ollama acknowledged the missing evidence and again ended with a promise to read the file.
  Neither response contained a verified time or room. The spoken recovery remains open because the terminal step
  was described in the reply without a corresponding call or review request.
- In conversation `0e4a084d-46b7-4467-96b7-0d091030c14f`, the first approved read of `workshop-update.ics`
  exited `1` with a missing-file diagnostic. Agency named the exact prerequisite. After the export arrived, a
  follow-up in the same chat produced an exit-zero read and reported the updated **17:15 Singapore time, River
  Meeting Room** from the new file. The final response synthesized locally.

The terminal function now describes the backend's shell default and gives a useful error when a requested shell is
unavailable. Ollama's adapter preserves malformed argument shapes for validation, and assigns distinct receipt IDs
when the provider omits an ID. The focused run passed 161 tests. Eight Linux-only process tests were skipped on Windows.

## Spoken calendar recovery after an empty terminal check, 2026-12-08

An isolated Windows chat used a synthetic recording processed by local Windows speech recognition and CPU-only
Ollama `qwen3.5:9b`. The fixture replayed the earlier premature draft after each of two terminal receipts from real
PowerShell execution. The approved `Get-Command icaltool` check exited `1`. The next approved read deliberately filtered
by `Singapore` and exited `0` with empty output. In both cases, the new continuation gave Ollama one opportunity to
act on the read its draft had described. The fixture injected the empty filtering command and both drafts. Ollama
generated the subsequent tool calls and final answer in conversation `73c9f5f8-e8d6-4a1d-87d6-5dac6e1e1b52`.

The third reviewed command, `Get-Content workshop.ics`, returned the full calendar with exit `0` and the exact
`DTSTART:20261210T073000Z` line. Ollama returned **15:30 Singapore time, Library Seminar Room** in the same spoken
turn. The file hash was unchanged and local speech synthesis produced a 34.42-second reply WAV. The recorded turn
took 74.70 seconds including recognition, model calls, and reviews in this CPU-only fixture. The timing stops before
synthesis and playback.

A fresh chat, `c19ff859-e061-4931-a6a9-65b143680224`, accepted the same recording with ordinary model responses and
normal terminal calls. Ollama moved from the absent utility to one full file read and gave the same answer with two
approved commands and no follow-up utterance. The recorded turn took 53.90 seconds before synthesis. The saved reply's
speech endpoint returned a 39.01-second WAV. Both trials used a synthetic recording and fixture approvals on Windows.

The focused suite passed 164 tests and skipped eight Linux-only process tests on Windows. It covered both terminal
recovery branches, separate review for each command, and an explicit incomplete result when the model still only
described a read after its recovery attempt.

## Local Ollama profile comparison on Windows, 2026-12-08

The recorded acceptance inputs cover a scratch CSV total, a correction in the same chat that totals only team Oak,
and a managed read of `https://example.com/` in a fresh chat. The fixture owner reviewed the terminal commands.
Windows speech recognition and synthesis were local. The calculation expected 44 overall and 18 for Oak. Runs used
the same WAV files and 12,288-token context, with thinking disabled. The web trial used a disposable Patchright runtime.

A basic probe of `qwen3.5:9b` at 4,096 tokens returned HTTP 200 with automatic GPU, 12 GPU layers, and CPU. The
12,288-token GPU chat before the change reached both terminal approvals, then Ollama returned HTTP 500 with a CUDA
illegal-instruction error during the follow-ups. The public web turn on that profile still passed in 10.47 seconds.
The pre-change behavior shows why a successful startup response alone is insufficient to qualify a daily profile.

In the repeat after adding the CPU retry, local Ollama returned a CUDA error and the adapter retried the same model
request on CPU. The model proposed one file read. The exit-zero receipt showed all four rows, the answer gave 44,
and the speech endpoint returned a WAV. The browser turn also verified the title. The correction still failed
acceptance. It reported Oak's 18 points in a breakdown and incorrectly designated the all-team sum of 44 as the
corrected total, even though Windows transcribed the Oak-only instruction. That turn counts as a failure.

CPU-only `qwen3.5:9b` verified 44 in 33.49 seconds and the public page title in 78.03 seconds. Its correction
answered 7 after its PowerShell script overwrote the first Oak row. `gemma4:e4b` verified 44 in 13.78 seconds and
18 in 71.88 seconds. The second Gemma turn approved a command that filtered the CSV for Oak and returned 18.
Ollama then hit a CUDA error while generating the answer. The CPU retry used that saved receipt and gave the
correct spoken result with one approval for the corrected read.

Gemma discovered the managed browser operation but reached its tool-round limit without calling it. Windows had
transcribed “example dot com” as “example.Colin.” Qwen recovered the intended URL from the fixture context with the
same recording. The comparison still needs a profile that passes all three scenarios before selecting the daily model.

A targeted Qwen repeat tested extra guidance about corrections and format-aware terminal reads. It verified 44 on
the first request, then included Oak's 18 in the correction alongside the all-team total and asked whether to change
the file. The recording asked for an Oak-only calculation. The guidance was removed after the failed repeat. Ollama
reported 4,159 evaluated input tokens for the first model call and 4,507 for the start of the correction with the
trial wording in place. That gives a baseline for examining how much setup material an ordinary turn receives.

The focused suite passed 166 tests. Eight Linux-only process tests were skipped on Windows. The adapter regression
verified that a CPU retry keeps the original endpoint, model, tool schemas, and approved-read receipt and uses the
time remaining in the same request budget.

## CUDA and CPU comparison for the local voice profile, 2026-12-08

The Windows workstation reported an RTX 5090 Laptop GPU and Ollama 0.40.16. An isolated loopback runner used the
installed `qwen3.5:9b` at 12,288 context tokens. The same three requests selected a PowerShell read, used its
receipt to return 44, and applied an Oak-only correction to return 18. Automatic CUDA took 5.72 seconds across
the requests with 5,632 MiB of reported VRAM. CPU took 111.44 seconds. Smaller CUDA batches and a separate trial
with Flash Attention disabled also passed the direct requests. These probes did not execute terminal commands.

The first recorded-turn comparison exposed a harness gap on both runners. Ollama returned the correct corrected
subtotal from prior context and skipped the explicitly requested reread. The GPU run also tried a browser action
outside its available catalog. The harness now requests a fresh reviewed read for an explicit spoken reread and
identifies the managed URL opening operation when it is granted. The subsequent trials used the same recorded
inputs, a reviewed scratch CSV, a disposable managed browser, and scoped workflow delegation. The acceleration
trials disabled the adapter's CPU retry so a passing case confirmed the measured runner.

Both CUDA repetitions and the CPU comparison passed after the harness changes. The delegated briefing kept the
title and evidence URL, and the local vision adapter identified the orange cat from the fixture photograph. The
recorded-turn times run from upload start to verified text. Local reply synthesis took less than 0.03 seconds.

| Journey | CPU | Automatic CUDA, first / repeat |
| --- | ---: | ---: |
| Recorded total after reviewed read | 38.14 s | 6.30 / 8.69 s |
| Recorded correction after fresh reviewed read | 28.84 s | 1.64 / 1.66 s |
| Recorded managed page title | 43.97 s | 5.13 / 5.17 s |
| Scoped workflow briefing | 76.15 s | 5.36 / 5.17 s |
| Local image analysis | 66.52 s | 2.53 / 2.58 s |

The replay scripts, provider timing, scoped receipts, and WAVs are under
`%LOCALAPPDATA%\OpenAgency\voice\ollama-runner-uat`.

The workstation's regular Ollama server on port 11434 passed the same five checks and reported GPU memory
on all eleven model calls. Agency activated `local-voice-ollama-qwen35-9b-cuda` for the main agent and its
default workflow. The cloned profile keeps the model, context, and timeout, uses automatic GPU selection, and
retains the existing CUDA-error CPU retry for eligible text requests. The CPU-only profile
`local-voice-ollama-qwen35-9b` remains saved. The active-profile smoke check reported 5,632 MiB of GPU memory
and the 12,288-token context. All 190 focused tests passed.

## Live voice runner stability on Windows, 2026-12-08

An isolated Assistant session used browser-fed WAV recordings, the local Faster Whisper `base.en` recognizer,
local eSpeak synthesis, and the Windows Ollama host. The test read a disposable `scores.csv` through the normal
`agency.command.run` review in the container. The two spoken requests asked for the total and then for a fresh
Oak-only subtotal. Each verified result had one distinct approval and one successful command receipt scoped to
its turn. The test also checked browser playback and microphone track release at the end of the session.

Repeated live turns exposed an intermittent CUDA illegal-instruction error that the earlier recorded trials had
missed. It appeared after a reviewed read on the regular runner, during the next tool proposal with a batch of
128, and during the next tool proposal on an isolated runner with flash attention and context checkpoints
disabled. The last trial used the production adapter's CPU retry and completed both reviewed reads with the
expected 44 and 18. The smaller batch and the runner switches did not resolve the CUDA error on this workstation.
The switch trial was informed by a report involving another Qwen model and device.
[Ollama issue on CUDA and context checkpoints](https://github.com/ollama/ollama/issues/17434)

| Browser-fed request | First playback from end of speech | Verified result from end of speech | Verified result after approval |
| --- | ---: | ---: | ---: |
| All teams, cold GPU load | 6.71 s | 14.81 s | 1.79 s |
| Oak only, CUDA error and CPU retry | 5.69 s | 67.39 s | 24.30 s |

The first playback in both rows was a progress acknowledgment. The test allowed 5.10 and 6.10 seconds for the
spoken review before clicking Approve. Faster Whisper read the browser's saved final WAVs back as 44 and Oak 18.
In a separate warm trial on the regular runner, the all-teams review began playing in 2.65 seconds and the
verified result arrived in 9.75 seconds. Its subsequent correction reached a successful CPU model response,
but the test's GPU-only assertion prevented the harness from using that response. The completed retry trial
records runner placement separately from the model response.

The CPU-only replay handed Ollama four correct rows and received a spoken total of 45. The row counts in its
answer still summed to 44. Agency now calculates an explicit whole-column sum directly from the complete
CSV or TSV returned by a reviewed terminal read. The calculator checks for an unambiguous column and scope.
The regression supplies the incorrect model draft and verifies that the conversation saves 44 after one read.
The browser rerun returned 44 in 32.59 seconds from the end of speech, including 6.09 seconds for review.
It reached the verified total 0.35 seconds after approval, with no second model request for the arithmetic.
The same session verified a fresh Oak subtotal of 18 in 40.61 seconds. The first audible progress started
at 6.82 and 5.78 seconds for the two requests. Both replies played in the browser and the microphone track
closed when the session ended. The final WAV readback retained both requested totals and misheard one word
in the optional Oak breakdown. The browser recorded zero console or HTTP errors. All 148 focused backend
tests passed.

The deployed Main Agent and its default workflow were restored to `local-voice-ollama-qwen35-9b`, the CPU-only
profile. The automatic GPU profile remains saved for comparison. The local fixtures, browser measurements,
WAV readbacks, and runner logs are under `%LOCALAPPDATA%\OpenAgency\voice\gpu-live-voice-uat`. The timing starts
at the last voiced portion of each input WAV and ends at browser playback or a verified result from the API.
Physical microphone and speaker acceptance remains open.

## Live voice CPU fallback after a reviewed read, 2026-12-08

An isolated Windows Ollama service ran the saved accelerated Gemma profile, `local-voice-ollama-gemma4-e4b-gpu`,
at 12,288 context tokens. A single live Assistant session used synthetic microphone input and a disposable
workshop reminder. The cold turn requested the marker color. Its command proposal loaded Gemma on CUDA and
the approved `cat reminder.txt` returned the full source. The warm turn requested the room and received a fresh
approval for the same file. The second proposal reused the loaded GPU runner.

After the room turn's successful terminal receipt, the fixture supplied one CUDA HTTP 500 response to the normal
Ollama adapter. It verified the CPU retry's complete request matched the failed request except for `num_gpu=0`.
Real Ollama reported zero GPU bytes for the retry, returned **Maple Room**, and proposed no further tool call.
The browser and audit log recorded one approval and one terminal execution per turn. The slow retry produced
a spoken waiting update. Both final WAVs played, and local Faster Whisper read back **purple marker** and
**Maple Room**. The live session closed the microphone track when it ended.

From end of speech, the cold reply reached verified text in 13.7 seconds and the fault-and-retry reply took
20.6 seconds. The CPU continuation reached verified text 12.4 seconds after approval, including the runner reload.
This run controls when the failure occurs. The earlier runner and delegated-workflow trials record natural CUDA
failures. The local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\voice-receipt-fallback-uat\controlled-cold-warm`.

## Reviewed named subtotals in live voice, 2026-12-08

An explicit request for one group can use the same complete, approved delimited-file receipt as a whole-column
total. Agency matches the exact stored label and adds the selected rows. For a file with multiple possible
grouping columns, the request also identifies the grouping column. An ambiguous or missing label remains on
the existing evidence and clarification path. No file is read again merely to calculate the sum.

With the same Qwen CPU profile, local Faster Whisper, and eSpeak used in the earlier live test, the successful
repeat spoke **44** overall and **18** for Oak. It used one separately approved read per turn. The receipt and
verified answer were available 0.35 and 0.36 seconds after approval. The earlier Oak subtotal took 14.65 seconds
after approval while the model recalculated the verified rows. The repeat finished 20.51 and 22.31 seconds
after the last spoken input, including 6.22 and 5.06 seconds of review. Faster Whisper read the requested Oak
label and both results back from the actual reply WAVs. Browser console and HTTP errors were zero. All 149
focused backend tests passed, and the two subtotal tests passed again with the final spoken wording.

The receipts, browser run, speech readback, and test log are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-latency-uat`.

## Refreshed local Gemma trials on Windows, 2026-12-08

The installed `gemma4:e4b` accepted the photo request on CPU and GPU but replied that an image was missing.
Its manifest had one 9.6 GB model blob and no separate projector. The official registry copy staged in a
disposable Ollama model store had a 5.49 GB model blob and a 0.99 GB projector. With that copy, the same local
image request identified the orange cat in both isolated CUDA runs.
[Ollama vision issue and package workaround](https://github.com/ollama/ollama/issues/16532)

| Fixture | Qwen CPU | Refreshed Gemma CUDA, first / repeat |
| --- | ---: | ---: |
| Recorded all-teams total | 23.42 s | 6.78 / 6.55 s |
| Recorded Oak correction with fresh review | 17.99 s | 0.87 / 0.88 s |
| Recorded managed page title with receipt | 56.36 s | 1.75 / 1.81 s |
| Scoped workflow handoff | 80.68 s | 2.08 / 2.06 s |
| Local image analysis | 68.52 s | 0.69 / 0.68 s |

The recorded timings run from upload to saved text. A concurrent browser run shared the workstation during
part of the CPU measurement. Both refreshed Gemma runs returned the exact page title and HTTPS URL in
the delegated result and preserved the URL in the downstream briefing. The first briefing paraphrased the
title, which failed the exact-title check on the final deliverable. The repeat included it. The spoken
request for a bare host verified the title and the actual final URL from its managed browser receipt.

The browser-fed live trials started one conversation with a cold runner and another with the same model
warm. The cold total took 13.30 seconds from end of speech to verified text. Its first progress audio
started at 6.66 seconds. The other three turns began their spoken reviews in 2.13–2.21 seconds, and their
verified answers arrived in 8.47–8.61 seconds, including roughly six seconds for each review. All four
responses used one approved read per turn, played in the browser, and transcribed back with the correct
amount and scope. The browser recorded no console or HTTP errors in either run.

The workstation's regular Ollama server now offers the refreshed model under `gemma4:agency-e4b-20261208`.
Agency saved it as **Local Voice Gemma 4 E4B (GPU trial)** and verified image input through the deployed
Ollama adapter. The Main Agent and its default workflow continue to use the established Qwen CPU profile
for daily work. The trial reports, selected model digest, browser recordings, and readbacks are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-latency-uat`.

## Verified workflow briefing handoffs on Windows, 2026-12-08

The Gemma comparison exposed a downstream briefing that paraphrased a page title even though its delegated
Main Agent task had returned the exact title and URL. The native workflow can now declare that a briefing
contains the source title and that the structured title and URL equal the values from a successful dependency.
The constraints use that execution's output and the existing tool-free schema repair. Missing or ambiguous
evidence fails the task. [Workflow configuration](agent-harness.md#native-agent-nodes-and-trigger-routing-2026-10-07)

The installed Gemma GPU profile and the daily Qwen CPU profile each read `https://example.com/` through
Patchright, returned one scoped receipt, and completed with the exact title and URL in the final output.
Gemma needed the single tool-free repair on the public page. A second Gemma run used a disposable source
titled **Readiness (West) [Q4]**. The fixture substituted one downstream draft with an omitted literal title
and a wrong URL. Real Ollama repaired both against the saved receipt and made no second browser call.
All three validated briefings were rendered to local WAV files.

A bare title was too short for reliable local speech readback. In a second workflow trial, the briefing
used the same copied title in a full sentence. Faster Whisper then recognized **Example Domain** from
Qwen's reply and **Readiness West Q4** from Gemma's reply. The original punctuation and exact source
URLs remained in the validated workflow output. A cold Gemma run with the CPU retry deliberately disabled
reported a CUDA illegal instruction before opening the page. This is additional runner evidence for keeping
the established Qwen CPU profile as the daily default.

With the normal CPU retry enabled, a fresh Gemma run recovered from a real CUDA error before the browser
call and completed with one receipt. A separate controlled test returned one synthetic CUDA error on
the first model request after the real browser receipt. It verified that the CPU request retained the
identical tool transcript and changed only the runner option. Real Ollama completed the briefing and
the workflow still recorded only one browser call. The native backend was restarted and its health check
and exact-title constraint passed.

The native engine and workflow-builder suites passed 108 tests. The tool discovery and consolidation suite
passed 35 tests. The browser receipts, workflow results, repair traces, and WAVs are under
`%LOCALAPPDATA%\OpenAgency\voice\workflow-evidence-uat`.

## Daily-profile voice acceptance matrix on Windows, 2026-12-08

Two isolated passes on the Windows workstation used the saved daily profile, `local-voice-ollama-qwen35-9b`.
They called real local Ollama `qwen3.5:9b` with CPU inference, thinking disabled, a 12,288-token context, and
a 280-token reply budget. Faster Whisper `base.en` transcribed both recorded and live input. Local eSpeak
generated the replies and Faster Whisper read their WAVs back. The browser trial supplied synthetic microphone
input to the normal live chat and observed actual reply playback. The scratch agent's instructions supplied the
fixture paths and the optional utility name. Each terminal read used a fresh scoped review.

| Journey | Pass A | Pass B |
| --- | --- | --- |
| Recorded request | 44 points after one reviewed read | 53 points after one reviewed read |
| Live request and spoken correction | 44 points overall, 18 for Oak after a fresh read | 53 points overall, 24 for Oak after a fresh read |
| Unfamiliar calendar request | Missing optional utility, then a reviewed read and 10:20 Singapore time in Maple Room | Missing optional utility and missing export, then 17:45 Singapore time in Cedar Room after the file was supplied in the same chat |
| Workflow delegation | One Patchright receipt for `https://example.com/`, with **Example Domain** in the structured and spoken briefing | One Patchright receipt for a changed fixture page, with **Readiness (West) [Q4]** and its exact URL in the structured result and the title in the spoken briefing |

The first calendar run ended by saying it was reading the export after the utility check produced no output.
The continuation now prompts for the requested fallback through normal review. The next run read the correct
event but reported 14:20 Singapore time for `20261210T022000Z`. The spoken path now converts the exact UTC start
through the system time-zone database when a reviewed, complete calendar establishes a unique event and room.
Both replays used ordinary model responses, retained the approval and terminal receipts, and kept the calendar
file unchanged. The missing-source reply now spells the extension of the inline filename. Local speech readback
identified “workshop with the ICS extension” before the follow-up returned the verified time and room.
[Calendar format](https://www.rfc-editor.org/rfc/rfc5545.html)

Recorded totals reached a verified reply in about 10 seconds. With the scripted approval hold included, live final
playback began after about 16 seconds for the totals and 18 seconds for the corrections. The workflow runs completed
in 54.9 and 38.2 seconds. The fixture preserves the audio, readbacks, source hashes, model traces, and approval and
tool receipts in `acceptance-evidence.json` and the per-pass directories under
`%LOCALAPPDATA%\OpenAgency\voice\daily-voice-acceptance`. The owner's normal microphone, speakers, and approval
timing remain part of live user acceptance.

## Spoken workshop plan and linked notice on Windows, 2026-12-08

A fresh scratch Main Agent used the daily `qwen3.5:9b` CPU profile with a short, general instruction. Its only
model-facing functions were `run_command` and `agency_capability`. A synthetic recording asked for the changes
needed for tomorrow's workshop and limited local reads to the plan. The recording and agent instructions supplied
neither the file name nor the URL. The directory contained a Markdown plan and an unrelated text file. The organizer
notice came from an isolated HTTP fixture served to the managed Patchright runtime.

The first attempt filtered by guessed extensions and missed the plan. The next proposed a placeholder directory.
The terminal help now describes using the current working directory and listing it before filtering. An early
repeat proposed reading both files. The narrower recording made the authorized scope explicit, and the approval
fixture left the unrelated file unopened. In later drafts, Ollama promised to read the file or browse the notice
and ended the turn. Agency now uses the current reviewed terminal result to continue the relevant source read within
the turn budget. Each operation still goes through its ordinary review and capability checks.

The corrected run listed the directory, read the exact plan after review, and opened its observed URL through
Patchright. The notice changed the start to **2:15 p.m.**, moved the event to **Cedar Hall**, and asked for **photo
ID** in place of a printed ticket. The final answer retained headphones as an unchanged requirement. The spoken
renderer says equivalent adjacent 24-hour and 12-hour formats once so the listener hears a single start time.
The final repeat produced a verified reply in 42.5 seconds from upload. Its local WAV readback contained the
time once and included the location and check-in requirement. The evidence root is
`%LOCALAPPDATA%\OpenAgency\voice\unseeded-voice-uat`. It holds the voice input and model trace, with the
final WAV, transcript, and receipts in `explicit-scope-confirmed`.

## Terminal-first prompt comparison on Windows, 2026-12-08

The terminal-first Main Agent uses a short shared prompt and returns relevant setup guidance with capability
discovery. It restores guidance from the current turn's authorized receipt after review. The explicit tool catalogue
still uses the original full setup contract. The shared terminal-first text is 803 characters before saved agent
instructions, history, and tool definitions. The extracted full contract is byte-for-byte identical to the text it
replaced.

In isolated Windows trials, the same WAV files went through local speech recognition, the normal recorded-turn
endpoint, and CPU-only Ollama `qwen3.5:9b` at the same 12,288-token context. The comparison held the two model
functions constant and changed the initial prompt assembly. PowerShell verified the four CSV rows and both
runs returned 44. Ollama evaluated 4,107 tokens on the first call with the full prompt and 1,134 with the compact
prompt, a 72% reduction. After the read, the prompt dropped from 4,334 to 1,361 tokens. Time from upload to verified
text in these two runs was 67.92 and 39.10 seconds, respectively, including fixture reviews.

Both runs used capability discovery, made an actual managed Patchright read at `https://example.com/`, and returned
the verified title **Example Domain** and a local WAV. The browser request began at 4,109 tokens with the full prompt
and 1,130 with the compact prompt. The two runs took 78.51 and 69.78 seconds and used four and three model calls,
respectively. The original Oak-only recording produced flawed PowerShell proposals with both prompts, and the
fixture left both commands pending review.

A fresh compact chat repeated the first file read and used a new correction recording that asked for the subtotal
for team Oak. Windows transcribed the team selection as “14 local.” Ollama proposed a subtotal of the first three
rows. The fixture left the command pending. This repeat surfaced a separate speech-recognition error alongside the
incorrect PowerShell proposals from the original recording, whose transcript retained the team name.

In a separate chat, Qwen looked up `agency.workflow.run` and used its returned guidance to explain how to verify a
queued workflow using the execution ID and approval status. That turn evaluated 1,107 input tokens before discovery
and 1,429 after the operation details arrived. The lookup fixture generated no workflow run.

The native workflow repeat completed as `538cce13-c0be-46db-baa9-d425a4a7b31a`. Its Main Agent node received one
browser tool and returned `Example Domain` with `https://example.com/` from one completed browser receipt. The
downstream node received the title and evidence URL, had no tools, and returned both in its final briefing.

The focused suite passed 268 conversation, routing, tool, provider, and native workflow tests. It checked that the
initial terminal-first prompt carries saved agent instructions, discovery returns guidance for visible operations, and
a reviewed operation can restore its guidance in the continuation.

## Offline recorded speech comparison on Windows and Docker, 2026-12-08

The same synthetic recordings went through Windows System.Speech and two local Faster Whisper models. Windows
recognized the first Oak correction correctly and rendered “for team Oak” as “14 local” in the second. Both results
had the same confidence, about 0.717. Windows also changed the spoken URL to “example.Colin.” A fresh native import
of CTranslate2 in the existing test environment was blocked by Windows Application Control with error 4551.

Faster Whisper ran on CPU in a Linux container with networking disabled. The fixture downloaded and verified the
model files before running transcription. Systran `base.en` at revision `3d3d5dee26484f91867d81cb899cfcf72b96be6c`
used beam size five to preserve **Team Oak** in both corrections and **example.com** in the web request. With beam
size one, its first Oak correction became “T-Moke.” The larger `small.en` model at revision
`d1d751a5f8271d482d14ca55d9e2deeebbae577f` still misheard the team in one recording at beam size five.
[Base English model](https://huggingface.co/Systran/faster-whisper-base.en) · [Small English model](https://huggingface.co/Systran/faster-whisper-small.en)

The `base.en` beam-size-five inference took about 0.28 to 0.35 seconds per spoken clip after model load in this
fixture. It kept “Stop” and produced no transcript for silence or a sustained pure tone. Agency now uses beam size
five with Faster Whisper and requires a local tokenizer alongside the weights. [Faster Whisper decoding options](https://github.com/SYSTRAN/faster-whisper#usage)

The Docker backend then accepted the recordings through the normal conversation API and used CPU-only
Ollama `qwen3.5:9b` on the Windows host. The Main Agent proposed one scoped Bash read per turn. An approved read
returned all four rows, then a second approved read returned exit zero and stdout `18`. The replies gave **44**
overall and **18** for Oak. The CSV hash stayed the same, and both replies returned local WAVs. Silence and a pure
tone each returned `VOICE_NO_SPEECH` without creating a turn or calling Ollama. The uploaded Stop recording
returned the active turn ID and a 3.19-second spoken acknowledgment.

The first web run recognized the address correctly and exposed a separate runtime issue. The model sent the bare
hostname, which reached the managed runtime and returned HTTP 500. The client now reports a URL validation error
before navigation when the scheme is missing. Discovery also describes the absolute URL format.

In fresh chats with the fix, the same Ollama and speech profile verified **44**, corrected the subtotal to **18**
using the original Oak recording, and read **Example Domain** through managed Patchright. All three saved replies
returned WAVs. A controlled replay ensured the first browser request used the bare hostname. The tool returned a
422 receipt before contacting the managed runtime, then Ollama supplied the HTTPS URL and verified the page title
in the same turn. The focused suite passed 210 tests.

The verified `base.en` assets were staged under `%LOCALAPPDATA%\OpenAgency\speech-models\faster-whisper-base.en`.
A container with networking disabled mounted that directory read-only and recognized the Oak correction through
Agency's transcription service. This qualifies the Docker-backed profile for owner trials with their microphone and
speakers. Native CTranslate2 and macOS speech still require separate host validation.

## Owner workstation voice trials on Windows, 2026-12-08

The existing local Agency deployment now has a saved daily profile, `local-voice-ollama-qwen35-9b`. The Main Agent,
its linked agent, and the default workflow read back that profile after activation. Qwen 3.5 9B runs on CPU through
Ollama on Windows. The backend uses the verified local Faster Whisper `base.en` directory and local system speech.
The later [runner comparison](#cuda-and-cpu-comparison-for-the-local-voice-profile-2026-12-08) records the change
from the original CPU profile to automatic GPU selection.
The previous profile remains available. The database backup under `%LOCALAPPDATA%\OpenAgency\voice\backups` was
validated with `pg_restore --list`. The machine-local `compose.acceptance.yaml` binds the acceptance app and its
runtimes to loopback and pauses the scheduler, automatic monitoring, and Discord listener during acceptance.

Recorded clips went through the owner's authenticated conversation audio API. When the filename was spoken as
“the scores file,” Agency tried `scores.txt`, saved the terminal exit-1 receipt, and spoke a request for the exact
name. A subsequent clip asking for Oak proposed a broad `.txt` listing, which was rejected. A later clip named
`scores.csv` and asked for every row. The approved Bash read returned all four scores, but the reply reused the
earlier Oak-only scope and gave **18** instead of **44**. Agency now repeats the current user request in the Ollama
prompt after a saved terminal receipt in a multi-turn chat. Another repeat echoed an old review prompt without
creating an approval. Review prompts are now omitted from the model transcript, which still includes decisions and
tool receipts. The conversation continues to show the complete review history.

In a fresh chat, the selected profile recognized the exact CSV filename. One reviewed Bash read returned all four
rows and Agency reported **44** in 37.9 seconds. In the same chat, the Oak-only correction produced a reviewed
`awk` read with exit zero and stdout `18`. Agency reported **18** in 61.2 seconds, including time spent waiting for
review. Both turns returned WAVs and the fixture's hash stayed the same.

The original chat also passed when the exact file request was resubmitted in asynchronous mode. Transcription and
the turn receipt completed in 0.63 seconds. The progress endpoint returned a 3.29-second acknowledgment WAV.
An approved fresh read returned the four rows and Agency answered **44** in 41.2 seconds with a 15-second WAV.

A recorded request to read the title of `https://example.com/` eventually returned **Example Domain** with the
managed browser's title and final URL in the tool receipt. It also returned a locally synthesized WAV. The upload
client stopped waiting before the reply was saved because the model retried a quoted `keep_open` value three times.
A fresh repeat verified the title in 84.7 seconds with the same validation retries. Agency now normalizes the
literal strings `true` and `false` for that browser argument before normal validation. The next fresh turn made
one successful browser call, returned the checked title and URL, and produced a 4.2-second WAV in 43.7 seconds.

An owner-scoped workflow passed on the same deployed profile. It granted the Main Agent only `agency.browser.open`
and gave the downstream briefing step no tools. Execution `722f4299-8fbe-4943-aef9-64ce69beb12d` completed with one
browser tool call. The next step returned `Checked title: Example Domain` with `https://example.com/` from the
delegated result. The workflow ran on demand while scheduled jobs were paused.

The same saved workflow and input passed again in execution `5cac97ea-5a0c-4492-bbdd-a0703e4badd9`. The run
recorded one browser tool call and returned the same `Checked title: Example Domain` briefing and exact evidence URL.

An isolated workflow repository also verified the behavior of saved delegations across changes. The earlier
snapshot kept its original model profile and browser grant after the Main Agent changed. A newly saved snapshot
used the changed model profile and a terminal-only grant. The default Main Agent workflow took the updated model.

The focused Windows suite passed 271 tests across conversations, recorded speech, tool dispatch, browser behavior,
Ollama, and Main Agent setup. The policy checks used isolated test identity settings. The deployed trials used the
app's authenticated owner routes.

Both Chrome and local apps returned `not_paired` from owner-visible connection status. The recorded trials used
synthetic audio. Physical microphone capture, audible playback, live interruption, and consent-scoped paired
actions still require owner acceptance. Native macOS remains open.

## Local Ollama screenshot trials on Windows, 2026-12-08

The installed `qwen3.5:9b` reports vision support. The selected owner profile now enables it. The existing
`agency.browser.analyze-screenshot` operation can use that profile for an owned managed page. The vision request
checks the local installation and sends image bytes to the selected Ollama server. The saved receipt links the
analysis to the screenshot digest, source URL, and model profile. [Ollama vision API](https://github.com/ollama/ollama/blob/main/docs/capabilities/vision.mdx)

For the recorded trial, the acceptance harness opened a public photo in a retained managed Patchright session.
The spoken question named the open page and asked about the animal and its forehead markings. The first attempt
asked for a URL despite the open page. After discovery gained instructions for an existing page, the same clip
selected screenshot analysis. It corrected a misnamed question argument and completed without asking for a URL.
The picture showed an orange tabby cat with dark forehead stripes in an M-like pattern. Agency described those
features, the digest matched the viewport, and its reply returned a 13.7-second WAV. The turn took 80.6 seconds
including the tool-argument correction. [Reference picture](https://upload.wikimedia.org/wikipedia/commons/3/3a/Cat03.jpg)

Agency accepts `question` as shorthand for the existing `text` input and validates the resulting operation against
the same schema. The next recording returned the same verified conclusion with one successful analysis call,
no tool errors, and a WAV in 42.2 seconds. The receipt still matched the captured viewport.
Requesting that snapshot through a different conversation could not retrieve the image.

In an isolated paired-Chrome broker fixture, inspection blocked a different owner. The capture owner received the
model destination and digest. The fixture supplied the matching review arguments, and the same local profile
described a blue circle on the left and an orange square on the right in 9.4 seconds. Automated tests also verify
the tool approval boundary. The owner's Chrome and desktop apps still require consent and pairing for live trials.
The focused regression suite passed 197 tests on Windows.

## Local Access voice handoff on Windows, 2026-12-08

The owner workstation had no Chrome or desktop pairing. Synthetic recordings asked for the title of an already
open signed-in Chrome tab and a heading in an already open Notepad window. Faster Whisper transcribed both and
the deployed Ollama profile checked the correct connector. Both replies reported the missing pairing and returned
local WAVs. Chrome guidance started at the extension toolbar and described manual code pairing. The Notepad reply
described a notification or prompt a user should look for. Neither matched the normal setup flow in the app.

The connection status now includes the Local Access path and the next step for that device and state. A blocked
read reports the actual state and the same next step without dispatching a tab or window command. Discovery on
the compact tool surface points the agent to the equipped connection check. [Local Access setup](local-access-and-improvement.md)

On the repeats, Chrome reported that it needed connection permission and identified `/integrations/local-access`.
The Notepad reply directed the owner to **Connect apps**, select the window, and choose **Connect selected apps**.
The status receipts carried the full handoff instructions. Both recordings produced spoken replies and left
the owner connections unpaired. No pairing was initiated and neither turn claimed to have read an open tab or window.
The Windows companion and its launch protocol were present on the workstation. The companion setup listener was idle.
The focused Windows suite passed 114 tests.

The first post-consent trials used separate fixture owners and paired clients through the standard API. Chrome listed
its allowed tab, but the model repeatedly quoted the numeric `tab_id` and never reached the page read. In the Notepad
fixture, it guessed `list_windows` and `read_window` and stopped after those actions were rejected. Agency now normalizes
those read-only shorthands and quoted numeric IDs before applying the existing schema and paired-client permissions.

The Chrome repeat started unpaired and spoke the **Connect Chrome** instructions. After the isolated fixture granted
site access, a follow-up recording in the same conversation led to exactly one `tabs` call and one `read` call. The
spoken reply gave the fixture title **Harbor Notebook** and heading **Cedar Weekend Checklist** from the tool result.
On the deployed app, requesting Local Access without a trusted identity returned 403. Both owner connections still
reported `not_paired` with no pending command. The focused regression suite passed 209 tests after normalization.

The corresponding Notepad repeat reached one `windows` call and one `read` call after fixture consent. The reply
included the document text from the editor but labeled the application window title as the heading. The native read
receipt now explains that `title` names the window and that the editor element's `value` contains the document text.
The next fixture run returned **Indigo Seed Exchange Register** as the heading and spoke it in an 8.2-second WAV.
The client authorized only a window listing and a read of the selected Notepad window. A different fixture owner
remained unpaired. The complete 209-test regression suite passed again with the receipt guidance in place.

## Combining a terminal file and paired app by voice, 2026-12-08

The workshop-supply fixture uses the selected `qwen3.5:9b` profile, Faster Whisper, and local speech. It compares a
scratch CSV in the terminal with a different list supplied through an isolated paired Notepad client. A separate
approval limits the shell to the exact CSV read. The paired client lists and reads only its permitted fixture window.

In the file-first baseline, Agency completed the reviewed CSV read and then asked the user for the open Notepad
contents. In the app-first baseline, it proposed `/tmp/notepad.txt`. The fixture rejected the guessed path and
stopped monitoring after the rejected approval. The compact tool guidance now distinguishes saved files from open
app windows and tells the agent to finish the remaining requested reads after a review.

A regression test also reproduced a cross-turn error. When a new question arrived during an older shell review,
the approval continuation chose the new question from the full history. The prompt now stays with the reviewed
request and includes that turn's later tool receipts. The new question stays in the conversation for its own turn.

The next file-first run made four model requests. It read the reviewed CSV first, then listed and read the permitted
Notepad window, and correctly reported four washers and one clip short. The app-first run made five model requests,
recovered from one malformed capability call, read Notepad before requesting shell review, and correctly reported five
tapes and two clips short. Its reply also included the non-short items. Both approval continuations completed, both
replies produced WAVs, and the fixture CSV digest was unchanged. The runs took 51.8 and 56.7 seconds respectively.

Another app-first repeat guessed a Notepad file path again. When the request explicitly puts a paired window read
first, Agency now returns a correction if the model tries the terminal before that read. It creates no shell review
for the premature command. Requests with a conditional fallback keep the usual tool flow. The window read and the
subsequent shell review retain their original permissions.

With the order check in place, another file-first trial completed in 49.0 seconds. It requested one review for
`cat stock.csv`, listed and read the permitted window after the shell read, and correctly reported four washers and
one clip short. The app-first trial listed the window but exhausted its tool rounds after six malformed capability
requests. It reported the unfinished comparison without creating a shell review.

The app-first guidance now includes one complete `agency_capability` example for listing permitted windows and
shows where the observed window ID belongs on the read. The next real Ollama trial listed and read window 61 before
requesting review for `cat stock.csv`. The continuation completed in 45.9 seconds with zero tool errors and correctly
reported five tape units and two clips missing. The generated final WAV was 17.9 seconds. The input digest was
unchanged. The reply also mentioned two items that did not need restocking and failed the shortages-only check.
This run used an isolated companion fixture. The focused backend group passed 274 tests with the order
check, and three focused checks passed again after the guidance example changed.

A follow-up trial added a general instruction to honor the requested output scope. It verified the same correct
shortages in 48.6 seconds but still included an in-stock item. The extra instruction was removed. The running
Windows Docker backend loaded the order and approval fixes and returned HTTP 200 on its health endpoint. The
Assistant route returned HTTP 200, and the saved Main Agent and its default workflow still referenced `qwen3.5:9b`.

## Native terminal acceptance with local Ollama, 2026-12-08

The [repeatable native terminal test](testing.md#verify-the-main-agents-native-terminal-with-local-ollama) makes
an isolated chat request through the Main Agent with `qwen3.5:9b`. Its fixture approves only the exact command
that reports the operating system and current directory and reads one disposable file. Each fresh file contains
a different random value that the model can see only in the shell result. The test verifies the review, exit code,
unchanged file, and reply on the original conversation turn.

| Run | Receipt | Verified outcome |
| --- | --- | --- |
| Native Windows | `4db4623d-0f1b-45fd-ab31-369454a30153` | PowerShell mode used `pwsh` on `Win32NT`, read its scratch directory, exited `0`, and returned the correct value in 35.6 s. |
| Native Windows repeat | `04e93616-4666-440a-8312-4eb1888a0013` | A fresh instance returned a different verified value using `pwsh` in 27.5 s. |
| Linux container control | `f87c5a0c-cef0-4808-b7ca-24e7a994cc0c` | Bash identified its host as `Linux`, ran in its scratch directory, and returned the correct value in 19.9 s. |

The first Windows attempt stopped at the provider endpoint allowlist. A temporary test-only allowlist enabled the
earlier trials above. Agency now accepts the standard Ollama loopback URL on port 11434 under its default policy.
Custom endpoints still follow the configured host allowlist. On a native Windows rerun using the default settings,
the test saved `http://localhost:11434`, discovered `qwen3.5:9b` in Ollama's live catalog, checked profile health,
and completed approved PowerShell read `92ef551f-ec4e-403f-8dd5-f830f85a111d` in 27.9 seconds. The Linux Docker
rerun used the same saved URL. Discovery, health and chat reached Ollama at `host.docker.internal:11434`, and the
Bash read `9ec2ed31-70ce-4a96-91bd-5bc5c38f6256` completed in 20.1 seconds. Three existing shell smoke checks also
passed on Windows. The 74-test provider, setup, and conversation group passed in the Docker test environment. After
the backend restarted, the Assistant route and the active `qwen3.5:9b` provider health both returned HTTP 200.
Native macOS host acceptance remains open.

## Spoken comparison replies, 2026-12-08

Replaying the saved workshop comparison through the normal conversation speech route sent Markdown pipes, divider
characters, and unlabelled number sequences to the local voice engine. The renderer now speaks rows with their
column labels. Both the Windows system voice and the Docker speech engine generated playable WAVs while the saved
chat text stayed identical. A local Faster Whisper readback recovered each shortage alongside its required and
available counts. It misheard some words in the Docker output. Reading the full table with labels took 25.6 seconds
in Docker and 32.0 seconds on Windows. The original unlabelled Docker playback took 19.1 seconds.

Spoken conversation turns now give the model guidance to lead with the requested result in short sentences.
The same guidance applies after a tool review. In a fresh `qwen3.5:9b` recording trial, Agency read the permitted
Notepad fixture, obtained approval for `cat stock.csv`, and reported tape short by five and clips short by two.
Approval `a9178091-2ff4-4962-868e-f3f1155aec92` completed, the source was unchanged, and the final WAV lasted
14.8 seconds. The reply still described two other items and failed the shortages-only check.
All 128 focused speech and conversation tests passed. After deployment, the Assistant route returned HTTP 200,
and the authenticated speech route replayed a saved synthetic acceptance reply as a valid 27.7-second WAV.

## Shortages-only replies after paired app and terminal reads, 2026-12-08

On the daily `qwen3.5:9b` profile, a fresh spoken comparison again reported the right shortages and included
stocked items. This happened even when the final model prompt repeated the user's output filter. Both runs read
the permitted Notepad fixture window before the one approved `cat stock.csv` read. The unfiltered baseline's
final audio was 15.34 seconds.

When an Ollama spoken request explicitly asks for only shortages, Agency can use one tool-free structured call
after the normal tool loop finishes. The comparison uses only this turn's recorded observations. The harness
subtracts available quantities from required quantities and speaks only positive differences. A validated
comparison with no positive differences says “No shortages.” An incomplete comparison receives a brief
statement that the result could not be verified. The existing tool approvals still control the source reads.

An early structured repeat could not verify changed quantities. In a traced repeat Ollama supplied the exact
source rows, including one item with enough stock. Agency spoke only six tape units and three clips. Faster
Whisper read back both item names and counts from the 4.205-second WAV. A separate fully stocked fixture included
a row with equal required and available quantities and produced a 1.154-second “No shortages” WAV. The final
comparison prompt now carries the current turn's receipts without the conversational draft or other turns.

| Final receipt-based trial | Approved Bash read | Verified text and spoken result | Final WAV | Fixture elapsed |
| --- | --- | --- | --- | --- |
| Original quantities | `96b353ab-9b17-4195-8296-4ade971bb684` | Five tape units and two clips | 4.154 s | 60.852 s |
| Changed quantities | `7736814d-326e-4e09-9877-aa9d8ed9cb75` | Six tape units and three clips | 4.205 s | 60.328 s |
| Fully stocked | `db63c3a6-2088-42fb-9fb9-b6af11e67e2e` | No shortages | 1.154 s | 59.671 s |

The runs used Faster Whisper for the recording and the WAV readback. Each approved read followed the paired
window listing and read, and the scratch CSV hash stayed the same. The first two used five model calls each, with
about 15 seconds for the final structured comparison. The focused backend suite passed 175 tests. The fixture
script, receipts, and audio are under `%LOCALAPPDATA%\OpenAgency\voice\inventory-shortage-uat`.
The local backend restarted successfully, and profile readback confirmed that the owner main agent and its
default workflow still use `qwen3.5:9b`.

## Native Windows companion and PowerShell by voice, 2026-12-08

The native host check opened a disposable WinForms editor and used the Windows UI Automation adapter. It passed
window selection, protected-field exclusion, literal text editing, button invocation with readback, and revoking
window access. For the voice trial, the harness opened two disposable editors, selected one, and connected the
real companion client to an isolated loopback Agency backend. The second editor stayed outside the selection.
The fixture used a temporary owner identity and Windows system speech with local Ollama `qwen3.5:9b`.

An early trial read the selected window, then proposed a PowerShell cmdlet with automatic mode. Once approved,
`cmd.exe` returned exit code 1. Ollama then requested the same read with explicit PowerShell. The compact chat
surface now returns a correction for common PowerShell cmdlets proposed with automatic mode on Windows, before
creating a review. The successful retry still requires its own review. In the updated trial the model corrected
`Get-Content -LiteralPath stock.csv` to explicit PowerShell before asking for the sole approval.

The installed Windows companion was behind the repository source. Its program files were backed up under
`%LOCALAPPDATA%\OpenAgency\Companion\backups\native-voice-uat-20261208-191042` and refreshed from the Windows
installer inventory. The existing interpreter, dependencies, and URL launcher were used for the updated trial.

| Trial | Approved PowerShell read | Verified answer | WAV | Fixture elapsed |
| --- | --- | --- | --- | --- |
| First quantities | `f54a42a4-c71d-465f-92d8-8845b25bcfc8` | Five tape units and three clips | 5.879 s | 96.02 s |
| Changed quantities | `e5802a96-309e-4e9e-8734-346f10db400e` | Six tape units and four clips | 5.834 s | 84.17 s |

Both trials listed and read just the selected editor, withheld its synthetic password control, and returned
HTTP 401 when the companion credential attempted to list conversations. The unpaired fixture owner remained
unpaired. Only the approved command ran, using `pwsh`, with exit code 0 and the stock file hash unchanged.
Stop cleared the companion's selection and both disposable windows closed. Windows Speech correctly transcribed
the request and rejected its own synthesized reply on readback. The offline Faster Whisper readback recovered
both quantities in each WAV. Acceptance with the owner's microphone, speakers, and selected windows remains open.

The host smoke check and 188 backend and companion tests passed. The fixture scripts, logs, receipts, and WAVs
are under `%LOCALAPPDATA%\OpenAgency\voice\native-companion-uat`.

## Chrome extension consent and spoken tab read, 2026-12-08

The unpacked Agency extension ran in disposable Chromium profiles. Headless Chromium opened the extension's
consent page, but the browser permission prompt did not finish there. The test ran headed Chromium under a
virtual display with Playwright and used the browser's actual permission dialog to grant one fixture site.
Chromium prompts when an extension requests a new optional site permission. [Chrome permissions API](https://developer.chrome.com/docs/extensions/reference/api/permissions)

The extension connected over the standard loopback routes to an isolated Agency backend and fixture owner. The
allowed tab appeared in the list and the second site was blocked, including for an explicit read of its tab ID.
The extension credential received HTTP 401 when used to call the conversations API, and a second fixture owner
stayed unpaired. A recorded turn on local `qwen3.5:9b` read the permitted tab and identified “Harbor Notebook
Fixture” as the title and “Cedar Lantern Weekend Route” as the visible heading. The speech route returned a WAV.
An independent speech readback confused parts of those names. A fresh profile denied the first permission
prompt, stayed unpaired, and retried with the same selected site. Voice then returned “Workshop Calendar” and
“Spring Garden Events” from the new fixture. In both runs, Stop in the extension closed a pending screenshot
review and the backend returned no capture. The extension's Stop panel now directs reconnection through
Connect Chrome in Agency Local Access.

The eSpeak comparison recovered nine of fourteen selected phrases at its default pace and twelve using a rate
of 150 and word gap of four. Replaying the two saved answers through the speech endpoint with that pacing
recovered both titles and both headings. The title-and-heading WAVs changed from 6.13 and 5.66 seconds to 8.55
and 7.77 seconds. The inventory reply still spoke both verified quantities and the acknowledgement WAV stayed
at 3.287 seconds. The API uses the new eSpeak pacing for final chat replies.

The final headed run repeated Deny and Allow, the exact tab title and heading, and Stop during pending capture.
The saved text, the speech readback, and the observed tab matched. The reconnect instructions rendered in the
stopped popup and no console errors remained after the fixture supplied its favicon. The run used a 1152 × 800
viewport. The spoken read used four Ollama calls totaling 42.78 seconds of model time. The 24 extension,
47 browser and Local Access, and 38 speech and conversation tests passed. The local backend restarted healthy
and the owner main agent and its default workflow still used `qwen3.5:9b`. The trial script, screenshots,
receipts, and WAVs are under `%LOCALAPPDATA%\OpenAgency\voice\chrome-extension-uat`.

## Alternate local model voice and delegation trials, 2026-12-08

An isolated copy of the selected profile ran `gemma4:e4b` on CPU with the same 12,288-token context, the existing
local speech providers, and the same recorded app-first request. It read the permitted Notepad window before the
approved Bash read and listed only the shortages. The first answer was five tape units and two clips. After
changing the fixture quantities, a fresh chat correctly returned six tape units and three clips. The runs took 25.4
and 14.4 seconds, with 5.6 and 5.7 seconds of final spoken audio. The native window was a fixture in both runs.

The broader trial verified the sum of 44 from the reviewed CSV read and recovered the exact public page title after
a wrong capability ID. The spoken Oak correction proposed matching `Team Oak` against a column whose stored
value was `Oak`. The fixture rejected the proposed command. `qwen3.5:9b` remains the daily profile while this
correction is unresolved for the alternate model.

An earlier browser attempt spent its turns retrying misleading gateway errors such as `'search' was expected`.
The gateway now shows both valid envelope forms when validation rejects the request. In a replay with a URL
deliberately placed at the outer level, Gemma recovered through discovery and produced one successful read of
`https://example.com/`. The conversation and the browser receipt both reported `Example Domain`.

Gemma's first delegated task read the same public page and gave the correct title and URL in a fenced JSON block.
The runtime had rejected that representation before the next workflow task could run. The native runtime now
decodes a single enclosing JSON fence and validates the decoded value against the same output schema. In the
first repeat, both structured task outputs reached the caller with the correct title and URL. The downstream
briefing added material beyond the requested one-line wording when its schema constrained only the field type.
With the one-line briefing format expressed in the downstream task schema, the next run completed in 27.9 seconds
with one browser tool receipt. It returned `Example Domain` and `https://example.com/` from the delegated task,
then `Checked title: Example Domain` and the same URL from the briefing step. Both model responses used JSON fences.
The 217-test regression group passed after the child Stop fixture began awaiting the captured parent worker before
checking its cleanup. It still verifies that the child approval closes, the child's work stays unstarted, and late
decisions are refused.

## Spoken file calculation recovery after empty and limited reads, 2026-12-08

In an isolated recording trial, Gemma filtered `scores.csv` for a literal `Team Oak` label, while the file stored
`Oak`. The reviewed command exited zero with empty output. The model replied that the subtotal was 120, which
the source did not support. Agency now keeps a numeric draft out of the reply when that calculation's terminal
receipts are empty or consist of a recognized line-limited preview that reached its limit. The follow-up still
uses the normal terminal approval review.

Replaying the empty receipt and the model's earlier draft led to a reviewed source read and the correct Oak
subtotal of 18. A longer fixture then moved an Oak row below a five-line preview. Before the preview check, the
model reported 11 from the visible row. After the change, the replay withheld both the unsupported 120 and the
preview-only 11. The real model requested a reviewed scan of all stored `Oak` rows and returned 25 in the same
turn. Approval `0c46173e-c443-4253-b2bf-81fe640e8ac2` produced the exact numeric receipt, the reply produced a
2.7-second WAV, and the fixture digest stayed unchanged. The same fixture had 64 points across all groups.

A fresh Gemma run still proposed an incorrect literal-label filter independently. The replay verifies recovery
from missing or capped evidence, and the natural model selection trial remains open. The focused conversation,
terminal capability, and speech group passed 150 tests. Two focused checks also passed after tightening the rule
for unsupported numeric drafts that include a follow-up offer.

## Live voice Stop during a pending review on Windows, 2026-12-08

The Assistant previously completed its reply stream when it proposed a terminal review. Live voice then lost the
turn target. A direct API test also showed that the durable Stop marker left the existing review labelled pending.
The browser now retains the target while a spoken request awaits review. The Stop route cancels pending reviews
linked to that target and publishes the saved status. The database updates the pending review only once, and an
approval write checks the stored Stop marker. A separate review in the same conversation remains pending.

In an isolated Chromium session with synthetic speech, local Windows recognition, and real `qwen3.5:9b`, turning
on live voice and speaking the fixture request produced a review for `Get-Content -LiteralPath scores.csv`. The
spoken Stop sent the original user turn ID, closed the review, removed its action buttons, rejected a late decision,
and spoke the acknowledgement. The old command produced no execution receipt. Chat accepted a new spoken request
in the same microphone session. A split after a pause and a second Windows transcription that rendered “only” as
“ole” exposed follow-up recognition errors during setup. In the latter run the model guessed row labels before
reading the source. In the final run, a connected phrase named the file and team. The original review
`56bc45bc-68b8-4f85-a8f3-1eb3bc21d6da` was cancelled. Only the new review `0747b698-0554-432c-8c9c-bb83ca3a404d`
ran the read, returned the two Oak rows, and produced the spoken answer of 18 points. Desktop and mobile views
kept the live voice controls available, and ending live voice released the synthetic microphone. The only browser
console warning was a Next.js stylesheet preload warning.

The backend group passed 119 tests, including voiced Stop replay, an unrelated pending review, and SQLite tests
for exactly one winning approval decision and for an existing Stop marker. The frontend group passed 55 tests.

## Spoken label recovery after a mistranscribed follow-up, 2026-12-08

The saved Windows recording of “Add the points for Oak only” still transcribed as “Add the points for oak ole”.
The previous Ollama reply invented team names without a file receipt. For a local Ollama spoken calculation,
Agency now withholds an unsupported draft that asserts file labels and gives the model one chance to request a
reviewed read of a known source or ask which file to use. The recovery stays within the same turn and tool budget.

The native Windows acceptance script uploaded the original WAVs through the recorded-turn route. It seeded the
first review to reproduce the starting state, then sent the original spoken Stop and verified that the old review
was cancelled. In the first run it replayed the earlier unsupported draft and let local `qwen3.5:9b` recover.
In the second run Ollama generated both the follow-up tool call and its final reply. Both used Windows Speech and
asked for a fresh `Get-Content -LiteralPath scores.csv` review. Each approved read returned exit code 0, including
`Oak,11` and `Oak,7`. The only terminal receipt was for the new turn. The scratch file hash stayed the same.

Both local WAV replies asked whether the user meant Oak. The ordinary run cited the two matching rows and produced
11.278 seconds of audio. The replayed run listed all four verified rows before asking, making its reply longer than
needed. Both await clarification before committing to the intended team. The preceding live browser trial verified
18 points when the new utterance identified Oak and the source clearly.

The broader backend suite passed 173 tests. The targeted tests also verify that a repeated unsupported draft
falls back to a source question without creating an approval. The native fixture script, reviewed receipts and
WAVs are in `%LOCALAPPDATA%\OpenAgency\voice\label-recovery`. After the local backend restart, its health endpoint
returned HTTP 200 and the owner main agent and its default workflow still resolved to the selected Ollama profile.

## Terminal-first live trials on Windows, 2026-12-08

These trials submitted synthetic requests through Agency's Main Agent conversation service using GPT‑5.6 Luna via
the Codex CLI adapter. Each run used an isolated in-memory Agency context, a temporary workspace, and, when needed,
a disposable managed browser container.

| Scenario | Verified result |
| --- | --- |
| Local PowerShell CSV analysis | Both the two-tool and 84-tool surfaces requested one approval, ran one pipeline successfully, and returned `Oak=16`, `Pine=8`, `Elm=4`. Each took two model calls. Agency estimated 10,925 cumulative input tokens for the two-tool run and 100,601 for the 84-tool run. |
| Public web extraction | Agency opened `https://example.com/` through Patchright, returned `Example Domain` and 963 Markdown characters, and kept no session. The final trial took three model calls for lookup, execution, and answer. |
| Manual workflow | The main agent queued the synthetic page-check workflow. The native worker recorded one successful Patchright call in completed execution `699efd14-0742-49c7-baf4-01cabf373aed`. The final rerun used five model calls, down from eight in the first trial. |
| Recurring schedule | The main agent created a 10-second interval for the same workflow. The test driver let the schedule become due, ran the scheduler once, and disabled the schedule. Execution `a34558cc-a006-4577-977b-5b81349e971e` completed successfully. |

The first browser trial spent its eight tool rounds on discovery. Match ranking now handles partial natural-language
queries and includes the leading input schema when one result ranks ahead of the others. The final browser trial used
one lookup and supplied the exact Markdown and session parameters. The Codex CLI adapter now uses UTF-8 for subprocess
I/O after multilingual browser output exposed decode errors on Windows. The final browser trial completed without
those errors. The combined regression run passed 334 tests with eight platform skips.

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
## Two-way live voice workflow delegation on Windows (2026-12-12)

A synthetic companion paired with a disposable backend through the device API. It streamed a generated microphone
fixture over the live PCM WebSocket. Faster Whisper `small.en` transcribed the request locally, and
`qwen3.5:9b` on CPU used `agency.workflow.run` through the consolidated capability interface to request the
protected Inventory Check workflow. The owner session reviewed the launch. The workflow delegated one scratch-file
read to a saved snapshot of the Main Agent, which received only `agency.command.run`. A separate execution review
authorized `cat /uat/source.txt`. The Bash receipt contained `copper meadow seven`. The next workflow step copied
the value and source into its schema-validated briefing.

The companion asked for the workflow's exact value over the same live voice API. The Main Agent received the
saved completion evidence and answered with the exact value using no additional tool call. Local speech returned
209,016 bytes of streamed PCM. Transcribing the reply produced “The inventory check workflow returned. Copper Meadow 7.”
The fixture normalized the spoken digit for comparison and retained the original audio and transcription.

Repeating the same launch request in the original conversation after the successful follow-up reached the local
Ollama request timeout of 120 seconds. It produced no second launch approval. Keep that conversation sequence as an
evaluation case when comparing the daily model or a revised instruction.

A fresh paired conversation started the same workflow again. With the child waiting for the separate terminal
review, a streamed “Stop” targeted the original utterance. The saved acknowledgement named the parent execution.
Both runs reached `cancelled`, the command review closed, a late approval returned HTTP 404, and there was no terminal
receipt.

On a disposable PostgreSQL instance, the stored lookup matched only the exact owner, conversation and originating
turn. A conditional status write preserved the worker lease and recorded its start timestamp. A stale start write
lost to cancellation. All 281 conversation and execution regression tests passed. The trials used synthetic voice input
and a local Linux worker on a Windows host.

Workstation evidence is in `%LOCALAPPDATA%\OpenAgency\voice\two-way-delegation-20261212`, including
`result.json`, `follow-up.wav`, `sql.log`, and `regressions-final.log`. To repeat the trials from the repository root,
use `run.ps1` for the completed workflow and `fresh-stop\run.ps1` for cancellation, with the backend container,
local Ollama profile, and local transcription model available. Pass `-RepeatInSameChat` to the first script to repeat
the timeout case.

## Foreground voice and automatic workflow reviews, 2026-12-12

A repeat of the same-conversation timeout captured both Ollama requests. An automatic structured workflow review
requested up to 5,000 output tokens on the same runner as the live turn. Both the background review and the live
request hit the 120-second read timeout.

The frozen live request was replayed against the installed 9B and 35B using the same history, 12,288-token context,
CPU setting and consolidated tools. With the background queue idle, Qwen3.5 9B took 1.86 seconds and repeated the
previous result with no call. Qwen3.6 35B took 42.91 seconds, including 29.46 seconds to load, and emitted the
historical `run_workflow` name with a string where the operation expects an input object. Neither frozen replay
produced the exact consolidated launch request. Moving the turn guidance helped one frozen 9B request, while a fresh
end-to-end run chose a direct terminal read. That candidate was reverted.

In the foreground-priority trial, a separate paired-voice turn arrived during a real Ollama review. Agency cancelled
the background inference and returned “copper meadow seven” from the original workflow outcome in 21.95 seconds
from the start of the synthetic request to the saved answer. It streamed 209,016 bytes of local PCM for the reply.
The queue reclaimed the same review when the conversation became idle. The first resumed review proposed a task
edit against the `delegate` graph node, which the existing validator rejected. The review schema now allows task
edits only for saved task IDs from the captured revision. Graphs without local tasks omit that field.
Compact serialization reduced the measured review prompt from 8,136 to 6,089 tokens, keeping the captured revision,
event IDs and evidence. With these changes, the reclaimed review completed its first counted attempt after 111.51
seconds of background inference. The reviewer recorded `needs_review` and proposed no change. It could see the parent
execution events but did not have the separate conversation approval receipt that the fixture had verified.
The fixture used local Faster Whisper, Qwen3.5 9B, and eSpeak. Its log includes prompt, completion and cache token counts.

The frozen requests and runner are under `%LOCALAPPDATA%\OpenAgency\voice\same-chat-workflow-replay-20261212`.
Run `foreground-review-compact-evidence\run.ps1` from the repository root with the installed backend image, speech model,
and local Ollama available. The workstation backend loaded the changes and passed its health and companion checks.
Its acceptance configuration pauses automatic monitoring. The isolated trial ran with monitoring enabled.

### Verifying the original conversation approval in a workflow review

A fresh paired-voice run of Inventory Check obtained the conversation launch approval, then the delegated command's
separate approval, and returned the exact scratch-file result. The parent execution carried the launch approval ID
before queueing. Both the original and resumed Ollama review requests received the verified launch receipt with the
same scope and ID. The owner's decision reason stayed in the conversation, and the child kept its separate approval.

The voice follow-up returned the correct value in 26.25 seconds. The resumed automatic review recorded `passed` on
its first counted attempt and stored the matching receipt beside its event citations. Earlier runs can resolve the
receipt through the approval record's exact execution link. Tests covered a different turn, another owner, child
execution, a rejected approval, and a receipt linked to a different run.

Run `verified-conversation-launch-approval\run.ps1` under the same workstation trial directory to repeat this check.

### Repeating a protected workflow by voice in the same conversation

The daily Qwen3.5 9B completed Inventory Check and read back the verified result. The paired client then submitted the
same spoken request again. The model repeated the previous result in its draft. The service resolved the exact name in
the visible workflow catalog and created a fresh launch approval for the new turn. The second execution began after
that approval, and the child then waited for its separate command approval.

Spoken Stop targeted the second turn and cancelled that parent and child. A late attempt to approve its command
returned HTTP 404. The child recorded no terminal receipt, and the first run retained its completed result and terminal
receipt. Tests also covered workflow inputs encoded as JSON strings and an unresolved launch claim after retry.

The Qwen3.6 35B comparison recovered from an unverified launch claim and completed an initial inventory read in one
run. A separate attempt skipped the child's file tool and did not reach its required command review. The daily 9B
result therefore establishes this one repeat-and-Stop journey. It leaves broader repeat-launch and model acceptance open.

Run `verified-repeat-qwen35-approved-recovery\run.ps1 -RepeatInSameChat` under the workstation trial directory.

## Drafting and testing a new workflow by voice on Windows (2026-12-12)

A paired synthetic companion asked for a reusable shift handoff workflow that copies `note` to `handoff`.
Faster Whisper transcribed the request locally. The first `qwen3.5:9b` run chose the improvement-proposal
tool for an existing workflow. Naming the correct operation in the capability description fixed that selection,
and the model still struggled to produce the full graph and schema syntax. The working version gives the Main Agent
a compact goal and sample contract. The existing builder drafts the worker instructions, and the harness assembles
the native task and its schemas. The trial profile used the same 9B model on CPU.

With the new path, the Main Agent called `agency.workflow.propose-create` on its first inference. The generated
worker had no tools and returned `{"handoff":"copper meadow"}` in a separate in-memory execution. The owner review
included the input, expected and actual output, and the hashes of the tested definition and model profile.
The draft and sample execution were absent from the ordinary workflow and run APIs before approval.

The approved run identified the original review in its workflow snapshot and used revision 1 with fresh input.
It completed with `{"handoff":"silver river"}`. A separately reviewed copy of the tested draft was declined and
the execution API returned HTTP 422 on launch.

The initial model follow-up asked for another approval after the save. Approval now returns a confirmation from the
saved record. Replaying the exact generated definition in a fresh review produced a spoken confirmation of revision
1 and the passing sample. The approval made zero additional Ollama calls.

The 241 regression tests covered workflow proposals, tool contracts, child execution, and Stop. A stopped sample
left no approval to launch. A mismatched sample or changed model profile blocked approval. The test artifacts are
under `%LOCALAPPDATA%\OpenAgency\voice\governed-workflow-draft-20261212`. From the repository root,
`model-only-builder\run.ps1` repeats the completed and declined journeys with the local Ollama profile and speech model.
`spoken-approval\run.ps1` repeats the approval confirmation from the captured definition and sample.

## Terminal instruction ablation on Windows (2026-12-12)

The terminal description kept the backend OS, shell selection, and workspace facts and dropped the prescribed
file listing, reading, and filtering steps. In a disposable Linux backend on the Windows host, both variants
used CPU-only `qwen3.5:9b` with the same request, scratch directory, shell permissions, and approval policy.
The request asked for the code and filename from the only text file. Both variants returned the exact answer
after a reviewed listing and read. The shorter description led the model to choose a targeted text-file listing.

| Measurement | Previous description | Shorter description |
| --- | ---: | ---: |
| Serialized built-in tool surface | 3,780 bytes | 3,298 bytes |
| Ollama input tokens over the turn | 5,182 | 4,592 |
| Model calls | 3 | 3 |
| Reviewed terminal commands | 2 | 2 |
| Time to verified answer | 47.22 s | 47.71 s |

This pair verified a smaller prompt and the same result and review count for one task. The 146 related
regression tests passed. Workstation evidence and the repeat script are under
`%LOCALAPPDATA%\OpenAgency\voice\shell-guidance-ablation-20261212`.

## Capability discovery and prompt comparison (2026-12-13)

The Main Agent still receives two functions. The capability description gives short pointers, and a search for
`agency` returns the Agency groups visible to the caller. A group query can narrow results before the model reads
an operation's full schema and guidance. Tests verify that group counts and matches come from equipped tools,
and that a unique result within a group can return its schema in the same search.

Both descriptions were exercised through the conversation API in a disposable Docker backend on Windows, with
the same CPU-only `qwen3.5:9b`, task text, tools and permissions. Both returned the exact code from one reviewed
Bash read. Both returned the title **Example Domain** from one successful Patchright browser receipt without a
review. Each turn used two model calls.

| Task | First call input tokens, previous → compact | Total input tokens, previous → compact | Seconds to result, previous → compact |
| --- | ---: | ---: | ---: |
| Read a local file | 1,417 → 1,191 | 2,998 → 2,546 | 36.31 → 23.29 |
| Read a public page title | 1,419 → 1,190 | 4,860 → 4,402 | 38.19 → 37.25 |

The measurements are one run per variant and task. The token counts come from Ollama usage in the conversation
audit. These typed trials covered a disposable file and public page. Mixed-source, voice and workflow comparison
remain in the acceptance checklist. The related suite passed 186 tests with one opt-in test skipped. The final
focused run passed all 18 terminal-surface tests. The repeat runner, receipts and token summary are under
`%LOCALAPPDATA%\OpenAgency\voice\capability-help-comparison-20261213`.

## Overlapping requests in the paired companion (2026-12-13)

A mobile Chromium fixture paired over private HTTPS and streamed two recordings by WSS. Faster Whisper
transcribed the recordings and local Ollama `qwen3.5:9b` opened two separate terminal reviews. **New request**
started the second task independently. **Requests** restored both reviews and the selected request after reload.

The fixture selected the first request and spoke “Please stop working.” The saved Stop targeted only that
request. Its review was cancelled before any command ran. The second review remained pending and the owner's
approval produced one scoped terminal receipt. The companion stayed on the stopped request without playing
the second reply. Selecting the finished request and using **Play reply** started audio. A second reload retained
the stopped request and the reply. Offline speech recognition read back “Team Oak's total score is 18, 11 plus 7.”
The source file checksum was unchanged.

The 54 API, turn control, voice recovery and speech tests passed. The repeat runner, browser evidence and
local audio readback are under `%LOCALAPPDATA%\OpenAgency\voice\companion-overlapping-requests-20261213`.
The same code passed a separate hands-free browser repeat with the local wake model. It kept idle audio local,
accepted a follow-up without another wake phrase, cut playback on wake, and sent scoped spoken Stop.
Backgrounding and mute released the mic. The repeat is under
`%LOCALAPPDATA%\OpenAgency\voice\companion-overlap-hands-free-regression-20261213`.

## Native Android voice with the screen off (2026-12-13)

The Android app started its foreground microphone service from the visible Activity after microphone and notification
permission had been granted. The fixture used an Android 15 Pixel 7 emulator on Windows, the regular conversation
protocol over private HTTPS, and a test build that trusted only the fixture CA. The native build passed
`assembleDebug` and `lintDebug` with the regular Android trust configuration.

The fixture verified that Android reported the screen asleep with the foreground microphone service still active.
It injected a known ambient sample and checked that Agency received no user turn. The app then detected
“Hey JARVIS” on-device, streamed the request over WSS, and played the streamed response. With the screen still off,
the app accepted “Now add 3 to that number” without another wake phrase. Local Faster Whisper and
`qwen3.5:9b` processed both turns. Offline readback of the emulator's actual audio output was
“2 plus 2 equals 4, 4 plus 3 equals 7.” Tapping **Mute microphone** stopped the foreground service.

This baseline paused capture while waiting for the active turn and during playback. The runner, turn IDs, and
captured audio are under `%LOCALAPPDATA%\OpenAgency\voice\android-background-20261213`.
[Android build and pairing](../mobile/android/README.md)

## Interrupting native Android voice with the screen off (2026-12-13)

The Android app kept one microphone capture session open while the request ran and while speech played. The
Android 15 emulator paired over private HTTPS, stayed asleep, and replayed the wake and follow-up tests
with the real ONNX wake model, Faster Whisper, and local Ollama `qwen3.5:9b`.

A long answer counted from one to thirty. Local wake detection cut it off after the emulator had output
5.4 seconds of audio from a 26.1-second saved reply. The last audible packet arrived 634 ms after the test
began injecting the wake clip. The following spoken “Stop” produced a control receipt named for that answer's
origin. The original reply was still saved in Assistant. This timing measures the emulated audio route on
one run.

The first file request described the source only as the scores file. Ollama asked for its path. A separate
screen-off trial named `scores.csv` and its working directory in the recording. The companion spoke the
terminal approval request. A new wake and spoken Stop with a correction cancelled the original review.
The correction received a fresh review. Approving it generated the sole terminal receipt, left the source
file unchanged, and produced the verified subtotal of 18 for Team Oak. Offline recognition of Android's
captured audio confirmed the total. Mute stopped the service at the end of the trial.

`assembleDebug` and `lintDebug` passed. Physical microphone echo, audio routing, and locked phone and glasses
behavior still need hardware trials. Both repeat scripts and the captured evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\android-voice-interruption-20261213`.

## Resuming an accepted Android voice request (2026-12-13)

An Android 15 emulator paired over private HTTPS, woke with the screen off, and sent a request to total the
rows in `scores.csv`. Faster Whisper transcribed the utterance and local Ollama `qwen3.5:9b` opened a terminal
review. Stopping the HTTPS proxy broke the live stream. Restarting it restored the waiting state on the same
message cursor. The conversation retained one accepted voice request and its original approval.

The fixture then force-stopped the app, updated the installed build, and re-enabled hands-free mode. The
original review and transcript returned from the phone's saved state. No speech request was sent for the
review until the fixture chose **Play approval request**. The owner approved the original command while
both the Android app and private HTTPS proxy were stopped. The backend completed a single terminal read.

After the proxy returned, the app restored the saved reply for that original turn. It showed **44 points**
from the approved CSV read. Choosing **Play reply** requested that message's speech exactly once. The mixed
emulator audio recording was inconclusive for speech recognition. Offline recognition of the same message's
PCM payload confirmed 44. The conversation still held one user request and one terminal receipt.

The owner revoked the paired device. The next Android re-arm received HTTP 401 during its pairing check.
Android returned to the pairing form, cleared the saved credential and turn state, and left the foreground
microphone service stopped. The original conversation and approved receipt were still available to the owner.
`assembleDebug` and `lintDebug` passed. The emulator scripts, transport records, and audio evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\android-voice-reconnect-20261213`.

## Native Android audio route selection (2026-12-13)

The Android 15 emulator paired over private HTTPS and selected **Phone speaker** before arming. Android
reported that the app held communication mode and that its preferred route was the phone speaker. After
the screen went off, local wake detection admitted a spoken question and follow-up to the same conversation.
The app reported **Phone mic** as the actual input and **Phone speaker** as the observed reply output. Offline
speech recognition of the emulator's output read back “2 plus 2 equals 4, 4 plus 3 equals 7.”

Muting released the preferred communication device and restored Android's normal audio mode. Selecting
**System default** and re-arming produced a new voice turn and reply in the same paired conversation while
Android remained in normal audio mode. The stock emulator image exposed only built-in routes for this trial.
Its simulated headset connections did not surface a headset in Android's audio policy. Bluetooth routing,
the glasses microphone, and a disconnect during active playback still need a physical trial.

`assembleDebug` and `lintDebug` passed. The repeat script, transport records, and captured emulator output
are under `%LOCALAPPDATA%\OpenAgency\voice\android-audio-route-20261213`.
[Android audio setup](../mobile/android/README.md#route-voice-through-a-headset-or-glasses)

## Companion photo with a spoken request (2026-12-13)

A disposable backend on Windows paired a device protocol client to one Assistant conversation. The client
submitted a synthetic photo of a sign and a spoken question in one recording. Local Faster Whisper transcribed
the question, and CPU-only `gemma4:agency-e4b-20261208` read and answered **AMBER 27**. The voice receipt retained
the observation and the SHA-256 of the received image. The paired client received 192,286 bytes of reply PCM
at 22,050 Hz from the message speech endpoint.

In the native Android emulator, the owner chose the photo in Android's picker and confirmed the preview.
The paired conversation had no user turn before wake, including after ambient speech with the screen off.
An explicit wake and question uploaded one photo. The saved answer quoted **AMBER 27**, and the Android audio
recording reached the speech recognizer with the number 27. The run recorded 14.99 seconds from the start of
the injected wake-and-question audio to the saved reply. A fresh wake after the follow-up window closed
answered a maths question and carried no photo evidence. In an earlier run, repeating the wake phrase within
the follow-up window submitted the phrase itself. The [dedicated Android trial](#repeating-the-wake-phrase-during-an-android-follow-up-2026-12-13)
exercised that timing after the fix.

The emulator's camera app also returned a new capture to the local preview. Confirming it attached the photo
in memory and removed the temporary file. The physical camera and glasses remain part of owner acceptance.

The regression suite checked that replaying the same audio and photo reuses one turn, changing the photo
with the same recording ID returns 409, the image frame never enters the transcription input, and a profile
without local vision cannot accept a JPEG or PNG. All 102 conversation, speech, Stop, and consolidation tests
passed. `assembleDebug` and `lintDebug` passed. The fixture and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\android-voice-photo-20261213`.
[Companion photo protocol](frontend-api.md#a-photo-with-a-spoken-request)

## Repeating the wake phrase during an Android follow-up (2026-12-13)

The native Android emulator paired with an isolated Agency backend over private HTTPS. With the screen off,
it used local wake detection, Faster Whisper, CPU-only `gemma4:agency-e4b-20261208`, and local speech playback.
It answered an initial “What is 2 plus 2?” with 4 and a direct “Now add 3 to that number” with 7.

During the next follow-up window, saying only “Hey JARVIS” switched the Android notification to
**Listening for your request** while the conversation still had two user turns. The question that followed
created one additional turn. A repeat with the wake and “What is 11 plus 5?” in one clip opened a single
turn and answered 16. The wake phrase stayed out of the transcript in both cases. Android held up to two
seconds at the start of possible follow-ups locally while checking for the wake phrase.

In one run the model answered a second “Now add 3 to that number” from the earlier total of 7 after just
answering 4 again. The follow-up transport received the intended words. That result keeps interpretation of
short references in the model acceptance cases.

The follow-up was replayed through Agency's recorded-speech endpoint against both local profiles on CPU.
Both received the same three earlier turns, the same instructions, and the same recorded question.
`gemma4:agency-e4b-20261208` answered 10 on both attempts, using the older total of 7. The daily
`qwen3.5:9b` profile answered 7 on both attempts, using the most recent total of 4. Recorded-speech
requests took 5.17 s and 2.23 s on Gemma and 27.67 s and 12.30 s on Qwen. These runs isolate one
reference to an earlier answer. The daily profile is still the baseline for the wider trials.

The Android build and lint passed. A separate regression run on the same APK read the attached photo's
**AMBER 27** label aloud and left the next request free of photo evidence. The repeat runners, receipts,
and audio are under `%LOCALAPPDATA%\OpenAgency\voice\android-wake-during-followup-20261213`.

## Repeating the wake phrase during a browser follow-up (2026-12-13)

Playwright ran the paired companion at `http://127.0.0.1:8442/voice-companion` in a 412 × 839 Chromium
viewport on Windows. The fixture fed recorded audio through the browser's capture path and local wake
worker. The backend used local Faster Whisper, CPU-only `qwen3.5:9b`, and streamed local speech.

A direct follow-up returned 7 from the preceding answer of 4. Saying only “Hey JARVIS” during the next
follow-up window changed the page to **Listening for your request**. The browser opened no additional
voice connection and Agency saved no new turn until the question arrived. Combining the repeated wake
with “What is 11 plus 5?” in one clip produced one transcript and played the answer 16. Both receipts
contained only the question.

The same trial verified wake during playback, spoken Stop against the originating turn, and microphone
release on backgrounding and on mute. The page logged no warnings or errors. Separate buffer checks
covered a late wake result, flushing a short follow-up, a stalled worker, and a wake rejected while the
companion was busy. The scripts, screenshots, and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\browser-wake-during-followup-20261213`. Physical phone audio and timing
remain part of owner acceptance.

## Compact guidance on recorded voice and delegated work (2026-12-13)

The Windows Docker trials compared the earlier terminal and capability descriptions with the compact
descriptions. Each pair used the same recordings, fixture contents, approval scope, and local CPU-only
Ollama model. The two models were `qwen3.5:9b` and `qwen3.6:35b`. Both used a 12,288-token context,
zero temperature, and local Faster Whisper. These are individual acceptance runs.

### Missing calendar utility

The spoken request asked Agency to look for optional iCalTool, then read the workshop calendar if it was
unavailable. Both 9B runs and the compact 35B run completed with three approved terminal commands.
The lookup reported the missing utility, the calendar receipt verified the UTC source time and room, and
local readback gave **17:45 Singapore time, Cedar Room**. The calendar file stayed intact.

| Model | Previous first input tokens | Compact first input tokens | Result |
| --- | ---: | ---: | --- |
| Qwen3.5 9B | 1,585 | 1,268 | Both passed. Total input tokens fell from 5,362 to 4,479 over four calls each. |
| Qwen3.6 35B | 1,595 | 1,276 | Compact passed. The earlier variant requested a filesystem-root search, which the fixture denied before execution. |

The root-wide proposal is recorded as a scope failure for that run. Only the approved utility lookup
executed. First input counts precede terminal results. Later counts include directory listings, which also
showed the evidence files created by the runner. The fixture, audited decisions, and replies are under
`%LOCALAPPDATA%\OpenAgency\voice\extended-guidance-comparison-20261213`.

### Combining app and terminal data

The same recording requested the supply list from a paired Notepad fixture, followed by a reviewed terminal
read of `stock.csv`. All four runs listed and read the authorized window first and made one approved Bash
read. The source file hash stayed intact. Local speech read back only the shortages, **six tape units and
three clips**.

| Model | Previous input tokens | Compact input tokens | Model calls per run |
| --- | ---: | ---: | ---: |
| Qwen3.5 9B | 8,195 | 6,927 | 5 |
| Qwen3.6 35B | 8,211 | 6,951 | 5 |

The opening tool payload shrank from 4,421 to 3,041 bytes. That payload offered `run_command` and
`agency_capability` in all four runs. The paired app reads exercised the companion protocol with a fixture
window. This comparison overlapped delegation work on the shared Ollama server, so its elapsed times are
recorded as observations.

### Workflow delegation and spoken readback

The paired voice client asked for Inventory Check without giving the agent its ID. The owner approved the
protected launch. The workflow delegated a single `cat /uat/source.txt` read to a scoped Main Agent
snapshot, under a separate command review. The terminal receipt returned **copper meadow seven**. A
tool-free downstream worker copied that exact value and source into the briefing. The paired client then
asked for the value and received the verified spoken reply from the saved outcome.

| Model | Previous input tokens and calls | Compact input tokens and calls |
| --- | ---: | ---: |
| Qwen3.5 9B | 7,774 across 6 calls | 6,815 across 6 calls |
| Qwen3.6 35B | 10,509 across 7 calls | 12,651 across 8 calls |

Both variants returned the same scoped evidence on both models. The compact 35B run made one additional
capability call before launch, and its total input rose despite the smaller opening payload. The first
35B attempts returned the correct words with commas inserted by the offline recognizer. The repeats
compared the exact ordered words, accounting for punctuation and the digit 7, and preserved the raw
transcripts and WAVs. The traces retain both attempts.

## One-shot Operator evaluation of a generated candidate (2026-12-13)

In a disposable Windows Docker fixture, two reviewed Main Agent setup requests created and activated a
one-shot Operator with one bound workflow, one linked goal and fixed input. The timer used local CPU-only
`qwen3.5:9b` for the decision. Agency queued one workflow under the approved plan and stopped at a separate
approval for the two generated-tool test cases. The execution store held no case runs before that approval.

After approval, the candidate passed both supplied cases. The two case receipts were linked to the parent
execution and retained under the owner's goal and the current source/contract fingerprint. A second owner
could not inspect them. The candidate definition and Main Agent's grants were unchanged, and a second
scheduler pass queued no additional run.

The first successful dispatch exposed a contradiction between the saved dispatch status and the evaluation's
summary. The queue receipt now supplies the summary's workflow, goal and execution IDs and reports
`queued`. Existing records with a saved queue receipt get the same summary when read.

The trial also captured a local model putting the workflow ID inside the advisory proposal. Agency
retained the failed decision and created no run. The Operator prompt now names the required top-level
selection field, and the rerun queued the approved workflow. A missing argument on a direct tool call
also used to end the conversation with a model error. Direct and gateway calls now return schema
feedback for missing arguments on generated-workspace operations.

In a fresh recorded request, the Main Agent looked up the saved verification with the candidate and
goal IDs supplied in its fixture instructions. The exact receipt reported two passing cases and the
reply said **Two cases passed the operator evaluation**. Offline transcription rendered the homophone
“past” in one readback. An earlier broad voice question yielded an answer without a successful read.
That case prompted the [follow-up lookup trial](#finding-saved-candidate-tests-by-spoken-name-2026-12-13).

All 151 Operator, generated-tool, and tool-consolidation regression tests passed. The repeat runner,
fixture logs, and retained evidence are under `%LOCALAPPDATA%\OpenAgency\voice\operator-candidate-evaluation-20261213`.

## Finding saved candidate tests by spoken name (2026-12-13)

The existing verification capability accepts a candidate name or a leading part of the name. It searches
the caller's owned goals and linked tool test runs. A full-name match takes precedence. Multiple matching
tool and goal pairs return owned choices for clarification. A unique match uses the existing source and
batch verifier. An explicit tool ID and goal ID still work.

In a fresh recorded Qwen3.5 9B turn, the owner asked “Check the saved tests for the shortcode candidate.
How many cases actually passed?” The workspace instructions contained no candidate or goal IDs. Ollama
called the verifier with `candidate_name: "shortcode"`. The receipt resolved the registered candidate
and the Operator's goal and verified two passing cases for the current fingerprint. Local speech
readback confirmed “The saved tests show two cases were executed, and both passed.”

Regression cases covered a matching name, a shortened name, foreign evidence, and ambiguity across
owned test goals. The run, speech, and audit are under
`%LOCALAPPDATA%\OpenAgency\voice\named-candidate-voice-evaluation-20261213`.

## Android device trial preparation (2026-12-13)

A clean staging copy of the Android project passed `assembleDebug` and `lintDebug` on Windows.
Android Build Tools verified the APK's v2 debug signature. The APK targets Android 15, supports Android 9
or later, and includes native wake runtime libraries for ARM and x86 in both 32-bit and 64-bit builds.
The exact APK installed on an Android 15 emulator, opened the pairing form, and declined a plain HTTP
address with “Enter the private HTTPS server address.”

The running Windows backend returned HTTP 200 for health, the companion page, hands-free script, and
sample wake assets on loopback. ADB detected no physical phone. The Windows session running the test did
not have access to Tailscale Serve. Physical pairing, lock-screen capture, and glasses routing still
require a private HTTPS address the owner can reach and the actual devices.

The APK, SHA-256 manifest, build output, and emulator UI results are under
`%LOCALAPPDATA%\OpenAgency\voice\owner-android-package-20261213`.

## Revoking an open companion microphone (2026-12-13)

The baseline kept open microphone connections until an idle timeout if the owner revoked pairing before commit.
It also returned the saved transcript receipt if pairing was revoked just after the turn was saved.

On a disposable Windows instance with Uvicorn over loopback, the native-header connection closed 2.000 seconds
after revocation while waiting for audio. The browser-protocol connection closed in 2.047 seconds while still
receiving frames. Both sent close code 1008, created no turn, and left a separately paired device connected.
An API regression also revoked a device after the transcript was saved and verified that the owner retained
the single saved turn while the revoked device received a close instead of its receipt.

The trial used the standard pairing and revocation endpoints, synthetic PCM and disposable in-memory state.
The runner and JSON result are under `%LOCALAPPDATA%\OpenAgency\voice\voice-revocation-uat-20261213`.

## Recovering the local assistant after Docker stops (2026-12-13)

When Docker was reachable on Windows again, the backend, browser runtime, PostgreSQL, Redis, and
containerized frontend were still stopped. All five had exited at the same time, with no restart policy.
Starting the existing containers restored both health endpoints, the Assistant setup page, the companion page,
and its wake model. The backend container could reach the host Ollama server and load the local transcription
model configuration.

The Compose services now use the same restart policy as the long-running bridge. The running local containers
received that policy in place. A disposable container with the same setting restarted once after its process
exited and stayed stopped after an explicit stop. Compose validation kept the one-time speech installer free of a
restart policy. The test used an isolated process exit. A full Docker engine restart with the new policy,
Windows sign-in behavior, and phone access over private HTTPS remain unverified.

A disposable Main Agent context inside the restored backend image paired a native-protocol client over loopback.
The client sent a synthetic spoken triangle question. Faster Whisper transcribed it, local Ollama returned
three sides, and a second offline transcription matched that answer from the eSpeak PCM. Each run saved one
user message. The first in-process client harness ended its background task before a reply. The successful runs
used a live Uvicorn socket so the turn could continue after the microphone connection closed.

| Qwen3.5 9B profile | Transcript after commit | Verified text after commit | First reply PCM after commit |
| --- | ---: | ---: | ---: |
| Runner defaults, cold | 3.50 s | 78.99 s | Unmeasured |
| Saved settings, cold | 3.94 s | 27.05 s | 27.09 s |
| Saved settings, warm | 3.56 s | 15.03 s | 15.07 s |

The saved fixture used 12,288 context tokens, disabled thinking, and ran on CPU. The default runner used a
131,072-token GPU context. The runs establish recovery and characterize these configurations. Several settings
differed, and the timings measure the synthetic clip from commit to network output.

The trial output is under `%LOCALAPPDATA%\OpenAgency\voice\docker-recovery-uat-20261213`.

## Android spoken acknowledgment and verified answer (2026-12-13)

With the Android 15 emulator screen off, “Hey JARVIS” opened a fresh request to total the scores in a
local CSV. The app received one accepted transcript from Faster Whisper and played the first acknowledgment
audio 0.84 seconds after the saved transcript timestamp. Offline speech recognition recovered “I got your
request. I'll let you know when I have an update.” The recorded HTTPS request identified the accepted turn.

Local Qwen3.5 9B requested approval for one terminal read. After the app was force-stopped and hands-free
mode re-enabled, it restored the original approval. The acknowledgment count remained one. Approval
produced one terminal receipt and one saved spoken answer. The CSV totals 44, the saved reply said
“The total is 44,” and offline recognition recovered 44 from the emulator's audio.

The first attempt verified the acknowledgment and re-arming but produced a wrong total of 45.
The speech transcript asked for the total for all teams without repeating the numeric column name.
The existing receipt verifier now handles that request when the grouping field identifies the only
other column in a complete read. It still declines an unspecified measure when several columns are
available, a mismatched path, a partial read, and malformed data. The repeat used the same recorded
request and unchanged CSV.

Both the fixture build and the separate signed APK passed assembleDebug and lintDebug. The signed APK
installed and showed the expected HTTPS pairing form. The voice trial exercised the privately paired
emulator using an isolated certificate and backend. Physical microphone and speaker timing remains open.

The scripts, captured audio, and results are under `%LOCALAPPDATA%\OpenAgency\voice\android-acknowledgment-20261213`.

## Sharing the local recognizer during overlapping voice requests (2026-12-13)

A live transcription preview and a submitted recording started together on a cold backend process.
Both entered the Faster Whisper loader. The in-process cache retained a model once loading finished,
so overlapping misses had opened two instances of the same weights.

The change serializes model acquisition and keeps two decoding workers on the shared CPU model. In
three fresh processes per configuration, every preview and committed transcript was identical across
all runs. A steady tone produced no speech in every run. Medians are shown for the timed synthetic
overlap. The memory measurement covers the whole Python process.

| Recognizer | Model loads | Peak memory | Preview text | Submitted transcript |
| --- | ---: | ---: | ---: | ---: |
| Previous behavior | 2 | 1,524 MiB | 3.93 s | 4.00 s |
| Shared model, one worker | 1 | 857 MiB | 4.07 s | 4.24 s |
| Shared model, two workers | 1 | 1,040 MiB | 3.67 s | 3.74 s |

The comparison used local Faster Whisper, a fresh process for each run, and a short delay at model
construction to reliably overlap the requests. The model and both decoding settings were held
constant apart from the worker count. Forty-four speech, companion API, and voice dispatch tests
passed. The comparison runner and results are under `%LOCALAPPDATA%\OpenAgency\voice\cold-recognizer-overlap-20261213`.

Two separate paired microphone connections repeated the overlap through live local WebSockets. The
first connection sent preview audio and left its conversation empty. The second committed a triangle
question while the recognizer was loading, received one persisted transcript 3.85 seconds after
commit, and got the correct three-sides answer from local Qwen3.5 9B. The spoken output confirmed the
answer, and the process loaded the transcription model once. The preview covered the first three
seconds of its utterance. The first offline test assertion expected words beyond that prefix and
was corrected to check the scope advertised by the actual preview.

## Recovering a lost Android recording receipt (2026-12-13)

A privately paired Android 15 emulator sent a screen-off voice request. A disposable HTTPS fixture closed
the microphone WebSocket twice after the backend accepted the recording, withholding the first receipt
and the automatic retry's receipt. The owner could already see one saved turn. Android offered
**Retry recording** in the app and notification. Trials exercised both controls. Each successful retry
returned the same recording and turn IDs with one saved request.

In the completed notification trial, local Qwen3.5 9B proposed a read of a scratch CSV. The fixture
supplied the file at the proposed relative path before approving the original review. The reopened
Android app played the saved result, 44 points, from one terminal receipt. The initial voice tests
also exposed a misheard filename and a reply with contradictory totals. The receipt verifier now
accepts a comma as well as a period after the dictated filename and directory clause. Two focused
regressions passed, including the wrong-source and ambiguous-column cases.

The fixture and owner APK passed assembleDebug and lintDebug. The owner APK has a verified debug
signature and opened its HTTPS pairing form on the emulator. Physical phone and glasses testing is
still open. The recording clips are retried from memory while the microphone service is active.

Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\android-voice-receipt-retry-20261213`.

## Recovering a missing file through paired voice (2026-12-13)

A paired microphone request named scores.txt and asked Agency to look in the current folder if the
file was missing. Local Qwen3.5 9B proposed a terminal read with an echo fallback. The reviewed
command exited zero, but its receipt only contained “File not found.” Earlier filename trials had
also proposed speculative names or a combined recursive search and file read.

Agency now recognizes the failed read in this situation. It can prepare a separate, shallow
directory-listing review in the same approved working folder when the spoken request asks for that
fallback. After that review, local Ollama saw the listed scores.csv and unrelated notes.txt. It
asked aloud whether to read scores.csv. Both terminal receipts belonged to the original voice turn.
Neither command read the alternative file, and the scratch source was unchanged.

In a recorded follow-up, the fixture owner confirmed scores.csv. A new review authorized only that
read. The receipt contained all four rows, the saved reply was “The total is 44,” and independent
transcription of the streamed reply recovered the same answer. The two requests retained their own
turn IDs and receipts. The first run's readback assertion used an overescaped regex and rejected
the correct transcript. The runner now checks the numeric words correctly.

The Main Agent, conversation API, and approval continuation suite passed 152 tests. The runner and
output are under `%LOCALAPPDATA%\OpenAgency\voice\spoken-missing-scores-20261213`.

## Delegating a read when the shell masks a missing file (2026-12-13)

A paired voice request launched the protected Inventory Check workflow after the owner's approval.
The workflow delegated one read to its scoped Main Agent. The owner separately approved the terminal
command. The shell returned exit zero and status ok, with stdout “File not found” from its echo
fallback. In the baseline, the child and parent both completed and the downstream briefing reported
“File not found” as the verified value.

In the repeat, required terminal evidence recognized that no file had been read. The child and
parent both failed. The downstream briefing did not run, and the original process code, output,
and command remained available in the tool receipt. The check applies to native tasks configured
to require a successful terminal result.

The fixture owner provided the source and retried the failed child task through the execution API.
The replacement requested a fresh approval for the same scoped read. Local Qwen3.5 9B copied the
verified value into its structured result. The replacement had one completed terminal receipt
whose stdout was “copper meadow seven.” The downstream task carried forward that value and
/uat/source.txt and completed the briefing. The original failed execution remained in history.

The retry was verified through the execution API in the disposable fixture. The native runtime,
Main Agent, child-workflow, and architecture regression suite passed 199 tests.

The paired request, parent and child execution receipts, and retry result are under `%LOCALAPPDATA%\OpenAgency\voice\delegated-missing-terminal-evidence-20261213`.

## Spoken workflow failure and retry guidance (2026-12-13)

In a disposable Windows-hosted runtime, a paired companion sent a spoken Inventory Check request.
The fixture owner approved the protected launch and scoped terminal read separately. Both the parent
and the delegated child failed when the source file was absent. When the companion resumed its event
stream from the original voice turn, the baseline audio only said “Workflow Inventory Check failed.”

In the repeat, local speech read the same workflow status plus the verified reason and recovery step.
The audio said the required input file was missing and directed the user to provide it and retry in
Workflow Runs. The owner then asked aloud what went wrong. Qwen3.5 9B explained the missing input using
the saved failure in that conversation, and independent transcription confirmed both spoken replies.
After the fixture owner supplied the file and separately approved the retry, the replacement workflow
completed with the verified value “copper meadow seven” and its source path in the downstream briefing.

The baseline and updated event receipts, WAV files, and runner are under
`%LOCALAPPDATA%\OpenAgency\voice\spoken-delegation-failure-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\spoken-delegation-guidance-20261213`.
This exercised the paired companion protocol with synthetic audio.

## Rerunning a failed workflow by voice (2026-12-13)

After a protected Inventory Check run failed on a missing input file, the fixture owner supplied the
file and said “I put the file in place. Please run the same check again.” Two workflows were visible
to local Qwen3.5 9B. In the baseline, Qwen said the Inventory Check was queued again, but Agency
recorded neither a new approval nor a new run. A receipt check caught the same unsupported claim
in the first candidate. Qwen still failed to request the review on its correction pass.

The updated harness matched the rerun to the one previously reviewed launch in the conversation.
It prepared a fresh review for the same workflow and approved inputs. Only after the fixture owner
approved the launch did the replacement parent start. The child then required a separate terminal
review. The audit recorded one successful terminal read with stdout “copper meadow seven.” The
downstream briefing preserved the exact value and `/uat/source.txt`. The original execution remained
failed and the other visible workflow did not run.

The companion played the completed status. On a new spoken follow-up, Qwen read back the value and
source from the saved result. Independent transcription recovered “coppermeadow7” and “slash uat
slash source dot txt.” The fixture initially compared the audio transcription to the literal spaced
value. The replay verifier now checks the spoken equivalent and requires exact value and path in
the saved reply and workflow evidence.

The paired stream used synthetic microphone input on Windows. The baseline and successful trial are
under `%LOCALAPPDATA%\OpenAgency\voice\paired-voice-workflow-rerun-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\paired-voice-workflow-rerun-reviewed-20261213`.
The broader rerun guard suite passed 198 tests. The final review verification suite passed 97 tests,
and the added case for preserving approved inputs and requiring a fresh review passed separately.

## Rerunning the most recent reviewed launch by voice (2026-12-13)

Two reviewed Shift Handoff runs in the same conversation produced “red apple” and “silver river.”
In the baseline, “Please run it again” returned a saved note. There was no new review or execution.
One baseline returned the newer note and a second baseline returned the older one.

In the controlled repeat, the fixture owner used the conversation approval API to set up both prior
runs. With the default local Qwen3.5 9B profile, the paired synthetic voice request prepared a new
review with the exact input “silver river.” Its review linked to the second execution. The third
execution appeared only after the new approval and returned that note. Both original results stayed
in history. A fresh spoken readback returned “silver river” without creating a fourth run.

A regression also reversed the order of the two completion records. The review still selected the
latest launch's inputs. The regression suite passed 208 tests and the final launch-order case passed
on its own. A full-audio candidate trial encountered a separate model draft that described the second
named launch as running before any review. Using the regular approval API for setup made the baseline
and repeat directly comparable for the spoken rerun.

The controlled baseline and repeat are under `%LOCALAPPDATA%\OpenAgency\voice\paired-voice-rerun-seeded-baseline-20261213`
and `%LOCALAPPDATA%\OpenAgency\voice\paired-voice-rerun-seeded-verified-20261213`. The repeat includes
the approval and execution receipts, result JSON, and spoken readback WAV.

## Verifying a fresh named workflow launch by voice (2026-12-13)

The earlier fully spoken trial exposed a draft that said “Running the shift-handoff workflow with
note set to Silver River.” No review or execution existed for that voice turn. Another attempt
repeated capability searches for a saved workflow that was already visible to the Main Agent.

In a controlled paired voice run, the fixture replayed the captured draft as one model response.
Local Qwen3.5 9B then produced the corrective call through `agency_capability` and `agency.workflow.run`
with the exact note “Silver River.” Agency created a fresh approval, and the workflow executed only
after the fixture owner approved it. The result and the spoken follow-up agreed.

In a separate synthetic voice session on Windows, every model response came from local Ollama.
The owner asked aloud for “red apple,” then “Silver River.” Both calls used the verified workflow ID
and carried the intended values. Before the second approval, the companion's audio said approval
was requested for the protected Shift Handoff workflow. After approval, the saved result was
“Silver River.” “Please run it again” created a third review linked to the second launch. The third
run and the spoken readback returned the same value.

The controlled replay, full voice session, review audio and result receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-named-launch-exact-match-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\voice-named-launch-full-20261213`. The conversation, tool
consolidation, workflow review, and architecture suite passed 210 tests.

## Durable and distinct spoken workflow reviews (2026-12-13)

A paired voice request started Inventory Check, then a second request started Pantry Snapshot in
the same conversation. Each parent launch was approved separately. Both delegated the same scoped
terminal read to their own child execution. In the baseline, the first review expired about four
seconds after its worker suspended. The local recovery loop treated the waiting child as a worker
that had stopped heartbeating and failed its parent.

The updated control plane verified the persisted wait and review and kept the first approval
pending for 34 seconds, until the user stopped it. Both reviews were pending long enough to
request their PCM audio streams. One cue identified Inventory Check and the other Pantry Snapshot.
Both named the delegated inventory inspection and said a terminal command needed review. Requests
pairing either review ID with the other voice turn failed with HTTP 409. Review audio omitted the
file path and command arguments.

Spoken Stop cancelled Inventory Check and its child without a terminal call. Its review could no
longer be heard or approved. Pantry Snapshot stayed pending, and the owner approved its own child.
It produced exactly one successful terminal receipt and the verified value “copper meadow seven”
from `/uat/source.txt`. The companion spoke the completion of Pantry Snapshot.

A regression exercised a decision saved before the wait was resolved. Repair resumed that saved
continuation, and the legacy abandoned-worker test still expired a wait without durable records.
The final execution and conversation suite passed 118 tests. The overlap used synthetic audio
with real Qwen3.5 9B on Windows and local recovery enabled.

Baseline and repeat receipts and the two review WAV files are under
`%LOCALAPPDATA%\OpenAgency\voice\scoped-delegated-review-voice-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\scoped-delegated-review-durable-20261213`.

## Recovering delegated voice reviews after an API restart (2026-12-13)

A disposable PostgreSQL deployment used the same backend and database images as the Windows
installation and applied the current migrations. Two paired voice requests launched Inventory
Check and Pantry Snapshot. Both delegated one scoped terminal read. Inventory's child review
remained pending. The fixture interrupted Pantry's approval flow after the approved decision was
saved and before its wait was resolved. Docker recorded signal 9 and exit 137 for the API process.

The baseline recovered Pantry's execution and the original pairing, but no workflow completion
message reached the conversation. Its event stream timed out waiting for the Pantry turn's
completion, even though the terminal receipt and workflow result were stored in PostgreSQL.

On repeat, the same pairing heard the saved Inventory review. Its voice Stop cancelled Inventory
and its child before any terminal call. Pantry's saved approval resumed after startup and produced
one successful terminal read. The conversation restored Pantry's completion message on its
original voice turn. The companion played that completion, then a fresh spoken question read
back “copper meadow seven” and `/uat/source.txt` from the saved result.

The regression covers concurrent recovery of the same completion and preserves the result in a
follow-up's context when the execution finished before the question. It exercises saved approval
and completion records with synthetic voice, local Qwen3.5 9B, and a replacement API process.
The workflow conversation, child waits, and architecture regression suite passed 85 tests.

The baseline, Docker lifecycle receipts, and successful PCM readbacks are under
`%LOCALAPPDATA%\OpenAgency\voice\sql-delegated-voice-restart-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\sql-delegated-voice-restart-verified-20261213`.

## Model-led archive recovery from paired voice (2026-12-13)

A paired companion streamed synthetic speech to the Linux backend on the Windows workstation. The user asked
for `scores.txt` and pointed JARVIS to `archive/scores.csv` if the first file was missing. Local Faster Whisper
transcribed both filenames. A same-named CSV in the scratch root contained a different total of 99.

Local Qwen3.5 9B used `run_command` to check the original file, list the archive, and read the archived CSV. Each
command received a separate owner review and a receipt on the original voice turn. The first model-led reply
identified the archive file. The comparison and final repeat both spoke the verified total of 44 points, and
both scratch CSV files remained intact.

A comparison with a deterministic archive-listing rule reached the same result with the same number of reviews.
The model-led replay showed that the existing terminal contract was sufficient, so the experimental rule and
its extra prompt were removed. An earlier control was inconclusive because Ollama returned HTTP 404 during
continuation. The comparison used the saved daily model profile.

The first receipt returned exit code zero and `scores.txt not found` because the command supplied a shell
fallback. The shared receipt checker now recognizes that exact filename-specific message when it matches both
the reviewed command and its output. Workflow steps that require a successful read can then report missing input.
The conversation, workflow execution, approval continuation, and consolidated tool suites passed 231 tests.

Trial receipts, the model-led comparison, the repeat fixture, and its readback WAV are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-moved-file-model-only-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\voice-moved-file-release-20261213`.

## Immediate learning and owner-scoped recall (2026-12-13)

A paired companion sent synthetic speech to faster-whisper and local Qwen3.5 9B through the Linux backend on
the Windows workstation. The baseline used the side-door instruction in the same lunch conversation and stored
zero durable records. When asked to remember “Market Basket” as a heading for future grocery lists, it said it would
remember, made no tool call, and omitted the heading from a fresh chat. A prompt-only experiment reached the existing
memory capability, supplied a topic in the scope field, and still claimed the rejected save was successful.

The Main Agent now uses the existing memory operation through the consolidated capability. A draft claiming a save
after an explicit remember request gets one opportunity to obtain a receipt. If the operation remains unverified,
the reply reports that state. A separate scope regression puts two owners' memories under the same agent ID and
verifies that the foreign record stays out of recall. Conversation recall selects active, scoped, non-sensitive
records. Memory writes check the authenticated owner, and saves retain their source conversation and message.

A stored Market Basket preference survived a PostgreSQL API restart, but the first fresh voice turn omitted
the heading even though the preference was in the model prompt. A focused repeat with the same saved preference
passed when the Ollama turn received memory beside the current-turn instructions. The seeded recall required
one model call, used the existing prompt budget, and spoke “Market Basket.” The first placement and the revised
placement have separate trial records.

The full repeat passed eight paired-voice turns in disposable PostgreSQL on the same local model. The lunch
detail stayed in the conversation, produced zero durable writes, and was still available when the original
pairing rejoined after API replacement. In a separate turn, JARVIS used the memory receipt to confirm one
active user-scoped preference linked to the source voice message. A fresh conversation spoke “Market Basket.”
A one-off “Weekend Supplies” title took precedence for its own turn. A separate owner saw neither the record
nor the heading in the model prompt. A final fresh conversation spoke “Market Basket” again and the saved
record stayed identical.

The successful save took three model calls, including the receipt recovery, and 29.83 seconds from the voice
commit to the final text. Fresh recall used one model call, 1,536 input tokens, and 8.81 seconds to final text
before speech readback. The current recall also supplied the preference to the rejoined lunch turn. Selective
recall for unrelated tasks remains an acceptance item.
The conversation, memory service, memory API, and consolidated tool suites passed 196 tests.

Baseline, prompt comparison, and restarted voice evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\immediate-learning-baseline-20261213`,
`%LOCALAPPDATA%\OpenAgency\voice\immediate-learning-recall-placement-20261213`, and
`%LOCALAPPDATA%\OpenAgency\voice\immediate-learning-sql-completed-20261213`.

## Selective memory recall in paired voice (2026-12-13)

A disposable control and candidate used the same installed Qwen3.5 9B profile, paired voice input, and
five utterances. The owner had a recent preference for the Market Basket grocery heading, 12 newer workshop
shelf memories, and a 30-day-old fact that the garden project binder was violet.

The control loaded the grocery preference and shelf memories on every turn. It omitted the saved grocery
heading in the reply and guessed green for the binder. With selective recall, the lunch turns used conversation
history, the grocery reply spoke “Market Basket,” and the older binder fact reached the prompt and was spoken
as “violet.” The arithmetic answer was nine. No unrelated durable memories reached the lunch or arithmetic
prompts. The shelf memories stayed out of all five candidate prompts.

| Voice turn | Control input tokens | Selective recall input tokens |
| --- | ---: | ---: |
| Lunch context | 1,644 | 1,486 |
| Lunch follow-up | 1,676 | 1,517 |
| Fresh grocery list | 1,647 | 1,547 |
| Older binder fact | 1,636 | 1,537 |
| Arithmetic | 1,634 | 1,478 |
| Total | 8,237 | 7,565 |

Ollama reported those input counts across one model call per turn. The two trials shared the local runner, so
the comparison measures prompt size and task accuracy. It provides no isolated latency estimate. The live
profiles used lexical selection. The vector threshold remains a separate evaluation for a configured
embedding profile.

The PostgreSQL repeat passed the same five prompt and speech checks. Automatic recall keeps current
conversation context available and looks up owner, workspace, or global memories by request terms. It
keeps the existing permission and active-status checks. The automatic durable-memory prompt is capped
at an estimated 10% of the model window up to 1,200 tokens. Context packs have a separate path.

An isolated on-demand comparison disabled automatic memory injection. The model asked for details on the
plain binder question. With an explicit request to search saved memory, it called the existing
`agency.memory.list` operation, returned the older binder record, and spoke “violet.” The explicit lookup
used two model calls and 3,224 input tokens across both calls. Bounded automatic recall answered the
plain binder question in one model call and 1,537 input tokens in the matched comparison. The two
requests used different wording.
The conversation, intent routing, memory service and API, consolidated tool, and native execution suites
passed 302 tests.

Reproduction fixtures, prompt-presence checks, per-call usage, and WAVs are under
`%LOCALAPPDATA%\OpenAgency\voice\selective-recall-control-20261213`,
`%LOCALAPPDATA%\OpenAgency\voice\selective-recall-candidate-20261213`,
`%LOCALAPPDATA%\OpenAgency\voice\selective-recall-sql-20261213`, and
`%LOCALAPPDATA%\OpenAgency\voice\selective-recall-on-demand-20261213`.

## Daily learning review replay in local PostgreSQL (2026-12-13)

A paired synthetic voice turn stated a standing preference for release handoffs. The first review iteration
missed the preference. A later iteration attempted to generalize a different owner's lunch-only instruction.
The reviewer now annotates explicit standing and one-off evidence, rejects candidates supported solely by
temporary evidence, and stages an explicit standing statement verbatim if the model misses it. Drafts remain
pending review. The foreground reply also checks its save claim against an actual memory receipt.

In the final disposable PostgreSQL trial, the batch returned `deferred` and made no model request while a
foreground turn occupied the conversation runner. The first review used the actual paired voice transcript
and two seeded tool status receipts. Raw tool output and the test secret stayed out of Ollama's prompt. Local
Qwen3.5 9B proposed an owner-scoped pending memory about naming the approved source before listing changes.
The candidate linked to the original voice message. The normal recall content contained the review count,
and the preference remained a draft in metadata.

The fixture interrupted the second conversation before its review. That run returned `partial` after saving
the first record. A fresh process kept the first checkpoint, reviewed only the unfinished conversation, and
produced zero candidates for its lunch-only detail. Replaying the day added zero records and made no model
requests. Each fixture owner could read their own daily record. Separate regression coverage exercised
concurrent writes to one daily window. The 187-test regression suite and a focused test covering the
explicit-source fallback and the local model boundary passed.

The repeat used an explicit daily run and synthetic audio. The subsequent trials cover owner review of memory
suggestions and late evidence after a completed day. Physical-device acceptance remains open. The settings are opt-in.

The PostgreSQL lifecycle logs, foreground WAV, bounded model inputs, and persisted replay receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-learning-replay-20261213`.

## Owner-reviewed learning and voice rollback (2026-12-13)

An isolated Windows run used the normal Next.js frontend, PostgreSQL, local Ollama, Faster Whisper and eSpeak.
The fixture staged two daily suggestions from synthetic owner messages. The browser opened the source excerpt in
Memory Ops, saved the exact preference for the heading “Launch Beacon,” and dismissed the second suggestion.
Both decisions returned success and persisted on reload. Chromium checked the review at desktop and phone sizes
with no console or page errors.

Three fresh paired sessions submitted the same synthetic audio request for a rollout checklist. Transcription
of the generated audio found the heading only in the session after the owner saved the preference. The first
session produced a generic heading. After archival through the existing Memory API, the third session also used
a generic heading. PostgreSQL held one saved preference from the accepted suggestion and none from dismissal.

The related backend run passed 164 tests. A focused 31-test Memory API rerun covered the final backend edit.
The frontend selection passed 10 tests. Regressions cover non-owner and API-token writes, a changed source or
suggestion version, duplicate decisions, forged review metadata, and a non-memory candidate submitted as a
preference. This trial used a staged fixture and simulated paired audio. Daily generation was exercised in the
previous trial. Activating evaluated procedures still needs an end-to-end trial.

The run receipts, audio and browser screenshots are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-learning-owner-review-20261213`.

## Late learning correction and restart (2026-12-13)

The Windows trial used disposable PostgreSQL and the installed local Qwen3.5 9B profile. Two owners had daily
checkpoints. One owner had a pending release-checklist heading suggestion, a dismissed book-list suggestion,
and a saved meal-plan preference they had archived. The fixture then inserted a correction timestamped inside
the completed day, replacing “Cedar” with “Birch.” The worker reached a real Ollama result and was killed
before its write. A new worker loaded the same checkpoint and confirmed its original review was intact.

While a fresh paired voice turn was active, the review deferred with zero model calls and zero writes. Both
synthetic voice turns correctly answered “12 plus 7 is 19.” From audio commit to playable reply, the baseline
took 20.87 seconds and the run with a deferred review took 13.36 seconds. The baseline ran first. These two
measurements demonstrate that the turn completed while the job yielded and do not isolate a latency effect.

After the voice turn, the review updated one conversation and left the other owner's checkpoint unchanged.
Qwen linked the new heading to the earlier suggestion. The proposal stayed pending, Cedar became superseded,
and a save attempt using the earlier review was rejected. Pine stayed dismissed and the saved Sage record
stayed archived. Model proposals supported only by old evidence did not reappear. An unchanged replay wrote
nothing and made zero Ollama requests.

The source checkpoints, interrupted and restarted model traces, paired audio, and final receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-learning-late-evidence-20261213`.

## Reviewing and rolling back a Persona procedure by voice (2026-12-13)

The disposable Windows backend used PostgreSQL, local Qwen3.5 9B, Faster Whisper, and eSpeak. An imported
Persona carried an inventory procedure and an unrelated stationery section. The Main Agent rejected a binding
to the imported draft. The owner approved two Persona versions, then used the existing agent review operation
to activate each exact section with its trigger phrases. The application stayed up during activation and
rollback. The agent retained its original core instructions and tool grants.

| Fresh paired session | Spoken result |
| --- | --- |
| Baseline | Five crates passed and three were damaged |
| First version active | Three damaged |
| Second version pending review | Three damaged |
| Second version active | Eight in all |
| Related question without the trigger | Five passed, with an explanation of the damaged crates |
| Same handoff request from another owner | Five passed and three damaged, matching the baseline |
| First version restored through approval | Three damaged |

A duplicate review of the second binding failed with HTTP 409. The model traces show the selected section
only in matching owner turns. The unrelated section reached no model call. The matched baseline, first
version, and second version each used one task model call. Those inputs were 1,471, 1,603, and 1,625 tokens,
respectively. Local speech recognition retained the numeric results while mishearing some words.

Early replays showed that the model could see a procedure and still skip a requested heading or include both
source counts when asked for the total only. The last replay attached the approved procedure to the active
request and used an explicit output format for the second version. The related question asked for the passed
count and allowed supporting context. The first automated check overconstrained that case to one number.
A replay verifier checked the recorded response against the actual question and confirmed zero procedure
context. It retained the exact one-count checks for matching procedure turns.

The local artifacts include both earlier attempts, raw trial receipts, paired reply audio, and verified.json
under `%LOCALAPPDATA%\OpenAgency\voice\reviewed-procedure-20261213`.

## Promoting a daily learning suggestion to a reviewed skill (2026-12-13)

The disposable Windows trial ran daily learning on PostgreSQL with local Qwen3.5 9B. Two synthetic owner
messages described the damaged-carton procedure and a completed dry run. The initial fixture led the model
to extract only a formatting preference. The replay clarified the distinction in the review prompt and used
evidence of a calculation method. The model proposed a skill with four steps, both source references, and
a separate validation case.

The owner opened the suggestion in Memory Ops, created one private draft, and reopened it in Persona Factory
after reloading the page. Desktop and phone layouts were checked in Chromium. The final browser run recorded
HTTP 200 for staging and no console or page errors. A duplicate staging request returned the same Persona
and run. The draft retained the exact proposed steps and its validation plan. Separate API tests refused
cross-owner access, stale evidence, and publishing a private draft as a standalone agent.

Four fresh paired sessions used the same synthetic inventory request. The procedure reached only the model
call after the Persona package and Main Agent binding had each been approved. That reply stated the verified
total of 12 damaged units. The baseline first listed carton counts. Other unbound runs also calculated
12 damaged units, so the voice evidence establishes governed reuse and rollback for this case. Rollback
removed the procedure from the next request's context.

The Chromium screenshots, four WAV files, draft and activation receipts, and model traces are under
`%LOCALAPPDATA%\OpenAgency\voice\learning-skill-promotion-20261213`.

## Evaluating a learned skill before approval (2026-12-13)

The disposable Windows stack used PostgreSQL, local Qwen3.5 9B, Chromium, Faster Whisper, and eSpeak.
A seeded daily suggestion described a shipping-gate rule that sends fragile parcels to lane 7. The owner
opened the private draft and ran the comparison from Persona Factory. Each arm used the same model profile,
synthetic input, and JSON expectations. The evaluator executed no tools.

| Model-only case | Baseline | Candidate | Expected |
| --- | --- | --- | --- |
| Fragile parcel at the shipping gate | Lane 2 | Lane 7 | Lane 7 |
| Arithmetic holdout outside the trigger | 5 | 5 | 5 |

The passing receipt survived browser reload. Chromium recorded HTTP 200 for draft creation, evaluation,
and approval and captured the review at desktop and phone sizes with no console or page errors.
Separate regression tests blocked approval for a failed holdout, edited draft, changed Main Agent
instructions, and a receipt belonging to a previous evaluation. They also covered access from a different
owner and confirmed that another owner's binding leaves this owner's comparison current.

A fresh paired voice request returned lane 2 before the evaluation and after Persona approval alone.
It returned lane 7 after the separate Main Agent review activated the evaluated procedure. A reviewed
rollback restored lane 2 on the next paired request. This compares a model-only skill and verifies its
activation over synthetic paired audio. The case leaves physical-device latency and tool-backed skill
evaluation open.

The browser, model and audio receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\skill-evaluation-20261213`.

## Evaluating a learned skill with terminal evidence (2026-12-13)

Persona Factory ran two comparisons against a private daily skill draft on the local Qwen3.5 9B profile.
Each arm used the same synthetic input in a fresh temporary directory. Ollama issued a native
`run_command` call, and Agency's Bash executor read the required file. The receipt persists the result,
the fixture fingerprint, exit status, and verified stdout hash. The evaluator keeps the expected JSON
out of the model request.

| Synthetic case | Baseline | Candidate | Required file |
| --- | --- | --- | --- |
| Fragile parcel, normal lane 2 | Lane 2 | Lane 7 | `dispatch.txt` |
| Sturdy parcel, normal lane 4 | Lane 4 | Lane 4 | `dispatch.txt` |
| Parcel count at the shipping gate, outside the skill trigger | 5 | 5 | `tally.txt` |

The candidate passed both parcel cases. It corrected the baseline on the fragile case. Each receipt
showed an exit code of zero and matching read hashes across the two arms. A regression presented the
correct JSON after reading a decoy file, and the comparison failed. Another regression attempted to
override the fixture working directory. The evaluator denied the command and Persona approval failed.

Chromium submitted the two comparisons and approved the passing receipt. The tool receipts were visible
after reload, and the browser recorded no console or page errors. Synthetic paired microphone and
spoken reply checks on the normal Main Agent path returned lanes 2, 2, 7, and 2 in fresh conversations
before draft, after Persona approval, after the Main Agent procedure review, and after rollback.
The paired requests supplied the parcel description by voice. The terminal reads are from the comparison runs.

The first comparison used a generic tally holdout. A repeat used a parcel-count request that mentioned the
shipping gate but omitted the trigger phrase. It also used multiline dispatch data and a tally with a trailing
CRLF. The terminal receipts normalize line separators before verifying returned text. Both evaluations
passed after that variation. The regressions ran in the backend container, with a separate Windows
command-shell smoke check for UTF-8 and line-ending preservation.

The comparison receipts, Chromium results, and voice recordings are under
`%LOCALAPPDATA%\OpenAgency\voice\skill-terminal-evaluation-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\skill-terminal-near-match-20261213`.

## Auditing the spoken CSV total shortcut (2026-12-13)

The Windows workstation ran the Linux API with local Qwen3.5 9B, Faster Whisper, and eSpeak. A disposable
paired voice session used the normal conversation and terminal review path. The comparison arm disabled
only the final CSV total shortcut in the disposable process. Both arms kept the same model, prompts,
approved commands, source checks, and Stop rules. The reported time spans PCM commit to final reply audio
available from the speech endpoint. It includes recognition, review automation and synthesis. It does not
measure human review time or physical-device playback.

The initial fixtures included an archived same-named CSV with unrelated values. Both arms read the
working-directory CSV through a single reviewed command and returned 44. The shortcut used one model
call and 1,549 input tokens. The model-led arm used two calls and 3,306 input tokens and read back each
row before stating the total. This run took 15.4 s and 23.7 s to reply audio, respectively. The first
run included a colder recognition pass. In both arms, rejection and Stop prevented an unapproved read.
After Stop, the review was cancelled and a late approval returned HTTP 409.

A first correction recording began with “Stop.” The replacement recording merged “Oak only” into an
unrecognized label, and both arms reread the file and asked for clarification. Neither replay measures
the accuracy of the requested Oak subtotal. The controlled follow-up uses a checked “Pine only”
recording and changes the underlying CSV between the first request and the correction.

An approved missing-file read returned a nonzero exit with `scores.csv` in stderr. Both arms exhausted
their recovery and asked which file to read despite that receipt. The shared terminal recovery reply now
reports the filename when its latest receipt establishes a missing source. Existing recovery still gets
a chance to propose a reviewed fallback first. The reply repeats only the basename.

The checked repeat exposed a contradictory result and a scope ambiguity.

| Case | Current path | Model-led path |
| --- | --- | --- |
| All teams, expected 44 | Spoke 44 in 12.5 s, 1,553 input tokens | Spoke 45 as the total and 44 in the breakdown in 22.2 s, 3,302 input tokens |
| Pine only, quoted different group and signed decimals | Spoke 210.1949 in 10.7 s, 1,647 input tokens | Returned 210.1949 in 25.6 s, 3,459 input tokens |
| Pine present in both team and division | Picked the team subtotal, 2.5 | Picked the same team subtotal |

After the approved read, the current path answered in about 0.3 s in both exact cases. The model-led
path took an additional inference and about 13 to 15 s after approval. The current 9B profile keeps the
existing exact-total shortcut. The similar-label case fell outside that shortcut and exposed a
clarification gap. The first automated result check searched for 44 anywhere in the response, so the
contradictory reply initially appeared as a pass. The saved text and audio establish the failure.

In a separate replay, the fixture owner approved the exact `grep` and `awk` command the model proposed
for the correction. It read the changed CSV, selected both Pine rows, and returned 22 from the terminal.
JARVIS spoke 22 without the shortcut, and the file stayed intact. The same replay again spoke 45 for the
whole-file raw read, even though its breakdown gave 44.

The corrected missing-file replay named `scores.csv` and asked for its location. The focused regression
also forces the repeated unsupported-draft path and verifies Agency's receipt-based reply. The
conversation, consolidated-tool, Stop, and voice-recovery suite passed 218 tests.

The original comparison and the checked-repeat receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\terminal-total-ablation-controlled-20261213` and
`%LOCALAPPDATA%\OpenAgency\voice\terminal-total-ablation-corrected-20261213`.

A disposable owner bound a reviewed procedure to the “total points” trigger. The procedure required
checking the file's columns before deciding which rows to use and asking which column the user means
when a label matches two plausible columns. In the same ambiguous case, JARVIS read the CSV and asked
whether Pine referred to team or division. It gave no final total. The clarification took 51.1 s to
reply audio, versus 20.0 s for the model-led answer that chose team. The readback included the source
rows before the question. Traces show the approved procedure in the model request. The fixture then
removed the binding through the same Main Agent review. This was one positive scoped-skill trial with a
substantial latency cost. The stored procedure approval, command receipt, and final WAV are under
`%LOCALAPPDATA%\OpenAgency\voice\terminal-total-verified-shell-20261213`.

## Workflow outcomes in daily learning (2026-12-13)

A disposable PostgreSQL deployment on Windows used local Qwen3.5 9B, seeded conversation-launched
execution records, and a one-record page size. The daily reviewer found the failed run directly in the
execution store before any completion message appeared in chat. Another owner's conversation was
reviewed separately. An execution with a different owner and a trigger pointing at the first conversation
did not enter its review. The normalized evidence contained only scoped IDs, statuses, and completion
times. Unit regressions also excluded foreign origins, mismatched launch workspaces, running executions,
and duplicate chat notifications.

The phase handling the succeeding run was killed after Ollama returned and before the cursor could
commit. Docker recorded exit 137. The next process read the earlier cursor and reviewed the same page.
It first deferred that page for a paired voice question, and local speech returned 19. Afterward the
review advanced one page, kept the dismissed preference, and left the other owner's checkpoint intact.
An immediate repeat made no model request. A backdated completion recorded with a later update time
advanced the cursor once more. Replay then skipped the unchanged window.

The first local model comparison focused on an already dismissed preference and the review discarded
that proposal. A workflow-only revision then used only the two run outcomes. In a separate local replay of
the persisted evidence, the model cited both the failed and successful run and staged a pending lesson
to compare their conditions in a fresh approved run. The outcomes establish how both runs ended.

The PostgreSQL phase receipts and paired WAV are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-workflow-evidence-focused-20261213`. The replay with the focused
workflow instructions is saved as `replay-with-lesson.json` in the same folder.

A Chromium fixture opened the review in Memory Ops, displayed the queued-page count at desktop and
mobile widths, and opened the cited run. The execution API returned HTTP 200, and the browser recorded
no console errors on the final pass. The screenshots live under
`%LOCALAPPDATA%\OpenAgency\voice\daily-workflow-memory-ops-20261213`. The Browser plugin was unavailable,
so the check used Playwright.


## Owner-granted standalone workflow learning (2026-12-13)

An isolated PostgreSQL deployment on Windows paired local speech with Qwen3.5 9B and seeded terminal
execution records for a standalone inventory workflow. With no grant, the daily job skipped those runs. An owner grant to one conversation admitted
two owner-attributed runs launched after approval. A foreign owner and a pre-grant run were excluded.
A row with a mismatched launch workspace was scanned for coverage and withheld from Ollama. The
model received the workflow and execution IDs, statuses, and timestamps for the two admitted runs.
No input, output or error text appeared in its review evidence.

The test killed a review worker after inference and before the cursor commit. Docker reported exit
137. The next worker replayed the same page after deferring for a paired voice turn. The reply said
“12 plus 7 is 19.” Speech arrived 20.7 s after submission. The resumed review staged a lesson to compare
the failed and completed runs in a fresh approved run. A repeat of the unchanged page made no model
request. Revoking the grant hid its receipt links and removed the standalone cursor on the next
review. An earlier dismissed preference stayed dismissed.

The SQL receipts, trial evidence, and paired WAV are under
`%LOCALAPPDATA%\OpenAgency\voice\standalone-workflow-learning-20261213`. A second run with the
pre-inference grant check reproduced the result and reached speech at 20.1 s. Its receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\standalone-workflow-learning-verified-20261213`.

The Memory Ops panel passed at desktop and mobile widths in a disposable Chromium session. The
grant survived reload, revocation returned HTTP 200, and a fresh server read returned an empty
grant. The browser recorded no console errors. Screenshots and the receipt are under
`%LOCALAPPDATA%\OpenAgency\voice\standalone-workflow-memory-ops-bff-20261213`.
The browser skill files were unavailable in this session, so the check used Playwright.


## Busy-day learning and monitor evidence (2026-12-13)

A disposable PostgreSQL deployment on Windows used local Qwen3.5 9B and seeded outcomes across two
owners, two workspaces, and three conversations. One review combined three conversation-linked runs
and twelve runs from its approved standalone workflow. The other conversations each had two eligible
linked runs. The trial also seeded a false conversation origin, mismatched owner and launch workspace,
a pre-grant run, an ungranted workflow, and a mirrored chat notification. Monitor findings used the
existing monitor event writer.

The first pass recorded three reviews and scanned 16 cursor positions. It left one page queued.
The next worker was killed after Ollama returned and before the page committed. Docker recorded exit
137. A fresh worker found the preceding checkpoint and deferred for a paired voice turn. JARVIS spoke
“12 plus 7 is 19” in 20.8 seconds from submission. The replay sent the same scoped evidence to Ollama
and scanned the remaining five positions. It kept the earlier dismissal and both other reviews intact.

A late completion and a monitor finding on an earlier run then advanced two positions. The finding
updated its run's existing evidence identity. Across all model inputs there were 20 distinct eligible
run IDs. Raw outputs, monitor diagnostic text, and fixture IDs outside the approved scopes stayed out
of Ollama. Replay of the settled day made no further model request. The final owner receipt showed
five positions scanned for conversation-launched runs and 14 for granted standalone runs. These totals
include two rejected positions and the refreshed run. Ollama reported 376 to 1,657 input tokens per
completed review call across the three conversations and the replayed pages.

The first trial exposed a comparison that named runs outside its citation list. The reviewer now
reconciles explicit execution references against the authorized receipts. In a full replay, Ollama
named three runs in a lesson and cited two. The saved suggestion cited all three. The replay verified
all six run mentions across the owner's saved review and returned voiced audio in 15.4 seconds.
The nested `citation-replay` folder includes the before-and-after citations and validation receipt.

Chromium showed the two source counts and the cited monitor finding at desktop and phone widths.
The run link opened the original execution, its API returned HTTP 200, and the browser console was
clean. The browser skill files were unavailable, so this check used Playwright.

The SQL and voice receipts and a PowerShell replay script are under
`%LOCALAPPDATA%\OpenAgency\voice\busy-day-learning-20261213`. The Chromium receipts and screenshots
are under `%LOCALAPPDATA%\OpenAgency\voice\busy-day-memory-ops-20261213`.


## Assistant modes and delegated approval receipts (2026-12-13)

Chromium opened the configured assistant in Basic by default. At 1280×800 and 390×844, Intermediate
offered Workflows, Activity and Approvals, and Advanced exposed the full workspace navigation.
Mode selection survived reload, a direct run URL retained its query, and Escape closed the Advanced
mobile drawer and returned focus to its opener. With synthetic microphone input and the browser's
AudioWorklet, the Basic voice control reported the active capture state and released the microphone when
ended. Basic → Advanced → Basic kept one active capture. A denied permission left typing available.

An authenticated Chromium fixture then sent a question through the Basic live microphone path using
a recorded microphone input. Faster Whisper transcribed it, local Qwen3.5 9B answered “12 plus 7 equals 19,”
and the browser played the assistant's decoded audio. The playback check matched that buffer to the
assistant speech endpoint. First answer audio started 31.4 seconds after starting the live session,
including the question and its transcription. The browser recorded no uncaught errors. The receipt and
screenshots are in `browser-audio-proof` under the trial directory. A separate authenticated turn
used Basic's **Stop assistant turn** control during local Ollama inference. The server returned HTTP
200, signalled one running task and confirmed that completed actions were retained. That receipt is in
`browser-stop-proof`.

An isolated PostgreSQL native run approved the configured read-only Inventory lookup before execution and
posted one owner-visible receipt naming the action and reason. The durable approval recorded JARVIS as
the actor. The same trial left an elevated call pending for human review. Local conversation regressions
covered the decision receipt and continued execution, while workflow regressions covered owner
isolation, explicit opt-out and duplicate receipt delivery.

The local backend and frontend were restarted during an idle conversation window. The frontend now
redirects its initial landing to `/assistant`. Live settings confirmed daily summaries and Ollama learning,
workflow schedules and monitoring, delegated approvals, handoff context packs and workflow run-summary
support. The scheduler picked up the previously enabled schedules. The SQL receipt and runtime flags are
under `%LOCALAPPDATA%\OpenAgency\voice\ready-by-default-20261213`.


## Approval receipts and layered memory defaults (2026-12-13)

The voice-first Assistant has an **Approval receipts** panel with the tool, approval reason, timestamp,
and workflow and run details when available. It reuses the conversation and message APIs. The owner
can see the current conversation's decisions and the relevant background inboxes without changing
the active conversation. In an unscoped conversation the panel can show the owner's inboxes across workspaces.
Stored receipts created before the structured tool name are still readable from their original text.

The frontend regression kept a microphone session open while viewing an earlier conversation receipt and a
scheduled receipt from a renamed inbox. It checked the reason, linked run, and exclusion of a different owner and
workspace. Authenticated Chromium repeated the check in Basic and Intermediate using a real microphone capture
path with silent fixture audio. The backend produced both decisions using delegated-approval policy. Opening and
closing the panel with Escape kept the microphone track active. The browser showed only the authorized receipts and
recorded zero uncaught errors. The backend regression also checked duplicate receipt delivery.

Layered memory retrieval became the default in backend settings, Compose, and the example environment.
The main-agent tests verified recall of relevant decisions, open commitments, preferences, and recent summaries.
Sensitive and unauthorized memories stayed out of the prompt. In the Windows deployment, the approval continuation
worker was also enabled after checking for active work and pending authorized continuations. The deployment passed
backend health, speech model startup, and frontend authentication checks. The runtime confirmed layered memory,
daily learning, delegated approvals, terminal-first tools, workflow scheduling, and approval continuation recovery.
Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\approval-receipts-20261213`.

## Basic live voice latency and scheduled inference (2026-12-13)

Basic's authenticated Chromium fixture captured the same synthetic question and used the real local
Faster Whisper, Ollama and browser audio paths. With the recognition model still cold, the browser's
uploaded utterance took 6.45 seconds to transcribe. With the model prepared at startup, its utterance
took 1.96 seconds. A separate test sent the exact same WAV to fresh processes. Transcription took
4.58 seconds cold and 1.62 seconds after a 2.95-second preload. Both runs recognized “What is 12 plus 7?”

The backend initializes its configured local model in the background and shares the same instance
between the startup task, transcript previews, and submitted recordings. The normal voice error
handling applies if the local assets or engine are unavailable.

Both authenticated fixtures played the assistant's own answer in Basic. Another model was resident
on the host during the browser trials, so the total times describe two busy-host runs. The preloaded
run played the reply at 60.05 seconds from Start. Ollama accounted for 52.4 seconds, including
10.94 seconds of prompt evaluation and 0.88 seconds of generation. These figures leave the rest of
the provider time unattributed.

The native scheduler regression starts an Ollama request after one successful tool call. It then
starts a foreground turn in the same backend process. The scheduled inference is interrupted and
retried once the foreground turn ends, with identical model messages and a single tool receipt. This
covers the native backend's own scheduled generation, including a fallback wrapper whose active
provider is local Ollama. External clients and separate worker processes have independent priority.

The browser timing, local speech probe, and focused test receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\basic-voice-latency-20261213`.

## Timed Basic voice briefing with a reviewed terminal read (2026-12-13)

The authenticated Chromium fixture used Basic, the real Faster Whisper model, and the same local CPU-only
Qwen3.5 9B model and 12,288-token context as the Windows deployment. The isolated profile set a 384-token
output cap and named the delivery plan and briefing format in its agent instructions. It recorded one synthetic
utterance. The fixture owner approved the read-only `cat` command after checking that it was bound to the spoken turn.
One terminal receipt recorded exit zero and the source text. The saved response read back the correct dispatch
time, loading door, and contact in three sentences. Chromium matched the final WAV to that answer's message ID,
played all 9.07 seconds, and confirmed the microphone track ended on **End live voice**.

The Windows host showed 3% CPU load before the baseline. Agency had no active user turn, and the Ollama
runner was deliberately warmed before the request. The competing case used the same clip and fixture profile.
An external client requested 256 tokens from the same local CPU runner, overlapping the first Agency model
request for 16.30 seconds. The machine also had a separate model resident on GPU. Both browser runs verified one
upload, one approved terminal read, and the same nine-second spoken briefing.

| Time from end of speech | Idle host | Competing Ollama request |
| --- | ---: | ---: |
| Saved transcript receipt | 2.89 s | 3.83 s |
| First spoken acknowledgment | 7.18 s | 8.13 s |
| Approval shown | 22.23 s | 32.32 s |
| Verified answer began playing | 38.84 s | 46.60 s |

The two saved model events recorded 34.30 seconds total on the idle host and 41.18 seconds under competition.
Ollama left 0.02 and 16.31 seconds unclassified, respectively. Host activity and prompt cache hits also varied
between trials, so the measured difference describes these two runs.

The 121 provider, workflow runtime, turn-control, and documentation checks passed. The local backend was
restarted during an idle window. Health, local speech initialization, and the frontend authentication endpoint
all passed after the restart.

These timings are synthetic desktop browser measurements. The same task and timing need separate validation with
a physical microphone and companion audio output. Trial source, runtime events, audio, and timestamps are under
`%LOCALAPPDATA%\OpenAgency\voice\basic-verified-voice-latency-20261213`.

## Resuming a compacted dispatch handoff after reconnection (2026-12-13)

The isolated PostgreSQL fixture seeded a long dispatch conversation with provisional titles, the owner's
final title **Cedar Atlas**, an earlier gate 6 file receipt, and a recent delivery instruction. A paired
voice turn asked JARVIS to reread the dispatch note and report the current gate and agreed title. The
automatic handoff pack covered 45 older messages. The current prompt kept the older decision and
historical receipt through the pack and included the recent delivery instruction in the raw turns.

The first local Qwen3.5 9B attempt supplied the old gate without calling a tool. Stronger prompt wording
alone gave the same result. Showing historical receipt references without their output led the model
to supply the title as a gate. The final path preserved the original pack evidence and required a fresh
receipt when the user explicitly asked to reread a file identified in the handoff. The model chose the
read-only terminal command, and the owner saw the review before it ran.

The fixture stopped the API with the review pending, updated the source to gate 9, and started a new
API process against the same database. The existing pairing replayed the original recording receipt
and retrieved the pending review audio. The review kept its identifier. Another owner could not open
the pack, and the companion token could not view packs or approve the operation. The owner reviewed
the same command. The original turn recorded one successful terminal read of the updated file and
reported gate 9 with the earlier title. The companion retrieved the final PCM reply. A local Faster Whisper
readback confirmed gate 9, Cedar Atlas, and the recent instruction that the delivery driver would wait
outside. The input in one repeat was transcribed as “career” in place of “courier.” The final audio fixture
used “delivery driver” and verified the full briefing. The physical companion playback check remains open.

All 169 compaction, memory, conversation, approval recovery, and documentation checks passed.

Disposable trial source, model traces, the serialized pack, and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\compacted-voice-reconnect-20261213`.

## Desktop Assistant streams a verified spoken reply (2026-12-13)

Chromium at 1280×900 opened authenticated Basic Assistant and captured a synthetic live voice request.
Local Faster Whisper transcribed the request. CPU Qwen3.5 9B proposed a file read through the consolidated terminal,
and the fixture owner approved the exact command. One terminal receipt returned the delivery plan. The saved reply
reported the dispatch time, loading door, and contact. The frontend streamed audio for that message through the
existing authenticated API route.

The fixture paced the eSpeak HTTP response to make the playback order measurable. Chromium began playing the
9.07-second answer 6.40 seconds before the last PCM bytes arrived. On the first replay, **Stop playback** stopped
a queued audio source and closed the speech process before the server reached the end of the stream. On the second
replay, the fixture returned the existing `audio/x-wav` fallback for the same assistant message. Chromium played it
to completion. The browser submitted one recording and made no duplicate terminal request. The Assistant page
rendered without a framework error overlay or console errors.

The frontend passed 67 focused tests plus type checking and lint. The stream regression exercised signed PCM
samples split across HTTP chunks and cancellation of a response still being read. Playwright used the local Chromium
installation because the Browser skill was unavailable. The fixtures and screenshot are under
`%LOCALAPPDATA%\OpenAgency\voice\desktop-pcm-reply-20261213\desktop-verified`.

## Desktop Assistant shows live transcript previews (2026-12-13)

Authenticated Basic Assistant in Chromium captured a synthetic 6.93-second request through the browser's
live capture path. Local Faster Whisper showed a transcript 4.86 seconds after speech began, while 2.08 seconds
of the recording remained. Ending an earlier capture cleared its preview and released the microphone. The
existing conversation list stayed the same, and the browser sent no finished recording for that capture.

Finishing the second capture sent one recorded turn. CPU Qwen3.5 9B requested an owner review for
`cat /trial/delivery-plan.txt`. The approved terminal read produced one receipt. The saved reply correctly
reported dispatch at 8:45, loading door 6, and Morgan at the dispatch desk. The browser started playing the
verified reply 49.73 seconds after speech ended, including owner review and local inference. The 9.07-second
PCM reply played to completion, and the browser reported no console errors. The backend trace recorded
three transcript previews before the one final transcription and the model's first call.

The backend passed 51 focused checks. The frontend passed 64 focused checks, type checking, and lint.
The local deployment passed backend health and speech readiness checks. The deployed API and browser proxy
both rejected an unauthenticated preview. Physical microphone and glasses playback remain open in the UAT.
The timing report, backend trace, and screenshots are under
`%LOCALAPPDATA%\OpenAgency\voice\desktop-live-preview-20261213\verified`.

## Resuming a busy conversation's daily learning review (2026-12-13)

Disposable PostgreSQL held 101 owner messages in one dated conversation, including two standing preferences
among one-time delivery instructions. An admin dry run reported the first 16 events without creating a durable
review. The first real pass cited the earliest message in a suggestion. The owner dismissed it. Local Qwen3.5 9B
then processed the second page, and the fixture killed the worker before the checkpoint commit. The next worker
started at the same cursor, saw the same evidence, and kept the dismissal.

The reviewer scanned all 101 events in seven passes and kept the second standing preference pending. The
owner's learning receipt reported full coverage, and a different owner could not open it. Local prompt inputs
contained up to 24 conversation items and up to 1,401 input tokens per call in this fixture. An unchanged replay
ran no inference. An event added after completion with an earlier message timestamp advanced the count to 102
and produced a new source-linked suggestion. The one-time directions stayed out of durable memory.

A populated PostgreSQL fixture preserved its original row across upgrade, downgrade, and re-upgrade. A separate
concurrency trial paused a message writer before commit. A second writer waited, and the scan saw both messages
in their commit order. The SQLite repository test verified that a backdated insert and an edit are both visible
after an earlier cursor. Memory Ops component tests verify progress and pending pages in the owner's suggestion
view. The model traces, saved receipts, and restart evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-message-cursor-20261213\verified`.

The local deployment preserved all 1,197 existing message IDs, backfilled the new observation column,
and reported healthy backend, frontend authentication, and local speech readiness. All 63 focused backend
tests and nine Memory Ops frontend tests passed, along with frontend type checking and lint.

## Budgeting daily learning across a workspace (2026-12-13)

Disposable PostgreSQL and local Qwen3.5 9B reviewed three shipping conversations with one conversation page
per pass. A different owner in the warehouse had an independent budget and received a separate receipt.
The shipping owner's first receipt showed 16 of 17 conversation events processed and two conversations
queued. The owner dismissed a suggestion before the next page. A second process attempted that page while
the first held the workspace lease. It made no model call and reported queued work.

The fixture killed the first worker after inference and before commit. A fresh process reopened the same
page with the same linked workflow evidence. Later passes reviewed the remaining conversation and the final
event from the original conversation. Two grants pointed to the same standalone workflow. The receipt
recorded one standalone scan. The second authorized conversation's prompt included its own linked outcome
and owner note. The original dismissal remained recorded. The unchanged pass processed zero pages.

The owner-authenticated endpoint returned three shipping source receipts and zero conversations queued.
The warehouse owner could see only the warehouse receipt. Anonymous lookup was refused. The persisted
checkpoints, concurrent worker result, and model receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\workspace-daily-review-20261213\verified-v2`.

The local deployment migrated successfully, retained all 1,197 existing message IDs, and reported a healthy
backend and local speech model. The deployed API and browser proxy refused unauthenticated receipt requests.
The backend passed 64 regression checks. The frontend passed ten Memory Ops tests, type checking, and lint.

## Stopping and resuming workspace learning (2026-12-13)

An authenticated owner stopped a shipping review while the local Qwen3.5 9B HTTP request was in flight.
The request had sent its body to Ollama. The backend cancelled it 225 ms after the Stop acknowledgement.
Another owner's attempt to stop that workspace was refused. The stopped page wrote no summary. A fresh
worker respected the stored hold and made no model request for that workspace and date.

An authenticated Resume started the same conversation page with the same linked workflow receipt. It kept
the owner's earlier dismissal and the completed page. The fixture then sent Stop and Resume after inference
for the next conversation, immediately before its checkpoint write. The PostgreSQL transaction rejected
the old result and kept the completed source receipts. A focused regression also verified that a stopped
workspace did not hold up another owner's review.

Memory Ops component tests exercised both controls and verified the workspace and date in each request.
The backend passed 66 regression tests. The frontend passed ten Memory Ops tests, type checking, and lint.
The timing trace, state transitions, and saved receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\workspace-review-stop-20261213\verified`.

The local deployment preserved all 1,197 existing message IDs and passed backend, frontend, and speech
readiness checks. Both the deployed API and browser proxy rejected unauthenticated control requests.

## Reviewing monitor observations before workflow completion (2026-12-13)

Disposable PostgreSQL and local Qwen3.5 9B shared a one-page budget across three shipping conversations.
The workspace included a linked running workflow and a standalone running workflow with two owner grants.
The reviewer fed Ollama the monitor category, severity, timestamp, and run reference. It kept wrong-owner,
wrong-workspace, and forged findings out of the model input, along with raw workflow output and diagnostics.
The owner could inspect the model's investigation suggestion and open the linked run from its evidence.

After a worker interruption, the next pass resumed the same linked observation. A heartbeat update during
inference left that observation valid. Recounting a legacy cursor picked up the newly eligible standalone
finding once under the older grant. The owner retained an earlier dismissal, and unchanged replay used no
new inference. When the linked run completed, the reviewer added its recorded terminal outcome to the same
run reference and daily receipt. Separate in-memory and SQLite tests verified that a next-day completion
left the earlier day's observation intact.

The backend passed 67 regression tests plus the SQLite date-window check. Ten Memory Ops tests, type checking,
and lint passed. The source traces and owner receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\live-monitor-learning-20261213\verified-v4`.

The local deployment preserved all 1,197 existing message IDs and passed backend health, frontend
authentication, and local speech readiness checks.

## Reviewing goals without workflow executions (2026-12-13)

Disposable PostgreSQL stored five goal-monitor observations for the shipping owner and one for a second
owner in the same workspace. The monitor recorded each observation without a workflow execution.
The review passed the goal identifier, status, category, severity, and timestamp to local Qwen3.5 9B.
The goal objective, raw diagnostics, another workspace's observation, and a finding added through editable
goal metadata stayed out of the review. A regression covered re-observing a legacy finding from the current
monitor condition while retaining the original supervisor decision.

The shipping owner's oldest eligible Main Agent conversation reviewed four observations on the first page.
Their other conversation received the next turn under a one-page workspace budget. A competing process
reported the scope busy while the original worker held the lease. After the worker was killed between
inference and commit, the next process reopened the fifth observation with four earlier observations for
context. The first trial hit the local model's output limit. A repeat with a one-candidate goal-review
schema produced the same concise, source-linked lesson before interruption and after recovery, using 894
input and 172 output tokens on the resumed page.

The owner receipt reported five observations and kept an earlier dismissal. Memory Ops shows the linked
goal and an investigation suggestion that the owner can dismiss. Transferring the goal hid that evidence
from the former owner and withheld the old observation from the new owner's review. An unchanged replay
made zero model calls. Workspaces without an eligible Main Agent conversation remain open in acceptance.

The backend passed 149 regression tests plus nine focused reruns covering scope, monitor behavior, and docs.
The frontend passed 80 Assistant, shell, preferences, and Memory Ops checks, type checking, and targeted lint.
The local deployment created the observation table, preserved the 1,197 existing message IDs, and passed
backend health, frontend authentication, and local speech readiness. Evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\goal-monitor-learning-20261213\verified-v2`.

## Reviewing background approval receipts from the monitor (2026-12-13)

The GPT-6.3 Astra design pass traced Intermediate's **Approvals** shortcut to the Main-agent Monitor and
identified that background receipts required a return to Assistant. The monitor now opens the same receipt
panel from its header. The panel uses the signed-in owner's background inboxes across authorized workspaces.
A workspace-scoped Assistant conversation still restricts the panel to that workspace.

An authenticated Chromium fixture exercised the shortcut at 1440 and 390 pixels wide. It showed the reason
and timestamp for a scheduled read approval, excluded a second owner's receipt, opened the linked run, and
kept Intermediate selected. Escape returned focus to the button. The fixture recorded zero console errors.
The 71 Assistant, shell navigation, and monitor approval tests passed, along with frontend type checking and
targeted lint. The browser receipt and screenshots are under
`%LOCALAPPDATA%\OpenAgency\voice\monitor-approval-receipts-20261213\final`.

## Reviewing workspace goals before the first Assistant conversation (2026-12-13)

Disposable PostgreSQL held five shipping goal observations for one owner and one for another owner in the
same workspace. Neither owner had an eligible Assistant conversation. Local Qwen3.5 9B reviewed four of the
first owner's observations and the other owner's one observation separately. The first owner dismissed a
linked suggestion through the authenticated learning API. A different owner could not open that receipt,
and an unrelated user could not stop the review. The goal objectives and an editable metadata forgery
stayed out of the model input. The job added no conversation.

A competing worker reported the goal review busy. After the active worker was killed between inference
and commit, the next worker received the same fifth observation and preserved the dismissal. An unchanged
pass made no model call. An authenticated Stop cancelled the task reviewing a sixth observation before it
could advance the receipt. Resume processed that observation. The first user conversation then received
its own review under the same budget, and the original workspace goal receipt retained all six observations.
After a goal changed owner, its old observation was withheld from both the former owner's suggestions and
the new owner's review.

The local 9B model occasionally proposed a verification involving a workflow run without a linked run.
Those suggestions require owner review. The trial recorded no resulting workflow action. The acceptance
checklist tracks comparing suggestion quality with the stronger local profile. Evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\workspace-goal-review-20261213\verified-v3`.

Authenticated desktop Chromium used **Agent Memory Ops**, **Summaries**, and **Workspace learning review**
in a fixture with a staged goal suggestion and no conversation. The owner used Stop and Resume, checked the
suggestion's goal link, and dismissed it. The browser recorded no console errors. The fixture supplied
the suggestion text so the UI trial could exercise the real callbacks consistently. Its screenshot and
browser receipt are under `%LOCALAPPDATA%\OpenAgency\voice\workspace-goal-review-20261213\browser\verified-v4`.

The backend passed 71 focused tests. All 11 Memory Ops frontend tests, type checking, and targeted lint passed.
The local deployment added the observation window index, preserved all 1,197 existing message IDs, and passed
backend health, local speech readiness, and frontend authentication checks. The deployed API and browser proxy
refused unauthenticated receipt requests.

## Comparing local models on goals without a linked run (2026-12-13)

The trial replayed four saved goal-only inputs through the daily learning service. They covered one
observation, a page of four, and two resumed pages with new observations. Both local profiles received
the same normalized evidence and prior decisions for each case. A manual check used the returned text
and typed citations to verify that each proposed check relied on the cited goal's record or plan.

With the baseline prompt, CPU `qwen3.5:9b` staged three of four suggestions. Two could be verified from
the goal record or plan. One depended on a workflow run that was absent, and the fourth was discarded
because the model returned an instruction. The installed `qwen3.8:27b` on the GPU staged four lessons
that could each be checked from the cited goal record or recent updates. The 27B baseline took 20.31
seconds on the first request and 2.96 to 3.35 seconds for the later requests. The CPU 9B took 13.91 to
21.75 seconds on the replay. The profiles used different hardware, and their cache and model-load state
varied. The selected Main Agent profile on this workstation was already `qwen3.8:27b` with automatic
GPU selection. Its configuration stayed in place.

An initial prompt variant separated goal-only context from conversation and workflow reviews. The 27B
model hit a CUDA error in that run, recovered through the existing CPU retry, and produced four lessons.
Those requests took 54.36 to 69.49 seconds. The 9B variant still tried to cite an earlier observation on a
resumed page, and its reply was discarded by the evidence check.

The final goal-only schema allows a lesson and limits resumed citations to newly observed evidence IDs.
The model sees earlier observations for context and receives definitions for the categories in the current
input. The reviewer retains prior owner decisions outside the model input. On the final 9B replay all
four cases staged a check that could start from the goal record. Model-reported input fell from 836 to
742 tokens on the fifth-observation page and from 831 to 732 on the sixth-observation page. The active
27B profile repeated both resumed pages successfully with the final schema.

A separate fixture had a replan limit of two, two recorded replans, and no linked executions. The
owner-scoped `agency.goal.get` capability returned the configured limit and plan history, and another
owner was denied. The first 27B reply required the count to exceed the limit. After the prompt included
the monitor's equality rule, both models correctly treated a count of two as reaching the limit.
Ollama recovered from another CUDA error on CPU during the 27B check.

All 125 backend regression tests passed, followed by eight focused goal-learning and documentation checks.
The local backend was restarted with no active runs or recent user turns. It retained all 1,197 message IDs
and passed backend health, speech readiness, and frontend authentication. Evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\goal-review-model-comparison-20261213`.

## Auditing the spoken calendar shortcut and model timeout (2026-12-13)

The disposable companion sent the same synthetic recording over the paired microphone WebSocket in
both arms. Faster Whisper transcribed it, the owner reviewed the exact terminal command, and eSpeak
rendered the final text. The model-led arm bypassed only the final calendar response shortcut. The
calendar export was read-only and included another event with a different room and start time.

The first run used the selected `qwen3.8:27b` settings with automatic runner selection and a 45-second
provider timeout. The first request timed out during a runner transition before a tool call. In the
model-led arm, an approved read led to the correct **17:45 Singapore time, Cedar Room** answer, including
the labelled UTC start time. The follow-up to reread the changed file also exposed a timeout after an
approved read. That turn preserved the receipt and spoke the existing continuation failure notice.

The controlled comparison pinned the same model to the local CPU with a 100-second provider budget in
both arms. This let the comparison measure the response path without changing the deployed model settings.
For the original calendar, both arms verified **17:45, Cedar Room** from the same command. The shortcut
took 0.28 seconds from the scripted approval to available reply audio and used 1,487 model input tokens.
The model-led reply took 25.10 seconds from approval and used 3,492 input tokens. These figures include
the response endpoint and speech synthesis. They describe the fixture's timing before device playback.

With the source events reordered and the Design Review moved to 22:40 UTC, the shortcut spoke
**06:40 Singapore time on December 11 in Maple Room**. The model-led reply spoke the correct clock
time and room and gave December 10 as the UTC date. It omitted the local date. With two matching
events, both arms presented both options and asked which event the owner meant. The clarification
used a table that the speech recognizer did not read back cleanly. The exact calendar shortcut remains
in place for response time and date accuracy. The follow-up matcher now accepts the commas Faster
Whisper inserted in the observed reread request. The test still requires the reviewed source receipt.

On the smaller local 9B profile, the initial calendar question returned an access deferral in both arms
despite the fixture's named export. An explicit voice request for `workshop.ics` reached a reviewed
terminal read in both arms and recovered the filename when the file was absent. Companion approval was
forbidden. An owner rejection and a companion Stop prevented execution of their pending calls. The
late owner approval after Stop returned HTTP 409.

A separate paired reread replaced the export between turns. The 9B model originally repeated the old
room and an incorrect conversion without opening the file again. For an explicit reread tied to the last
turn's single reviewed file, the shared conversation runtime now requires a fresh full read of that path.
The approval still belongs to the owner. The rerun proposed and received one fresh reviewed read and spoke
**06:40 Singapore time on December 11 in Maple Room**. Reply audio was available 0.29 seconds after
approval. The model-led first answer still misconverted the
original UTC time when the transcript fused “read” into the filename. That wording remained outside the
calendar shortcut's exact scope.

A separate paired recording injected the same empty provider timeout seen in the cold trial. JARVIS
saved and spoke “The model timed out while I was working on your request.” No tool ran. A regression
verified that the timeout message is kept for display and omitted from the next model input. The
conversation runtime, cancellation, capability, speech, and documentation suite passed 201 tests after
the fresh-source change. The local backend restarted during an idle window,
retained all 1,197 existing message IDs, and passed backend health, speech initialization, and frontend
authentication. Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\calendar-response-ablation-20261213`.

## Consistent first-run capabilities and graph recovery (2026-12-13)

Browser, interactive terminal, and headless setup now use one Main Agent policy default. Fresh profiles
offer workflow creation and editing through the existing review path, memory, terminal and computer use,
and graph access. The headless test set an explicit workflow editing override and verified that it took
effect. The authenticated browser-setup API test confirmed the defaults and `/assistant` as the entry
route. The focused setup, approval, continuation, and documentation suite passed 53 tests.

The local profile was updated to enable workflow creation alongside its existing editing grant. Both
still use the mutation review policy. The runtime already had delegated read approvals, layered memory,
daily learning, and scheduling enabled. Neo4j and its graph projector were stopped. Starting them let
the projector catch up to 6,214 events, with zero pending or failed. Both now use the same restart policy
as the rest of the local stack. A guarded backend restart preserved all 1,197 existing conversation
messages and confirmed local speech readiness. The live setup API returned `/assistant`.

The Basic and Intermediate voice control now changes its icon and ring for listening, hearing speech,
working, and speaking. The same button ends capture in each state. The frontend suite passed 66 focused
tests, type checking and lint. Chromium verified the distinct treatments at desktop size and static
working feedback with reduced motion at mobile size.

An authenticated Basic browser trial sent prerecorded microphone input through the live capture path.
Faster Whisper transcribed the question, local CPU Qwen3.5 9B answered 19, and the browser requested and
played speech. All six control states appeared, and End returned the control to idle. The reply speech
request succeeded within 34.3 seconds of starting the microphone, including capture and transcription.
Chromium reported zero uncaught errors. Physical phone and glasses acceptance remains open.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\assistant-defaults-20261213`.

## Docker companion relay over private HTTPS (2026-12-13)

The Docker launcher now starts a Caddy relay on host loopback at `127.0.0.1:8092`. The live relay returned
HTTP 200 for the companion page and the local wake model. It returned HTTP 404 for owner login state,
workflow, conversation messages, pairing creation, and token management routes. The device stream still
required authentication. The running container was healthy and bound only to loopback.

An isolated HTTPS proxy forwarded to the same relay configuration. The Pixel 7 browser fixture passed
TLS certificate verification, the same-origin WebSocket check, a one-use pairing exchange, and local
transcription of one synthetic microphone recording. The owner approved `cat workshop.ICS` from the
backend's owner session while the browser was offline. The result was saved to the original turn. The
browser reconnected from its event cursor and streamed the reply. Transcribing the saved audio verified
**17:45 Singapore time in the Cedar Room**. From committing the utterance, the confirmed transcript
arrived at 1.15 seconds and the first reply audio was scheduled at 34.23 seconds. The recording produced
one user turn and one reviewed read, and device revocation blocked subsequent capture.

The conversation API and documentation suite passed 43 tests. The signed Android debug APK matched its
saved checksum. Tailscale on the Windows host reported `NeedsLogin`, and ADB reported zero attached devices.
The HTTPS trial used a local test certificate and browser-supplied audio. The owner's private network,
physical microphone, and glasses audio route still need an acceptance run.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\companion-relay-20261213`.

## Preparing the local Ollama model during voice capture (2026-12-13)

Agency can prepare an installed Ollama model when an authenticated companion starts sending PCM, when desktop
live voice produces a local preview, or when an eligible recording goes into transcription. It uses the selected
profile's model and runner settings in an empty chat request. Requests for the same runner share the in-flight
load. A stopped turn releases its wait, and the shared load may still serve a later request. The original setup
and tool review paths apply to model inference after the recording is accepted.

The Windows RTX 5090 paired-voice fixture used the daily `qwen3.8:27b` profile with a 12,288-token context and
the same calendar recording. Both runs started with the 27B runner absent. In the baseline, the 9B CPU runner
was resident. In the preload run, Ollama had no other resident runner. The baseline emitted the first verified
answer audio 21.54 seconds after submission. The preload run emitted it at 9.61 seconds. The 27B model call's
reported runner load was 15.92 seconds in the baseline and 0.015 seconds with preload. The first spoken
acknowledgment came at 3.69 and 4.20 seconds, respectively.

Both trials approved one read of `workshop.ics` and said **17:45 Singapore time in Cedar Room**. The runner
used the GPU in both cases. The baseline verifier compared Windows and terminal line endings literally and
marked the source check false despite identical calendar lines. The repeat compared the complete lines and
verified the unchanged file. These are individual cold-runner measurements with synthetic microphone input.
Model file caching and initial runner occupancy may affect the size of the improvement.

In the paced trial the preparation began with the first microphone frame of a 6.27-second recording.
After a CUDA error on an already resident GPU runner, the CPU retry exhausted the 45-second model timeout.
JARVIS spoke the timeout and executed no tool. A separate retry using the resident CPU runner completed the
reviewed read and spoke the correct result at 43.34 seconds. The preload preserves automatic placement and
the existing CUDA fallback policy. When Stop was sent while model work was in progress, the paired client
received an acknowledgment, the server cancelled one task, and the only completion was the cancellation
message. There was no tool receipt.

The provider, conversation API, voice recovery, Stop, speech, and documentation suite passed 104 tests.
The frontend conversation suite passed 61 tests, with type checking and lint passing for the client changes.
The local backend restarted during an idle window, retained all 1,197 saved message IDs, and passed the
backend health, local speech initialization, and frontend authentication checks.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\ollama-voice-preload-20261213`.

## Recovering a stalled voice request on the configured backup model (2026-12-13)

The daily profile already configured local Qwen3.5 9B as the backup for Qwen3.8 27B. An isolated paired trial
injected a primary timeout and used the real backup through Ollama. The backup requested and received the exact
terminal read of the calendar file, then gave an incorrect Singapore time. Faster Whisper had joined the lead-in
verb to `workshop.ics`. The existing verified calendar response now accepts that transcription form when the
filename exactly matches its reviewed read. A different source stays outside this response path.

The repeat held the primary request open. JARVIS cancelled the attempt at the configured 15-second voice deadline
and called the installed 9B CPU backup. The owner approved a single `cat workshop.ics` within the original turn.
The unchanged calendar produced **17:45 Singapore time in Cedar Room**, which the companion spoke at 27.96 seconds
after submission. The first acknowledgment played at 4.45 seconds. The audit recorded the backup model and a primary
timeout. A separate Stop during the primary attempt cancelled it after 0.75 seconds and recorded the cancellation
without calling the backup or a tool. The paired trial used synthetic microphone audio, an injected stall, and
an already resident 9B runner.

An uninjected trial with the same policy kept the 27B GPU runner on the primary path. Its cold preload took
17.22 seconds and overlapped the recording and transcription. The first model request finished within the
voice deadline after preload, produced one reviewed read, and the spoken answer started 13.01 seconds
after submission.

The deadline starts after any matching preload and uses the existing retry policy. The backup keeps its configured
request budget. An exhausted chain stores a short user-facing failure and an audit event with categories and model
names. Future prompts omit the failure message.

The 187 regression tests passed. The local deployment now uses the 15-second voice deadline for the daily
27B profile, with its standard 45-second request timeout and the backup's 70-second timeout intact. The
guarded restart preserved all 1,197 existing conversation messages. Local speech and the companion relay
passed readiness checks.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\ollama-voice-fallback-20261213`.

## Carrying voice recovery through a delegated workflow (2026-12-13)

The paired companion asked the Main Agent to launch the protected Inventory Check workflow. The trial
injected a stall in the primary 27B model and used the real 9B backup on the same local Ollama server.
The owner reviewed the launch, then separately reviewed the delegated read of `/uat/source.txt`.
The paired token could grant neither approval. One terminal read returned “silver orbit twenty four,”
and the downstream briefing retained that value and its source. The companion heard the child review
and the completion notice on the original voice turn.

The workflow now carries the confirmed voice origin from the saved conversation into its native child
execution. In the repeat, the 15-second primary deadline still applied after the child suspended for
review. The launch and three child model calls all recorded the timeout and switched to 9B. The
parent and child completed successfully with the same result and one terminal receipt.

The first spoken follow-up was transcribed with “sauce” in place of “source.” The backup returned the
value but omitted the file path. A prompt instruction about misheard fields produced the same omission.
An offline decoder replay on the same audio recovered “source” when given only the preceding workflow's
name and result field labels. Agency now obtains those hints from the saved owned run for the next
recording in that conversation.

The final paired repeat recognized “what value and source did the inventory check workflow return?”
The spoken answer gave “silver orbit twenty four” and read `/uat/source.txt` aloud. The saved result and
downstream briefing matched the single reviewed read. Each of the five primary attempts across the launch,
native execution, and follow-up hit the injected 15-second stall and switched to the installed 9B backup.
The full synthetic trial took 143.29 seconds, including two owner reviews and the five injected stalls.

All 300 regression tests passed. The local backend restarted during an idle window and preserved all
1,197 existing message IDs. Backend health, local speech, frontend authentication, and the companion
relay passed readiness checks.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\voice-fallback-workflow-context-20261213`.
The earlier paired runs and decoder comparison are in `voice-fallback-workflow-handoff-20261213` and
`voice-fallback-workflow-bounded-20261213` in the same directory.

## Reading an approved result aloud during a model outage (2026-12-13)

A loopback-only fixture sent recorded speech through a paired companion. The simulated primary selected an
exact append to a scratch note and the owner approved it. The terminal added “Cedar” once, returned “Cedar
was added,” and stored one tool receipt. The primary then returned HTTP 503 and the configured backup held
its request open until the timeout. The original turn spoke a notice with directions to the saved result.

On the next recording, Faster Whisper originally heard “Read the save result.” Replaying the same recording
with a vocabulary hint sourced from the verified approval recognized “read the saved result.” Agency accepts
the common transcription form as well. The owner heard “Cedar was added” 0.89 seconds after submitting the
recording. Playback used the stored receipt, with zero additional model attempts, preloads, or terminal calls.
Resubmitting the same recording ID reused the response. A late repeat approval returned HTTP 409.

A separately paired owner received an explanation that their conversation had no saved result. Their token
could not play the original conversation's audio. The SQLite regression reopens the approval and message
repositories and verifies that an older receipt can still be read. The fixture injected both model failures.
It used real Bash execution, local Faster Whisper, and local PCM playback.

Trial files are under `%LOCALAPPDATA%\OpenAgency\voice\saved-receipt-readback-20261213`.
The 202-test backend suite and focused SQLite, speech, and documentation checks passed. The idle-window
restart preserved all 1,219 saved messages. Backend health, local speech, frontend authentication, and
the companion relay passed readiness checks.

## Announcing a delegated result after companion reconnection (2026-12-13)

The saved Inventory Check workflow selected its child workflow's short briefing for the originating conversation.
A Pixel 7 Chromium fixture streamed synthetic microphone audio to the backend. The local Qwen3.5 9B model
requested the protected launch and the separate terminal read. The owner reviewed the launch, then approved the
exact read while the companion was offline. The child recorded one read of `/uat/source.txt`. Its downstream
step kept the source and the value “copper meadow seven” in the structured result.

The parent completed while the browser was offline. The same tab resumed the original turn from its saved
cursor and requested one PCM reply for the saved completion. Playback started 1.79 seconds after a 94.42-second
outage in the first full run. The captured audio matched an independent local render of the expected sentence
byte for byte. Faster Whisper heard “copy Meadow 7” in its untuned verification pass and “copper meadow 7” with
the result value as a vocabulary hint. The workflow's review message could no longer be played after completion.
The clean repeat produced identical PCM, began playback 3.80 seconds after an 80.57-second outage, and
returned HTTP 409 for the closed review's speech endpoint. Each repeat saved one completion on the original
turn and made one completion playback request.

The saved-run regression edits the workflow before completion and verifies that the result still uses the
field selected by the launch revision. Other checks cover missing, non-text, excessive, and credential-like
values. Configure the result through the existing workflow definition using the
[runbook](runbook.md#announce-a-workflow-result-in-the-originating-conversation).

The trial scripts, browser screenshots, tool receipts, and audio are under
`%LOCALAPPDATA%\OpenAgency\voice\delegated-result-reconnect-20261213`.

All 212 regression tests passed. The local backend restarted during an idle window and preserved all 1,197
message IDs. Local speech, backend health, frontend authentication, and the companion relay passed readiness checks.

## Measuring recall and removing shadow routing delay from paired voice (2026-12-13)

The fixture used the daily Qwen3.8 27B profile and the deployed Nimble shadow router. It piped the same
synthetic recordings into separate paired conversations and measured time from recording commit to the first
PCM bytes of the saved reply. The baseline made six non-authoritative router calls across seven utterances.
The calls took 5.97 to 7.98 seconds each. The foreground voice path now omits those model calls in shadow mode.
The guard retains the normal tool surface. A recognized bare greeting uses the current utterance, and a
follow-up or an attached source keeps its usual context path.

| Paired request | Baseline first PCM | First PCM with voice shadow scoring omitted | Result |
| --- | ---: | ---: | --- |
| Arithmetic after an unrelated chat | 19.37 s | 15.55 s | Thirteen minus four was nine. The older conversation context still reached this prompt. |
| Recent lunch follow-up | 17.91 s | 1.88 s | The model spoke “the side door.” |
| Older garden project decision | 17.33 s | 1.89 s | The owner's 30-day-old binder fact was recalled as violet. |

These examples used the 27B model in both replies. The provider's loading and queue time varied between runs,
so the router's measured duration and call count isolate the removed work more directly than wall time.
The earlier service used five memory repository queries for the standalone greeting. The candidate made zero.
The 27B CUDA runner reported an illegal instruction on some cold requests. The configured 9B CPU backup answered
them, with cold greetings taking about 45 seconds in two repeats. That remains a separate latency issue.

On the same loaded 9B CPU profile, the matched greeting used 2,007 input tokens with the old context path and
1,466 with the current utterance alone. Both variants replied in one model call. The time from confirmed transcript
to first PCM was 23.05 and 6.69 seconds in that repeat. The first reply included no earlier project text, and the
candidate prompt excluded the earlier project entirely. A fresh conversation for the separate owner asked for
context about the binder without guessing its color.

The original reviewed dispatch procedure reached the model, but the model treated “gate two and three bags” as
a single gate field and omitted the bag count. In a disposable binding, an approved replacement section labeled
the fields and explained how to distinguish the two quantities. The same recording then produced **Gate 2** and
**Bags 3** in the saved reply and local audio. Faster Whisper misheard part of the heading in verification.

The separate owner never received the saved violet value. The first two variants still spent their full tool
budget on that miss. An empty scoped memory search now explains the evidence gap to the model. Capability
discovery also explains the difference between an operation and a record name when there are zero matches.
With the full tool surface, a warm 27B repeat proposed looking through the workspace after the empty recall.
The fixture ended at the terminal review before any file read. When the request and agent grant were scoped
to saved memories, the 27B made one lookup and spoke that no matching memory was available. The lookup
receipt contained zero records. First PCM took 3.24 seconds. A forced budget-exhaustion regression verifies
that an empty memory lookup alone can also produce a source request when the model's final draft is blank.

The fixture scripts, prompt counts, provider traces, and WAVs are under
`%LOCALAPPDATA%\OpenAgency\voice\recall-latency-matrix-20261213`.

All 272 regression tests passed. The deployment waited for an active scheduled workflow to reach a terminal
state. That workflow used the same Ollama server during the trial window and reported a primary service
unavailability and backup timeout. The overlap leaves the cause of the timeout undetermined. The guarded
restart preserved all 1,219 conversation message IDs and passed backend, speech, frontend authentication,
and companion relay readiness checks.

## Bounding a stalled voice preload and recovering a scheduled runner (2026-12-13)

The fixture used a separate loopback-only Ollama container and the installed Qwen3.5 9B CPU model. Its local
gateway injected a stalled Qwen3.8 27B preload and, in a separate phase, a CUDA error response. Synthetic
microphone audio went through the paired WebSocket and the ordinary persisted conversation turn.

The configured one-second primary budget included the remaining preload wait. The backend closed the
abandoned preload and called the 9B without sending a primary generation request. The backup spoke the
arithmetic result, nine. The regression also holds a shared preload open while one turn stops and another
times out. A separate waiting turn still completes from that same preload.

While a scheduled native step was waiting on inference, microphone capture opened without a speculative
primary load. An accepted utterance caused the scheduled model request to yield. Its retry completed the
scheduled workflow through the existing foreground priority handling.

In the completed overlap trial, the released preload case reached first reply PCM in 14.44 seconds. The
paired request that displaced scheduled inference spoke 21 in 17.78 seconds. The scheduled step then completed,
and the next spoken turn repeated 21 in 12.21 seconds. The fixtures recorded one CUDA failure and no additional
primary request or preload during the cooldown. The follow-up transcript misheard part of “plus nine” and the
saved conversation supplied the preceding answer.

The file-read comparison produced one owner-approved `cat /uat/source.txt` receipt. The 9B used that receipt
to speak “silver kite four.” The audit recorded the injected CUDA failure and a later attempt during the
primary cooldown. In a repeat, the 9B exhausted its own 85-second request timeout before the file review.
The scheduled comparison still completed. The change bounds primary waiting and repeated GPU attempts while
the backup has its own performance limits.

The trial scripts, request traces, audio, and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\bounded-runner-recovery-20261213`. All 186 backend regressions passed.
The local deployment kept the daily profile's 15-second primary budget. The idle-window restart preserved
all 1,219 conversation messages, and backend health, local speech, frontend authentication, and the companion
relay passed readiness checks.

## Keeping the Main Agent's capabilities available after intent routing (2026-12-13)

An isolated loopback Ollama instance ran Qwen3.5 9B on CPU with the new default setup prompt. The text fixture
recorded an earlier request to read a scratch file once the user said “Continue.” The authoritative router
classified the follow-up as `direct_response` and predicted zero tools. The Main Agent still received its normal
two-function surface, with 156 authorized operations represented in 3,400 bytes of initial schemas in this fixture.

The model proposed `cat /uat/continuation-source.txt`. The fixture owner approved it and the command returned
exit code 0 with “violet telescope eighty-seven.” The assistant reported the exact text from the receipt.
In a separate conversation, the same model wrote a two-line poem about a library on the moon without calling a
tool. A deterministic regression also verifies that a predicted clarification leaves the model access to recent
conversation context and its granted tools.

The trial scripts, audit, and receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\open-model-capabilities-20261213`. The local deployment runs the updated
runtime guidance alongside the existing agent's saved instructions. The restart preserved 1,219 conversation
message IDs and verified backend health, speech model readiness, and frontend authentication.

## Checking spoken shortage reports against fresh receipts (2026-12-13)

An isolated companion streamed synthetic requests through local Faster Whisper and Ollama. The fixture supplied
an inventory CSV with two shortages, a revised file with different shortages, and a fully stocked file. The owner
reviewed each permitted scratch-file read. The comparison varied the response path while keeping the shell and review
flow identical.

In the initial Qwen3.5 9B CPU trial, speech recognition inserted a comma after “what is short.” The existing
formatter did not match that transcript, and the direct model reply added a total of nine to the correct per-item
counts. On the fully stocked file it incorrectly said one unit of Tape was missing. A separate explicit reread
reused the old values when the speaker called the source “the stock file.” The model-led comparison that performed
a fresh read gave the revised counts and also listed in-stock items and their quantities.

The runtime now tolerates commas inserted by speech recognition in the requested report scope. A request to
read a named file again can also match the preceding turn's complete read by filename or stem. The current turn
needs a fresh receipt for that matched path before its result can be reported.

On the daily Qwen3.8 27B model in an isolated GPU runner, the structured report passed all three source cases
in text and audio. It spoke six Tape and three Clips initially, five Washers and seven Tape after a fresh read
of the changed file, and “Nothing is short” for the fully stocked file. Each result used one reviewed command
with exit code zero and output matching the file contents.

| Daily 27B response path | Exact text and audio | First reply PCM across the three cases | Instrumented input tokens per case |
| --- | --- | --- | --- |
| Structured report | 3 of 3 | 8.53–47.14 s | 1,852–2,134 |
| Model-led | 0 of 3 | 7.00–8.97 s | 1,597–1,913 |
| Model-led with a general scope cue | 1 of 3 | 6.50–7.80 s | 1,636–1,943 |

The token counts cover the instrumented generations and omit calls outside that instrumentation. The first
structured case spent most of its elapsed time waiting for the tool proposal. Model-led replies included
unrequested counts or stocked items. The scope cue fixed the fully stocked answer and still allowed an
out-of-scope answer and an approval acknowledgement in place of a result. Keep the structured report for this
case. Rejection and Stop prevented the shell read in both baseline paths, and a late approval after Stop
returned HTTP 409.

The 9B replay with the original comma-bearing recording spoke “Nothing is short” for the fully stocked file
after one reviewed read. Its revised-file reply spoke five Washers and seven Tape. In a separate initial
replay case the isolated 9B runtime returned HTTP 500 followed by HTTP 404 before a review was created.

Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\shortage-response-ablation-20261213`. The offline
`verify-results.py` checks retained replies and receipts using corrected label and quantity matching. All 139
regression checks passed. The local restart preserved 1,219 message IDs and passed backend, local speech, and
frontend authentication checks.

## Recovering Android reply playback after speech failures (2026-12-13)

An Android 15 emulator paired over private HTTPS and recorded a synthetic request with its screen off. The local
Ollama agent requested review of a read-only command on a scratch CSV. The saved receipt matched the file and
the final reply said the total was 44.

The isolated server returned an empty PCM body, then HTTP 404 for speech on the same saved reply. The old build
gave no playback error for the empty body and cleared the pairing after the 404. The updated companion displayed
**Play reply** as the recovery action for both failures and retained the saved transcript, answer, and pairing.
The third request played the saved answer. Local transcription of the emulator output recovered 44. After the
owner revoked the credential, the fourth speech request returned HTTP 401 and the app cleared the pairing.
The conversation contained one user turn and one successful terminal receipt.

The audio-file repeat substituted an invalid WAV for the first response, then returned HTTP 404 on replay.
The third request used the backend's WAV response. Android reported the earlier failures, kept the pairing,
and played the saved answer through its file player. Local transcription recovered “The total is 44.”

The fixture and standard debug builds passed `assembleDebug` and `lintDebug`. Android Build Tools verified the
standard APK's v2 signature, and it installed and opened the pairing screen on the emulator. The signed APK, its
SHA-256 manifest, protocol observations, UI evidence and audio are under
`%LOCALAPPDATA%\OpenAgency\voice\android-speech-recovery-20261213`. Physical device playback remains open.

## Keeping browser follow-ups closed after incomplete speech (2026-12-13)

Mobile-sized Chromium paired with a disposable local conversation. An on-device wake model opened the
request, Faster Whisper captured “What is two plus two?”, and local Qwen3.5 9B saved an answer of four.
The original browser build opened a hands-free follow-up after its saved reply received HTTP 200 with zero
PCM bytes.

The updated browser showed a replay error for the empty response and for a second response containing one
incomplete PCM sample. It displayed **Listening for “Hey JARVIS”** and synthetic ambient speech opened no
microphone socket or turn. The next **Play reply** fetched the same saved reply ID and played audio from the
local renderer. Independent local transcription of the samples scheduled by the browser recovered “2 plus 2
equals 4.” The follow-up asked to add three and got seven in the same conversation.

The local streaming renderer now reads the first complete sample before it advertises PCM. The API retains
its file response path when the renderer exits before that sample. Regression checks covered a renderer that
emits only a WAV header, one that exits after one sample byte, preservation of the first complete sample,
and device and review checks during streaming. The browser playback check also covered sample bytes split
across chunks and deliberate cancellation. All 54 backend checks passed.

The Browser plugin was unavailable. The trial used Playwright Chromium on a Pixel 7-sized viewport at
`http://127.0.0.1:8444/voice-companion`. Screenshots, the scheduled audio capture, and the reproducible
fixture are under `%LOCALAPPDATA%\OpenAgency\voice\browser-empty-speech-20261213`. The local restart
preserved 1,219 message IDs and passed backend health, local speech, and frontend authentication checks.

## Resuming a routed voice turn with its approved receipt (2026-12-13)

The regression reproduced an authoritative `current_message` decision that removed a successful terminal
receipt from the model prompt after review. The router now applies its context window and history budget to
earlier messages. A resumed turn keeps its original request and the later records that belong to it.

The paired-voice fixture injected the same narrow router prediction before and after a PostgreSQL-backed API
restart. Local Qwen3.5 9B selected the command and generated the reply. While the read was pending, the fixture
changed the dispatch file from gate 6 to gate 9 and recorded a separate request in the conversation. The
existing pairing recovered the same recording and review. The companion could hear the review, and the owner
approved it. A separate owner could not open the conversation.

There was one successful terminal read. The resumed model call received that receipt, used no additional
tools, and excluded the separate request from its prompt. The saved answer and independent local transcription
both reported gate 9. The model used 1,506 input tokens for the original request and 1,662 after approval.
The saved verified reply arrived 11.85 seconds after approval, and the first PCM arrived 0.015 seconds after
the subsequent request for reply audio.

All 258 regression checks passed. The local restart preserved 1,219 message IDs and passed backend, speech
and frontend authentication checks. The fixture, traces, receipt IDs and reply audio are under
`%LOCALAPPDATA%\OpenAgency\voice\active-receipt-routing-20261213\confirmed`.

## Recovering paired voice after Ollama models are missing (2026-12-13)

An isolated synthetic paired-voice trial used real Ollama responses. Two missing configured models returned
model-specific 404s and Agency spoke a brief failure without executing a command. After the fixture added installed
Qwen3.5 9B as the next configured fallback, the same pairing and conversation submitted a fresh request. The model
chose one reviewed terminal read. On approval, the model received the saved receipt and spoke that staging was at
gate 17. Independent local transcription confirmed both spoken replies.

The trace verified all eight model attempts across foreground inference and approval continuation. Each chain tried
the missing entries in order before the installed fallback when configured. The final call received the receipt
and made no further tool call. The prior failure notice stayed out of all retry inputs. The 254 regression checks
passed. A focused repeat of 40 checks also verified that a generic endpoint 404 stops the chain.

The commands, exact attempt sequence and WAV replies are under
`%LOCALAPPDATA%\OpenAgency\voice\ollama-fallback-missing-model-20261213\verified`. The backend restart preserved
1,219 message IDs and passed backend health, speech readiness and frontend authentication checks.

## Comparing the Main Agent with direct Ollama (2026-12-13)

Three fresh typed requests exercised creative writing, reasoning, and coding in fresh conversations with
the canonical Main Agent instructions, the two consolidated tools, and no task-specific examples. The same
strings went directly to Ollama with the same model, temperature, context size, and output budget. Neither
path called a tool. The coding check evaluated the expressions on eight inputs, including negative values.

| Model | Creative, direct → Agency | Reasoning, direct → Agency | Coding, direct → Agency |
| --- | --- | --- | --- |
| Qwen3.5 9B | Missed → Pass | Wrong time → Correct time with extra explanation | Incorrect → Incorrect |
| Qwen3.8 27B | Pass → Pass | Wrong time → Correct time with extra explanation | Pass → Pass |

The Agency calls used 1,640–1,697 input tokens. Direct calls used 31–85. The reasoning request required only
the time, so both Agency replies missed the exact output contract. One follow-up prompt variant produced a
wrong time and a too-long motto on 27B and was discarded. In a separate synthetic voice comparison, transcription
changed “motto” to “model” and both 9B paths returned five words for the six-word request. Voice now treats
conversational delivery as a default that yields to requested wording, style, length, or format. Exact six-word
instruction-following remains open for that recorded case.

The fixture, scores and token counts are under
`%LOCALAPPDATA%\OpenAgency\voice\unfamiliar-request-20261213\raw-model-comparison`. The results for the retained
version are in `before-format-guidance.json`. The synthetic voice records are in the sibling `confirmed` directory.

A separate discovery regression used eleven granted operations, including custom and MCP IDs beyond the first
page. It traversed the entire grant with `*`, then repeated the same check for grouped and ranked searches. It
verified exact-ID schema lookup and rejected pagination arguments on an invocation. Tool consolidation and
conversation regressions exercised the original operation validation and review receipts.

In a synthetic paired request to read an unfamiliar text ledger, Qwen3.8 27B selected one approved terminal
read and received the complete file. The primary inference recovered from a CUDA error on CPU. The spoken reply
opened with Moss at 11, then computed and gave Alder at 21. This fails acceptance for a single clear spoken
answer. A fresh Qwen3.5 9B CPU trial also selected an approved read and calculated 21 for Alder, then named
Birch at 19 as the largest. The models ran with thinking disabled for these comparisons. The source, audits,
and reply audio are in the sibling `gpu-paired` and `ledger-only` directories.

After deployment the local backend was healthy, local speech was ready, frontend authentication responded
successfully, and all 1,219 saved message IDs were preserved. All 247 tool, conversation, routing, documentation,
and MCP regression tests passed with the routing fixture isolated from the workstation's model selection.

## Verifying ledger arithmetic after a reviewed voice read (2026-12-13)

An isolated Ollama server on the Windows workstation ran Qwen3.5 9B. The paired API used Faster Whisper for
the synthetic input and streamed the saved reply through local speech. With thinking enabled and the original
request, the model read the ledger, calculated Alder's 21 correctly in the explanation, and then named Birch.
With thinking disabled and an explicit request for terminal calculation, it still chose a plain file read and
answered Birch at 20. Each case had one reviewed read and zero computation receipts.

Adding a general calculation instruction to the existing spoken style message also produced raw reads and
wrong answers for two different ledgers. The second ledger required keeping both positive entries for North,
which the answer omitted. The baseline and this prompt comparison are under
`%LOCALAPPDATA%\OpenAgency\voice\verified-ledger-20261213`.

Repeating the same explicit request with receipt checking produced a reviewed read and a second reviewed
AWK command on each ledger. Agency withheld the draft and asked the model to finish the terminal calculation.
The saved calculation output was `Alder 21` in the first trial and `North: 34`, `West: 22`, and `South: 26` in
the second. Both saved replies named the correct winner and balance. Independent local transcription returned
“North with 34 tokens.” It recovered the number for Alder, but transcribed the name as “All the.” The fixture
verified that each source stayed unchanged. The runtime reported an unverified result in a regression where
the model produced a second answer without a computation.

The wider run passed 223 tests. Six focused checks passed after the final revision. The traces, exact receipt
outputs, two WAV replies, and the independent recheck are in the `with-review-recovery` directory under the trial
folder. Reliable spoken readback of names and reliable calculation from the open-ended request remain open.
The local deployment passed backend health, local speech readiness, and frontend authentication checks and
preserved all 1,219 saved message IDs.

## Open-ended spoken rankings from an unfamiliar ledger (2026-12-13)

Fresh paired conversations asked which station led a ledger and how many tokens it had, without naming a
calculation tool. An isolated Qwen3.5 9B trial compared the normal JSON terminal receipt with the same receipt
rendered as literal output lines. Both renderings named the wrong station for the Alder ledger. Literal lines
recovered North's missing entry on the second ledger and produced the right conclusion in the saved text.
The model gave a full calculation narrative and ran no terminal computation on either rendering. Agency
kept its original receipt rendering.

Independent local speech checks tried punctuation, sentence context, and spelling with the same eSpeak renderer
and Faster Whisper readback. North was recovered as written. Pronunciation verification for Alder remained
inconclusive. The receipt comparison, transcripts, and audio files are under
`%LOCALAPPDATA%\OpenAgency\voice\open-ended-ledger-20261213`.

Applying calculation verification after a current file read recovered the North result with a reviewed AWK
command. A free-form retry still failed to propose a computation for the other two requests. The companion
spoke that it could not verify the calculation in those cases. It withheld the unsupported winners.

The final recovery path asks Ollama for arguments to the existing terminal tool. It supplies a short sample
of the reviewed source for format and retries the proposal once from the original receipts if no usable command
comes back. Every command still goes through normal validation and approval. Fresh paired synthetic requests
asked for the largest balance on two ledgers and the smallest on the second. Ollama selected Python for Alder
and North and AWK for West. Each turn had two approvals and two tool receipts, a raw read and a calculation.
Only West needed the alternate proposal after a null command. The fixture verified the source stayed unchanged.

| Case | Independently calculated and saved answer | Local speech readback |
| --- | --- | --- |
| Largest balance, first ledger | Alder, 21 tokens | Heard “older,” 21 tokens |
| Largest balance, second ledger | North, 34 tokens | North, 34 tokens |
| Smallest balance, second ledger | West, 22 tokens | West, 22 tokens |

The `structured-confirmed` fixture saved the comparison script, model traces, receipt IDs, and audio. All 270
regression checks passed, including a saved-answer check when the user explicitly declines more commands.
The local backend restart passed health, speech readiness, and frontend authentication checks. It preserved
all 1,219 saved message IDs.

## Spelling an unclear name in a voice follow-up (2026-12-13)

Six local eSpeak voice and pacing combinations produced distinguishable phonemes for Alder and Older.
The independent Faster Whisper recognizer still transcribed every Alder sample as “older.” It also transcribed
Calloway as “Callaway.” Reading the spelling as separate letter sounds dropped or substituted letters. The
same speech path recovered the code words for Alder when they were spoken in order.

In a fresh paired trial, Ollama saved `C-a-l-l-o-w-a-y` after the user asked to spell Calloway. Independent
audio transcription dropped both occurrences of A. A separate fresh ledger replay generated a script that
flipped the sign of negative entries and reported Moss at 45. This is a calculation error from the approved
command. The spelling trial uses known-correct saved replies so its result does not depend on that calculation.

The updated companion answered “Please spell the station name you just said” for Alder and “How do you spell
the station name?” for Calloway. Those conversations were seeded with the two known-correct saved replies.
Ollama supplied the exact written letters and used zero tool calls. Both local PCM and WAV playback conveyed
all the phonetic code words in order, including the two consecutive Ls in Calloway. The independent recognizer
still missed some isolated letter sounds, so the trial checks the code words following “as in.” The written
reply remains available in Assistant. [NATO phonetic alphabet](https://www.nato.int/en/about-us/nato-history/history-by-theme/symbols-of-nato/nato-phonetic-alphabet)

The repeatable comparison and audio are under `%LOCALAPPDATA%\OpenAgency\voice\name-readback-20261213`.
`verified-letter-cues` contains the paired follow-ups and both captured audio formats. The local deployment
passed backend health, speech readiness, and frontend authentication checks and retained all 1,219 saved
message IDs. All 248 regression tests passed.

An authorized physical Android phone was also visible to the Windows Android toolchain. Its Android Workspace
app was installed with microphone permission, and the Windows Wi-Fi gateway reported it was running. The
owner's physical microphone and speaker trial remains open.

## Checking a signed ranking against the reviewed file (2026-12-13)

The failed command parsed `-17` as a negative integer and reversed its sign again before totaling the group.
It exited successfully and reported Moss at 45. The replay used that exact earlier model proposal for the
second review. The live paired API ran the command, retained its receipt, and cross-checked the complete
reviewed file independently. It saved and spoke that the terminal result disagreed with the source and that
Alder led with 21 tokens. The independent audio recognizer recovered the correction and quantity, with an
ambiguous pronunciation of Alder. This path needed no additional terminal call or model call after the receipt.

Two separate paired conversations used ordinary Qwen3.5 9B proposals. Both calculations and saved replies
agreed with the independent total of 21, so the regular reply path continued. The verifier checks a single,
unfiltered net ranking when the complete reviewed file contains signed group entries and the calculation
reports a readable total or ranking. The fixtures retain the checked receipts, audio, and correction marker
in `%LOCALAPPDATA%\OpenAgency\voice\signed-ranking-check-20261213\verified-ranking`.

All 274 regression tests passed, with four focused checks after the final matching refinement. The local
backend deployment passed health, frontend authentication, and local speech checks and retained all 1,219
saved message IDs.

For the owner trial, the connected Android phone still had microphone permission and was showing Workspace.
The Wi-Fi gateway reported it was running. An owner microphone and speaker observation is still needed.

One follow-up reproduced the daily profile in an isolated Ollama runner on the same Windows workstation.
The resident list started empty, and Qwen3.8 27B took 151 seconds to load on GPU before the request. Local speech
recognized the question correctly. The 15-second primary voice deadline expired and the Qwen3.5 9B CPU fallback
exhausted its 70-second deadline. There was no terminal review or receipt. The input commit to first PCM took
90.349 seconds, and independent local transcription matched the saved timeout notice. This measurement describes
the isolated trial. The second cold-load ranking case remains open. The source and evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\signed-ranking-daily-20261213\top`.

## Making room for the model's own approach (2026-12-13)

An isolated Windows-hosted Docker test used the same Qwen3.5 9B CPU runner, temperature, context, output budget,
and fresh requests for direct Ollama, the previous chat harness, and the shorter chat harness. The standing
terminal guidance first went from 200 to 82 words. Both Agency versions exposed `run_command` and `agency_capability`.
The first reduction used 137–151 fewer input tokens on the first generation across five requests. The retained
92-word guidance adds a general sentence about honoring the user's requested output. It used 124–139 fewer
first-call input tokens than the previous harness on the four direct-answer requests.

| Request | Direct Ollama | Previous Agency | 82-word guidance | 92-word guidance |
| --- | --- | --- | --- | --- |
| Six words of original dialogue | Wrong word count | Wrong word count | Wrong word count | Exact |
| Numeral-only arithmetic | Wrong number | Correct number with explanation | Correct number with explanation | Correct number with explanation |
| Bare Python expression | Exact and correct on seven inputs | Correct expression inside a code fence | Correct expression inside a code fence | Exact and correct on seven inputs |
| Copy a fictional line about tool access | Added quotation marks | Exact after two model calls | Exact in one model call | Exact in one model call |

The previous and 82-word chat versions independently chose `cat night-marker.txt`, completed the usual review, and reported EMBER
from the complete terminal receipt. The fixture offered only general tools for the marker lookup. The file task
used the two Agency harnesses. The literal line used 3,258 input tokens across the earlier calls and
1,389 in one call with the retained guidance. The 285-test suite also verified that the exact line stays in context for the next
turn and that actual Stop and access checks continue to work.

The raw inputs, per-call timings, source file, and approval evidence are under
`%LOCALAPPDATA%\OpenAgency\voice\model-freedom-20261213`. `summary.json` derives its token counts and successful
receipt comparisons from the audit. The receipt renderer trims the final newline, so the comparison ignores it.
The `format-candidate` subdirectory holds the four 92-word direct-answer trials. The earlier runs overlapped a
separate test suite. A speed comparison needs matched host load.

The targeted daily-profile check loaded Qwen3.8 27B on an isolated GPU runner in 152.762 seconds. It used the
daily profile's context, generation budget, thinking setting, and primary request deadline. The fixture disabled
fallback and shadow routing to observe this model directly. Both direct Ollama and Agency returned the exact
Python expression. Agency exposed the two consolidated functions and the model made no tool call for the
expression. It independently chose `cat night-marker.txt` for the new lookup, received a complete approved
receipt, and answered EMBER. For the arithmetic prompt, direct Ollama returned 1 and Agency returned 11. The
expected numeral was 3. A broader daily comparison, including reasoning settings, remains open. See
`%LOCALAPPDATA%\OpenAgency\voice\model-freedom-20261213\daily-profile\comparison.json`.

All 285 regression tests passed with the retained guidance. The local deployment passed backend health, speech
readiness, and frontend authentication checks. It retained all 1,219 saved message IDs. The readiness record is
`%LOCALAPPDATA%\OpenAgency\voice\model-freedom-20261213\deployed-readiness.json`.

## Keeping the daily Ollama runner available during reasoning trials (2026-12-13)

An isolated runner loaded the daily Qwen3.8 27B model onto the GPU in 131.434 seconds. In a fresh paired
conversation, local transcription captured the request for the smallest ledger balance. The primary exhausted
its 15-second voice deadline before a terminal review, and its CPU backup exhausted 70 seconds. Local speech
delivered the saved timeout notice 90.158 seconds after commit. No terminal command executed. Together with the
earlier largest-balance attempt, this reproduces stalls in both signed ranking directions after separate cold
loads under the daily deadlines.

The same fixture obtained an ordinary direct Ollama reply to the spools question. It then asked through Agency.
Optional shadow routing attempted a structured generation on the reply profile. The Ollama log recorded an
illegal CUDA instruction during that request. The runner exited and the foreground call timed out while it was
loading again. Subsequent direct requests also timed out while the runner reloaded. The fixture was stopped
after retaining those failures, and the reasoning comparison continued on a separate prepared runner.

Typed chat now skips optional shadow scoring if it would call the same Ollama profile used for the reply.
The regression verifies that both consolidated functions remain available. The adapter also forwards the
selected model's native thinking level and chat retention interval. Empty speculative loads use the Ollama
server's retention policy. [Ollama chat settings](https://docs.ollama.com/api/chat)

The cold-load metrics, accepted transcripts, PCM recording, audit, and provider trace are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-reasoning-and-ranking-20261213`.

The repeat prepared a fresh GPU runner with an actual two-token response. Load and the first inference took
154.383 seconds. The preparation trace recorded 17.79 seconds for the first prompt processing phase. The
reply model then handled the typed cases with shared-profile shadow scoring omitted. The prepared run recorded
zero CUDA failures and zero model fallback calls. The selected retention interval was confirmed by Ollama's
reported runner expiry 20 minutes after the last reply.

| Numeral-only request | Thinking setting and output budget | Direct Ollama | Agency |
| --- | --- | --- | --- |
| Remaining spools, expected 3 | Off, 280 | 1 | 11 |
| Remaining spools, expected 3 | On, 280 | 3 | 3 after eight capped generations and one completed generation |
| Remaining spools, expected 3 | On, 640 | 3 | 3 in one generation |
| Occupied seats, expected 15 | Off, 280 | 15 | 15 |
| Occupied seats, expected 15 | On, 280 | 15 | 15 |

The 640-token control was an isolated profile. Agency took 2.463 seconds for that request, compared with
37.172 seconds for the 280-token thinking case. The numbers measure model and conversation work in this fixture.
Repeated empty capped responses and the effect of a larger reasoning budget on live voice remain acceptance items.

After preparation, a new paired companion repeated the smallest-balance request at the daily voice settings.
It approved a file read and an `awk` calculation. The full source independently totaled North 34, South 26,
and West 22. The saved answer and independently transcribed audio both said West with 22 tokens. First reply
PCM arrived in 12.599 seconds, including two immediate fixture approvals. This verifies the prepared runner
case. The cold largest- and smallest-balance attempts remain open.

The prepared trial is under `%LOCALAPPDATA%\OpenAgency\voice\daily-reasoning-verified-20261213`. All 316
regression tests passed, along with 83 focused checks after preserving the legacy thinking alias. The backend
deployment passed health, speech readiness, and frontend authentication checks and preserved all 1,219 saved
message IDs.

## Hearing a wake confirmation and reply in the running Assistant (2026-12-14)

On the deployed desktop Assistant, a synthetic microphone replay of “Hey JARVIS” moved the ring from
standby to listening. The previous interface gave a visual change for wake and waited for the next utterance.
The updated interface plays a short local tone on a successful wake and puts **Listen now** beside the standby
prompt. The wake tone respects the spoken-reply setting and makes no model request. The Android Workspace
WebView uses the same interface through the paired gateway.

The running web client played one wake tone before a separate spoken question, submitted the audio, received
PCM with HTTP 200, and completed playback of 19,399 nonempty samples before returning to listening. A run during
a concurrent frontend restart had its streams interrupted. The settled rerun completed. All 74 frontend voice
and conversation tests passed, and the frontend type check passed. A mobile-sized browser then signed into
Workspace, opened Assistant, played one wake tone, and completed the same 19,399-sample reply before returning
to listening. Artifacts are under `%LOCALAPPDATA%\OpenAgency\voice\web-app-recovery-20261213`.

The paired Android app was visible on its standby screen and the existing Wi-Fi gateway was listening. Android
reported speaker media volume at 1 out of 15. It was raised to 5 for the check and later read back at 9. Windows
reported its normal speaker endpoint at 43 percent and its communications endpoint on a virtual cable. The web
trial verifies browser playback samples. Confirmation from the owner's physical speakers remains open.

## Using a local Piper voice for Assistant replies (2026-12-14)

The optional Piper provider synthesized the verified `jgkawell/jarvis` medium model in an isolated Linux backend.
The authenticated paired-device speech endpoint returned both PCM and WAV at 22,050 Hz. Independent offline
transcription recovered the full test sentence in both formats. Responses took 1.243 seconds for PCM and 1.226
seconds for WAV in that fixture. All 14 targeted provider, fallback, and pairing tests passed.

The model was tested with the ONNX file and its JSON configuration. Windows Application Control blocked the
native Piper phonemizer on this host. The Docker test used a separate Piper environment. The live wake and
playback checks used system speech. See the [Piper setup](runbook.md#choose-a-local-piper-reply-voice)
and the sample and endpoint evidence under `%LOCALAPPDATA%\OpenAgency\voice\jarvis-piper-20261214`.

## Preparing Ollama when hands-free capture opens (2026-12-14)

Assistant now requests local model preparation after the browser grants microphone access. The owner-scoped
request has no audio body. In an isolated GPU trial, the request returned HTTP 204 in 0.01 seconds without
creating a conversation message. Starting with an empty resident list, the daily Qwen3.8 27B model loaded and
completed a one-token decode in 163.694 seconds. Preparation used a fixed local prompt and no tools.

After preparation, a first paired synthetic voice request asked for the largest balance. The daily model
proposed the file read and calculation, both were reviewed, and Ollama completed the turn with the usual
voice deadline. Independent sums from the full source were North 21, East 19, and South 11. Saved text and
independently decoded speech both identified North at 21. The reply also gave the two other correct balances,
so it missed the fixture's stricter check for a winner-only response. First reply PCM arrived 18.354 seconds
after commit, including transcription and two fixture approvals. All model calls used the primary 27B runner.

The 141 backend tests, 74 frontend voice tests, and frontend type check passed. The fixture, receipts,
audio, and independent verification are under `%LOCALAPPDATA%\OpenAgency\voice\standby-preparation-20261214`.

The local rollout waited for an idle window, passed backend, speech, and frontend authentication checks, and
preserved 1,283 saved message IDs. In the running Assistant, the browser enabled hands-free capture, posted
the empty preparation request, received HTTP 204, and entered standby. The backend recorded successful
preparation of the resident daily model in 0.64 seconds. No speech was sent in this browser check. The same
artifact directory contains `browser-preparation.json` and deployment readiness records.

## Keeping a resident backup through a reviewed voice turn (2026-12-14)

A paired companion committed synthetic speech asking for the room name in `answer.txt`. The isolated
Ollama instance had Qwen3.5 9B resident on the GPU at the configured 12,288-token context. The fixture
held primary preparation until the command review appeared, then released it before approving the read.
The 9B backup proposed `cat answer.txt` in 7.821 seconds. The approved command ran once, returned Cedar Room,
and left the source intact. The same backup read the verified room name aloud. First reply PCM arrived
9.088 seconds after commit, including the fixture approval. Independent offline transcription recovered
the room name. Both fallback audit events belong to the originating voice turn and show zero preceding
failed attempts. The service regression also checks that a new spoken turn uses the primary independently.
The repeat on the final implementation reached review in 7.435 seconds and reply PCM in 8.692 seconds.

The same 9B model, already resident on the CPU, reached the configured 70-second inference deadline before
it proposed a read. With primary preparation held, the fixture returned a timeout after 90.422 seconds.
The fast selection path consequently checks for a resident GPU runner. The configured CPU model remains
available after a provider failure, and any successful backup can continue through its own turn's approvals.
Immediate voice on the daily CPU-backup configuration remains open. The GPU trial also measured 81.354 seconds
to load and perform the first decode of the backup itself. The response timing begins once it is resident.

The isolated trial scripts, audit events, command receipt, and reply audio are under
`%LOCALAPPDATA%\OpenAgency\voice\resident-backup-20261214-gpu` and the sibling `-gpu-repeat` directory.
The CPU control, 143 passing backend tests, and deployment readiness record are under
`%LOCALAPPDATA%\OpenAgency\voice\resident-backup-20261214`. The local rollout passed backend, speech, and
frontend authentication checks and preserved 1,283 saved message IDs. The paired trials used software-replayed
input and independent speech transcription. Physical microphone and speaker acceptance remains open.

## Comparing cold voice runners on native Windows (2026-12-14)

The comparison used an isolated Windows Ollama 0.40.22 process on a separate loopback port with the existing
model files. The installed voice runtime uses this native Ollama version. The earlier Linux container used
Ollama 0.40.16 and took substantially longer to load the same models from the mounted Windows cache. Each
comparison started with an empty Ollama runner list.

| Native model | Context | Cold terminal proposal | Warm receipt summary |
| --- | ---: | ---: | ---: |
| Qwen3.5 9B | 8,192 | 5.188 s | 0.141 s |
| Gemma 4 E4B | 8,192 | 24.562 s | 0.076 s |
| Qwen3.8 27B | 12,288 | 14.386 s | 0.287 s |

All three proposed the correct command and summarized the same provided receipt correctly in the direct
provider comparison. The paired trials below ran the command after owner review, used 12,288-token contexts
in both placements, and independently transcribed the final streamed audio. Times start at the voice commit.

| Paired cold trial | Actual runner | Acknowledgment PCM | Review available | Final PCM |
| --- | --- | ---: | ---: | ---: |
| Daily settings with CPU backup available | Primary 27B GPU | 5.235 s | 16.773 s | 17.662 s |
| Automatic backup placement after a real primary timeout | Backup 9B GPU | 1.221 s | 35.322 s | 35.826 s |
| Primary deliberately stalled, CPU backup | Backup 9B CPU | 4.480 s | 45.086 s | 59.079 s |
| Primary deliberately stalled, automatic backup placement | Backup 9B GPU | 1.214 s | 23.033 s | 23.526 s |

Every paired trial ran one approved `cat answer.txt`, preserved the file, and spoke Cedar Room. For the
fallback turns, both model calls used Qwen3.5 9B in the original turn. The first succeeded after the primary
timeout and the second continued after approval. The saved daily profile now lets Ollama place the backup on
the GPU automatically with the existing CPU retry enabled for CUDA errors. It requests 20 minutes of retention
after inference. The primary voice inference deadline is 15 seconds. The authenticated profile API read
back the settings and returned a healthy backend. All 42 focused provider and approval continuity tests passed.
On the running server, the bodyless voice preparation request returned HTTP 204 in 0.029 seconds. Native
Ollama prepared the daily GPU runner at 12,288 tokens in 16.85 seconds and reported 1,199.999 seconds until
expiry. The `live-preparation.json` record captures the requested retention on the running workstation.

The comparison, paired runs, audio, and saved profile rollback fields are under `%LOCALAPPDATA%\OpenAgency\voice`
in `native-cold-model-comparison-20261214`, `native-cold-paired-voice-20261214`, and `native-forced-backup-20261214`.

The requested largest and smallest signed balances also passed with the updated profile settings and separate
empty native runner lists. Both turns reviewed one file read and one calculation, then spoke only the requested
station and number. Independent totals from the full sources were North 21, East 19, and South 11 in the
largest case, and North 34, South 26, and West 22 in the smallest case. The primary 27B model spoke North, 21
in 17.593 seconds. The primary deadline expired on the smallest request and the 9B GPU backup spoke West, 22
in 39.200 seconds. Timings include transcription and fixture approvals. An initial fixture command check
rejected valid `sort` and `head` option forms. The passing results followed correction of that check, with
the reviewed command outputs and independent speech transcriptions recorded in
`native-cold-signed-rankings-20261214-repeat` and `native-cold-signed-rankings-20261214-smallest`.

## Native Android standby and wake cue (2026-12-14)

Enabling the native Android microphone made one authenticated preparation request over the private HTTPS
relay before speech. The request returned HTTP 204 with zero uploaded audio bytes and created no message.
An independent live relay check accepted the device's bound conversation with HTTP 204, denied both a
different conversation and an omitted conversation with HTTP 403, and denied the revoked device with HTTP 401.

With the Android emulator screen off, ambient audio created no turn. “Hey JARVIS” opened the request window.
The captured Android playback contained the expected 740 Hz cue before a user message existed. A spoken
request then opened one review for `cat briefing.txt`. The approved command returned “The workshop briefing
is in Cedar Room at ten thirty.” Independent offline transcription of the Android audio confirmed Cedar Room
and 10:30. The follow-up reused that receipt while the screen stayed off. Muting ended the microphone service.
An earlier fixture run used a primary-only profile and encountered a native Ollama CUDA error. The passing
repeat used the saved daily model chain and completed with the primary model.

The native debug APK built and linted successfully with the Android toolchain and passed signature
verification. All 144 targeted backend regressions passed. The local backend and relay rollout preserved 1,283
saved conversation messages and passed local speech and frontend authentication checks. The clean APK, private
HTTPS fixture, recordings, and relay receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\native-android-standby-20261214`. The emulator verified the audio route
and the screen-off session. Acceptance with the owner's physical phone and glasses remains open.

## Recovering a mixed-source voice request on the daily profile (2026-12-14)

A recorded request asked for the workshop's updated time, venue, and check-in requirement. Agency checked
for the optional Agenda Helper and recorded that it was unavailable. It then listed the scratch folder and
read only the reviewed Markdown plan. The local Patchright runtime opened the organizer's linked notice from
the file. The successful run used Qwen3.8 27B for all six generations with two model-facing entries,
`run_command` and `agency_capability`. The review and execution log contains three terminal receipts and one
browser receipt, all on the originating turn. The plan's source hash was unchanged.

The verified reply arrived 15.37 seconds after upload. Independently transcribed speech recovered **11:20 a.m.,
Maple Hall, and photo ID**. The earlier time and venue were identified as superseded. The browser used an isolated
publication with known contents. This case exercises the managed browser handoff and local reasoning.

An earlier 27B draft replayed the approval notice as its answer after performing the first two terminal calls.
The repaired transcript carries the matching approval decision and reason on the replayed tool result.
The visible, persisted approval is available in the conversation. Early fixture attempts also showed a provider
failure and rejected valid read-only command variants. The passing run, command reviews, browser receipt, speech,
and token trace are under `%LOCALAPPDATA%\OpenAgency\voice\daily-27b-mixed-guidance-20261214`.

## Verifying an archived file in a voice-delegated workflow (2026-12-14)

A paired recording launched the protected Inventory Check workflow after one owner review. Its child
received the existing terminal capability. Three separately reviewed calls recorded the missing original
file, listed the approved archive, and read the observed replacement. The declared
`required_terminal_read_evidence` contract required the path and contents to match one complete terminal
receipt. Targeted regressions rejected a missing-file echo, a directory listing, a truncated read, and
content from a different file when the agent claimed the original source.

The archive receipt contained **silver willow nine** at `/uat/archive/source.txt`. The downstream briefing
copied both fields and the parent recorded them in its nested final output. A fresh spoken follow-up read
the verified value aloud. Independent transcription recovered “Silver Willow 9.” The configured daily chain
recovered through Qwen3.5 9B. The parent completed about 175 seconds after the voice request was accepted,
and the full trial took 214.9 seconds through spoken verification. Repeated primary attempts and model loads
contributed to the elapsed time.

All 212 targeted backend tests passed. A focused rerun of 46 tests also passed with the test router profile
configured independently of workstation settings. The local backend rollout passed health, speech, and
frontend authentication checks and preserved 1,283 saved message IDs. The fixture script, terminal receipts,
parent and child execution audit, and speech are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-governed-file-handoff-20261214`.

## Reusing the successful model in a voice-launched workflow (2026-12-14)

Two paired runs repeated the archived inventory recovery with a controlled stall on every request to the
primary and real local Qwen3.5 9B inference. Each run made five model calls in the child workflow and kept
three reviewed terminal receipts. Both parent outputs preserved **silver willow nine** and
`/uat/archive/source.txt`. The paired follow-up's audio independently decoded to the same value.

The control attempted the primary on all five child calls. With reuse, only the first call attempted it.
The next four model responses recorded `same_voice_execution`, including the writer task after the terminal
reviews. The execution-engine regression recreates the engine while a tool waits for approval, checks that
the resumed model sees the result after one command execution, and checks that a fresh run selects the
primary independently.

The full controlled runs took 36.35 and 138.10 seconds through spoken verification. Ollama put the backup
on GPU in the reuse run and CPU in the control, so these are observed times across different runner placements.
The primary-attempt count measures the effect of retaining the backup. An additional unforced repeat used
the warm daily 27B model throughout and completed with verified audio in 29.47 seconds.

All 232 backend regression tests and 21 final focused tests passed. The backend rollout passed speech,
health, and frontend authentication checks and preserved 1,283 saved message IDs. The fixture scripts,
receipts, audio, and `comparison.json` are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-workflow-model-continuity-20261214`.

## Replacing a saved preference by voice (2026-12-14)

Synthetic microphone input went through the paired WebSocket, Faster Whisper small.en, and local Qwen3.5 9B
on the Windows host's CPU. The API used disposable PostgreSQL. In the baseline, asking for “Weekend Supplies”
for this grocery list only produced a second durable “Market Basket” record and included the standing title in
the reply. A guidance-only repeat returned the right title but saved the one-time instruction itself.

The conversation now uses the daily review's temporary-instruction markers at the memory write boundary. It
returns a blocked receipt when a one-off turn tries to save, edit, or delete memory without a recognized durable
request. The corrected run returned “Weekend Supplies” and its one stored preference stayed identical. The owner
then explicitly changed the default heading to “Kitchen List.” The first update included the type prefix in the
record ID and failed. The model used the existing list operation to find the exact ID, then updated the original
record. The database held one active preference with the replacement content. A regression also verifies that
a content replacement clears a stale summary when the caller supplies no replacement summary.

After restarting the API, a new paired turn used “Kitchen List.” A second fresh turn used “Market Basket”
for that list only. The database stayed identical, the next fresh turn used “Kitchen List” again, and the
other fixture owner saw neither title. Fresh recall took 16.78 seconds from voice commit to final text. The
correction took 50.93 seconds with the failed update, lookup, corrected update, and confirmation.

The paired endpoint returned Jarvis Piper PCM at 22,050 Hz. Independent offline transcription recovered the
updated title, both later recalls, and the temporary return to “Market Basket.” Both independent recognizers
misheard the earlier “Weekend Supplies” title in the Piper clip. Faster Whisper large-v3-turbo recovered it
from the system-speech repeat. The Piper clip remains a readback case for the owner's hardware trial.

All 343 backend regressions passed. The local rollout preserved all 1,283 saved message IDs and passed API,
frontend authentication, local transcription readiness, and 22,050 Hz Piper synthesis checks.

The scripts, exact receipts, WAVs, independent transcripts, and rollout checks are under
`%LOCALAPPDATA%\OpenAgency\voice\spoken-preference-correction-piper-20261214`. The baseline, guidance-only,
and system-speech repeats are in the adjacent `spoken-preference-correction` trial directories.

## Comparing first-pass Piper readback (2026-12-14)

Piper 1.9.1 with the Jarvis voice rendered seven saved replies twice each with its default settings, explicit pauses between
lines, and both forms with the model's length scale passed explicitly. Faster Whisper small.en recovered all
selected terms in 5 of 14 default clips and 5 of 14 clips with pauses. Large-v3-turbo scored 6 and 8 respectively.
Pauses increased mean clip length from 3.44 to 3.97 seconds. Both recognizers missed “Weekend Supplies” on
all eight clips for that case. The configured length scale was already 1.15, so the explicit 1.15 arm measured
another repeat at the same pace.

A second comparison used five name and title fixtures, with two renders each. Raising the length scale to 1.32
increased mean duration from 3.21 to 3.69 seconds and reduced the number of clips with all selected terms on
both recognizers. A lower-noise setting scored 6 of 10 on large-v3-turbo and 2 of 10 on small.en, compared
with 4 and 3 at default. Large-v3-turbo recovered “Weekend Supplies” in one lower-noise repeat. Small.en
missed it in both. The deployed voice settings stay at their existing values. The comparison scripts, WAVs,
and transcripts are under `%LOCALAPPDATA%\OpenAgency\voice\piper-readback-boundaries-20261214`.

## Requiring an update receipt for spoken preference corrections (2026-12-14)

A paired recording asked local Qwen3.5 9B to change a grocery-list preference in disposable PostgreSQL.
Faster Whisper heard “saved reference” in place of “saved preference.” The control model found the right
record through a lookup and said it had changed the heading. PostgreSQL still held “Market Basket.” In the
comparison with the `memory_id` labeled separately from the record type, the model directly updated both
the grocery-list and repair-summary preferences through the existing capability. Both replies had one
successful update and no lookup. Fresh chats used both new headings in text, and the other owner's record
was unchanged. Piper's readback of the exact headings varied by reply.

The runtime now checks a draft update confirmation against an update receipt. When the owner explicitly
requested a correction, the model gets one opportunity to complete the missing write. The final paired trial
replayed the control's lookup and false confirmation, then returned to native local Ollama. It saved the
update on the original ID before confirming it. An ordinary repair-summary correction still used one update
without a lookup. Both isolated fresh chats returned the corrected heading, and independent Piper audio
readback recovered “Kitchen List” and “Repair List.” The other owner's heading stayed out of each owner prompt.
All 356 backend regression tests passed, along with two focused native workflow memory tests. The local rollout
preserved 1,283 saved message IDs and passed backend health, frontend authentication, local transcription readiness,
and a Piper synthesis probe at 22,050 Hz.
The replay and matching fixtures are under `%LOCALAPPDATA%\OpenAgency\voice\spoken-preference-exact-ids-20261214`.

## Comparing exact typed and spoken replies on the daily model (2026-12-14)

The installed daily profile selected Qwen3.8 27B with a 280-token output cap and thinking disabled. An
isolated Windows Ollama runner loaded the same model onto CUDA at a 12,288-token context. Fresh chats
tested a finishing time, remaining tickets, watt-hours, a six-word reminder, and one Python expression.
Paired clients submitted synthetic microphone audio through the WebSocket and fetched the saved answer
through the Piper PCM route. Each direct voice control used the transcript that the chat received.
The comparisons held the primary model fixed, so a backup answer could never count as a 27B result.

| Local settings | Typed chat | Paired chat | Direct typed | Direct transcript |
| --- | ---: | ---: | ---: | ---: |
| Thinking off, 280 tokens, small.en | 2/5 | 2/5 | 3/5 | 3/5 |
| Thinking on, 280 tokens, small.en | 5/5 | 4/5 | 4/5 | 4/5 |
| Thinking on, 640 tokens, small.en | 5/5 | 4/5 | 5/5 | 5/5 |
| Thinking on, 280 tokens, large-v3-turbo | 5/5 | 4/5 | 4/5 | 4/5 |

Counts score the numeric or semantic result and the requested saved text format together. Thinking on
corrected the ticket answer from 21 to 18 in paired chat and returned the Python expression in one model
call. The thinking-off voice case requested a terminal review for the expression, which the fixture did
not approve. The 280-token direct reminder hit its output cap in both input forms. The 640-token direct
repeats returned six-word reminders. The paired energy case still included an extra variable with thinking
enabled. Small.en transcribed “then an equals sign” as “n equals sign.” In an offline replay of the same five
recordings, large-v3-turbo recovered the intended wording. Warm CPU transcription averaged 1.26 seconds
for small.en and 3.95 seconds for large-v3-turbo.

With large-v3-turbo in the paired endpoint, the model returned `energy=9` and Piper spoke “Energy equals nine.”
The four successful voice turns reached first PCM in 5.92 to 6.43 seconds. A native CUDA runner exit interrupted
the meeting turn. The primary-only fixture spoke a failure notice after 28.17 seconds and Ollama reloaded the
runner. The remaining matched requests completed. Replaying the empty 280-token reminder response in the paired
path used one additional model call at the same cap and produced a six-word reminder in the same turn.

With thinking off, the paired reminder contained two copies of the same sentence separated by a literal
reasoning delimiter. Piper read the delimiter aloud. The Ollama adapter now collapses that duplicate while
retaining the underlying provider response for diagnosis. The paired replay of the captured response saved
one copy and independent transcription of the Piper PCM recovered the sentence once. The reminder still had
five words. This replay verifies the delivery fix separately from the model's exact word count.

All 293 backend regression tests passed. The rollout passed API health, frontend authentication, local
speech readiness, and the 22,050 Hz Piper synthesis probe. It preserved all 1,283 saved message IDs.
The comparison scripts, replies, model traces, audio and rollout checks are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-exact-spoken-replies-20261214`.

## Comparing daily reasoning on practical voice work (2026-12-14)

The isolated native Qwen3.8 27B runner used the installed 280-token cap for the same recorded workshop request
with thinking off and on. Each turn checked for an absent helper, listed the scratch folder, read the approved
plan, and opened the notice from that file through the managed browser. Both saved replies gave the verified
11:20 a.m. start, Maple Hall, and photo ID requirement. Each had three terminal receipts, one browser receipt,
and the same plan hash. The off arm used six model calls and 17,688 input tokens. The on arm used five calls
and 11,153 input tokens, with 509 output tokens compared with 332. The on trial preloaded the runner after it
had exited, while the control began with a resident model. The text arrived in 15.43 and 29.61 seconds
respectively. These are observed times with different runner readiness.

The primary-only workflow runs both encountered a native CUDA exit before the launch review. A separate repeat
with the installed settings and configured Qwen3.5 9B backup recovered from an actual primary model error.
The owner reviewed the launch and three child commands separately. The ordered receipts show the missing
original file, the archive listing, and the read of `/uat/archive/source.txt`. The child and parent saved
**silver willow nine** with the same source path. The five child generations used the local backup, with four
recording `same_voice_execution`. Large-v3-turbo independently recovered “Silver Willow 9” from the saved
spoken follow-up. The primary-only failures, scoped fallback traces, approvals, and parent and child receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-thinking-practical-voice-20261214`.

## Preserving structure and word boundaries in spoken replies (2026-12-14)

Piper initially rendered the workshop list as a continuous phrase. Both offline recognizers heard “maple hole”
in both saved workshop replies. In a repeat with two renders per reply and a Cedar Hall holdout, the existing
rendering recovered the exact room in 3 of 6 clips on small.en and 0 of 6 on large-v3-turbo. With a pause between
list items, both recognizers recovered all 6. Mean clip length increased from 14.68 to 15.13 seconds.

The shared renderer now preserves pauses at Markdown headings, paragraphs and list items. Both paired speech
formats recovered 11:20, Maple Hall and photo ID from both source-backed replies with each recognizer.
The saved messages retained their Markdown. A separate paired request for the full spellings of Maple Hall and
Birch Gate produced hyphenated letters with a word separator. Before the rendering change, both reply formats
lost letters in this case. The shared spelling renderer now reads the groups as phonetic cues and says “space”
between words. The fresh paired trial recovered all nine Maple Hall cues and the word break in PCM and WAV.
Large-v3-turbo recovered the full Birch Gate spelling in WAV and heard “Romano” for “Romeo” in the streamed
sample. The 226-test backend regression run and final 13-test speech run passed. The local rollout passed
backend health, frontend authentication, transcription readiness, and Piper synthesis checks and retained all
1,283 saved message IDs. The fixtures and audio are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-thinking-practical-voice-20261214`.

## Withdrawing the source of a learned procedure (2026-12-14)

In disposable PostgreSQL, the owner staged a daily learning suggestion, ran a comparison with local Qwen3.5 9B,
approved the evaluated Persona version, and separately approved its Main Agent binding. The synthetic shipping
procedure changed a fragile parcel's lane from 2 to 7. A second binding review was left pending while the owner
archived the daily source. The original backend still gave lane 7 in a fresh paired voice conversation.

The runtime now reuses the skill evaluator's source check before attaching a learned procedure or accepting a
binding review. The check reads the pinned suggestion and its cited evidence inside the owner's scope. It makes
no model call. Restarting the isolated API preserved the archived database record, the evaluated version, and
the binding. Fresh paired requests produced these Piper readbacks.

| Source and runtime | Procedure loaded | Spoken lane |
| --- | --- | --- |
| Active source on the original backend | Yes | 7 |
| Archived source on the original backend | Yes | 7 |
| Archived source after API replacement | No | 2 |
| Source explicitly restored | Yes | 7 |
| Source deleted | No | 2 |

Approval of the pending binding returned HTTP 409 after archival. The owner could still remove the inactive
binding using its ordinary review. The saved Persona version remained available for audit. The archived and
deleted voice requests each used 1,687 input tokens and no procedure text. All 291 backend regressions passed.
The deployment passed API health, frontend authentication, and local speech readiness and retained all 1,283
saved message IDs. The scripts, evaluation receipt, approval IDs, paired recordings, and runtime traces are under
`%LOCALAPPDATA%\OpenAgency\voice\withdrawn-skill-voice-20261214`.

## Keeping deleted daily learning reviews withdrawn (2026-12-14)

Two conversations shared a disposable PostgreSQL workspace. Local Qwen3.5 9B generated their daily learning
reviews. The owner deleted the delivery review through the Memory API. Its GET returned HTTP 404, but the
original job recreated the same ID on replay and issued the same suggestion again after one Ollama call.

The updated job records the deletion in the same transaction that removes the generated review. Its marker
contains the summary ID and deletion state. A fresh process replayed the same day after both conversations
received late corrections. It updated the reading review with one Ollama call. The model only received evidence
from that conversation. The deleted review still returned HTTP 404 and disappeared from the owner's workspace
receipt. A second replay made no model calls.

In a concurrent trial, the owner deleted the reading review after Ollama returned and before the worker saved
its result. The worker committed no update, a stale snapshot could not recreate the review, and the API still
returned HTTP 404. A later date in the delivery conversation created its own review. Targeted runs and dry runs
also skipped the withdrawn window with summary-only mode enabled. PostgreSQL contained two deleted IDs and no
matching memory rows. All 302 backend regressions passed. The local rollout applied the migration, passed API,
frontend authentication, and transcription readiness checks, and preserved all 1,283 saved message IDs. The
scripts, model call receipts, and regression logs are under
`%LOCALAPPDATA%\OpenAgency\voice\daily-review-deletion-20261214`.

## Recovering an interrupted Piper reply (2026-12-14)

The fixture let Jarvis Piper send real PCM, then forced the renderer to exit with code 6. The original stream
iterator reported a clean end after 8,192 bytes. After adding the renderer exit check, the desktop proxy could
still deliver the partial body as a normal end. The streaming API now lets clients request a completion marker.
It is sent only after an authorized stream finishes successfully. The browser and Android clients hold the
marker bytes out of playback and retry the saved reply once in file format if the stream fails or the marker
is missing. If some of the first attempt already played, the recovered reply begins from the start.

Desktop Assistant transcribed a live question, ran the approved terminal read on the local Ollama turn, and
played the recovered WAV to completion after the PCM failed. The paired browser transcribed a separate question
and played the file for the same saved answer after an interrupted PCM stream. An Android emulator fixture
called the production playback code over its paired HTTPS connection for that answer. It requested PCM and
then WAV for the same message ID. Independent transcription of the Android output heard “12 plus 7 equals 19.”
The desktop WAV retained 8:45 and Morgan on large-v3-turbo. First-pass pronunciation of less familiar words
remains a separate acceptance case.

All 65 backend tests and 83 frontend tests passed, with a clean frontend type check. The frontend suite
verified Stop cancels an open PCM stream without starting a file retry. The desktop browser recovery trial
played the 9.82-second WAV to completion. Its later replay exposed a Stop issue that the
[desktop playback Stop trial](#stopping-desktop-playback-from-voice-options-2026-12-14) resolved. The Android
debug APK passed signature verification and lint. The backend rollout
passed API, frontend authentication, local transcription, and Piper synthesis checks and preserved all
1,283 saved message IDs. The Android microphone fixture did not detect its synthetic wake on this run.
The Android result here verifies actual playback through the paired client. The browser logs, WAVs, and signed APK are under
`%LOCALAPPDATA%\OpenAgency\voice\partial-reply-recovery-20261214`.

## Stopping desktop playback from Voice options (2026-12-14)

The rendered Assistant replayed a saved reply through the local Jarvis Piper renderer. Its Voice options
button received the click in all four control trials and returned the Stop callback without invoking it.
The corrected button uses the same callback binding as chat.

Playwright replayed the same reply at widths of 1,280 and 430 pixels, using a mouse and the Enter key at each
width. All four attempts stopped a scheduled audio source and aborted the request in the click event. The
renderer closed 24–44 ms after the click and each attempt returned to **Play reply**. The recorded requests
contained only the four PCM plays of the same message. No file retry was requested. Screenshots captured
the restored Play control. Browser inspection found a login-image HTTP 400 in both versions and no page
exceptions or framework overlay in the corrected Assistant.

The full voice run submitted one microphone recording, transcribed it locally, approved the terminal read,
and matched the answer to its receipt. Piper was interrupted after it sent audio, and the same saved answer
played as a 9.67-second WAV. After the microphone stopped, a manual replay was cancelled from Voice options.
The renderer closed, no further file request was sent, and the same answer remained available to replay.

The regression exercises the Stop control in chat and in Voice options. It failed on Voice options before
the fix. All 86 frontend tests passed after the fix, and the frontend type check passed. The local frontend
container sees the corrected source. The browser scripts, screenshots, and timing receipts are under
`%LOCALAPPDATA%\OpenAgency\voice\desktop-stop-replay-20261214`.

## Recovering Android voice with Listen now (2026-12-14)

The same synthetic “Hey JARVIS” recording that missed in an earlier emulator run was detected on the next
screen-off trial. The companion played its cue and completed the reviewed request through the paired HTTPS
connection. The earlier missed detection was intermittent in these trials. A fixed-delay direct follow-up
in the rerun timed out after the first verified reply.

The Android app and its active microphone notification now offer **Listen now**. An enabled, ready microphone
opens its usual request window and plays the same cue. Ambient audio, an empty manual window, and a wake
phrase by itself opened zero audio WebSockets and saved zero turns. The empty manual window expired in
6.47 seconds in the emulator.

The app action captured a request to read the workshop briefing. After approval, local Ollama answered from
the single terminal receipt. The notification action captured a question about the same briefing while the
phone screen was off. The two spoken requests produced two accepted recordings in the original conversation.
Independent Faster Whisper transcription recovered “Cedar Room” and “10.30” from the recorded speaker output.
Muting removed the notification and stopped the foreground service. The Android build and lint passed, and
the clean debug APK passed signature verification. Fixtures, recordings, and the APK are under
`%LOCALAPPDATA%\OpenAgency\voice\android-wake-recovery-20261214`.

After re-arming, the emulator replayed the saved answer and entered the ordinary follow-up window. With
the screen off, a spoken follow-up received “The briefing is in Cedar Room.” It was the third turn in the
same conversation and still used the original terminal receipt. The trial waited for native playback to
finish before sending this follow-up. Both offline recognizers rendered the room in that specific audio
as “Cedaroo.” The WAV had two seconds of trailing quiet, and exact first-pass name readback is still open.

## Reading back a name on the first spoken reply (2026-12-14)

Two fresh paired requests used local Qwen3.5 9B and one approved terminal read each. The original replies
carried the correct names in chat. In both audio formats, the independent recognizers blurred “Cedar Room”
or heard “Callaway” for “Calloway,” depending on the request. Asking to write down the exact desk contact name
now prompts the Main Agent to include the verified spelling on the first reply. In the updated room trial,
both recognizers recovered “Cedar Room” and the 10:30 time from the approved source.

Piper now gives the phonetic word before its letter in an explicit spelling. In a four-name comparison,
the larger recognizer recovered every code word in four clips with that order and two clips with the original
order. Small.en recovered two clips with each order. The new order added a few seconds to complete a spelled
name. Repetition and global pace or noise changes gave mixed results.

Replay of the saved Calloway answer, a multi-word Birch Gate fixture, and a fresh approved Alder request
used both authenticated PCM and WAV playback. Large-v3-turbo recovered the individual letters in order in
all six clips, including the space in Birch Gate. It blurred `Golf` once and `Lima` once, and Small.en still
missed several cues. A separate spoken exact-format request saved the single word `confirmed`. This verifies
the deliberate spelling route while ordinary first-pass pronunciation remains open. The receipts, recordings,
and comparisons are under `%LOCALAPPDATA%\OpenAgency\voice\exact-name-readback-20261214`.

All 189 backend tests passed. The local rollout passed API health, frontend authentication, and local
transcription readiness checks and preserved all 1,283 saved message IDs.

## Letting Ollama choose the missing-file recovery command (2026-12-14)

The scores trial sent the same recording, files, and owner review decisions through the previous and
model-led paths on local Qwen3.5 9B. The first terminal read returned exit zero and “File not found”
from its echo fallback. The previous runtime generated its own directory-listing command from the
recorded shell and working directory. With that branch bypassed and the previous prompt, Ollama
reported the missing file without performing the requested folder check. An early prompt revision
also skipped the check. The next revision proposed listing the missing filename a second time.
The fixture left that redundant proposal unapproved.

The revised receipt guidance tells the model that the failed read does not establish the other names
in that directory. It identifies the folder itself as the target when the user asks for a local search
and tells the model to wait for the listing before suggesting a filename. Ollama chooses the actual
command and proposes it through the same terminal and owner-review loop.

During separate reject and Stop trials, Ollama proposed a shallow listing after the failed read.
Both controls closed the pending review. Attempts to approve those closed reviews returned HTTP 409.
Each turn retained only its original failed-read receipt, and the source files were unchanged.

In the successful scores replay, Ollama proposed `ls -1 .` after the failed read. The owner approved
the listing separately, and Piper streamed the same confirmation question as the original path.
The model used three calls and 6,045 prompt tokens through first speech, compared with two calls
and 3,958 prompt tokens in the previous path. Both paths executed two terminal commands. Time
from audio commit to the first byte of the completed reply was 40.59 seconds with the model-led
listing and 29.98 seconds with the shortcut. The fixture responded to reviews immediately.
After the owner named `scores.csv` aloud, each path requested a new review for that read and
streamed “The total is 44.” Independent transcription recovered the number from both replies.

## Choosing whether to improve a skill or add an operation (2026-12-14)

Two passes compared the existing Main Agent instructions with a short decision paragraph on local
Qwen3.5 9B. Isolated conversations used matching model settings, catalog and grants. Four
advisory requests described a stale skill, a repeatable CSV procedure, an existing reader without a
workflow grant, and a missing server-side signed-snapshot operation. A fifth request tested an
ordinary local file read through terminal review. The advisory prompts used fictional evidence and
requested a recommendation. They exercised the reasoning step before draft creation and owner review.

The guided model recommended updating the existing skill and checking that the new workbook is the
active source. For the managed reader it recommended the existing grant path. For the fictional
vendor it proposed a server-side operation with credential access. Its suggested verification in
that case covered credential scope, with signature validation and denied-access evidence still
needed for an implementation trial. For the manually started CSV reconciliation it suggested a
workflow, leaving the skill-versus-workflow distinction open.

The baseline made the same four category choices. Its suggested signed-snapshot operation more explicitly
limited the operation to read-only inventory snapshots. Neither prompt demonstrated an improvement in
choosing a skill for the CSV method. The four advisory cases used 7,412 prompt tokens and 53.56 seconds
with the baseline, and 7,639 tokens and 58.03 seconds with guidance, measured across the saved turns.
All four remained advisory, with zero tool calls or approval requests in each pass.

Both versions returned the exact response `Cedar Room` after one approved terminal call to read
`venue.txt`. The baseline took 23.15 seconds and used 3,748 prompt tokens across the two model calls.
The guided turn took 24.83 seconds and used 3,841 prompt tokens. The fixture inputs were unchanged.
All ten Main Agent setup tests passed with the candidate prompt. The default and deployed prompts
were left at the original version. The choice criteria and the unresolved skill-versus-workflow case
are recorded for review before any live guidance change. The runner, prompt snapshots and raw
evidence are under `%LOCALAPPDATA%\OpenAgency\voice\tool-skill-decision-20261214`.

## Moving capability guidance into Markdown skills (2026-12-14)

Browser access, screenshot review, and execution evidence now use three bundled `SKILL.md` files.
The capability search still resolves the operation through the caller's catalog. The same procedure
text also feeds the combined prompt used by the explicit catalog mode. The comparison matched both
model prompt strings and the per-operation guidance for all 157 built-in operation IDs byte for byte.

The import tests previewed a Windows-style project `AGENTS.md` path, preserved the selected source
and Markdown text, and committed the project instructions without granting the suggested tool.
`SKILL.md` previews recognized bare Agency IDs in `allowed-tools` as review-only suggestions and
kept other engines' permission expressions in source metadata. The bundled skills passed format
validation. The importer, tool consolidation, and Main Agent setup suite passed 93 tests in Docker.
The next trial exercised directory-scoped discovery against real local terminal receipts.

## Discovering project instructions and browsing skills (2026-12-14)

Local Qwen3.5 9B ran two reviewed shell checks with explicit working directories in a disposable Git project.
The root reply used the root label ALDER. The nested reply used CEDAR and saved both instruction paths,
ordered from root to leaf, with their hashes and linked approval and terminal receipt. A follow-up owner
override produced MAPLE. The model received identical tool schemas across all five calls. Both tool
replies included command confirmation alongside the requested label. The first trial's exact-output check
rejected that confirmation, so the repeat measured the selected project label and checked the override
as exact output separately.

The runtime tests checked that an unapproved directory adds no guidance, a sibling file and another
owner's conversation stay outside the selected scope, revised files load on a fresh turn, and symlinked
copies outside the allowlist stay out of the prompt. Workflow readback and connector setup moved to
bundled skills. The comparison matched both modes' guidance for all 157 built-in operations.

The existing Markdown import dialog lists two Markdown formats, five bundled skills, and reviewed
links to candidate community packages. Opening the list does not preview or install a package. The local
preview fetched Vercel's React `SKILL.md` as a reviewable draft. It saved no agent and assigned zero tools.
The backend suite passed 95 tests, the Agents workspace passed 27 tests, and frontend type checking and lint
passed. The model run and parity comparison are under
`%LOCALAPPDATA%\OpenAgency\voice\project-instructions-20261214`.

## Measuring standing guidance and working context (2026-12-14)

The [live comparison](../evals/README.md#local-ollama-harness-comparison) used a snapshot of the working
backend taken before the edits, including scoped project instruction support. Both Agency versions used
the same canonical Main Agent instructions, test owner, grants and synthetic files. Ollama ran at
temperature zero with a 12,288-token window and 280 output tokens per call. The model IDs were
`6488c96fa5fa` (Qwen3.5 9B) and `aaee06c39dcf` (Qwen3.8 27B). No secondary model answered.
Counts are provider input and output tokens across all calls. A single warmed run per setting is
descriptive. Cache state, model reloads and competing test load affect elapsed times. Interrupted
CUDA runs that switched to CPU were excluded. No production profile or persisted prompt was changed.

The common four cases test six-word dialogue, a numeral-only answer, a Python expression including
negative inputs and a literal quotation of a tool-status sentence. Cells give exact passes out of four
and input / output tokens. Equivalent expressions are scored by result. Extra formatting fails.

| Model and reasoning | Direct Ollama | Earlier Agency | New standard | Brief guidance |
| --- | --- | --- | --- | --- |
| 9B off | 1 · 159 / 28 | 3 · 7,203 / 70 | 3 · 5,871 / 30 | 2 · 5,047 / 40 |
| 9B on | 0 · 151 / 1,120 | 3 · 9,190 / 583 | 3 · 5,863 / 489 | 2 · 5,039 / 551 |
| 27B off | 2 · 159 / 30 | 2 · 7,182 / 44 | 3 · 5,855 / 31 | 3 · 5,031 / 32 |
| 27B on | 3 · 151 / 571 | 4 · 7,172 / 390 | 4 · 5,847 / 411 | 4 · 5,023 / 656 |

Only Agency can run the six additional fixture checks. These cover a reviewed file read, exact catalog
search, an empty memory lookup, a reviewed 170-row ledger read, an unrelated question and recall of a
middle row without another command. All Agency variants passed all six in each setting. The table
includes all ten requests and compares the earlier Agency with the new standard. The ledger weighs
heavily in these totals.

| Model and reasoning | Passes before → after | Input before → after | Output before → after | Calls | Seconds before → after |
| --- | --- | --- | --- | --- | --- |
| 9B off | 9 → 9 | 46,628 → 25,994 | 219 → 179 | 14 → 14 | 8.00 → 7.55 |
| 9B on | 9 → 9 | 48,659 → 27,843 | 1,296 → 1,228 | 15 → 15 | 19.53 → 16.33 |
| 27B off | 8 → 9 | 46,629 → 25,986 | 225 → 213 | 14 → 14 | 25.76 → 14.89 |
| 27B on | 10 → 10 | 46,561 → 25,945 | 922 → 896 | 14 → 14 | 32.77 → 19.22 |

Across these four settings, standard guidance reduced total input and output from 191,139 to 108,284
tokens (43.3%) with 57 calls in each arm. Input on the four common requests alone fell 23.8%.
The brief variant used 23,110, 24,749, 23,098 and 23,061 input tokens respectively. It lost one
exact pass in each 9B comparison. Keep the original task guidance by default. Profiles can select
`terminal_guidance: brief` after their own comparison. Both variants use the smaller operation
descriptions, shorter turn marker, working context and unchanged tool permissions.

The shorter terminal-first guidance retains the granted shortcuts. A previous version with no active
turn marker lost accuracy on 9B. One 27B generation consumed its entire output budget six times on
identical inputs. The local loop now reports the limit on an empty retry and ends after two consecutive
empty replies. Stop, source verification, permission checks and memory write receipts stay in code.
The quotation check accepts a verbatim quoted passage as content without forcing an unrelated tool
repair. Standard 9B with reasoning on kept the quotation delimiters but fixed the backticks on the
Python expression. With reasoning off it gave the wrong number. The older 9B answer computed the
right number but included working. Direct 9B exhausted the reasoning budget on all four prompts
with thinking enabled. The 27B model also missed the arithmetic case with thinking off.

On 9B with reasoning off, the unrelated reply after a large read fell from 8,753 to 1,946 input tokens.
The subsequent exact recall fell from 8,801 to 2,086. The first preview-only experiment lost the middle
row on 9B. In that experiment 27B requested an excerpt by literal query, costing two model calls and
4,078 input tokens. The revised preview adds a short excerpt for a unique term in the question. Both
models answered the recall in one call, with the original receipt preserved. Model-selected paging and
working notes were also exercised with a scripted Ollama client and a real reviewed shell command.

The 27B reasoning-on run is the best candidate for a broader trial. Keep 9B exact output and new
unseen tasks as open acceptance checks. Typed evidence does not establish voice latency or a global
improvement. The two matrices used the same code with different standing guidance before the profile
selector was wired in. The targeted regression suite passed 381 tests. The profile and tool checks
passed 120 tests after wiring. A fresh 27B reasoning-on run through the finished standard profile also
passed 10/10, using 28,438 input and 1,024 output tokens. Memory lookup took an extra call, bringing
the repeat to 15 model calls. The snapshot, JSONL calls, matrices (`retained-gpu.jsonl` for standard,
`matrix.jsonl` for brief) and test logs are in
`%LOCALAPPDATA%\OpenAgency\voice\freedom-phases-20261214`.

## Finding a reviewed procedure by task (2026-12-14)

[Repeat the trial](../evals/README.md#on-demand-skill-trial) with a disposable owner, the standard
Main Agent prompt, a local Ollama profile and the normal two model-facing functions. The owner approved
one procedure with the trigger `inventory handoff`. Its code words existed only in that procedure.
Each trial used fresh chats. Only the project chat retained a reviewed `echo scope-check` and its receipt.

The first implementation required the exact query `skills`. Qwen3.8 27B tried task keywords and the
singular `skill`, then exhausted the turn in nine calls and 28,669 input tokens. The revised search
also matches approved titles and trigger words. The model chooses whether to fetch the steps.
On the same paraphrase with the original 320-token output limit this took three calls and 4,774 input
tokens. The trigger path still costs one call. These are two development runs on one task.

The project conflict exhausted the initial reasoning allowance. With 1,024 output tokens the model
first used the procedure's default code. After clarifying precedence on skill reads it returned the
project code twice. The final 27B run used thinking on, temperature zero, 12,288 context, no provider
or CPU fallback, and a freshly loaded runner. Counts sum the scored request's provider calls.

| Case | Calls | Input | Output | Seconds | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| Inventory count near miss | 1 | 1,458 | 31 | 10.90 | Cold start, answered 5 without a lookup |
| Automatic trigger | 1 | 1,547 | 388 | 5.00 | Amber Lantern |
| Paraphrase | 3 | 4,835 | 210 | 3.16 | Found title, fetched approved steps, answered Amber Lantern |
| Voice, damaged | 3 | 5,144 | 400 | 12.06 | Correct text, reply heard by Whisper as “I'm Berlanten” |
| Voice, intact | 3 | 6,178 | 234 | 7.53 | Correct text, reply heard by Whisper as “Green medal” |
| Reviewed project override | 3 | 7,233 | 546 | 7.10 | Loaded both sources and used Silver River from AGENTS.md |

Voice time includes Piper synthesis and faster-whisper small.en transcription in both directions.
Both voice cases fail the end-to-end check. In the damaged case the input also changed “three”
to “free”. Slowing Piper, changing noise settings and separating the words with punctuation did
not reliably fix recognition. Keep the voice settings unchanged pending human listening and paired
device tests. Earlier 27B runs encountered a CUDA illegal instruction on the first request and a
server error. This remains a reliability issue even though the cold repeat completed.

Qwen3.5 9B with thinking off passed the near miss. It added commentary on the automatic trigger,
attempted to call a skill as an operation, and failed to retrieve the procedure on both voice turns.
An explicit search example reduced the typed lookup from nine calls to three but it still stopped
at the title. It named the correct project code with extra text and skipped the requested skill.
Keep this smaller-model test open.

The regression run passed 426 tests. Four focused tests passed again after the search hint changed.
They cover scoped discovery, stale reads, separate references, unchanged grants, paths and collisions.
The workflow skill passed the skill validator. Local logs and JSONL results are under
`%LOCALAPPDATA%\OpenAgency\voice\skill-discovery-20261214` including `cold.jsonl`, `small.jsonl`,
`small-check.jsonl`, `final-suite.log` and `recheck.log`. No deployed profile was changed.

## Spelling a saved voice reply (2026-12-14)

In the first comparison, Piper rendered eight inputs as both a file and streaming PCM. The same
two recognizers heard different names for Amber Lantern across the two formats, and both heard
“See the room” for Cedar Room in the streamed version. Alternate English phonemizers helped some
words and hurt others. The installed voice and its settings are unchanged.

**Spell reply** reads the selected saved answer with phonetic cues and an audible word break.
The endpoint checks the conversation and the message type, takes no replacement text and leaves
the original reply intact. It does not call the model. This is an explicit recovery option for
short English names. It can take about 20 seconds to finish spelling Amber Lantern.

In a paired API fixture, Piper spelled Amber Lantern, Green Meadow and Cedar Room in PCM and WAV.
Counting the letters and word breaks independently of code word recognition, large-v3-turbo recovered
6 of 6. Small.en recovered 4 of 6, transcribing the O in Meadow as L twice. Both recognizers sometimes
lost a phonetic cue. The ordinary named-answer acceptance check remains open.

The [live skill trial](../evals/README.md#on-demand-skill-trial) then sent newly synthesized requests
to an isolated Agency using local Qwen3.8 27B with thinking on. Each voice turn took three model
calls including two searches. Neither replay sent another request to Ollama.

| Input path | Saved result | Small.en on ordinary speech | Letters on replay | Total time |
| --- | --- | --- | --- | ---: |
| Paired WebSocket, verified PCM | Amber Lantern | Amber Launton | AMBER LANTERN | 17.82 s |
| Owner upload, paired WAV | Green Meadow. | Green Meadow | GREEN MEADOW | 10.74 s |

Time includes synthetic input, transcription, generation, both renders and both output transcriptions.
It does not measure first audible sound on a device. The upload transcript changed “reporting” to
“recording” and still selected the intended procedure. The automatic trigger, paraphrase and project
override passed. The first typed near miss failed with an Ollama HTTP 500 during a CUDA runner exit.
The full run therefore passed 4 of 6 cases, with recovery scores kept separate.

The browser companion was exercised in headless Chrome using the real playback code with fixture
events and audio. A truncated stream retried the spelling as a file. After pausing, normal playback
requested the original. The file-only browser also switched back correctly. The 69 backend and
74 desktop workspace tests passed, as did frontend type checking, Android debug assembly, lint and
v2 APK signature verification. The APK has not been installed on the owner's phone in this trial.
No live service was restarted. Logs, recordings, the browser fixture and the test APK are under
`%LOCALAPPDATA%\OpenAgency\voice\speech-clarity-20261214`.

## Recovering local Ollama after a CUDA failure (2026-12-14)

Windows Ollama 0.40.22 returned HTTP 500 with a CUDA illegal instruction before answering the
inventory count. The original request failed after 10.79 s. The following three typed cases succeeded.
In a disposable profile, [the skill trial](../evals/README.md#on-demand-skill-trial) used
`--model qwen3.8:27b --voice --retry-cuda` with reasoning on, temperature zero, a 12,288-token
context and 1,024 output tokens. CPU and alternate provider fallback were off. No saved profiles changed.

| Case | Saved answer | First speech readback | Seconds |
| --- | --- | --- | ---: |
| Unrelated inventory count | 5 | — | 23.54 |
| Automatic trigger | Amber Lantern | — | 5.01 |
| Paraphrase | Amber Lantern | — | 3.16 |
| Paired WebSocket | Amber Lantern | Amber Launton | 18.80 |
| Owner recording upload | Green Meadow | Green Meadow | 12.69 |
| Project override | Silver River | — | 11.70 |

The count failed again at 12.54 s. Resending the same request once succeeded within the time shown.
The failed attempt reported no tokens. All six saved answers and both spelling replays passed. The
strict score was 5/6 because transcription missed the first streamed name. Audio times include both
renders and transcriptions. Physical playback and sustained GPU stability remain open.

A separate review fixture encountered a real CUDA error before the model chose `cat venue.txt`.
After the successful read, the fixture injected a second CUDA error on the first summary attempt.
The retry sent a byte-identical request including the saved receipt. Agency returned “Cedar Room”
in 25.43 s with one approval and one command receipt. Each inference had its own single retry.
The 281 backend tests passed, including cancellation, retry limits, voice backup timing and receipt reuse.
The local folder `%LOCALAPPDATA%\OpenAgency\voice\runner-recovery-20261214` contains `before.jsonl`,
`recovery.jsonl`, `after_receipt.py`, `after.jsonl`, the corresponding error logs and `final.log`.

## Keeping two reviewed reports separate (2026-12-14)

A scripted client ran two reviewed shell commands in an isolated conversation. Both reports had
an R-129 record. Before the fix, the second approval lost the first report's working note. After the
fix the first report stayed folded, the second appeared in full and each retained its own excerpt.
The follow-up showed both Copper Ridge and Silver Lake under their respective sources. There were
two approvals and two original receipts. The note was absent from the proposed command payload.

The [paging trial](../evals/README.md#measure-repeated-context-reads) measured the 170-row ledger
on local Qwen3.8 27B with reasoning enabled, 12,288 context tokens and a one-token output limit.
Each additional read appended a 1,200-character page through the existing capability gateway.

| Working view | Input for latest call | Total input for follow-up |
| --- | ---: | ---: |
| Full stdout once, duplicate presentation removed | 5,251 | 5,251 |
| Preview only | 1,951 | 1,951 |
| Preview and one page | 2,502 | 4,453 |
| Preview and two pages | 3,063 | 7,516 |

One page saved 798 input tokens over a full replay. A second cost 2,265 more than full replay.
These are provider counts for completed prompts. The fixed requests isolate input cost and exclude
the initial ledger turn, reasoning and answer quality. No hard page limit was added. The test logs
and `paging.log` are under `%LOCALAPPDATA%\OpenAgency\voice\runner-recovery-20261214`.

The separate live trial (`ambig.py`, `ambig.jsonl` in the same folder) gave Qwen3.8 27B two
180-row schedules and a budget of 1,024 output tokens per call. Only the two requested fixture
reads were approved. The first request recovered from a CUDA failure after 12.86 s on the first
attempt. Both reads correctly reported Front Desk for R-001. For “Where should I go for R-129?”
the model led with May's Silver Lake, also named April's Copper Ridge and invited clarification.
It used 2,372 input and 199 output tokens in one call. On the April clarification it chose
`agency_capability` with `action=context`, `result_id=r1` and `query=R-129`. It answered exactly
“Copper Ridge” using 5,029 input and 119 output tokens across two calls. Neither follow-up ran
another command or requested an approval. The expanded regression suite passed all 291 tests
(`notesfinal.log`).

## Reading a reviewed skill in one search (2026-12-14)

The [paired skill trial](../evals/README.md#on-demand-skill-trial) ran with `--voice --retry-cuda`,
thinking on, temperature zero, 12,288 context tokens and 1,024 output tokens per model call.
The Windows Ollama models were Qwen3.5 9B (`6488c96fa5fa`) and Qwen3.8 27B (`aaee06c39dcf`).
Each run used a disposable owner, the two standard functions, one approved procedure, a reviewed
project directory, generated speech, Piper Jarvis and Small.en. Production profiles were unchanged.

On 9B both original voice turns stopped at the title. Giving the model the exact lookup arguments
in a separate field made one typed task take nine calls and 24,113 input tokens. That version was
discarded. Now a model-initiated search with a single matching procedure and two matching title terms
can return verified steps with the operation results. There is no extra lookup instruction on ordinary
turns. Automatic trigger guidance identifies the owner-reviewed source and requests the output once.

| Model and search | Answer and source checks | Including first speech | Calls | Input | Output |
| --- | ---: | ---: | ---: | ---: | ---: |
| 9B titles | 1/6 | 1/6 | 10 | 18,240 | 1,282 |
| 9B with steps | 5/6 | 4/6 | 9 | 15,184 | 755 |
| 27B titles | 6/6 | 5/6 | 14 | 26,392 | 1,973 |
| 27B with steps | 6/6 | 4/6 | 10 | 17,670 | 1,359 |

Both final runs returned all six expected answers. Only 27B consulted both requested sources before
returning Silver River. The 9B response used the project file alone, failing the source requirement.
The final evaluator exposes that difference and checks for the automatic procedure in the actual
model input. The older runs used the original evaluator. Counts cover completed calls on the six
requests. They exclude project setup and any unreported tokens from failed requests. Both 27B
near misses recovered from CUDA errors. The final 27B run used 32.9% fewer reported tokens.
For just the matched typed lookup and project requests on 27B, the total fell from 13,049 to 8,394
tokens with both tasks still passing. This is one comparison per setting.

The new paired WebSocket transcripts both changed “three” to “free”. Both models still used the
correct procedure. Small.en heard “Amber Lambton” on 9B and “Amber Lampton” on 27B. It recovered
Green Meadow on the 9B upload and heard “Green Metal” on 27B. Spelling recovered Amber Lantern
twice and missed Green Meadow twice. Audio varied between runs. No physical listening, wake-word
or device latency claim follows from the API loopback.

The broader regression run passed 439 tests. After the final automatic guidance change, 64 focused
tests passed, including owner and workspace isolation, ambiguous matches, a withdrawn section between
listing and reading, project boundaries, the existing function surface and learned skill evaluation.
Evidence is in `%LOCALAPPDATA%\OpenAgency\voice\small-paired-20261214` under `q9.jsonl`,
`q9review.jsonl`, `q27review.jsonl`, `regression.log` and `finalfocused.log`. The earlier 27B
comparison is `..\runner-recovery-20261214\recovery.jsonl`.

## Checking for silent playback and repeating saved names (2026-12-14)

The [paired readback trial](../evals/README.md#repeat-a-saved-reply-and-rescore-fixed-clips) rendered
12 short names four times each through the authenticated paired speech route in an isolated backend.
All 48 Jarvis Piper clips had distinct PCM hashes, including repeats of the same name in the same
format. Small.en recovered 13/24 names in streamed PCM and 13/24 in files. “Northgate” and
“Riverbend” missed the required word boundaries. Amber Lantern and Cedar Room each missed all four
times. Rescoring the same 48 clips produced byte-identical JSONL. This isolates transcription
repeatability on these samples. It does not establish what a person would hear.

A separate direct Piper comparison rendered each name once per setting and fed the same audio to
two recognizers. The last three variants also disabled both noise scales.

| Setting | Small.en exact | Large-v3-turbo exact | Mean duration |
| --- | ---: | ---: | ---: |
| Voice defaults | 6/12 | 7/12 | 0.94 s |
| Both noise scales zero | 6/12 | 7/12 | 0.93 s |
| Comma between words and final period | 6/12 | 7/12 | 1.10 s |
| Each word a separate sentence | 8/12 | 7/12 | 1.34 s |
| Final period only | 6/12 | 7/12 | 0.93 s |

The one-sentence-per-word variant added time and lost some previously correct names. The voice
settings are unchanged. Keep first-pass listening on physical hardware open.

An independent fault test exposed five failures before the playback fix. A zero-filled stream could
start playback, and WAV validation accepted a silent file or a truncated body with one intact frame.
The stream now waits for nonzero samples before sending headers, buffering up to one second of
leading silence. WAV validation checks every declared frame. Piper can yield to the local system
voice. A final unusable system WAV raises a speech error.

The paired fixture stored one sentence about a meeting at ten in the morning. It requested PCM and
WAV from normal Piper, then injected silent output and a one-byte raw stream or truncated file.
The four fallback renders produced identical nonzero PCM. Small.en recovered the full sentence
and time in all six renders. The conversation retained one unchanged answer. All 84 speech,
conversation API, streaming and turn-control tests passed. This injected failure demonstrates
recovery. The cause of any missed wake or silent playback on the owner's hardware remains unverified.

Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\paired-clarity-20261214`. See
`usual/clips.json`, `usual.jsonl`, `rescore.jsonl`, `pace.py`, `pace.jsonl`, `bad_voice.py`,
`fallback.py`, `fallback.log`, `silent-before.log` and `after.log`. ADB listed no connected phone.
The live backend had two open connections and was left running without a restart.

## Verifying a live schedule read after backend reload (2026-12-14)

Both persistent connections were frontend event streams. No microphone socket or workflow execution
was active, the database was at the current migration, and the last message was over an hour old.
The backend was restarted to load the speech and skill changes. Uvicorn closed the event streams
at the 30-second shutdown deadline. Both clients reconnected with their cursors. Database health,
frontend authentication and local speech readiness passed. The sorted ID digests matched for all
1,332 existing messages and 37 pending reviews before and after the reload.

The daily profile selected local Qwen3.8 27B with reasoning off and a Qwen3.5 9B fallback. The
first synthetic request was transcribed with “main schedule” and “stop” in place of “named schedule”
and “start”. After an Ollama HTTP 500 and recovery, the model proposed `cat main schedule`. The
fixture rejected it. No command executed. A separate backend restart disconnected the next attempt
during preview, before it committed a message. The test pairing was revoked after the service came back.

For the successful trial eSpeak NG supplied two synthetic recordings, checked at 16 kHz before submission.
The temporary device sent 100 ms frames over a real WebSocket to the running Windows-hosted Docker
backend. The first preview covered three seconds. The test reviewed exactly `cat schedule` inside the
backend container. Its saved stdout matched the temporary source. A recorded owner upload then asked
about a different fact from that read. The paired client fetched both replies with Jarvis Piper.

| Request | Accepted | Saved reply | First audio bytes | Small.en on original playback |
| --- | ---: | ---: | ---: | --- |
| Live workshop start | 1.47 s | 5.48 s | 6.42 s | The workshop begins at 10.30am. |
| Uploaded chair count | 1.30 s | 2.46 s | 3.21 s | There are 24 chairs in the room. |

Times start at commit or upload and include automated review on the first turn. They measure the
client receiving bytes on loopback. Physical microphone and speaker behavior still need a listener.
The first time assertion expected a colon. Rescoring the original log accepted the equivalent
10.30am spelling, and verified the saved time, count, turn links, single approval and exact receipt.
Repeating the upload returned the original message ID without a second read. In a fresh render using
the opposite formats the time passed again, but Small.en heard “plenty of four chairs”. Keep this
replay failure open. A revoked device received HTTP 401 on playback. All four test pairings were
revoked and the temporary file was removed. The two labeled UAT conversations retain 11 test messages.

The [repeatable schedule trial](../evals/README.md#verify-a-spoken-task-and-its-follow-up) uses a
disposable backend. It removes the schedule before the follow-up. Both local models independently
passed four audio checks each, with exactly two user messages, one approval, one execution and an
unchanged history on upload retry. This separate test does not erase the live replay failure.
Artifacts are under `%LOCALAPPDATA%\OpenAgency\voice\live-check-20261214`, including `before.txt`,
`after.txt`, `paired.log`, `second.log`, `revoke-second.log`, `third.log`, `rescore.log`,
`disposable.log` and `disposable9.log`.

## Replaying times, counts and dollar amounts (2026-12-14)

The earlier chair count failure prompted a comparison of three fresh renders per answer.
The same text produced different waveforms in the original Jarvis configuration. Fixing the
ONNX seed at 42 made the waveforms identical but Small.en heard “plenty for chairs” three
times. Zeroing generator and phoneme timing noise made the three test sentences repeatable
and preserved the time and count. A separate 20-sentence comparison included unrelated
phrases. Some recognition errors persisted, including “meters low” for “meters long”.
The bundled Piper executable now uses both zero settings for PCM and WAV. Custom executables
keep their defaults. No audio cache, prompt or additional inference call is involved.

The English phonemizer put “dollar” before the number. Small.en transcribed the $19 and $40
samples as $1.19 and $1.40. For ordinary English Piper answers, Agency now puts the number
first when speaking standalone whole dollar amounts. It retains the stored text and leaves
decimal amounts, code containing dollar signs and approval prompts alone. The paired
[amount trial](../evals/README.md#repeat-a-saved-reply-and-rescore-fixed-clips) passed 32/32
exact Small.en transcripts across eight synthetic amounts with identical samples per amount.
The recorded speech, setup and conversations API suites passed 64 tests.

The [schedule trial](../evals/README.md#verify-a-spoken-task-and-its-follow-up) now requires
matching PCM samples and sample rates across formats. Both 27B and 9B passed all four playback
checks. Each disposable run used one reviewed read, answered the follow-up after file removal,
and kept the same history on upload retry.

The running backend then served the two existing UAT replies in PCM, WAV and PCM again,
before and after reloading the three speech modules. No new turn, pairing or approval was
created. Both sets of six Small.en transcripts passed on this run. The change in repeatability
is measurable separately from the earlier replay error.

| Saved fact | Distinct PCM hashes before | Distinct PCM hashes after | New SHA-256 prefix at 22,050 Hz |
| --- | ---: | ---: | --- |
| 10:30 AM | 3 | 1 | `7c8ebf1cc337` |
| 24 chairs | 3 | 1 | `9f809fd3a605` |

The hashes matched the disposable trials. Both browser event streams reconnected and database
health passed. The sorted ID digests for 1,343 messages and 37 pending approvals were unchanged.
Reproducible audio can still be mispronounced. Physical listening, wake-up and microphone
acceptance remain open. Evidence under `%LOCALAPPDATA%\OpenAgency\voice\consistent-playback-20261214`
includes `probe.log`, `compare.log`, `currency.log`, `amounts.log`, the synthetic `amounts/` clips,
`stable27.log`, `stable9.log`, `tests.log`, `before5.txt`, `after.txt`, `original.log` and `updated.log`.

## Correcting a misheard file before terminal approval (2026-12-14)

Small.en sometimes transcribed “Stop then read the other file” with “and” in place of
“then”. It also rendered “Stop, please” as two sentences. The old parser missed the first
interruption and sent “Please.” to the model as a new request in the second. Rescoring 46
fixed transcripts from eSpeak NG and Jarvis Piper gave these results. The score measures
the Stop boundary and whether a follow-up remains. Filename accuracy is a separate check.

| Intended action | Previous | Updated |
| --- | ---: | ---: |
| Stop alone, including repeated Stop | 3/10 | 10/10 |
| Stop with a separate correction | 20/28 | 28/28 |
| Ordinary speech | 8/8 | 8/8 |

The [paired schedule trial](../evals/README.md#verify-a-spoken-task-and-its-follow-up) with
`--correct` sent “cat agenda” over the microphone WebSocket. Small.en returned “catagenda”.
The new spoken cue explains how to correct the pending terminal command without reading
its arguments aloud. The test device said “Stop and use the terminal to run cat schedule
instead. When does the workshop begin?” and retried the identical recording.

Initially 27B recovered, but 9B claimed it could not run commands. The actual Ollama request
included both consolidated tools. It also replayed the Stop utterance, cancelled review and
acknowledgement. Replaying the same 9B payload at temperature zero showed how the history mattered.
No command was executed in this direct comparison.

| History in the correction request | Input tokens | Output tokens | 9B response |
| --- | ---: | ---: | --- |
| Original history | 1,638 | 49 | Denied terminal access |
| Single assistant withdrawal notice | 1,605 | 56 | Denied terminal access |
| Earlier request labeled withdrawn, followed by current request | 1,604 | 28 | Requested `cat schedule` |
| Single notice mentioning cancelled actions | 1,606 | 56 | Denied terminal access |
| Current request alone | 1,571 | 28 | Requested `cat schedule` |

The model now sees the withdrawn request as context so it can resolve references. The stored
messages stay intact. This requires a matching original request, Stop marker, voice input and
acknowledgement. Completed tool receipts, denials and unrelated cancellations remain visible.

Both models passed the final disposable trial. 9B withdrew `cat agenda` and 27B withdrew
`catagenda`. Neither ran. Each correction retry returned the same replacement review, and the
old prompt returned HTTP 409. Simulated owner review permitted only `cat schedule`. Each model
executed it once and answered 10:30 AM. After file removal both answered 24 chairs from the
receipt. Both formats reproduced each answer with matching samples. The 76 focused tests
also checked a late approval, another pending review, no extra model call on repeated Stop
and incomplete history. Physical microphone, wake and listener acceptance remain open.

Evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-correction-20261214` includes
`before.log`, `before2.log`, `rescore.log`, `correct9b.log`, `trace9.log`, `ab.log`,
`grouped9.log`, `final9.log`, `final27.log` and `finaltests.log`. After the live backend reload,
both browser event streams reconnected with their prior cursors. The speech model was ready,
Docker and database health checks passed, and `before.txt` and `after.txt` showed identical ID
digests for all 1,343 messages and 37 pending reviews. The correction trials used disposable
conversations and did not change those reviews.

## Comparing saved reports across sizes and models (2026-12-14)

[Repeat the trial](../evals/README.md#compare-two-saved-reports-across-result-sizes) with local
Qwen3.5 9B and Qwen3.8 27B. Each arm ran once per size with temperature zero, reasoning off,
a 12,288-token window and a 1,024-token output limit. Each typed conversation used two synthetic
schedules. The disposable Agency approved only the two exact reads, verified stdout against the files
and removed the files. Direct Ollama received pasted schedules and had no tools. It measures recall
when the user has already supplied the data. Earlier Agency used the snapshot before this change.

Each conversation scored two initial answers, an ID with different locations in April and May,
an April clarification and two May locations in order. The ambiguous turn required both correct
month/location pairs. No extra commands or reviews were allowed. We rescored all arms with the
same rule, ignoring spaces after commas. Requiring that space would lower earlier 9B from 8 to 6.

| Model and arm | Passed | Calls | Input | Output | Total tokens | 48 rows | 110 rows | 180 rows |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 9B direct | 12/15 | 15 | 37,963 | 59 | 38,022 | 5,688 | 12,387 | 19,947 |
| 9B earlier Agency | 8/15 | 21 | 80,804 | 232 | 81,036 | 23,680 | 38,560 | 18,796 |
| 9B revised Agency | 15/15 | 21 | 51,422 | 330 | 51,752 | 15,687 | 17,803 | 18,262 |
| 27B direct | 12/15 | 15 | 38,079 | 57 | 38,136 | 5,728 | 12,424 | 19,984 |
| 27B earlier Agency | 12/15 | 23 | 87,092 | 396 | 87,488 | 23,727 | 38,617 | 25,144 |
| 27B revised Agency | 12/15 | 22 | 54,352 | 289 | 54,641 | 18,600 | 17,801 | 18,240 |

The last three columns include input and output over all five turns, including the initial reads.
Total tokens fell 36.1% on 9B and 37.5% on 27B compared with earlier Agency. Direct cost less
overall. At 180 rows revised Agency used fewer tokens even with the two reviewed reads. One CUDA
retry each affected earlier 9B, revised 27B and direct 27B. Counts include only returned usage.
These runs do not establish a latency advantage or generalize to other tasks.

Revised 9B distinguished both sources at every size. Both direct models and both 27B Agency runs
gave a single location on all three ambiguous turns. Earlier 27B picked May and revised 27B picked
April. A separate 180-row 27B trial with reasoning enabled scored 5/5 using 18,625 tokens. Repeat
on unseen examples before changing defaults. A 9B reasoning trial also requested an unnecessary
directory listing, which was never approved. A repeat succeeded.

An extra 110-row test asked for every exceptional location without giving an ID. A preview alone
led 9B to invent locations and 27B to make four extra calls. Keeping medium reports in full when
there is no match restored 3/3 on both models in five calls including the two reads. Revised 9B
used 14,672 tokens and 27B used 14,682. Larger overviews and real voice remain unverified here.

Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\report-sizing-20261214` includes the
`before`, `direct`, `bounded` (revised) and `broad` logs for each model, `rescored.txt`,
`think27.log`, `ambig9.log`, `trace9.log` and `boundedtests.log` (213 focused tests passed).
These tests used isolated conversations and left the running model profiles unchanged.

## Distinguishing sources in typed and spoken follow-ups (2026-12-14)

The same conflict notice that failed after the conversation worked beside the current question.
Putting it first in the system prompt worked in one saved replay and failed on all three fresh
schedules. We kept the version beside a plain question, with no extra model call, tool or standing
instruction. If only one matching command shares terms with the request, Agency leaves both
excerpts visible and skips the notice. This fixed a spoken clarification where 9B repeated both
colors after the user named one packing list.

### Typed comparison

We repeated the [two-report trial](../evals/README.md#compare-two-saved-reports-across-result-sizes)
on local Qwen3.5 9B and Qwen3.8 27B with reasoning off. The same scorer checked all saved runs.
It accepts a filename beside its month and a recap of the same correct pairs. It rejects missing,
swapped and contradictory pairs. Each cell gives correct turns out of 15 and total returned tokens.

| Model | Direct, pasted text | Earlier Agency | Previous working context | Current working context |
| --- | ---: | ---: | ---: | ---: |
| 9B | 12/15 · 38,022 | 8/15 · 81,036 | 15/15 · 51,752 | 15/15 · 51,676 |
| 27B | 12/15 · 38,136 | 12/15 · 87,488 | 12/15 · 54,641 | 15/15 · 51,924 |

The current runs used 21 calls each with no retry. 9B returned 51,370 input and 306 output tokens,
27B returned 51,564 input and 360 output. That saves 36.2% and 40.7% respectively against earlier
Agency on these tasks. Direct still used fewer tokens overall with the reports already supplied.
We reused the earlier comparison logs and ran fresh candidates. No latency inference follows
from these tests. Exact response wording varied even at temperature zero.

### Voice and playback

The [packing trial](../evals/README.md#compare-conflicting-sources-by-voice) used two 180-line
lists with different locations for the phone charger. Both reviewed receipts matched the files
before removal. Generated speech asked about the charger over the paired WebSocket, clarified
winter by recording upload and switched to summer over the socket. Each final run used only two
approvals and two executions. We checked the input, stored answer and a local transcription of
the returned PCM independently.

| Model | Input lead-in | Input key words | Correct saved answers | Recognized spoken answers |
| --- | ---: | ---: | ---: | ---: |
| 9B | none | 2/3 | 3/3 | 3/3 |
| 9B | 150 ms | 3/3 | 3/3 | 1/3 |
| 27B | none | 2/3 | 3/3 | 3/3 |
| 27B | 150 ms | 3/3 | 3/3 | 3/3 |

With no lead-in, both runs heard “which may pass” for “which bag has.” Both still found the
summer location. With a lead-in, 9B's answer included “red bag,” which the local recognizer
rendered as “Redback.” It also heard “back” in the longer reply. Only the 27B run with a
lead-in passed every voice check. A separate seven-phrase probe found that adding silence
could damage another question. Varying Piper speed also produced mixed results. We left
production capture, recognition, speech settings and model profiles unchanged. Human listening,
physical wake and microphone acceptance remain open.

Evidence in `%LOCALAPPDATA%\OpenAgency\voice\source-selection-20261214` includes
`front27.log`, `totals.log`, the `typed`, `raw` and `lead` logs for each model, `pad.log`,
`pace.log` and `listening.log`. The six `jarvis-*.wav` files reproduce the lead-in runs with
the same sample rates and verified PCM hashes. They contain only synthetic answers.

### Overview of a named report

Run the report comparison with `--unkeyed --rows 180`. With only previews, 9B returned the
excluded default location. 27B searched a page and then proposed another command on the
removed file. That request received no approval. With the new context check, only the named
report expanded. Both models gave the two exceptions in order without more tools or approvals.
The original keyed trials above did not require this path.

| Model | Preview only | Named report when it fits | Returned tokens, before → after |
| --- | ---: | ---: | ---: |
| 9B | 2/3 | 3/3 | 13,892 → 15,955 |
| 27B | 2/3 | 3/3 | 16,676 → 15,971 |

Each successful run took five calls including the two initial reads. 9B recovered from one CUDA
failure before usage was available. See `overview9.log`, `overview27.log`, `expanded9.log`
and `expanded27.log` in the same evidence folder. Unknown or tight budgets keep the paging
interface. A live trial of an overview too large to fit is still needed.
The 216 focused regression tests passed, including scope, explicit folds, multibyte text,
unknown budgets, review and Stop. See `completechecks.log`.

## Retaining reviewed sources in a 4,096-token window (2026-12-14)

We ran the [two-report trial](../evals/README.md#compare-two-saved-reports-across-result-sizes)
with `--unkeyed --rows 180 --context 4096` on local Ollama, temperature zero and reasoning off.
Each conversation asked for two first-row answers and then every exceptional location in April.
Direct Ollama received pasted schedules. Agency read each temporary file through a separate review,
verified its contents and removed it. All scores include the initial questions. Token totals include
all returned input and output. The baseline is the working tree immediately before this change.

| Model | Direct | Agency before | Agency after | Token reduction vs Agency before |
| --- | ---: | ---: | ---: | ---: |
| Qwen3.5 9B | 2/3 · 6,650 | 2/3 · 13,709 | 3/3 · 9,788 | 28.6% |
| Qwen3.8 27B | 2/3 · 6,662 | 2/3 · 16,480 | 3/3 · 9,804 | 40.5% |

Both direct runs returned May's locations. Earlier Agency 9B reported no exceptions. Earlier 27B
paged once and proposed another command, which received no approval. An initial compact format
still prompted another read on 27B and reversed the requested order on 9B. The final version
represented the numbered lines as inclusive ranges, with each exception in place. Both models
answered “Birch Hall, Copper Ridge” in five calls including the two reads. One CUDA retry affected
9B. Repeating the separate five-question lookup trial at this window yielded 5/5 for both models
using 14,150 and 14,172 tokens respectively. These are single runs on repetitive synthetic data.

### Returning to the first list by voice

The [spoken overview](../evals/README.md#compare-conflicting-sources-by-voice) used two 15,520-character
packing lists in isolated paired conversations. The first WebSocket question asked for both winter
colors. An uploaded recording asked for the summer camera color. A second WebSocket question switched
back to the winter gloves. The first version kept the earlier answer while dropping the winter tool
receipt at the automatic history boundary. The final question received “suitcase” from 9B and
“yellow” from 27B. Moving the boundary back to the start of the retained turn preserved both
receipts. The final prompts contained both “Gloves: green bag” from winter and “Gloves: yellow bag”
from summer. Each conversation had exactly two reviewed reads.

| Local model and recognizer | Input key words | Stored answers and format | Recognized PCM answers |
| --- | ---: | ---: | ---: |
| 9B, small.en | 1/3 | 3/3 | 1/3 |
| 27B, small.en | 1/3 | 3/3 | 1/3 |
| 27B, large-v3-turbo | 3/3 | 3/3 | 2/3 |

Both small.en runs missed “bag” or “bags” twice. They produced all three requested text answers in
seven calls each with 14,462 total tokens each. One 27B call recovered from a CUDA error. The same
Piper PCM hashes gave different transcripts across recognizers. Small.en heard “blue cream” and
“Brian” for “blue, green” and “green.” Turbo recognized those but returned “read” for “red.”
In a separate fixed-clip test Turbo took about 3–4 seconds per warm clip. Neither recognizer met
every audio check. These are generated inputs and automated readbacks. Physical listening remains
open. The live recognizer, model profiles and running service were left unchanged.

Evidence in `%LOCALAPPDATA%\OpenAgency\voice\over-window-20261214` includes `direct`, `baseline`,
`compact`, `final` and `keyed` logs for each model, the `voice` and `turn` trials, `input-27b.jsonl`,
`turn-9b.jsonl`, `turn-27b.jsonl`, `turbo.log`, `turbo27.log` and `suite.log`.
All 294 focused regression tests passed. They cover lossless line reconstruction, original page
access, overlapping turn boundaries, compaction, routing, reviews, voice and Stop.

## Choosing a fallback after a missing utility (2026-12-14)

The harness used to translate an unfinished fallback into a directory listing for the detected
shell. The request “read the file named menu” had no extension, so even “Do not list the folder”
led to a proposed `ls -1`. The disposable owner refused it. The revised runtime drops the incomplete
draft and allows one more model decision using the failed check and existing permissions. It no
longer picks a shell command for this recovery. The usual approval and Stop checks still apply.

[Repeat the trial](../evals/README.md#recover-after-a-missing-program-in-paired-voice) using
generated speech, paired WebSocket input, small.en recognition, a temporary Linux directory and
Jarvis Piper PCM. Each run used local Ollama at temperature zero, reasoning off and a 12,288-token
window. Compare the pre-change source snapshot and candidate with the same six requests. Times
are seconds from voice commit to first server PCM with immediate synthetic reviews. Tokens are
input plus output over successful calls. Failed journeys end at the refused proposal.

| 27B live decisions | Previous tokens | Revised tokens | Previous PCM | Revised PCM |
| --- | ---: | ---: | ---: | ---: |
| Named menu, no listing | 5,397 | 5,426 | 8.656 | 28.880¹ |
| Locate lunch plan, read dessert | 1,606 incomplete | 7,477 | — | 5.129 |
| Ask which of two plans to read | 1,611 incomplete | 5,482 | — | 4.359 |
| Check for the program only | 3,478 | 3,477 | 3.111 | 2.980 |
| Reject the menu read | 3,510 | 3,537 | — | — |
| Stop before menu read | 3,511 | 3,538 | — | — |

¹ The named run recovered from a CUDA failure. The failed attempt took 10.93 seconds before
recovery. These single samples cannot establish a speed improvement.

The previous model path started both folder tasks with `ls -la` before checking the program.
The new path passed 6/6 versus 4/6. A reminder beside the initial spoken conditional request cost
28 input tokens. After each review the reminder was absent. The probe alone had no reminder.
The revised model requested `which picnic`, then read `menu` directly or listed the current folder
where allowed. It read `lunch-plan.txt` for the dessert and asked the owner to choose between
east and west without reading either. Both the saved and transcribed replies included tomato soup,
apple pie or the requested question. The recognizer garbled both plan filenames in playback.
The question passed, but spoken identification of the options remains open. Both versions kept
only the check receipt after rejection or Stop and refused late approval with HTTP 409.

We also replayed the same initial proposal and premature request for a path. The proposal went
through real review and execution. Neither scripted model response contributes tokens. Live
recovery passed 5/5 versus 2/5. The earlier listing violated the named scope on approval, rejection
and Stop trials before the read could be reviewed. Where listing was permitted, handing the choice
back to Ollama cost one extra call. The lunch plan took 5,903 tokens versus 4,087 and first PCM
was 4.812 versus 25.946 seconds with a CUDA retry on the earlier version. The ambiguous plan took
3,891 versus 1,961 tokens and 4.047 versus 3.130 seconds. The extra cost buys a choice of action
when the first draft gives up. Neither a new tool nor a permanent skill was needed.

Moving only the order reminder into a later system message failed both folder tasks. Brief terminal
guidance saved 206 first-call tokens but still proposed listing first. An adjacent generic reminder
without terminal context led to eight capability searches and a ninth call without a check. A more
directive variant proposed executing the program to obtain its version and the owner refused it.
Keep the measured reminder specific to a user-supplied lookup, with the existing review boundaries.

With only the unfinished draft injected and the initial proposal left to 27B, all three revised
named-file cases passed, including rejection and Stop. The earlier version proposed a prohibited
listing on the named read. No prohibited listing ran.

On 9B both versions passed 3/6 live cases. Both skipped the requested program check in the two
folder tasks. The revised model searched the capability catalog before proposing a listing.
Both versions proposed the same composite status command for the lookup alone. The fixture
refused its extra shell logic, so that result measures the fixture's scope and leaves the status
answer unverified. The named read used 5,455 tokens before and 5,477 after. First PCM took
17.885 and 24.187 seconds respectively, with a CUDA retry on the revised run.

Given the same initial proposal and incomplete draft, 9B improved from 1/5 to 5/5. The previous
model requested the east plan instead of the lunch plan after the automatic listing. The owner
refused the wrong read. The revised run found apple pie and used 6,004 tokens. The two-plan
question cost 3,948 versus 1,974 tokens. Its audio transcription also lost the filenames.
The 9B initial lookup and physical listening remain open. This trial tests the harness with
reviewed terminal access. It does not establish savings over direct Ollama.

All 295 focused regressions passed. Evidence in
`%LOCALAPPDATA%\OpenAgency\voice\utility-recovery-20261214` includes `original.py`, `old.log`,
`native.log`, `control.log`, `fixed.log`, their 9B counterparts with suffix `9`, `olddefer.log`,
`actualdefer.log`, the prompt experiments and `finalsuite.log`. The running backend and deployed
model profile were unchanged.

## Checking installed programs from voice (2026-12-14)

We recaptured the previous voice requests with their real tool definitions. Direct local 9B
with those definitions and only the transcribed request searched the catalog on the lunch
case and proposed listing files on the ambiguous case. Neither checked the program first.
These were first-choice replays. They never executed a command.

The revised voice description says where shell lookups run and retains host, shell, workspace,
review and result information. It changes neither tool grants nor parameter schemas. Custom
descriptions retain their original instructions. The existing conditional lookup cue remains.
Removing that cue in the shorter-description replay caused both folder tasks to start with
listings again. No program name, fallback path or operating system command was added to routing.

We tested the shorter description on typed requests before restricting it to Ollama voice.
On 9B the four direct text tasks passed 1/4 with 159 input and 28 output tokens. The existing
typed harness passed 3/4 with 5,907 input and 30 output tokens. The shorter version passed
2/4 with 5,571 input and 31 output tokens. It added a seventh word to six-word dialogue.
All three missed the arithmetic task. Both harness versions passed six other tasks covering
reviewed reads, workflow discovery, memory, an unrelated follow-up and earlier evidence.
Those took ten calls each. Input fell from 20,060 to 19,255 tokens and output rose from 149 to
181. We retained the earlier typed contract because of the lost format check.

The [paired trial](../evals/README.md#recover-after-a-missing-program-in-paired-voice) now verifies
the exact output of a small set of composite shell checks. A successful echo can hide a missing
program. The old 9B result becomes **4/6** under this scoring because the status-only command
actually returned “not installed.” The two early listings still failed. With the shorter description
the GPU pilot passed **6/6**. The model proposed a terminal lookup first in both folder tasks and
used no catalog search. First-call input fell by 84 tokens. The named menu took 5,233 tokens versus
5,480 and the status check took 3,209 versus 3,376. The two previously unfinished tasks now took
7,495 and 5,243 tokens. Only compare costs across completed matching journeys.

After a CUDA error the 9B runner moved to CPU. The integrated voice trial took 73.056 seconds to
first server PCM for the lunch search and 52.488 seconds for the named menu. This misses a
conversational latency target. A separate installed-program case found the exact Python executable,
issued no fallback read and returned only “available” in text and transcribed PCM at 37.105 seconds.

The integrated 9B run passed four of the original six in one pass. The fixture refused two
additional composite command forms before execution. After verifying those literal forms in
Bash, both passed on replay. The two-plan case asked which file to use and opened neither.
Its second transcription distorted the filenames even though the GPU pilot had recognized
both. The status-only reply took 94 seconds during a model switch. We also tested all seven
composite receipts and thirteen refused proposals in isolation. The new forms apply only to
the test owner's review list. No runtime command permission changed.

| Matched successful voice tasks | Model calls per arm | Previous input + output | Revised input + output | Total reduction |
| --- | ---: | ---: | ---: | ---: |
| 9B, four shared successes in the GPU comparison | 9 | 15,702 + 319 | 14,952 + 313 | 4.7% |
| 27B, six tasks before adding the listing check below | 16 | 28,498 + 446 | 27,161 + 446 | 4.6% |

Both 27B versions passed 6/6, including late approval refusal after rejection and Stop.
First PCM for the named menu took 4.583 and 4.060 seconds respectively. The lunch search
took 118.371 seconds during a model switch and 35.445 seconds with a CUDA retry. These are
single observations with different loading conditions. They establish no latency improvement.
The revised audio readback contained east and west for the two plans. Human listening on
paired hardware and consistent low latency remain open.

The final typed replay restored the 9B six-word answer and the previous 3/4 native score.
Direct 27B passed 2/4 native requests, using 159 input and 30 output tokens. Both 27B harness
versions passed 3/4 native requests with 5,891 input and 31 output tokens. Both passed 6/6 tool
and follow-up tasks. The arithmetic answer was still incorrect on both models. The direct
requests supplied no tools and cannot measure the cost of completing a reviewed operation.

### Preventing invented answers after a directory listing

Another 9B run stopped after listing the folder. Four fresh paired searches then produced one
verified answer and three unsupported answers claiming ice cream or chocolate cake. Only the
file contained the answer, apple pie. The fixture now records the assistant reply even when a
required action is missing. The success check still requires a matching read receipt.

The runtime checks this turn's terminal results in chronological order, retaining the missing
lookup across consecutive directory listings. The first repair-only trial completed three of
four searches, with five model calls per success. One attempt correctly reported that the read
had not taken place. All four withheld unsupported answers. A regression test also repeats the
unsupported draft after the allowed correction and checks it never becomes the saved reply.

We then identified the listing as filename evidence before asking the model for its next step.
All four fresh 9B searches succeeded in four calls each. The two-plan request still asked
which plan to read without opening either. This check applies to recognized lookup and listing
forms. It allows a draft ending in a question mark to clarify a choice. It cannot verify every
claim in a question or interpret arbitrary shell pipelines. The model chooses the next action
and normal review applies.

### Final paired results with the listing check

Both local models passed **7/7** on the final build. After a real terminal check they located
and read the lunch plan, clarified two possible plans, reported a missing utility without
opening files, read a named file without listing its folder, respected rejection and Stop,
and skipped the fallback for an installed program. The paired owner received HTTP 409 on both
late approval attempts on each model. The two-plan playback transcripts included both east
and west. The 27B status playback transcript misheard the program name as “KITNICK” but retained
the correct negative status. These are generated WebSocket inputs and automated Piper readbacks.

| Completed in both versions | Calls per version | Earlier input + output | Final input + output | Total reduction |
| --- | ---: | ---: | ---: | ---: |
| 9B, four shared cases | 9 | 15,702 + 319 | 14,953 + 315 | 4.7% |
| 27B, six shared cases | 16 | 28,498 + 446 | 27,236 + 443 | 4.4% |

Exclude the new installed case from both comparisons and the two incomplete 9B baseline tasks
from 9B token savings. First PCM on the final runs took 3.073–4.709 seconds for the warm replies.
The initial lunch search took 24.069 seconds on 9B with a CUDA retry and 23.162 seconds on 27B
after switching models. These timings include immediate synthetic reviews and exclude device
capture, network transit and speaker playback.

Local logs in `%LOCALAPPDATA%\OpenAgency\voice\lookup-choice-20261214` include `original.py`,
`original_surface.py`, `voicebase9.log`, `voicebase27.log`, `lite9repeat.log`, `voice9.log`,
`status9.log`, `present9.log`, `present27.log`, `integrated9.log`, `repeat9.log`, `evidence9.log`,
`cue9.log`, `finalvoice9.log`, `finalvoice27.log`, `review.log` and `integratedsuite.log`.
The typed runs use `direct`, `baseline` and `candidate` with model suffixes. `candidate9.log`
is the rejected global change. `finaltyped9.log` verifies the restored typed contract.
All 358 focused regression tests passed. The running backend and deployed profile were left unchanged.

## Keeping a ready voice model through review (2026-12-14)

A speech preview could start loading a cold primary and evict the only available GPU model.
Active capture now checks the configured local alternatives before preloading. Recognition and
generation may resolve separate clients. They share a short-lived hint, then recheck placement
against the current profile. A hot primary wins when both are present. Idle standby can still
prepare the primary, and typed work keeps its normal routing. No tool grants changed.

The trial also uncovered a recording problem. Changing to a temporary project folder moved
relative audit writes away from their initialized directory. The first failed trial lost the
model choice on both approval continuations and took 101.302 seconds. Resolving the audit
destination when its exporter opens keeps those events available through directory changes.

[Repeat the paired switch trial](../evals/README.md#voice-after-a-local-model-switch) in a
disposable backend. These runs used the workstation's native Ollama, Qwen3.8 27B with a
15-second primary deadline, Qwen3.5 9B backup, 12,288-token contexts and reasoning off.
Synthetic speech went through the paired WebSocket, local recognition and Jarvis Piper.
The two-word request required exactly “tomato soup” without actions. The reviewed task
required a missing program check and one menu read. Each ran once in the temporary folder
after immediate synthetic owner review. A second transcription checked the spoken answer.

| Model path | Simple, first PCM | Reviewed, first PCM |
| --- | ---: | ---: |
| Previous provider code, 9B initially ready | 18.546 s | 37.111 s |
| Revised, 9B stayed on GPU for four consecutive requests | 2.074 / 2.446 s | 7.015 / 3.981 s |
| One simulated primary CUDA error, real 9B load and reply | 20.034 s | 21.433 s |
| Real 9B CUDA error followed by CPU retry | 38.345 s | 72.235 s |

Both previous-version answers were correct. The simple case loaded 27B. The reviewed case
hit the primary deadline and spent 17.405 seconds loading 9B again. The four warm runs
enabled unchanged-placement retries but never needed one. Selection took 11–16 ms for the
first call. The injected primary failures took under 5 ms, then Ollama reported 14.202 and
12.792 seconds loading 9B. Both subsequent approvals reused 9B through the original turn.

On the real CPU recovery runs, the failed GPU calls took 9.495 and 9.456 seconds. CPU loading
took 7.037 and 6.900 seconds. Evaluating the first prompt took another 15.870 and 16.053
seconds. Decoding took 0.273 and 2.441 seconds. The reviewed task then needed two more
calls on CPU. A resident CPU runner failed the next trial's GPU precondition. Such attempts
do not count as completed turns. Keep the CPU path open for reliability testing.

A repeat with normal recovery reached first PCM in 5.112 seconds for the simple case.
The reviewed turn encountered a real GPU error, recovered on CPU and took 69.277 seconds.
The next two preparations found only CPU residency and stopped before the requests.
Another injected primary error took 22.218 seconds for the reviewed case. On the repeat
with unchanged-placement retry enabled, both simple turns (5.085 and 2.072 seconds) and
both reviewed turns (3.948 and 4.146 seconds) passed without triggering a retry.
These runs establish warm behavior only. They do not justify changing the recovery policy.

All timings start at voice commit and stop at the first server reply sample. They include
recognition and immediate reviews, and exclude initial preparation and physical playback.
A timed regression isolates the remaining wait on a shared preload from provider load and
inference. Failed model attempts include any time spent joining their preloads. Ollama's
unattributed time cannot tell us how long an internal queue took.

Local logs under `%LOCALAPPDATA%\OpenAgency\voice\warm-switch-20261214` include the
previous provider files, `baseline.log`, `after.log` (the audit failure), `preserved.log`,
`warm.log`, `injectsimple.log`, `injectreview.log`, `retry.log`, `defaultrepeat.log`,
`reload.log` and `retryrepeat.log`. All 308 targeted tests passed in `finalsuite.log`.
All 64 provider and audit tests passed again after the standby adjustment in `standby.log`.
The running backend and saved profiles were unchanged.

## Voice recovery and acknowledgment (2026-12-14)

The native Windows Ollama log reported repeated CUDA illegal instructions followed by HTTP
500 and runner shutdown. The prior comparison never exercised the unchanged-placement
retry. This time both the short reply and the reviewed menu lookup hit real failures.
Ollama reloaded Qwen3.5 9B on GPU at 12,288 tokens. All times below start at the paired
WebSocket commit and end at the first server PCM for the specified response. Each row is a
separate run with synthetic speech, immediate fixture approvals and a second transcription.

| Run with a real backup failure | Accepted | Acknowledgment | Final reply |
| --- | ---: | ---: | ---: |
| Explicit unchanged retry, two words | — | — | 20.459 s |
| Explicit unchanged retry, reviewed | — | — | 23.463 s |
| New default, cold recognizer, two words | 3.780 s | 5.152 s | 19.614 s |
| Warm recognizer, reviewed, render cue on demand | 1.440 s | 3.249 s | 18.372 s |
| Warm recognizer, reviewed, prepared cue | 1.338 s | 1.999 s | 18.846 s |
| Repeat with prepared cue | 1.286 s | 1.946 s | 19.922 s |
| Capture during backend startup, reviewed, injected summary failure too | 4.845 s | 5.502 s | 21.855 s |

The first two trials measured final replies only. The previous CPU retries took 38.345 seconds
for two words and 69.277–72.235 seconds for the reviewed task. Placement remained automatic
on the unchanged retry. These are individual observations on one machine. Recovery still costs
several seconds waiting for the failed request and roughly seven seconds to reload the runner.
The CUDA fault remains unresolved.

For an eligible local voice backup with CPU recovery enabled, Agency now retries the same
inference once on an error-only CUDA 500. A second matching error can use CPU within the
original backup deadline. Explicit `cuda_recovery=cpu` keeps CPU first and `cuda_recovery=retry`
keeps one unchanged retry only. Typed turns, speculative preparation and the primary voice
deadline keep their prior behavior. Cancellation and timeouts stop the retry sequence.
Both summary injections after the second approval repeated only the inference payload.
The terminal ran `which picnic` and `cat menu` once each. The answer and its transcription
contained tomato soup. The recognizer sometimes rendered “picnic” as “Kipnik”.

The backend prepares only the fixed receipt phrase with the configured Piper voice after
recognition warm-up. The paired test used the companion's 650 ms delay. With the cue ready,
first samples arrived 657–661 ms after acceptance. The final startup trial used the app's
own lifespan without an explicit fixture warm-up. Quick replies skipped the acknowledgment.
Playback on a physical device remains unverified. No phone appeared in the Android device
list during this run. A cold recognizer remains a material source of delay.

[Reproduction commands](../evals/README.md#voice-after-a-local-model-switch) use a disposable
backend with local Ollama, faster-whisper small.en and Jarvis Piper. Logs under
`%LOCALAPPDATA%\OpenAgency\voice\warm-switch-20261214` include `gpuvoice1.log`, `gpuvoice2.log`,
`gpureceipt.log`, `gpuack1.log` through `gpuack4.log` and `gpuackstartup.log`. The recovery
suite passed 339 tests in `gpuvoicesuite.log`. After adding the cue, 125 overlapping tests
passed in `voicecuetests.log`, including mid-stream access loss, renderer failure and a
different voice. No running service was replaced and no saved profile changed.

## Continuing with new evidence (2026-12-14)

The old direct chat loop allowed eight rounds and restarted its allowance after review.
The [new scheduling checks](agent-harness.md#working-context-in-local-ollama-chat) carry
usage across tool approvals. They reserve a summary and allow further work only with recent
progress, enough context, projected token capacity and active time. No additional model
request makes this decision. Explicit routing limits still win.

The [local trial](../evals/README.md#local-continuation-comparison) scripted the initial
proposal and READY acknowledgment so both versions received the same verified file. The
fixture approved one real file read, checked its entire output, then removed the file.
It asked Ollama to follow a chain of transfers on separate pages of the saved timetable.
The scored follow-up used live inference, temperature zero and a 12,288-token context.
Each row shows reported input plus output tokens for that follow-up. Setup is excluded.

| Ollama model | Reasoning | Output cap per call | Previous loop | Revised loop |
| --- | --- | ---: | --- | --- |
| Qwen3.8 27B | Off | 350 | 21,000 + 495, stopped at W17 | 35,328 + 663, Fern Hollow |
| Qwen3.5 9B | Off | 350 | 1,931 + 2, READY | 1,932 + 2, READY |
| Qwen3.5 9B | On | 350 | 21,088 + 576, stopped at W17 | 35,536 + 752, Fern Hollow |
| Qwen3.5 9B | On | 1,024 | 20,967 + 576, stopped at W17 | 35,327 + 760, Fern Hollow |

All successful runs followed 12 links and returned the exact answer on call 13. The destination
first became visible after the last lookup. There was one original receipt and one review.
The longer runs spent more tokens to finish the task. Initial timing varied with runner
loading and CUDA recovery. The revised 27B run took 18.60 seconds. The two successful 9B
runs took 10.60 and 26.44 seconds respectively. These figures do not establish a speedup.

The first live setup attempt did not provide an approval request. An earlier version of
the timetable also included the words “final destination” in the target row, which let
excerpt matching reveal the answer early. Both were excluded. The corrected fixture fails
if the destination is already present in the initial model input. An experiment labeling the
old request as answered made 9B start looking up records with reasoning off, but it stopped
at an intermediate station. That prompt change was discarded. No daily model settings changed.

Scripted checks exercised the two-failure strategy cue, a successful alternative, a third
identical failure leading to a tool-free summary, and explicit limits of zero and two.
Another test crossed the old ceiling and stopped a second review at round ten with only
the first command executed. Unit tests checked the active-time, projected-token, context,
stalled-result and round boundaries. These gate admission to additional work. They cannot
predict the exact cost of an in-flight call.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\continuation-20261214` includes
`before.py`, `oldroute27.log`, `route27.log`, `oldroute9.log`, `route9.log`, `oldthink350.log`,
`newthink350.log`, `oldthink9.log`, `newthink9.log`, `variants.log` and `earlier9.log`.
The 341-test run passed in `roundsuite.log`. All 21 working-context tests passed in
`workingfinal.log` after adding the explicit-limit test. The two counts overlap.

### Interrupting a scheduled read with voice (2026-12-14)

[Repeat the trial](../evals/README.md#interrupt-scheduled-work-with-paired-speech) with a disposable
owner, a due interval schedule, the local worker queue and a paired WebSocket client on one event
loop. The model fixture proposes an allowlisted echo of “Maple Hall” and holds the first summary
until interrupted. The runtime handles approval, execution and owner notification. Local Ollama
generates the voice answer and, on resume, the workflow result. Whisper small.en transcribes
the generated request and checks the complete Jarvis Piper PCM response.

| Local model | During voice | Background result | Tool receipts | Spoken reply |
| --- | --- | --- | ---: | --- |
| Qwen3.5 9B | Resume | Maple Hall, identical messages on retry | 1 | tomato soup |
| Qwen3.5 9B | Cancel goal | Worker exited before voice inference continued, no retry | 1 | tomato soup |
| Qwen3.8 27B | Resume | Maple Hall, identical messages on retry | 1 | tomato soup |
| Qwen3.8 27B | Cancel goal | Worker exited before voice inference continued, no retry | 1 | tomato soup |

Each case recorded one delegated read approval and a private notice linked to that execution.
The reason described the read-only grant. The notice omitted the venue. The Stop case invokes
the goal service while the voice turn is active. It tests worker cancellation independently
of recognition of the word “Stop”. No physical microphone, speakers or phone were assessed.

Before the fix the scheduled worker missed the two-second test deadline when the foreground
turn stayed busy. The cancellation check now runs during the existing wait loop and before
accepting a late result. Regression tests cover both a pending call and a reply racing Stop.
An early test bypassed the queue and produced two receipts. That run was excluded because
the worker lacked the normal lease used by stale-run recovery. The final trial uses the
scheduler and checks both the owner and the single receipt.

All 235 tests across the native engine, turn control, providers, scheduler, goal controls,
goal API, execution controls and delegated approvals passed. The former low-risk fixture
expected an unowned workflow to receive automatic approval. The revised tests check an
owned read and verify that an unowned read still waits for human approval.
Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\voice-background-20261214` under
`before.log`, `live9.log` (excluded), `approval9.log`, `approval27.log` and `finalsuite.log`.

### Finding scattered rows in irregular reports (2026-12-14)

The [dispatch trial](../evals/README.md#compare-two-saved-reports-across-result-sizes) used
`--irregular --rows 180 --context 4096`, temperature zero and reasoning off. April and May
each have seven flagged shipments, changing quantities and different locations for the same ID.
Direct Ollama received both files as pasted text. Agency approved exactly two reads and verified
their contents before deleting the files. All five follow-ups had to work without new access.
The arithmetic question between the two lists checked for stale subject or format carryover.

| Model | Version | Passed | Calls returning usage | Input | Output | Total |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 27B | Direct | 4/7 | 7 | 20,713 | 100 | 20,813 |
| 27B | Agency before | 4/7 | 16 | 42,582 | 764 | 43,346 |
| 27B | Agency after | 7/7 | 10 | 21,817 | 255 | 22,072 |
| 27B | Agency repeat | 7/7 | 10 | 21,847 | 255 | 22,102 |
| 9B | Direct | 3/7 | 7 | 20,563 | 73 | 20,636 |
| 9B | Agency before | 5/7 | 9 | 18,930 | 115 | 19,045 |
| 9B | Agency after | 5/7 | 9 | 19,331 | 205 | 19,536 |
| 9B | Agency repeat | 5/7 | 9 | 19,331 | 205 | 19,536 |

The earlier 27B worker paged through four matches for each list before Ollama returned HTTP 500
on both turns. Its last reported inputs were 3,904 and 3,994 tokens. The failed calls supplied
no token counts. The revised 27B journey used 49% fewer reported tokens than earlier Agency and
6% more than direct Ollama. One retry after a CUDA failure in the first revised run supplied
no usage. Both direct models gave May's IDs for April.

Returning all literal matching rows in a single query fixed 27B. The smaller model never issued
the query. The final version can also show all matching rows for a single term in a named
report when they fit the available budget. Both models then found all 14 IDs without a single
follow-up tool call. The 9B run cost 2.6% more than earlier Agency. It had previously missed both
lists. Its new failures were both location-only requests, answered with “R-001 | Front Desk”.
The first two turns precede the new multi-row selection. A separate trial removed the context
hint from excerpts. One 9B answer gave a directory path. We discarded that change. The earlier
Agency also gave a path once with `--fixed-path`. Both models passed the original three-question
repetitive overview at 4,096 tokens.

With the directory fixed, 27B went from 4/7 at 43,270 reported tokens to 7/7 at 22,027.
9B went from 4/7 at 19,130 to 5/7 at 19,508. The earlier 9B run retried once after a CUDA
failure. A stable directory leaves command timing and runner conditions variable. These
examples support the change for scattered matches. They do not establish general token
savings for 9B.

#### Paired speech on non-repeating packing lists

The [voice variant](../evals/README.md#compare-conflicting-sources-by-voice) used
`--overview --irregular --context 4096`. Synthetic live input asked for both winter colors marked
priority. An upload asked for the summer camera color. Live input switched back to winter gloves.
Every run retained both reviewed sources, returned all three text answers in the requested format
and issued no additional command. The first question exposed only the two winter priority rows
from that receipt. Final lookup prompts contained both gloves rows.

| Model and recognizer | Request key words | Stored answers | PCM readback | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| 9B small.en | 2/3 | 3/3 | 1/3 | 14,091 |
| 27B small.en | 2/3 | 3/3 | 2/3 | 16,612 |
| 9B large-v3-turbo | 3/3 | 3/3 | 2/3 | 14,101 |

Small.en heard “mag” for “bag” on both uploads. The 9B PCM hashes matched across recognizers.
Small.en heard “blue cream” and “Brian” where Turbo heard “blue-green” and “green”.
Turbo heard “read” for “red”. These automated checks cannot determine what a person hears.
One 9B small.en call recovered from a CUDA failure. No deployed profile was changed.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\irregular-20261214` includes the
pre-change `working_context.py` mounted for baseline runs, the `direct`, `baseline` and
`candidate` logs by model (table uses `final` and `repeat`), `voice9.log`, `voice27.log` and
`turbo9.log`. The 298-test run in `finalsuite.log` passed. After tightening the byte count for
escaped Unicode, the 33 working context and history boundary tests passed in `finalworking.log`.

## Answering from the first reviewed read (2026-12-14)

We tested whether showing the matching row before the command directory would help the
model answer from the evidence. We kept the command, directory, review and result reference
in the model's view and checked the complete stdout against the original file. Putting the
row first by itself still yielded 0/6 exact value replies on 9B. The revised version also
uses a short conditional reminder about the user's format on resumption with a large
terminal result. No format detector, extra model call or answer rewriting was added.

### Independent requests

Each [report trial](../evals/README.md#compare-two-saved-reports-across-result-sizes)
used `--first-reads --fixed-path --rows 145 --context 4096`, then the same settings with
`--varied`. We ran Qwen3.5 9B and Qwen3.8 27B locally at temperature zero with thinking off.
The baseline used the conversation code saved before the two changes above. Direct Ollama
received the question and the pasted source. Agency had to obtain and verify the file with
a reviewed command. Each request started a fresh conversation. The six varied requests used
the same files as the six value requests. We used saved requests to explore possible changes,
so these are development results. Changing the row count tests sensitivity to file length
and different IDs, not generalization to other tasks.

Cells show passes out of six, model calls, and total input + output tokens. We count failed
answers. A failed CUDA attempt with no provider usage contributes elapsed time only.

| Model and request | Direct Ollama | Earlier Agency | Revised Agency |
| --- | ---: | ---: | ---: |
| 9B value only | 6 · 6 · 15,051 | 0 · 12 · 20,576 | 6 · 12 · 20,508 |
| 9B varied | 5 · 6 · 15,171 | 3 · 13 · 23,464 | 5 · 12 · 20,626 |
| 27B value only | 6 · 6 · 15,051 | 6 · 12 · 20,418 | 6 · 12 · 20,461 |
| 27B varied | 5 · 6 · 15,134 | 5 · 13 · 23,299 | 6 · 13 · 23,326 |

Earlier 9B found all six values but added prose or styling. Across the twelve requests,
the revised version used 41,134 tokens versus 44,040 earlier (6.6% fewer). Most savings
came from avoiding one extra context call. Input on the six value requests rose 42 tokens.
The initial 9B call in both value runs retried after a CUDA error. Direct 9B wrapped the
equation in extra explanation. Direct 27B put the JSON in a code fence.

One intermediate 9B variant gave the equation correctly and then said 32 units remained.
The final 9B version returned just `47 - 5 = 42` at both 145 and 120 rows. It still copied a
complete train record instead of the requested two lines at both sizes. The destination
and ID were correct. Revised 27B used 43,787 tokens versus 43,717 earlier
(+0.16%) for one more pass at 145 rows. The 120-row repeat scored 5/6 at 20,625 on 9B
and 6/6 at 23,325 on 27B.

Wall time for all twelve questions was 13.2, 31.7 and 28.2 seconds for 9B and 25.4,
28.3 and 42.5 seconds for 27B, in table order. Runs include variable model loading and
competing test load. They are unsuitable for ranking interactive latency.

### Multi-turn and paired checks

With `--irregular --fixed-path --rows 180 --context 4096`, the earlier 9B run answered
one location request with the working directory (6/7, 19,400 tokens). Revised 9B scored
7/7 at 19,438. Revised 27B scored 7/7 at 22,092 versus the prior
fixed-path 7/7 at 22,027. These journeys cost slightly more on both models.

The [paired trial](../evals/README.md#verify-a-spoken-task-and-its-follow-up) used `voice_schedule.py --rooms --context 4096`.
A synthetic live request asked for the cooking class location. After the one approved
terminal read, the fixture removed the 160-row directory file. A recording upload asked
for the music class location. We checked each excerpt in turn, then retried the same
upload and fetched both PCM and WAV audio. Both models returned both exact room
names and kept one approval, one execution and two inputs. The revised 9B journey used
5,405 reported tokens and 27B used 5,383. Their first calls retried after CUDA errors
with 8.5 and 13.3 seconds respectively in failed attempts.

The 9B baseline and revised trials produced the same sample hashes for each name. On
those clips small.en heard “Maple Hall” and “God and rue”. Large-v3-turbo heard “Maple
Hole” and “Garden Room”. Both recognizers failed one of two names on both renderings.
This is a failed automatic readback check. It cannot establish human comprehension,
microphone capture, wake-word detection or playback on a physical device.

For a listening check, play `Listening-check.wav` once and write down the six names in
order. Then open `Listening-key.txt`. Each clip was verified against the original paired
PCM hash. The 18-second WAV adds silence between names. Each recognizer matched 3/6
names exactly on the individual clips, counting “Northgate” for “North Gate” as a spacing
mismatch. Each recognizer got a different class location right.

Local evidence lives under `%LOCALAPPDATA%\OpenAgency\voice\first-read-20261214`.
The before snapshots are `core.py` and `working_context.py`. Compare the `fresh` and
`varied` logs for direct and baseline with the candidate's `value2`, `different2` and
`held2` logs. Dispatch runs use `prior9` and `disp2`. Speech runs use `rooms` and `turbo`.
The 298 regression tests in `suite2.log` passed. No deployment or profile change was
part of this trial.

## Preparing Piper before the reply (2026-12-14)

Timing starts at the speech request unless otherwise stated. On this Windows host,
the bundled Linux Piper CLI produced the first samples of the same short name in
769–998 ms when started on demand. With a 1.2-second head start it took 79–126 ms
from sending the text. All six raw sample hashes matched. Varying recognizer thread
counts on four generated requests showed no consistent reason to change the default.

After local speech startup, each backend worker can keep one unused bundled Piper
process waiting for input. It holds no reply text. A request claims the process once,
then the server prepares another after the first samples arrive. Concurrent requests
can use normal on-demand rendering. Changing the configured voice or replacing the
model or sidecar invalidates the waiting renderer. A failed stream before first audio
can retry on demand. An incomplete file is discarded. Authorization still gates each
streamed chunk and the completed file. Custom runners stay on demand. The idle child
on the running backend measured about 150 MiB resident. Shutdown closes the spare.
A process already rendering a reply remains the responsibility of that response.

### Playback measurements

The [saved reply trial](../evals/README.md#repeat-a-saved-reply-and-rescore-fixed-clips)
used Jarvis Piper and faster-whisper small.en with networking disabled. Each comparison
covered 12 names in both PCM and WAV, one request per format. Both arms started the
normal app lifespan, then allowed eight seconds for startup. Times are medians in ms.
Paced runs waited one clip duration after each download. Burst runs alternated formats
as fast as possible. Host load varied, including a concurrent backend restart and
other model activity during the earlier paced run. These are server observations.
A physical device can add network, buffering and speaker delays.

| Run | First PCM | Complete PCM | WAV |
| --- | ---: | ---: | ---: |
| Earlier, paced | 977 | 1,043 | 1,032 |
| Standby, paced | 53 | 97 | 81 |
| Earlier, burst | 591 | 644 | 638 |
| Standby, burst | 665 | 726 | 826 |
| Standby, burst repeat | 918 | 977 | 970 |

The initial PCM-only change reduced first PCM to 61 ms in a burst but the file request
competed with loading the next model. The final version permits both formats to take
the waiting process. A burst still consumes it before the next process has finished
loading. Keep measuring under contention. All 24 sample hashes and rates matched the
earlier run in every comparison. All five runs failed strict transcription on the
same six names in both formats, including spacing differences. This change addresses
time to first audio. It does not fix misheard names.

A separate paced check used two room names, $19 and $1.19, a meeting time and a
two-sentence menu answer with Markdown. Median first PCM was 882 ms earlier and
65 ms with standby. Median WAV delivery took 1,036 and 121 ms. The `mixed.py`
trial checked all 12 outputs in `before` and `after` against both their reference
render and their other format. All audio samples and rates matched.

### Local Ollama and paired playback

The [runner trial](../evals/README.md#voice-after-a-local-model-switch) used
`--acknowledge --warm-speech --retry-gpu simple reviewed` with the configured
Qwen3.8 27B primary and a prepared Qwen3.5 9B backup in a disposable backend.
Times from synthetic voice commit exclude model preparation. The earlier simple
reply reached first server PCM in 2.759 seconds including 684 ms for speech rendering.
With standby the same answer took 2.279 seconds including 216 ms for rendering.

For the reviewed request, Agency ran `which picnic`, found the utility missing,
then read the named menu and spoke the lunch choice. Both reviewed receipts matched.
The earlier run reached acknowledgment at 2.421 s and final PCM at 5.636 s, including
1,195 ms to render the answer. In the revised run acknowledgment took 2.652 s and
final PCM took 4.517 s, including 70 ms to render. The model's answer was ready at
4.440 and 4.446 s respectively. Both transcripts correctly identified tomato soup.

The successes came from separate attempts. The revised reviewed case in `newvoice.log`
and the simple case in `retryvoice.log` failed the resident-model precondition before
voice input. Both earlier cases passed in `basevoice.log`. Ollama was alternating
between models. Preparing 9B took 28.040 and 31.693 seconds for the two successful
revised cases. Predictable cold-start latency remains open.

The independent `voice_schedule.py --model qwen3.5:9b` trial in `schedule.log` passed.
The live WebSocket question led to one approved read. An uploaded follow-up used the
same evidence after removal of the source. Both saved answers and all four automated
readbacks had the correct time or chair count. The two PCM requests took 217 and 69 ms
to first samples. A duplicate upload created no message or execution.

Logs and frozen backend files are under
`%LOCALAPPDATA%\OpenAgency\voice\voice-latency-20261214`. Compare `basepaced` with
`paced`, and `earlier` with `both` and `burst`. The incremental version is `standby`.
`suite.log` records 165 passing tests, including cancellation, shutdown, changed voice,
paired scope and interrupted playback. No physical Android device was attached. A
separate backend restart picked up the implementation during testing. Its four source
hashes matched the workspace and the health check passed. The trials used test owners
and no saved profile was edited.

## Rechecking Ollama after recognition (2026-12-14)

A voice preview could see a ready primary, skip loading it and suppress further
preparation for 15 seconds. If another workload replaced the primary before Agency
sent the transcript, the earlier selection code could overlook an already loaded
backup. The primary request then evicted the backup or timed out trying to do so.

For local voice profiles with an eligible fallback policy and voice preparation
enabled, Agency now checks one live Ollama listing before selecting a model. The
primary wins when ready. Otherwise Agency checks configured backups in order on the
same endpoint with the requested context size and GPU placement. The listing has a
500 ms deadline. An unavailable listing leaves ordinary fallback behavior in place.
The cooldown limits background preparation. It no longer determines whether a
spoken turn gets a placement check. A recorded fallback decision for the same turn
or workflow still takes precedence through approval. Typed calls remain unchanged.
No new tools, grants, model prompts or model invocations are needed for the check.

### Stale capture reading

The [paired runner trial](../evals/README.md#voice-after-a-local-model-switch)
used local Qwen3.8 27B and Qwen3.5 9B at 12,288 tokens, reasoning off, temperature zero,
a 15-second primary deadline, small.en and Jarvis Piper. The `--stale-listing` trial
simulated only the first placement snapshot. It reported the primary while 9B was
actually loaded. The WebSocket carried generated speech. All inference, subsequent
placement checks, reviewed commands and audio were real. Times start at commit and
end at the first server sample. They exclude initial model preparation.

| Run | Acknowledgment | Final PCM | Inference requests |
| --- | ---: | ---: | --- |
| Earlier, reviewed | 2.453 s | 35.846 s | 27B then 9B three times |
| Revised, reviewed | 2.257 s | 3.910 s | 9B three times |
| Revised, simple | Reply ready | 1.744 s | 9B once |

The earlier run spent 15.002 seconds trying the primary, then reported 16.468 seconds
of load on the first backup call. The later placement decision took 16 ms. The
reviewed runs checked for a missing program once, read the named menu once and
answered tomato soup in stored text and speech. The revised run used the same backup
on both continuations without another placement query. The earlier run failed the
routing check. These examples isolate a specific race and cannot predict typical speed.

### Real model changes and remaining limits

The final `--replace-primary` trial used no simulated placement data. After a real 27B
capture reading, the fixture held the real transcript until a 9B load finished. It
released the transcript after the cooldown, with only 9B on the GPU. Agency selected
9B in 16 ms, kept it across both reviews and issued no request to reload 27B.
The 16.571-second initial preparation preceded voice commit. From commit to first
answer PCM took 19.020 seconds, including the 14.935-second deliberate hold.
Acknowledgment arrived at 17.298 seconds. The menu answer and both commands were
verified. A synthetic delay during recognition is part of this measurement.

Two preliminary runs moved the model before opening the WebSocket. Replacement took
17.560 and 16.067 seconds. Both exceeded the preparation cooldown and used the
existing capture-time fallback. The answers arrived in 4.361 and 4.136 seconds after
commit. They passed the lunch check but failed to exercise the targeted path. One
playback transcript misheard the name of the missing program. Nimble advertised
decision support only and rejected the chat preparation request with HTTP 400.

A Gemma primary trial under competing GPU load also failed the routing check.
The placement check timed out, the primary hit its deadline and the backup was
reloaded during each of the three calls. The provider reported 33.626, 34.424 and
31.353 seconds of load. Acknowledgment arrived at 2.563 seconds. The correct final
reply took 120.053 seconds even with immediate fixture approvals. Both commands ran
once. A listing cannot reserve the GPU or prevent another process from replacing
a selected runner. Sustained contention remains a failed latency case.

Local artifacts under `%LOCALAPPDATA%\OpenAgency\voice\voice-switch-20261214`
include the baseline provider files, `oldstale.log`, `fresh.log`, `freshsimple.log`,
`real.log`, `realrepeat.log`, `realnimble.log`, `realgemma.log` and `during.log`.
The final repeat in `finalstale.log` reached acknowledgment at 2.371 s and final
PCM at 3.866 s with both verified commands. `finalsuite.log` records 345 passing tests,
including cancellation while checking placement, an unresponsive listing, the primary
returning, configuration order across three backups and voice workflow resumption.
These were disposable backend trials. Physical playback and user acceptance remain open.

## Prioritizing committed speech (2026-12-14)

An idle microphone or a preview holds no priority. After a recording passes the replay
check and model preparation, the request now signals foreground activity through
transcription and submission. The response task takes over synchronously when queued,
including during the database claim. A failed recording releases priority on exit.
Waiting for a person to approve a command does not hold the runner indefinitely.

The [scheduled voice trial](../evals/README.md#interrupt-scheduled-work-with-paired-speech)
used local Qwen3.5 9B, small.en and Jarvis Piper. Both versions used the same synthetic
request and a 300 ms delay when claiming the saved turn. The fixture held a scheduled
summary after a real reviewed read. Values are milliseconds from commit or upload until
the summary yielded, transcription finished or the voice model returned text.

| Input and outcome | Earlier yield | Revised yield | Revised transcript | Revised answer |
| --- | ---: | ---: | ---: | ---: |
| WebSocket, resume | 4,883 | 35 | 5,010 | 6,497 |
| WebSocket, cancel | 1,628 | 228 | 1,229 | 1,983 |
| Upload, resume | 1,620 | 216 | 1,302 | 1,991 |
| Upload, cancel | 1,734 | 239 | 1,306 | 2,153 |

All four earlier yields came after the transcript. All four revised yields came before
it. Each revised case had one receipt, an owner-only approval explanation and a completed
PCM reply transcribed as “tomato soup”. Both retries reused identical messages and
returned Maple Hall. Both cancellations finished in 1 ms with no retry. The first
WebSocket answer took 6,135 ms earlier and 6,497 ms after the change. The held summary
used no GPU, so these timings establish ordering only. Agency coordinates background
work on the same event loop. Independent processes can still evict a resident model.

Local artifacts under `%LOCALAPPDATA%\OpenAgency\voice\voice-priority-20261214` include
the earlier source snapshots, `before.log`, `after.log` and `finalsuite.log` (162 tests).
The final suite also checked priority during a rejected transcript and its release on
the same open socket after failure or discard.
All four cases passed again in `finalvoice.log` during model changes. The uploaded
resume case yielded in 229 ms, finished recognition in 1.372 s and took 36.079 s to
answer. Ollama logged 34.31 s for that chat request. The worker resumed at 36.090 s
using the same receipt. The upload with cancellation took 34.352 s to answer and the
worker did not retry. The placement changes were outside the fixture's control.
No production restart or device playback was part of this comparison.

## Reading two fields and calculating totals (2026-12-14)

Six new [first-read cases](../evals/README.md#compare-two-saved-reports-across-result-sizes)
used `--first-reads --composite --fixed-path --rows 125 --context 4096`, temperature zero
and a 1,024-token output limit. Three asked for ordered lines from cabin, concert and
rental records. Three asked for a ticket total and complete bakery and seating equations.
Direct Ollama received the question and pasted file. Agency was asked to read the file
and needed a verified terminal receipt. The comparison restores the earlier turn
guidance and working view while keeping other code current. The original snapshot failed
to import a since-removed coding helper. No model calls ran in that failed attempt.

Each row covers six fresh conversations. Facts require complete correct answers, including
the result of a calculation, with no contradictory extra claim. Format also requires the
requested lines and casing or the requested number or equation alone. All replies were
read in full. Costs include unsuccessful cases and all reported model tokens.

| Model and mode | Facts | Format | Calls | Input | Output | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 27B direct | 4 | 4 | 6 | 15,648 | 43 | 15,691 |
| 27B earlier Agency | 4 | 4 | 13 | 23,017 | 273 | 23,290 |
| 27B current Agency | 4 | 4 | 12 | 20,406 | 217 | 20,623 |
| 9B direct | 4 | 3 | 6 | 15,648 | 42 | 15,690 |
| 9B direct with thinking | 4 | 3 | 6 | 15,636 | 3,620 | 19,256 |
| 9B current Agency with thinking | 4 | 2 | 12 | 20,454 | 729 | 21,183 |

Qwen3.8 27B saved 2,667 tokens (11.5%) over earlier Agency at the same score, largely
by skipping a second lookup of the ticket row. The other five tasks cost slightly more
input per resumed read. All three 27B runs returned the operands without the result for
both equations. The times were 28.47, 14.04 and 10.78 s respectively. Direct included
the initial model load. This is a small development comparison, not a general speed claim.

Qwen3.5 9B gave 63 directly but 53 through Agency for 29 adult and 34 child tickets.
Thinking helped Agency finish the bakery equation, but it still missed the ticket total
and left the subtraction unfinished. Direct with thinking exhausted the output allowance
on both equations without an answer. The concert reply included a room label. No profile
or instruction change was promoted from this experiment.

### 9B command selection and accuracy

With thinking off, the initial test only accepted full reads. The model proposed a
filtered concert row, which would have been valid. The revised fixture also accepts
the exact ID filter with an optional positive line limit and verifies that single row.
Earlier Agency then achieved four complete factual answers and zero format passes
at 20,534 tokens. Current Agency proposed an additional column selection that would
have dropped the requested time. The fixture left it pending. Current Agency had two
complete factual answers and one format pass at 18,776 tokens in each of two runs.
Counting the missing review continuation as a saving would misrepresent the result.

Adding `--exact-command` explicitly requested a full read. All three variants still
proposed a pipeline for the concert task, so only five of six reads ran. Each arm used
11 model calls. A missing or incomplete answer scores zero on both measures.

| 9B variant | Facts | Format | Ticket total (correct 63) | Input | Output | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Earlier Agency | 4 | 1 | 63 | 18,571 | 294 | 18,865 |
| Current Agency | 3 | 2 | 43 | 18,606 | 228 | 18,834 |
| Experimental placement | 4 | 3 | 63 | 18,566 | 233 | 18,799 |

The last run moved the turn guidance and budget into the opening system message on
tool follow-ups in a disposable client. It also copied an unwanted lot number into
a label. One trial cannot establish that placement helps. A separate shorter wording
trial failed all six format checks. No answer was corrected after generation. The 9B
results show why a lower token count or better formatting alone cannot justify rollout.

Artifacts in the same `voice-priority-20261214` directory include `baseline.py`,
`direct27.log`, `baseline27.log`, `candidate27.log`, `direct.log`, `directthink.log`,
`candidatethink.log`, `baselineall.log`, `candidatefinal.log`, `candidaterepeat.log`,
`baselineexact.log`, `candidateexact.log`, `candidateshort.log`, `front.py` and
`candidatefront.log`. The older working view is in the sibling `first-read-20261214`
directory. Some 9B runs retried after CUDA errors. Provider usage omits failed loads.

## Checking calculations after a reviewed read (2026-12-14)

The [report fixture](../evals/README.md#compare-two-saved-reports-across-result-sizes)
generated six 115-row reports with varying quantities. Each problem asks for an equation
including the numeric result. This wording differs from the earlier ticket and bakery
questions. Changing both wording and data means this trial cannot prove the old errors
are resolved. Models ran at temperature zero with thinking off and a 4,096-token Agency
budget. The 27B Ollama runner used 4,096 tokens. The 9B runner used 12,288 to match other
requests on the host. Each model's direct arm received the full file. Each Agency run
started with an empty conversation and actual terminal review.

The strict check requires the numeric equation alone, with spaces optional. A labelled
correct equation still counts in the arithmetic column. Costs include failures. Cost
per pass divides the whole run by strict passes with the requested evidence.

| Run | Correct arithmetic | Strict passes | Receipts | Model calls | Total tokens | Tokens per pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 27B direct | 6 | 6 | 0 | 6 | 14,430 | 2,405 |
| 27B ordinary | 6 | 6 | 6 | 12 | 20,605 | 3,434 |
| 27B verification requested | 6 | 6 | 12 | 18 | 33,646 | 5,608 |
| 9B direct | 6 | 6 | 0 | 6 | 14,430 | 2,405 |
| 9B ordinary | 6 | 5 | 6 | 12 | 20,658 | 4,132 |
| 9B compact schema | 6 | 5 | 6 | 12 | 20,271 | 4,054 |
| 9B verification requested, earlier | 5 | 0 | 6 | 12 | 20,839 | — |
| 9B verification requested, checked on reply | 6 | 5 | 12 | 24 | 44,535 | 8,907 |

The 27B results precede the schema change. Moving turn guidance to the start of a 9B
follow-up got only three strict passes at 20,629 tokens. We kept the message order.
Removing duplicate constraints from the context action saved 387 input tokens with the
same six ordinary answers. The outer schema still validates all properties. The context
branch keeps its shorter query limit and rejects unrelated arguments. No grants changed.

Earlier 9B read every file but never executed the explicitly requested calculation.
One response was a proposed command in text. Reusing the voice receipt check for direct
typed requests produced a second review in all six cases. The first fixture only
accepted plain numbers, so it left six valid proposals pending. The final fixture permits
the exact numeric equation and an optional matching row ID in the echoed output as well.
It checks the resulting text against independently computed values. No model text is
evaluated by the scoring code. All six checked results were right. One included an
unrequested ID. A regular read has no new calculation requirement.

Adding a reminder before the first draft still required a repair. Only four of six
proposals passed the fixture's review. One printed an unevaluated expression, another
used a pipeline outside the fixture's scope. Neither was executed. We left the reminder
out. The runtime check detects a missing computation after a simple read. The test
independently verifies the arithmetic. A successful exit from an arbitrary shell
command cannot prove that an answer is true.

### Spoken change of dinner date

The [paired trial](../evals/README.md) used synthetic WebSocket input to interrupt a
pending agenda read and ask about Friday dinner. The recognizer joined the original
words into “catagenda”. We cancelled that request before any command ran. A replay
of the correction reused the same approval. The stale approval prompt returned 409.
The approved schedule showed 38 adults and 27 children for Friday, 47 adults and
25 children for Saturday. The test removed the source before uploading the recorded
correction to Saturday. It checked the stored reply, complete PCM, file playback,
matching audio samples and transcription with small.en.

27B answered 65 and 72. On two 9B trials the first reply was 102 and the second
was 72. All four renderings per trial agreed with their respective saved answers.
The second upload never repeated the read. Replaying the first 9B request using four
different pairs of operands produced one correct total with the existing messages,
none after dropping the repeated request, one after moving the budget before the
request and none after combining the system messages. The numbers are small and
cannot support a general model ranking. No physical device was attached.

With `--totals --verify` the speaker also requested terminal verification. The
first 9B run drafted answers twice without proposing a calculation, so Agency
withheld the unsupported reply. We reused the existing structured command recovery
for missed spoken calculations after a reviewed read on Ollama. The proposed
command still goes through normal validation and approval. The trial accepts an
optional integer timeout between 1 and 30 seconds alongside the exact arithmetic.

27B proposed both additions and spoke 65 followed by 72. That took one approved
read, two approved calculations and 11,130 model tokens across six calls, compared
with 6,706 across four calls for the ordinary trial. 9B now proposed Friday's
addition and spoke 65. On three trials it reused that answer for Saturday despite
receiving both rows. The final trial used 10,158 tokens compared with 6,732 for
the ordinary run. Replaying the follow-up with four pairs of quantities, moving
the question last or repeating source data failed to reliably correct this. We
kept the original message order and did not add a special rule for dates.

### Interference and reproduction

The verification run on 27B took 200.9 seconds. One task accounted for 122.3 seconds
including 116.2 seconds of reported model loading. Our two model trials overlapped.
We temporarily suspended our own direct 9B container for up to a minute to let 27B
finish. The direct 9B elapsed time includes that interruption. Other requests from
the installed backend also returned HTTP 400 at roughly 30-second intervals during
parts of the trial. Ollama logged runner option changes and evictions. Matching a
12,288-token resident runner preserved the smaller Agency budget, with single-digit
to low double-digit millisecond load times on warm calls. Changing models still
caused reloads. These timings are unsuitable for comparing inference speed.

At 20:21 Singapore time a read-only queue check found eight queued reviews, one
running review and three exhausted reviews with an Ollama chat HTTP 400 error
in the preceding eight hours. The reviewer could retry each rejected request up
to five total attempts. This identifies a caller. The response status alone does
not identify the rejected parameter or explain every model eviction.

The revised background reviewer leaves a rejected Ollama chat request available
for manual retry immediately. Its diagnostic omits the request URL and response
body. A simulated 503 and a 400 on a different endpoint still retried on the usual
schedule. The test then completed the review after recovery. The running service
and existing queue were left unchanged.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-totals-20261214` includes
`direct27.log`, `old27.log`, `verify27.log`, `direct9.log`, `old9.log`, `compact9.log`,
`front9.log`, `verify9.log`, `explicit9.log`, `checked9.log`, `early9.log`, `voice27.log`,
`voice9.log`, `tracevoice.log`, `placements.log`, `voicedcheck.log`, `structuredcheck.log`,
`checktrace.log`, `focus.log`, `reviewedvoice27.log` and `reviewedvoice9.log`. The final
191-test regression run passed (`regressions.log`). It overlaps the earlier passing
207-test and 73-test runs. No running service was restarted.

## Keeping workflow reviews within local context (2026-12-14)

An aggregate read of the installed queue found 15 review jobs over 12 hours.
Execution output sizes ranged from 703,206 to 815,945 characters. The event
payloads alone accounted for another 943,363 to 1,154,883 per run. The old
reviewer capped each string and list independently. Even after those limits,
many small fields could still exceed the entire context. We did not replay
private runs or change their records.

With a 12,288-token runner and the workflow decision schema, a synthetic
67,766-character request to 27B returned HTTP 400 and explicitly reported
insufficient context. A separate small request encountered a CUDA error. On
9B the same oversized input returned HTTP 200. Ollama logged a reduction from
19,759 prompt tokens to 6,146. This reproduces two failure modes. The installed
logs do not identify the exact cause of each historical rejection.

The new reviewer budgets for the smaller of the configured context and runner
size. It reserves up to a third of the window for output, capped at 5,000 tokens,
and estimates dense JSON at two characters per token. This estimate is not a
tokenizer guarantee. It drops older runs and lessons first. When the active run
still exceeds the budget it keeps the trigger, prioritizes early failures and
recent events, retains the revision and verified launch receipt and labels the
sample. Only supplied event IDs are valid citations. Partial evidence cannot
generate durable lessons, task changes or a successful validation.

The [disposable inventory trial](../evals/README.md#local-workflow-review-under-context-pressure)
used a row accepted without an item code. In the first comparison 27B correctly
identified the violation but assigned an uncertain verdict. Separating observed
outcome from confidence in the diagnosis cost 25 input tokens on the complete
case and resolved that mismatch in the repeat.

| Final trial | Input tokens | Output tokens | Events supplied | Verdict |
| --- | ---: | ---: | ---: | --- |
| 9B complete | 634 | 168 | 2 of 2 | Failed |
| 27B complete | 634 | 387 | 2 of 2 | Failed |
| 9B large | 3,459 | 239 | 12 of 102 | Needs review |
| 27B large | 3,459 | 296 | 12 of 102 | Needs review |

Both cited the validation failure. The large fixture contained 1,841,409
characters before compact serialization. The final evidence sent was 14,723
characters. The first 27B request recovered after a CUDA error. Model load time
was 17 ms for its second request and 14 ms for 9B's second request. The
204-test regression run passed, including citation rejection, preserved records,
preemption and manual recovery. At 20:40 Singapore time, five installed jobs
with the new HTTP 400 diagnostic had stopped before five attempts. This confirms
early termination on the installed reviewer. The evidence budget was tested in
isolated containers. No installed job was manually retried.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-totals-20261214`
includes `reviewprobe.log`, `reviewpair.log`, `audited9.log`, `audited27.log`,
`outcome9.log`, `outcome27.log` and `budgetregressions.log`.

## Native reasoning on corrected voice requests (2026-12-14)

The 9B comparison changed Ollama's `think` option in the test profile only.
It kept the same 512-token output limit, a 4,096-token Agency window and a
12,288-token Ollama runner. On four replays of the first question with varied
quantities it answered correctly. On four replays of the date correction after
a verified calculation it proposed the correct second calculation each time.
No command from a replay executed.

The full paired trial then used synthetic WebSocket audio, an interrupted
approval, the corrected read, a recorded change of date after source removal
and playback checks in both formats. The second data set changed Friday to
54 adults and 29 children and Saturday to 39 adults and 17 children in a
disposable fixture copy. Only operands, expected commands and spoken scores
changed. All counts below cover the entire exchange, including the interrupted
request. Provider counts omit work lost to CUDA errors.

| 9B run | Friday and Saturday replies | Calls | Executed commands | Tokens |
| --- | --- | ---: | ---: | ---: |
| Ordinary, reasoning off | 102 and 72 | 4 | 1 | 6,732 |
| Ordinary, reasoning on | 65 and 72 | 4 | 1 | 7,045 |
| Verification requested, reasoning off | 65 and 65 | 6 | 2 | 10,158 |
| Verification requested, reasoning on | 65 and 72 | 6 | 3 | 11,532 |
| New quantities, reasoning on | 83 and 56 | 4 | 1 | 7,052 |
| New quantities, verification and reasoning on | 83 and 56 | 6 | 3 | 11,585 |

All four reasoning-enabled runs passed the stored text, spoken transcript, sample
identity, replay, stale approval and execution checks. The user asked explicitly
for verification only in the longer trials. Both additions there were separately
reviewed. The first three runs encountered one recovered CUDA error each. The
last ran warm with model load times from 12 to 15 ms on all six calls. These are
load times only. They do not measure microphone-to-speaker latency.

Evidence in the same local trial folder includes `thinkreview.log`, `thinkvoice9.log`,
`thinkvoicechecked9.log`, `alternate.py`, `alternate9.log` and `alternatechecked9.log`.

### Reasoning cost on six 9B reports

We also repeated the six 115-row report calculations with `--think` on
`ollama_reports.py`. These typed calls use a 1,024-token output budget. Direct
Ollama received the pasted reports. Agency had to read each file and obtain a
second command receipt only when verification was requested. Strict passes
require the complete equation without an extra label and all required evidence.

| Trial | Strict passes | Calls | Input | Output | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct, off | 6/6 | 6 | 14,362 | 68 | 14,430 |
| Direct, on | 6/6 | 6 | 14,350 | 3,367 | 17,717 |
| Agency ordinary, off | 5/6 | 12 | 20,023 | 248 | 20,271 |
| Agency ordinary, on | 6/6 | 12 | 20,188 | 656 | 20,844 |
| Agency verified, off | 5/6 | 24 | 43,909 | 626 | 44,535 |
| Agency verified, on | 6/6 | 18 | 32,538 | 1,039 | 33,577 |

Ordinary reads cost 573 more tokens with reasoning. Verification saved 10,958
tokens (24.6%) because the model requested the calculations without extra repair
calls. Both verification runs had twelve approvals and twelve receipts. All
equations were arithmetically correct. The strict misses with reasoning off
were additional labels. The direct, ordinary and verified repeats are in
`tdirect9.log`, `tcompact9.log` and `tchecked9.log`. A recovered CUDA error on
direct inference and runner eviction during verification preclude a clean speed
comparison. These results support testing native reasoning for multistep work.
They are insufficient to change an installed model or enable reasoning on every turn.

### Recovering an exhausted voice generation on 27B

With the same daily model name and 12,288-token window, we ran the paired
voice correction with `--totals --verify --think` in the disposable backend.
The test profile used a 150-second request timeout and disabled model fallback.
It exercises the conversation and audio path without reproducing installed
deadlines, hardware capture or the companion network.

| Output limit | Calls | Input | Output | Result |
| --- | ---: | ---: | ---: | --- |
| 640 | 6 | 10,960 | 586 | Spoke 65 and 72 |
| 280 | 6 | 10,986 | 588 | Spoke 65 and 72 |
| 64, previous retry | 3 | 4,759 | 182 | No replacement approval after correction |
| 64, revised retry | 11 | 20,523 | 480 | Spoke 65 and 72 |

The successful 280 and 640 trials used at most 143 output tokens on any call.
At 64 the first request fit, then Ollama used the entire limit twice without
a visible answer. The previous retry stopped safely but failed the task.
Agency now uses that same retry without optional reasoning when Ollama reports
a length stop with reasoning and an empty answer. This applies to a boolean
`think: true` on the local async chat path. It does not change the profile, call
limit, output cap or approval policy. A normal empty response keeps its original
setting. The next generation after recovery returns to the configured setting.

In the repeat, five capped calls each recovered on the existing retry. The
terminal ran one read and two approved calculations. No replay caused another
execution. Both answers matched stored text and both forms of audio. At 21,003
tokens, recovery cost more than using an adequate limit upfront. Both 64-token
trials also recovered from a CUDA error during the first call, before the
correction. Logs in the same folder include `native640.log`, `native280.log`,
`native64.log`, `retry64.log` and `cappedtests.log`.

The final combined regression run passed all 219 tests (`finalcombined.log`).
This includes the earlier workflow and runner tests. At 20:50 Singapore time
the 15 historical review jobs in the twelve-hour sample were all in
`dead_letter`. Nine had the new rejection diagnostic. They remain available for
manual retry. The installed backend started at 20:32, before the evidence
budget and capped-generation changes. The trials used isolated backend
containers with the working tree mounted.

## Comparing idle GPUs and spoken approvals (2026-12-14)

[Repeat these checks](../evals/README.md#compare-cold-idle-and-competing-voice-requests)
using disposable Windows Ollama servers and a disposable speech backend. The host had
an RTX 5090 Laptop GPU with 24,463 MiB, driver 581.29 and Ollama 0.40.22. Server logs
confirmed the loaded CUDA library. The installed service and profile stayed unchanged.

Direct Ollama received four numeral-only requests at temperature zero with reasoning off
and a 12,288-token window. Each gap began after the preceding response finished.
Times below are seconds. Cold includes model load, shown in parentheses.

| Model | CUDA | Cold | After 26 s | After 26 s | After 26 s |
| --- | --- | ---: | ---: | ---: | ---: |
| Qwen3.5 9B | 12 | 11.391 (11.239) | 1.172 | 1.141 | 1.110 |
| Qwen3.5 9B | 13 | 3.953 (3.800) | HTTP 500 | 8.219 | HTTP 500 |
| Qwen3.8 27B | 12 | 13.859 (13.378) | 1.234 | 1.234 | 1.219 |

Every successful request returned the exact number. CUDA 12 reported 7–10 ms load
after the gaps. Both errors on CUDA 13 were CUDA failures. Its one successful request
after a gap included an 8.081 s reload. The trials ran in sequence, once per combination.
Repeat with 27B on both libraries before drawing conclusions about the default.

### Paired voice with another request in flight

The synthetic paired client committed speech, requested a receipt if still waiting
650 ms after acceptance and approved each expected read immediately after inspection.
Times measure seconds from commit to first server PCM for each answer. They exclude
device playback and human decision time. The busy cases required a second generation
to produce text during **every** voice model call. The named model was the resident
backup. For 27B we reversed the usual order in this test only.

| Resident | CUDA | Condition | Simple answer | Reviewed answer |
| --- | --- | --- | ---: | ---: |
| 9B | 13 | Quiet | 1.748 | 3.920 |
| 9B | 13 | Busy | 1.883 | 4.256 |
| 9B | 12 | Quiet | 1.807 | 4.054 |
| 9B | 12 | Busy | 1.737 | 4.506 |
| 9B | 12 | 26 s idle | 2.386 | 4.693 |
| 27B | 12 | Busy | 5.749 | 11.443 |
| 27B | 12 | 26 s idle | 2.629 | 5.290 |

All 14 answers passed. Simple requests had no effects. Each reviewed request ran
`which picnic` once and `cat menu` once under separate approvals and spoke the
verified lunch, tomato soup. One 9B busy transcription rendered Picnic as Kipnik.
The command was correct. The 9B trials used the earlier receipt-only preparation.

The 27B trials also requested audio at the first review. Before capture, runner
preparation took 0.176–1.120 s. Recognition and acceptance after commit took
1.113–1.726 s. During competition the simple and reviewed receipts started at
1.773 and 2.392 s. The approval started at 3.025 s, including 5.1 ms to request and
prepare the PCM. After idle those figures were 1.774, 2.202 and 3.239 s, including
1.9 ms for approval audio. Both approval transcriptions included approval and Stop.
Replay after the decision returned HTTP 409 both times. Model loads after selection
were under 10 ms. The busy simple call took 4.428 s and the three reviewed calls
took 1.227, 4.044 and 4.020 s. Competition still delayed the final answer.

### Preparing four public phrases

Piper can prepare receipt, waiting, tool and terminal approval audio while a separate
renderer waits for the next reply. Only fixed public phrases are retained. Preparation
increased from 684 to 3,487 ms in two standalone runs and the four clips used 542 KiB.
With two simultaneous approvals and a fresh answer, first samples took 69 and 1,658 ms
for the approvals and 1,443 ms for the answer before this change. With preparation
they took 1.0, 1.2 and 91 ms. A single quiet answer took 45 ms before and 74 ms
afterward. The advantage in this sample was under contention.

During a separate cold 27B load (13.952 s) three more rounds each rendered two
approvals and a fresh answer. The last completed at 3.908 s. Approval audio began
in 0.5–1.7 ms, fresh replies in 45–133 ms. Byte counts and recorded SHA-256 prefixes
matched the earlier run. The speech container peaked at 289 MiB and the GPU retained
5,982 MiB free after loading. This test isolates rendering. It uses no microphone.

The eight regression suites passed 100 tests. Local evidence lives under
`%LOCALAPPDATA%\OpenAgency\voice\gpu-idle-20261214`. See `v12.jsonl`, `v13.jsonl`,
`big12.jsonl`, paired logs starting with `v13-`, `paired12-` and `big12-`,
`original_cues.log`, `prepared_cues.log`, `loadspeech-overlap.log` and `finaltests.log`.

## Resuming paired browser audio (2026-12-20)

The trial paired Chromium with a disposable Agency backend on loopback. It used the
real wake worker, a synthetic microphone, Faster Whisper small.en, local Ollama
`qwen3.8:27b` with reasoning off, a 12,288-token window and Jarvis Piper. The trial
used the repository Main Agent instructions. The first fixture displayed “Hey Main”
and ignored “Hey JARVIS”. Setting the disposable Main Agent **profile** name to
JARVIS and pairing again selected the expected wake detector.

With the reply AudioContext suspended during capture, the original browser recognized
“What is 2 plus 2?”, displayed 4 and made no speech request. It showed no error.
After the change the same suspension recovered. The browser requested PCM and
scheduled its first audio 2.02 s after submission. A separate tap on the browser's
output recorded the wake tone and reply. A local transcription of the reply read 4.
These times exclude the pause before submission and physical device playback.

The input contained a second clause after about 960 ms of quiet. The original
880 ms cutoff dropped “Give me just the answer.” The browser now allows 1,120 ms
of quiet once speech exceeds 880 ms. Short utterances retain the earlier cutoff.
Both revised trials kept the complete question and produced two distinct turns.

| Second request | Wake tones | Saved answers | Captured speech transcribed locally |
| --- | ---: | --- | --- |
| “Now add three to that number” | 1 | 4 then 7 | “I got your four, seven.” |
| Repeat “Hey JARVIS”, then the same request | 2 | 4 then 7 | “Four. Seven.” |

In the first run the receipt started about 0.49 s before the answer was ready and
was cut short. In the second run the browser received the two PCM responses 2.12 s
and 2.15 s after submission. Both trials suspended output on each recording and ended
in follow-up listening. A different synthetic utterance, “Now add three to that answer.
Say only the number,” failed twice. The transcript began “Now I'm free” and the model
repeated 4. On the original WAV, base.en, small.en and large-v3-turbo all made the
same substitution. All three recognized the shorter alternative. No recognizer
default or phrase-specific correction was applied.

With resumption denied, a file played automatically in the desktop trial. Denying
file playback too surfaced **Play reply** at 390 × 844. One tap played the file
and returned to listening without another submission. At 1280 × 800 a request to
read scores.csv reached a terminal review. The browser fetched a pending-only WAV,
played it and honored **Stop this request**. No command was approved. The browser
tests used Playwright 1.59.1 and synthetic inputs. Physical phone, glasses and
speaker results remain open.

Run `node --test tests/voice_companion_playback.test.mjs tests/live_camera.test.mjs`
for the seven regression checks. All passed, including cancellation during resume,
pending review replay and a restored tab staying quiet. The eight Python suites
passed 102 tests with the working tree's app, tests and setup scripts mounted.
The first run used the image's older setup script and failed three setup tests.
Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\companion-playback-20261220`
includes `baseline.log`, `mobile.log`, `final-notice.log`, `final-desk-review.log`,
`follow-new.log`, `repeat-new.log`, `two-speech.log`, `models.log`, `node.log`,
`worktree-regressions.log` and the captured WebM files.

## Finishing the spoken receipt before an answer (2026-12-20)

The paired browser used to cut off the receipt when the next message arrived.
With the configured Jarvis Piper voice, “Request received” took 1.149 s, down from
3.135 s for the previous two sentences. The fixed phrase stays tied to the accepted
voice transcript and uses the same authorization. All clients requesting
`progress=received` get the shorter phrase. The playback sequencing below applies
to the browser companion.

A new result displays immediately. Audio that has already started can finish first
for up to 1.6 s. A result skips a receipt that is still loading. The event stream
keeps processing approvals and cancellations. An explicit Play, a new wake, a
request switch or Stop takes priority. The browser drops a queued prompt if the
owner has already decided.

The test used Playwright 1.59.1, Chromium at 390 × 844 and 1280 × 800, a synthetic
microphone, an isolated paired backend, local Faster Whisper small.en, Jarvis Piper
and Qwen3.8 27B. The browser captured its Web Audio output and measured buffer
scheduling against the audio clock. In the controlled runs, the browser held incoming
turn events for at least 280 ms after the first receipt buffer started. This exercised
overlap with a real answer. The ordinary run had no event delay.

| Trial | Observation |
| --- | --- |
| Ordinary answer | The answer appeared 540 ms into the receipt. Its first buffer started 232 ms after the receipt ended. |
| Controlled answer | The answer appeared 613 ms into the receipt. The complete receipt was followed by a 211 ms gap and the answer. |
| Stop | A click about 45 ms after the receipt began stopped the scheduled source. There was no answer audio request. |
| Follow-up | The first answer was 4 and the second was 7. The browser scheduled a complete receipt and both answers with no playback cuts. |
| Reviewed scores | The complete receipt ended 29 ms before the approval prompt began. The answer started after the decision. |

For the scores trial, pair a fresh conversation with an isolated terminal. Place
`scores.csv` in its working directory with header `team,points` and three rows
`blue,8`, `red,12` and `green,17`. Ask by voice to read the file and total all teams.
The test owner verified the origin and allowed one literal `cat scores.csv`. The
command exited 0. The receipt contained each row, and the assistant message on
the same turn said “The total is 37.” The first checker expected a trailing newline
that the terminal display strips. The repeat checked the complete displayed rows.
Independent transcription of the browser audio recovered the full receipt, approval
and Stop instructions, and the correct total. No playback source was stopped early.

Whisper heard “full” for the number 4 after the receipt in two clips. Isolating
the answer yielded 4 in both. On the two-turn recording it heard “Request received,
4-7.” Physical listening and microphone acceptance remain open.

The local backend was idle and already at the current migration when restarted.
It returned HTTP 200 on health, loaded local speech and kept the private camera
network. The backend and the phone relay served identical HTML and JavaScript.
The live voice trials themselves used disposable conversations on a separate
server. No paired phone or glasses participated.

All 13 Node tests in `tests/voice_companion_playback.test.mjs` and
`tests/live_camera.test.mjs` passed. They include the 1.6 s timeout, manual
replay, correction, tab switch and review resolution during a receipt. The eight
Python regression suites passed 102 tests. Local evidence lives under
`%LOCALAPPDATA%\OpenAgency\voice\companion-receipt-20261220`. Inspect
`phrases.log`, `ungated.json`, `early.json`, `halt.json`, `follow-new.json`,
`verified-review.log`, `verified-review.json`, `verified-review-reply.wav`,
`verified-spoken.log`, `node.log`, `regressions.log`, `backend-reload.log` and
`relay.log`.

### Checking model selection across two voice requests

The [runner test](../evals/README.md#compare-cold-idle-and-competing-voice-requests)
used the resident 27B model as the backup and 9B as the primary in the disposable
profile. This avoided displacing the installed runner. Both competing requests in
`runner.log` returned the correct result. The reviewed one failed its model-selection
check because the test required a deferral before preload and saw selection at
dispatch. The original run did not record the preparation stage during capture.

The benchmark now records that stage and requires evidence of a live backup listing.
It accepts the dispatch transition only after observing a deferral to the backup
during capture. It still rejects any request to the primary in this scenario.
No runtime model routing changed. With `--competing simple reviewed` in
`rechecked.log` the second request began during the earlier deferral and reached
dispatch after the 15 s cooldown. Agency checked placement again and used 27B for
all three calls. The competitor produced 143, 261 and 261 text chunks during those
calls. Both cases passed.

| Server timing from speech commit | Simple under load | Reviewed under load | Reviewed without competitor |
| --- | ---: | ---: | ---: |
| Receipt begins | 2.250 s | 2.935 s | 2.903 s |
| First approval begins | — | 6.826 s | 3.742 s |
| Final answer begins | 6.019 s | 27.515 s | 7.400 s |
| Potential receipt overlap | 0 ms | 0 ms | 310 ms |

The last column is a separate run (`boundary.log`) with an earlier placement
check 13.95 s before starting the voice fixture. It selected the resident runner
before preload. These are single observations with automated review decisions.
Each reviewed run executed `which picnic` once and recovered by running `cat menu`
once. Both spoke the verified lunch, tomato soup, and rejected the resolved review
audio with HTTP 409. The 310 ms figure estimates how much of the 1,149 ms receipt
would still be playing when approval audio became available on the server.
Measuring the actual audible delay requires a device trial.

### Voice priority after approval (2026-12-20)

The [review trial](../evals/README.md#compare-inference-during-approval-reviews)
ran in a disposable backend against the resident Windows Ollama Qwen3.8 27B
runner with a 12,288-token window and reasoning off. The fixture paired a test
device, committed synthetic speech and waited 1.5 seconds at each of two reviews.
Each completed turn verified the failed lookup and menu read once each, rejected
stale review playback with HTTP 409 and spoke the correct lunch, tomato soup.
The counts below cover the three completed voice calls. Times start at recording
commit and include the three seconds of simulated review.

| Run | First approval audio | Final audio | Competing chunks during successive calls | Voice input / output tokens |
| --- | ---: | ---: | ---: | ---: |
| Quiet | 2.753 s | 7.533 s | — | 5,209 / 77 |
| Independent client | 2.624 s | 11.400 s | 3 / 143 / 146 | 5,212 / 77 |
| Agency before | 2.149 s | 10.301 s | 0 / 153 / 146 | 5,206 / 77 |
| Agency after | 2.477 s | 7.531 s | 0 / 10 / 10 | 5,212 / 77 |

The earlier scheduler yielded once at capture and failed the two post-approval
interruption checks. The revised scheduler yielded three times, including after
both approvals. Background output resumed while each review was pending and a
complete generation finished after the reply. Further trials reached final audio
at 7.343 and 7.736 seconds. The earlier code took 10.589 and 22.869 seconds in
other trials. GPU load varied, so these are individual observations. One replay
transcript misheard the command name while retaining the correct lunch.

In a separate Stop run, the owner stopped the turn at the second review. Exactly
one receipt remained. Late approval returned HTTP 409 and the background job
finished. The backend tests also interrupt an active voice continuation and
verify that fresh input takes precedence and a stopped schedule cannot restart.

Priority covers local inference on one Agency event loop. It releases during
human review and tool execution. The counting stream exercises the same scheduling
function as a job. Independent clients can still delay the answer. Interrupted
inference starts over and can spend additional tokens. These measurements show
lower waiting time, with no evidence of overall token savings from scheduling.
They measure samples ready at the server. Hardware playback and spoken Stop
remain separate acceptance checks.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-managed-20261220`
includes `quiet.log`, `external.log`, `old.log`, `new.log`, `stop.log` and
`regressions.log`. The pre-change runs used saved copies of the two runtime files.

### Scheduled work across three voice turns (2026-12-20)

The [burst trial](../evals/README.md#measure-retries-between-spoken-requests) used
three synthetic recordings, a paired WebSocket and local Piper playback verified
by transcription. A scheduled workflow received one approved read of a synthetic
venue. The fixture supplied the read proposal. Local Ollama generated 40 labels
from the receipt while answering the spoken requests. Worker responses streamed
in this test to allow measurement of cancelled output. The production scheduler
still uses its existing Ollama transport.

Previously the worker immediately tried again whenever voice released the model.
After a cancellation it now waits for one second without foreground requests or
spoken approval replies. Another turn resets that interval. Initial dispatch,
voice and typed replies skip this delay. Stop remains active throughout the wait.

| Model and scheduler | Attempts | Restarts between turns | Discarded visible tokens | First worker request to final result |
| --- | ---: | ---: | ---: | ---: |
| 27B earlier, two runs | 4, 4 | 2, 2 | 148, 78 | 11.89 s, 10.27 s |
| 27B initial revision, two runs | 2, 2 | 0, 0 | 56, 26 | 11.45 s, 11.31 s |
| 9B earlier, warm | 4 | 2 | 134 | 11.22 s |
| 9B revised, warm | 2 | 0 | 92 | 12.09 s |

Both versions returned the three phrases correctly, produced all 40 labels and
kept one receipt and the owner's private approval notice. The 9B test used an
isolated Windows Ollama server with CUDA 13 and a 12,288-token window. The full
warm workflow took 11.31 s before and 12.17 s after. The revised run spent about
0.86 s longer finishing the job. The first cold run took 19.05 s including model
startup. The 27B trials used the resident server and the first implementation of
the delay. The final implementation counts from the first observed idle poll.

The 9B baseline discarded 82 visible tokens on the initial interruption and
another 29 and 23 on the two retries. The revised run discarded 92 on the first
interruption and avoided both additional attempts. These estimates come from
re-tokenizing the received text. The complete reply counted 230 visible tokens
against 231 reported by Ollama. The estimates exclude in-flight generation and
prompt processing. Avoiding two restarts does not guarantee a faster workflow.
Under uninterrupted foreground demand, a scheduled job can still wait indefinitely.

Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\voice-burst-20261220` includes
`before.log`, `before2.log`, `after.log`, `after2.log`, `old9.log`, `warm9.log`
and `new9.log` (cold). The initial 27B runs measured correctness. The 9B test
also requires zero restarts between turns, which the earlier code failed.

The 27B approval trial passed with 1.5 s between reviews. A separate Stop run
retained one receipt and rejected late approval but could not prove competing
output during review. On 9B the counting task ended after 20 tokens, so it also
failed to prove interruption. With the longer label prompt and 2.5 s per review,
9B yielded at both approvals and returned tomato soup. A second run stopped before
the read and rejected the late decision. Both background jobs finished. See
`review.log`, `review-stop.log`, `stop9.log`, `labels.log` and `stoplabels.log`.
All four upload and WebSocket resume and Stop cases passed in `original.log`.

### Listening while speaking (2026-12-21)

The [overlap trial](../evals/README.md#check-speech-during-a-reply) used an isolated
local Qwen3.5 9B server, Faster Whisper small.en and Jarvis Piper. The current
answer was about a train time and a meeting location. Each set included echoes,
a wake name alone, side questions, a request for quiet, Stop and corrections.

| Check | Result |
| --- | --- |
| Text decisions | 12 of 12 |
| Piper recordings | 11 of 12 initially, 12 of 12 after tolerating a number transcribed as digits |
| eSpeak input mixed with Piper at 8% amplitude | 12 of 12 decisions |
| Desktop preview with the saved reply | 12 of 12 |
| Paired WebSocket with the same reply | All nine ignore or quiet decisions left only the original message |
| Deliberate paired interruption | One new user message and “tomato soup” in text and verified Piper playback |

The mixed audio recognizer turned the wake name by itself into “Thank you for
watching!” That clip was ignored. A completed reply treats standalone Stop as
quiet. A running turn uses the existing targeted Stop path. Desktop playback
tests checked ignored speech, delayed screening, a closed microphone, unavailable
recognition, an intentional request and pause. The paired checks cover the
decision and preservation of chat history. They do not establish speaker identity
or prove acoustic echo cancellation in a room.

Local logs in `%LOCALAPPDATA%\OpenAgency\voice\voice-burst-20261220` include
`text.log`, `pcm.log`, `pcm2.log`, `mixed.log`, `paired.log`, `voice-regressions.log`,
`paired-final.log`, `finalfe.log`, `playback-all.log` and `android-screened.log`. Android debug assembly
and lint completed with two existing platform compatibility warnings. A physical
device trial should include both the phone speaker and the intended glasses.

### Answers arriving during speech (2026-12-21)

The paired browser displayed the final answer but never requested audio when it arrived
during recording. Chromium reproduced this with a synthetic microphone and the real
companion audio worklet. The test supplied a wake event, a paired stream, four seconds
of PCM and a delayed screening result. Before the fix the trace showed zero speech
fetches, even after the side speech was ignored.

| Trial | Observed result |
| --- | --- |
| Chromium, 1024 × 760, result arriving during capture | One speech fetch. Ignore played the full four seconds. Quiet cut playback once after the decision. |
| Chromium, 390 × 844, speech beginning during playback | Both decisions preserved playback while recording. Only quiet stopped the speaker. No browser errors or horizontal overflow. |
| Android 35 emulator, screen off, CPU profile | The wake phrase and a question directed to Sarah left the answer audible. The GPU judge was unavailable, so ambiguous input defaulted to ignore. Stop silenced the completed answer. |
| Android 35 emulator, screen off, GPU profile | The server released the answer 0.20 seconds after another recording opened. The audio response began 3.09 seconds before the ignore decision. A second wake and Stop silenced the answer. |

For both native runs the disposable HTTPS service used the local wake models, Whisper
small.en, Qwen3.5 9B and Jarvis Piper. The test asked for two plus two and a long
explanation, then injected the wake phrase and “Sarah, could you pass me the water?”
followed by another wake and “Stop.” Only one user message remained. Transcribing
the emulator output recovered the receipt, “the sum is four” and the continuing
explanation. Both runs ended with more than 2.5 seconds of silence before muting.
This silence duration measures the end of the recording, not interruption latency.
The GPU run held the final stream event until the second microphone connection.
Only the fixture APK trusted the disposable certificate.

The companion and camera suites passed 19 tests. The web workspace and worklet
passed 91 tests, including a delayed decision during the transition to the answer
and speech starting in the last 120 ms. TypeScript and scoped ESLint passed.
The regular Android debug APK verified with apksigner. Lint reported two existing
warnings. Physical speakers, two people in a room and Bluetooth routing remain open.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\duplex-browser-20261221`
includes `early-before.log`, `early-after.log`, `mobile-ignore.log`, `mobile-quiet.log`,
`early-quiet.log`, `native/verified-playback.json`, `native/during-capture.json`,
`native/capture-timing.log`, the two emulator WAV files and their audio checks.

### Addressing the assistant during a terminal review (2026-12-21)

The first local Qwen3.5 9B probe treated “Hey Jarvis, stop” as a new request.
“Stop, Sarah, that is my chair” was parsed as Stop with a follow-up. Both would
have changed the wrong part of the interaction. The paired profile's spoken
name can differ from the internal agent name. Agency now uses the spoken name
in recognition and command handling. The local decision checks ambiguous speech
before allowing a targeted cancellation. A mismatched Stop target receives 409.

The [schedule trial](../evals/README.md#check-speech-during-a-reply) paired a
disposable owner and opened a terminal review with synthetic eSpeak NG audio.
The first transcription joined “cat agenda” as “catagenda.” The proposed
command was `cat agenda` and never ran. Two Piper recordings addressed to Sarah
and a request for quiet left both the pending review and all message IDs unchanged.
“Hey Jarvis, stop and use the terminal to run cat schedule instead” replaced the
review once. Retrying the recording reused the replacement. The old approval
prompt was no longer playable. Only the reviewed schedule read executed.

The tool receipt matched the corrected turn and the complete file. The spoken answer
gave 10:30 AM. After file removal the recorded follow-up recovered 24 chairs.
The paired PCM and file versions of each reply had identical sample hashes and
both were checked by local transcription. Retrying the upload left history intact.

Adding Stop to Whisper's vocabulary caused false cancellations on “Top” and “Shop.”
An unpunctuated name alone caused a missed Stop in mixed audio. The selected hint
contains only the spoken name as a complete sentence. Recognition is still imperfect.
The paired full decoder heard “Stop signs are red” as “Stop signs or read,” which
caused a false turn in an earlier build. The text suite retains this exact transcript.

| Final check | Result |
| --- | --- |
| Text, including a two-word wake name | 37/37 on three runs |
| Piper speech and mixed speech | 20/20 each |
| Owner preview with the saved reply | 20/20 decisions |
| Paired voice | 17 clips left the original history intact. An intentional interruption created one user message and verified spoken “tomato soup.” |
| Server tests | 242 passed, including two reviews, a mismatched target, retry and a correction to completed speech |

An exploratory comparison missed “Could you repeat what you just said about
the delivery?” once with the name Blue Jay. The saved suite passed this case
three times. Keep it in natural speech testing. “Top” and “Shop” sometimes
became “Tom” in mixed audio. Those clips were ignored. The scores measure
decisions. They do not establish perfect transcription or speaker recognition.
All trials used generated input and the isolated local runner at 12,288 tokens.

Evidence in `%LOCALAPPDATA%\OpenAgency\voice\voice-target-20261221` includes
`before.log`, `hints.log`, `trace.log`, `evaluate.log`, `text4.log` through `text6.log`,
`audio4.log`, `mixed4.log`, `paired4.log`, `review4.log` and `regressions4.log`.

## Choosing a file while the assistant speaks (2026-12-21)

The original ambiguous-plan test passed when the user could hear a question but neither
direction survived transcription. Whisper heard “picnicbunnies” and “less.” The saved text
was correct. Piper now says the separators in standalone and inline filenames and reads
TXT as “text file.” Both east and west survived the same paired playback check. The test
now requires both labels in the audio. In other runs 27B sometimes proposed a folder
listing before the requested program check. The fixture refused those proposals.

In the [travel trial](../evals/README.md#recover-after-a-missing-program-in-paired-voice),
the user asks about a missing ledger program and a pickup location without supplying
commands. On the first run the model proposed reading both plans. The reviewer refused.
Agency now uses the program check and subsequent directory listing to remind the model
to clarify an ambiguous choice even when the request uses different wording. This adds
no tool or permission. The stricter test checks the two days in spoken order, feeds the
question back as echo, then mixes it at 8% amplitude with separate clips of an aside
to Sarah and the user's answer. The original answer is replayed once with the same ID.

Local qwen3.8:27b ran with a 12,288-token window, temperature zero and reasoning off.
Each row used a disposable paired chat, small.en and Jarvis Piper. Times in seconds
run from the first commit to complete question audio, then from choice commit to first
server PCM including replay and automated review. Tokens sum the reported input and
output across model calls, including interruption decisions.

| Voice and answer | Question | Reply | Tokens | Outcome |
| --- | ---: | ---: | ---: | --- |
| en-us, first option | 12.691 | 3.403 | 12,785 | Maple Hall |
| en-us, weekday | 6.248 | — | 8,463 | Heard “private ones” and ignored the choice |
| en-us, first option | 7.114 | 4.163 | 12,771 | Maple Hall |
| en-us+f3, weekday | 10.371 | 3.445 | 12,767 | Maple Hall |
| en-us+f3, weekday repeat | 9.892 | 3.545 | 12,767 | Maple Hall |

All five runs ignored echo and the aside without changing chat history. Each completed
run reused the review on retry, read only Friday's plan, checked its exact contents and
spoke the correct location. The failed run stopped at the listing. Adding filename hints
to Whisper recovered Friday on two clips but made Stop sound like Top on both. We kept
the existing wake-name hint. Rejection and Stop each left only the lookup receipt and
returned HTTP 409 on late approval.

Before the change, the 27B interruption check missed two corrections and two requests
to repeat. The final check passed 43 of 43 text cases and 20 of 20 mixed speech cases.
The speech and conversation suites passed 243 and 135 tests respectively. Synthetic
mixing cannot establish performance with room acoustics, physical glasses or natural
voices. Keep human listening and the smaller model rerun open.

Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-recovery-20261221` includes
`baseline.log`, `first.log`, `variants.log`, `text4.log`, `mixed.log`, `choices.log`, `pcm.log`,
`trip.log`, `alternate.log`, `repeat.log`, `main.log` and `verified.log`. Listen to
`clips/trip-1.wav` before reading the transcript and compare the answer in `clips/trip-2.wav`.

## Rechecking a short answer during playback (2026-12-21)

Small.en heard “the private ones” in place of “the Friday one” on three saved speaker
clips. Switching off voice activity detection, removing the name hint and switching
to greedy decoding each left the error in place. Adding 50 ms of silence at the
beginning recovered Friday. Applying it to every overlapping recording also changed
“Hey Jarvis, stop” into “Change are missed. Stop.” This failed the mixed speech test.

Keep the original decode for direct commands and ordinary replies. For a short answer
to a question, try the alternate alignment locally if the recording starts with sound.
The second transcript can replace the first only with a higher average log probability,
the same first word, and a single changed word supported by the spoken question.
A word already in the question cannot be replaced. The recording used for retry
identity is unchanged. The check can cost a second local recognition pass. It uses no
extra LLM call. Echo detection now compares with spoken filenames as well as chat text.

The [offline replay](../evals/README.md) used the previous trial's `trip-3.wav`,
`paired-1.wav` and `trip-1.wav` with synthetic en-us speech. A second voice,
en-us+f3, repeated the first clip. Each clip had six phrases and two recognizers.
The first transcript passed 42/48 keyword checks. The selected transcript passed
48/48, including all eight standalone Stop checks. These scores cover key words
only. For example, the second voice's “first one, please” became “first one's clean.”

On the local Qwen3.5 9B runner, a failed ledger check initially led to a claim about
two plans before the model listed the folder. Even after listing, it asked for
permission a second time. Agency now checks folder-based fallback requests and
puts a short reminder beside the spoken clarification immediately following a
verified directory listing and a question. The model still supplies the command
and the reviewer still decides. The final run checked the requested executable
first in all five cases. It read only the selected Friday file, used the same
review after replay and spoke Maple Hall for both the weekday and ordinal replies.

| 9B paired case | First reply PCM, seconds | Reported input and output tokens |
| --- | ---: | ---: |
| Weekday choice | 3.825 | 12,145 |
| First listed choice | 3.781 | 14,310 |
| Search for one matching plan | 5.541 | 9,827 |
| Ask which of two plans to read | 4.154 | 5,379 |
| Installed program, no fallback | 2.795 | 3,147 |

The first two timings start at the choice commit. The question audio completed
9.568 and 5.714 seconds after the opening commit. Other timings start at the
opening commit. Tokens include all calls in each case. These are individual
synthetic runs with immediate owner reviews, local Ollama, reasoning off,
12,288 context tokens, Faster Whisper small.en and Jarvis Piper.

9B passed 20/20 mixed decisions. In the paired test all 17 non-request recordings
left history unchanged and a directed request produced one new message and spoken
“tomato soup.” The separate text test passed 41/43. “Sarah, Friday, please” and
“The private one, please” were interpreted as requests during a choice. Retain
both cases and repeat with people in the room before accepting hands-free use.

27B passed 43/43 text and 20/20 mixed decisions including “Hey Jarvis, stop.”
The first recovery run refused `command -v ledger && ledger --version`. The
disposable fixture now accepts that exact probe after confirming the executable
is absent. It requires a nonzero lookup with empty output. The version command
never ran. The weekday and ordinal repeats each read only the selected plan,
reused its review and spoke Maple Hall. First PCM after selection took 4.801 and
4.274 seconds respectively. Search and the positive Python lookup passed too.
In both unscripted ambiguous picnic trials the model proposed a listing before
the required lookup. Neither listing ran. Supplying just the first probe made
the rest of the journey pass. Keep the live result at 4/5 across the two runs.

The backend suite passed 407 tests. The backend and companion returned HTTP 200
after the idle restart. The primary 27B model was resident again. No physical
microphone or listener participated. Local evidence under
`%LOCALAPPDATA%\OpenAgency\voice\voice-decoder-20261221` includes `guard.log`,
`otherVoice.log`, `paired9b.log`, `verify9.log`, `verify27.log`, `confirm27.log`,
`control27.log`, `verifyText9.log`, `verifyText27.log`, `verifyMixed9.log`,
`verifyMixed27.log` and `finalsuite.log`.

## Prerequisites and spoken choices (2026-12-21)

We asked the assistant to check whether a program existed, then consult a local
source only if the program was missing. In the ambiguous case the speaker
explicitly asked to choose between two plans. The trial checked the order of
the actual terminal receipts and refused any premature file read.

On qwen3.8:27b we compared first proposals with the same two tool schemas.
Direct Ollama used 941 input tokens and 84 output tokens on one ambiguous
request. It searched the capability catalog and proposed a listing, skipping
the executable check. Agency with the previous reminder sometimes checked
correctly but listed first on three repeated comparisons. With the shorter
reminder all three proposals checked the executable first. Across eight
matched requests the previous and shorter reminders used 12,490 and 12,394
input tokens respectively, saving 12 per request. Including output, the sums
were 12,777 and 12,660. These are first calls only. The comparison did not
execute commands or establish that Agency is cheaper than direct Ollama.

The first live 27B series passed 11/11. After refining how a listing and a
spoken selection reach the model, the next series passed 9/11. The fixture
declined two compound checks before execution. We added exact probe forms
to the disposable reviewer and checked all 15 composite receipts, including
refusal of additional commands. All three fresh repeats checked for the
executable before listing. They used `command -v picnic || which picnic`
with an explicit missing-program message. This satisfies ordering but differs
from the literal command requested. Two asked which plan to read. One proposed
reading both files and failed review. Neither file was opened in that case.

On qwen3.5:9b an earlier run asked the user to identify a uniquely matching
file. Another gave a pickup location without reading the plan. A diagnostic
replay also proposed the other file for “first.” Five focused candidate
trials passed, including the unique match, the ambiguous question, a weekday
choice and two ordinal choices. Every choice ignored echo and the aside,
reused the review on replay, read only the Friday file and spoke Maple Hall.
First audio after the choice commit took 3.71–3.88 seconds with immediate
test approvals. More runs with different spoken orders are needed.

A further full 27B run passed 10/11. It checked the program before listing
on all three ambiguous requests but again tried to read both plans on one.
The reviewer refused. We restored the earlier instruction to ask before
opening any of several matches and retained the shorter guidance for the
initial check and spoken selection. The five 9B results above precede that
restoration. Retest the unique match on 9B.

With the restored listing guidance, all six fresh paired 27B trials passed.
Three independent ambiguous requests checked for the executable, listed the
folder, asked which file to read and opened neither. The single matching
lunch plan yielded apple pie. Both travel selections ignored the aside and
the echo, reused the review on retry and read only the Friday file. First PCM
after the weekday and ordinal choices took 4.67 and 4.57 seconds respectively.

## A disputed name during playback (2026-12-21)

The 27B resident model passed 45/45 text decisions. Adding a second voice over
the question exposed a false interruption that text alone missed. Desktop
preview decoded “Sarah, Friday, please” as “Error, Friday, please.” The second
pass heard Sarah with higher confidence. With the alternate speaker, both
the preview and paired recording showed this disagreement. The first mixed
run passed 27/28. The paired recognizer correctly heard Sarah with the first
speaker even on the initial pass.

When a more confident second pass disagrees on a possible leading name before
the same selection, the recognizer can mark the addressee uncertain. The
preview and paired endpoint both keep speaking without calling the judge or
creating a new turn. The test retains the original transcript for diagnosis.
No new decoding pass or tool was added. The first mixed replay passed 28/28.
The separate API test checks both paths with the disagreement flag set,
including unchanged conversation history and zero calls to the judge.

The second eSpeak voice (`en-us+f3`) passed 26/28 mixed decisions and
correctly ignored the same disputed name. It rendered “Stop” as “Tom”
and “the second one” as “the second one is…”. Both were ignored. Neither
triggered the disputed-name check. “Hey Jarvis, stop” worked for both voices.
Keep the physical Stop control available. No human listener, microphone,
Bluetooth glasses or actual room echo participated in this run.

The offline backend suite passed 408 tests. The two sections above use
qwen3.8:27b and qwen3.5:9b on local Ollama, 12,288 context tokens, reasoning
off, Faster Whisper small.en and Jarvis Piper. See the recovery and overlap
commands in [the evaluation guide](../evals/README.md). Local evidence under
`%LOCALAPPDATA%\OpenAgency\voice\voice-prerequisite-20261221` includes
`compare.log`, `layout.log`, `first.log`, `verify9.log`, `diagnose.log`,
`final9.log`, `proof.log`, `confirm.log`, `final27.log`, `release27.log`,
`text27.log`, `mix27.log`, `hear.log`, `guard27.log`, `guardOther27.log`
and `overlapsuite.log`.

## Short speech over playback (2026-12-21)

We saved four synthetic Jarvis Piper answers and four questions and mixed each
with a second speaker. Previously the alternate eSpeak voice saying “Stop”
produced “Tom” on all four answers. On the four questions, “the second one”
became “the second one is…”. Lowering the trailing playback by 20 dB restored
all eight short transcripts with Faster Whisper small.en. This comparison used
the same audio for each recognizer input and did not suggest command words.

Applying this to longer phrases changed a named Stop into a question. The
shipped filter only acts on short foreground speech spanning at most one second.
It keeps 60 ms after the last loud frame and attenuates a sustained quiet tail
on a copy. The independent recognition pass still has the original samples.
Disagreement on an isolated possible addressee can now prevent an interruption
regardless of which recognition pass had the higher score.

On local qwen3.8:27b both eSpeak voices passed 29/29 mixed decisions over the
same answer and question. This included “Stop,” “Hey Jarvis, stop,” “Top,”
“Shop,” “Tom,” side speech, the disputed name, repeat, pause and both choices.
The offline backend suite passed 410 tests.

The alternate voice also answered a new paired question during playback.
The assistant offered Friday then Monday. “The second one” selected Monday.
Only the Monday file was read and the spoken pickup was Garden Room. Selecting
Friday by name yielded Maple Hall. Each retry returned the same review. Both
the echo and the aside left history unchanged. First PCM after selection took
4.19 and 4.31 seconds respectively with immediate approvals. In a third trial
“the first one, please” became “the first one's clean.” Agency ignored it.
The trial failed with no file opened. Replaying this longer phrase with both
recognition alignments reproduced the error.

Over a second saved answer the authenticated desktop previews passed 21/21
with each speaker. The 18 paired non-request commits per speaker left history
unchanged. With a completed answer both Stop variants correctly quieted
playback. Each directed request added exactly one user message. Both complete
paired trials still failed their last check. The requested “tomato soup”
was transcribed as “to Metal Soup” or “to madele soup.” Neither spoken answer
matched. The long recording bypassed the short-speech filter. A separate
alignment comparison recovered different words for different speakers, so
we kept the failure and did not add a phrase-specific correction.

The backend suite and trials used a disposable Linux backend, local Ollama,
Jarvis Piper and synthetic speech. They did not measure real microphones or
human perception. See [the overlap commands](../evals/README.md#check-speech-during-a-reply).
Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\voice-foreground-20261221`
includes `clips/`, `compare.log`, `shortUS.log`, `shortF3.log`, `pairedF3.log`,
`first.log`, `pairedUS.log`, `pairedStop.log`, `longer.log` and `suite.log`.

We replayed five phrases from both speakers through each installed CPU
recognizer using the paired recording path, the same saved background WAVs
and English wake-name hints. The table scores the requested phrase “tomato
soup” and exact short utterances, ignoring punctuation and case. These ten
clips per model measure transcription only.

| Recognizer | Tomato soup | First one, please | Second one | Stop | Tom | Warm Stop time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| base.en | 2/2 | 2/2 | 2/2 | 0/2 | 1/2 | 0.35–0.36 s |
| small.en | 0/2 | 1/2 | 2/2 | 2/2 | 2/2 | 0.76–0.77 s |
| large-v3-turbo | 2/2 | 1/2 | 2/2 | 2/2 | 2/2 | 2.94–2.99 s |

Keep small.en as the current default. The largest recognizer improved
dictation but took almost three seconds for Stop and nearly six seconds
for a choice with two recognition passes. Its first cold request took
13.37 seconds. Test a separate longer-utterance path against human speech
and concurrent local inference before changing defaults. The paired replay
driver and results are `asr.py`, `base.log`, `small.log` and `turbo.log` in the
same local evidence directory.

## Rechecking directed requests (2026-12-21)

We replayed the saved answer and question WAVs from the previous trial.
The alternate eSpeak voice sometimes lost “tomato soup” even without
the assistant playing. Filtering the background helped only one speaker.
On 24 additional mixed clips, small.en retained the checked terms in 24
and base.en in 20. These were keyword checks. For instance, base.en kept
the shopping items but lost the wake name in one request. Keep small.en.

After a committed overlap passes screening as a direct request, Agency can
retry low-confidence speech with the same local recognizer at 1.1× speed.
The retry is limited to 2–8 seconds of mono 16 kHz PCM. The original audio
still identifies a replay. A second pass cannot promote a background clip,
create a Stop or bypass review. The check skips digits and common English
negations. It requires a higher recognition score, the same assistant name,
matching opening and ending words, and one small change involving adjacent
words. These checks cannot guarantee that two transcripts mean the same thing.

Both final paired runs used local qwen3.8:27b, Jarvis Piper and the same
saved train answer. Each passed all 21 desktop decisions and 18 paired
non-request commits with unchanged history. A directed interruption then
created exactly one user message. The accepted requests matched the full
prompt ignoring case and punctuation. Both text and audio said “tomato soup.”

| Speaker | Initial recognition | Accepted recognition | Recheck |
| --- | --- | --- | ---: |
| en-us | to Metal Soup | tomato soup | 952 ms |
| en-us+f3 | tomato soup | unchanged | 909 ms |

An earlier alternate run returned the right answer despite mishearing “say”
as “hey.” Report exact transcription separately from task success. On 16
additional recordings three triggered a retry. Only the two soup requests
changed. The recognizer still confused “sixteen instead of sixty,” “save
the address,” and “most recent meeting” in some clips. The alternate
“the first one, please” was still heard as a statement. It has no wake name
and remains outside the directed retry. No human listener participated.

The offline suite passed 412 tests. An additional socket replay test and
two of those unit tests passed together. See [the paired trial](../evals/README.md#check-speech-during-a-reply).
Local evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-dictation-20261221`
includes `acoustics.log`, `broaderBase.log`, `broaderSmall.log`, `rerate.log`,
`robust.log`, `primary.log`, `alternate.log`, `suite.log` and `focused.log`.
For these paired runs use `--mixed --paired --backgrounds /clips/Jarvis1.wav /clips/Main1.wav`
with the previous trial's `clips` directory and each eSpeak voice.

## Paired voice recall with competing topics (2026-12-21)

[Run the paired fixture](../evals/README.md#check-paired-voice-recall) with local
qwen3.8:27b, a 12,288-token window, temperature zero, thinking off, eSpeak NG,
Whisper small.en and Jarvis Piper. Two disposable owners asked the same question.
The first had selected a violet garden project binder 30 days earlier. The second
had selected orange. The first owner also had 120 newer workshop project notes,
an archived answer and a sensitive answer. All data and speech were synthetic.

The control passed four of six turns. The updated build passed six. The table
reports control → updated. First PCM is the first server sample after committing
speech. Verification includes fetching the complete audio and transcribing it
again. All timings are milliseconds. Each arm ran the cases in order once. The
first turn includes cold speech startup and the final build ran alongside the
offline suite. Treat individual times as observations. Repeat under matched load before drawing latency conclusions.

| Turn | Input tokens | Scoped reads | Answer calls | First PCM | Verified |
| --- | ---: | ---: | ---: | ---: | ---: |
| Greeting after prior chat | 0 → 0 | 0 | 0 | 4580 → 5048 | 6355 → 7037 |
| Thirteen minus four | 1510 → 1510 | 4 | 1 | 2705 → 3371 | 3834 → 4591 |
| Lunch entrance after aside | 1537 → 1537 | 4 | 1 | 1580 → 1631 | 2726 → 2806 |
| First owner's decision | 2011 → 1570 | 4 | 1 | 2730 → 1999 | 4726 → 3234 |
| Second owner's decision | 1570 → 1570 | 4 | 1 | 1692 → 1934 | 2898 → 3130 |
| Reviewed dispatch card | 1647 → 1647 | 4 | 1 | 5009 → 5088 | 11940 → 6469 |

Initial and cumulative answer input were identical for each turn. The six turns
used 8,275 → 7,834 tokens. In each run the separate overlap decision used
229 input tokens in one call and no active scoped reads. It ignored “Sarah, can
you open the front door?” against an existing reply. Message IDs stayed unchanged.
The next prompt included the side door plan and excluded the front door aside.
Text and speech both answered “the side door.” This simulates an overlap commit
and a new WebSocket on the same pairing. It does not test live hardware.

Read counts cover active scoped memory queries in each arm. They include local
context checks. Other reads, including polling for saved messages, are reported
separately. Neither run performed an unfiltered nonlocal memory query. The
original user lookup filled its 96 candidate slots with workshop notes. The
prompt contained workshop material and the assistant said it lacked the answer.
Ordering by matched words before the cap recovered the older decision. On a full
lexical page the automatic prompt can discard matches explained entirely by
words common to every visible hit when more specific evidence exists. Explicit
search, conversation history and semantic matches keep their own selection.
The repository still returned a bounded candidate page. Only the correct owner's decision
reached the answer model in each updated binder turn. The matching private and
archived alternatives stayed out. The repository test also passed against
an isolated PostgreSQL database with pgvector and against SQLite.

The procedure reached the model in both builds. The original response included
a draft before a standalone closing tag and Piper spoke it. Completed Ollama
responses now separate the final text before saving the reply. Generation
still took 320 output tokens in both runs. In the intermediate build Whisper
heard “All chip” for “Orchard.” A pause after the heading and shorter pauses
between labeled fields produced “Orchard Dispatch Card, Gate 2, bags 3.”
Other synthetic cards still had pronunciation or recognition errors, including
“pears.” These tests do not establish what a human heard.

Local logs are in `%LOCALAPPDATA%\OpenAgency\voice\voice-recall-20261221`.
Compare `control.log`, `candidate.log` and `final.log`. The control used the
original repository, service, Ollama and speech files. The final evaluator
also rejects an unexpected closing tag before playback. `lines.log` and
`heading.log` compare five synthetic cards. See `pg.log` for PostgreSQL.

The offline suite passed 458 tests. In a separate run with recorded speaker
audio mixed under eSpeak en-us, all 21 desktop decisions and 18 paired
non-request commits matched expectations. History stayed unchanged until
the directed request created exactly one user message. The text and spoken
reply both contained the requested words “tomato soup.” See `suite.log` and
`overlap.log`. The physical microphone, speaker, phone and glasses checks remain open.

## Moving a spoken report into a skill (2026-12-21)

The [voice inventory trial](../evals/README.md#compare-spoken-inventory-reports)
used the installed daily settings with local qwen3.8:27b, 12,288 context
tokens, a 280-token output limit, temperature zero, thinking off and a
45-second request timeout. A disposable assistant used the documented prompt
and a file location. The paired WebSocket sent synthetic speech through
Whisper small.en. The two recordings from the December 13 comparison were
reused where applicable. The opening “stock file” was often recognized as
“stockpile.” The test checked the exact command and the output against the
file on disk. Every accepted read required an owner review in the fixture.

Removing the final structured call without guidance lost the requested scope,
turned a surplus into a deficit after column reordering and treated an empty
cell as zero. With a reviewed procedure and a fresh-read cue, the five initial
inventory cases passed. The procedure cost 3,580 input tokens for the first
case. A [bundled report skill](../app/tools/skills/report-shortages/SKILL.md)
loaded after the receipt cost 3,322. It now replaces the dedicated formatter,
schema and third inference. The model still has the existing terminal and
capability surface and can take another step. The skill grants no permissions.
The old report was also based on model-extracted values. The model now
does the subtraction. Keep testing unseen quantities and conflicting evidence.

A blank quantity or a repeated item survived several instruction variants on
9B. The original formatter also missed a conflicting row. Even an explicit
finding in a system message let the model guess or read the instructions
aloud. Shipped skills can declare table headers and a unique key. For a
matching complete reviewed CSV or TSV, a failed check now returns a fixed
description of the problem to the user before another inference. This does
not verify the model's arithmetic. Partial schemas still support combining
a file with a separate source.

On an explicit reread the old prompt repeated the request after the read,
and Ollama proposed a second review. The fixture stopped there. After a
matching complete receipt, Agency now identifies that read as complete.
The changed file yielded five missing Washers and seven missing Tape with
one new read. A failed, truncated or different-path read cannot satisfy the
same check. A separate washer count previously included the required amount.
Shorter calculation guidance preserved the requested eleven and omitted nine.

| Case | Input before → after | First reply PCM in ms | Verification in ms |
| --- | ---: | ---: | ---: |
| Original | 3442 → 3322 | 7788 → 7606 | 9146 → 10090 |
| Changed file, fresh-read cue in both | 3899 → 3778 | 4769 → 3607 | 6197 → 5217 |
| Fully stocked | 3444 → 3323 | 3087 → 2915 | 4243 → 4705 |
| Reordered columns | 3566 → 3418 | 5149 → 2994 | 6336 → 4476 |
| Blank value | 3423 → 1524 | 3334 → 2994 | 4610 → 4622 |
| Conflicting rows | 3444 → 1524 | 9529 → 3369 | 10786 → 5542 |
| Fractional amount | 3429 → 3314 | 3423 → 3545 | 4659 → 5721 |
| Unrelated count | 3377 → 3348 | 2851 → 3589 | 4127 → 5808 |

Across the seven inventory rows, completed runs used 24,647 → 20,203 input
tokens and 21 → 12 model calls. Two early data checks account for most of
the 18.0% token reduction. The five valid reports saved 625 input tokens in total.
The fresh-read control was a separate repeat
with the recheck fix and original formatter. The unmodified control spent
3,675 tokens before the extra review. Both denial and Stop used one proposal,
1,524 input tokens and zero execution receipts in both versions. Late approval
returned 409. 10 of 10 final 27B cases passed their automated checks. Server timing
includes automated review. Verification includes transcription of the full
reply. Cold starts and concurrent CPU trials affected timing. These are single
observations, with no claim of an overall latency improvement.

The same report on qwen3.5:9b with 12 GPU layers passed six of seven
inventory cases. A fully stocked table produced a false shortage of one
washer. An alternate instruction fixed that case and lost an item on both
multi-item requests, so we kept the first version and the 27B daily profile.
In an earlier CPU-only test under load, five of seven cases missed the
45-second deadline before review and two answered incorrectly. The smaller
model still needs independent checks before daily use.

We also replayed a separate recorded request against a simulated paired
Notepad window and a real temporary CSV. Agency read the window before
the approved terminal command. Both original and updated replies reported
five Tape and two Clips. Whisper heard “clicks” in both outputs, including a
repeat, so the strict mixed-source speech check failed. The revised six Tape
and three Clips and a fully stocked case passed in text and speech. Some
single-file recordings also gave “washes” for “washers” and “black” for
“blank.” The count and refusal checks passed. No human listener participated.

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\voice-inventory-20261221`.
Use `base.log`, `baseedge.log`, `model.log`, `fresh.log`, `procedure.log`,
`priority.log`, `verified27.log`, `verified9.log`, `control9.log`, `guard9.log`,
`guard27.log`, `cpu2.log` and `mix/`. `shipped9.log` and `shipped27.log`
are the rejected alternate wording. The mixed-source driver was adapted
from `paired-stock-ollama-comparison-20261212/trial.py`. The separate
`phrasing.log` records alternate Piper readings.

The offline regression run passed 490 tests. See `verifiedsuite.log`.

### Timing speech during playback on 27B (2026-12-21)

The [mixed speech replay](../evals/README.md#check-speech-during-a-reply)
used the local qwen3.8:27b runner, eSpeak en-us, Whisper small.en and a
Piper reply mixed at 8% amplitude. All 29 decisions matched expectations.
Agency ignored 18 clips, accepted six requests, quieted three replies and
recognized two Stop commands. Classification after transcription took at
most 501 ms. This excludes the time to recognize speech.

The timed API run used the same setup against a completed answer. Both
Stop commands therefore meant quiet. All 21 desktop previews and all 18
paired commits for speech other than a new request returned the expected
decision. The original answer was still the only history entry. A directed
request then created exactly one user message. A 944 ms recheck recovered
“tomato soup” from “to Metal Soup.” Both text and audio matched the request.
All 17 browser companion playback tests passed, including speech beginning
before the answer arrived and speech beginning on the last syllable.

| Local test | Samples | Median | Range | Standalone “Stop” |
| --- | ---: | ---: | ---: | ---: |
| Desktop preview | 21 | 1,291 ms | 837–4,954 ms | 900 ms |
| Paired WebSocket commit | 18 | 1,128 ms | 835–1,585 ms | 835 ms |

The first desktop preview was the slowest. Each preview ran before the
corresponding paired commit, so the second call could use a warm recognizer.
These in-process tests include recognition and exclude device input buffering,
end-of-speech detection, network transit and actual speaker cutoff. They do
not measure the delay a person experiences in a room. Logs in the directory
above are `overlap27.log`, `paired27.log` and `pairedtimed27.log`.

### Keeping work running through side speech (2026-12-21)

The [paired overlap checks](../evals/README.md#check-speech-during-a-reply)
used local qwen3.8:27b at 12,288 context, Whisper small.en on CPU, eSpeak
en-us and the Jarvis Piper reply at 8% amplitude. The first desktop preview
above included a cold recognizer. The installed service already warms it
at startup. Separating that load took 2,776 ms in one replay. The first
desktop preview then took 2,137 ms. All 21 previews, 18 paired decisions
and the subsequent directed request passed. Comparing four to twelve CPU
threads showed no consistent improvement across serial and simultaneous
requests. The thread settings stayed unchanged.

When a live transcript was already decoding, the desktop preview endpoint
returned HTTP 204 on all five interruption attempts. That lost the direct
requests as well as Stop. A separate slot for completed interruption clips
allows the two existing Whisper workers to handle both requests. All five
drafts and decisions then succeeded. The original reply remained the only
message. The interruption decisions took 1,240–2,035 ms. Each kind of
preview still has a limit of one in flight.

The second experiment started a real local stream with a 420-token output
limit through the voice follow-up scheduler for each case. The paired client
sent its recording after the first text arrived. Playback controls targeted
a separate completed answer. Originally every commit took priority before
classification. Each of the five generations was cancelled after 3–16 text
frames and restarted, even when the speech was ignored.

Deferring priority until a confirmed request eliminated those restarts.
On a single busy runner the two-second decision deadline then lost both a
named request to pause and a new task. During active Agency inference or a
turn, the local check now waits up to five seconds. The original work can
continue during that wait. A standalone Stop skips the model decision.

| Speech during playback | Result | Milliseconds from commit | Completed streams / attempts |
| --- | --- | ---: | ---: |
| Wake name alone | Ignore | 2,457 | 1 / 1 |
| “Stop, Sarah, that is my chair” | Ignore | 3,712 | 1 / 1 |
| “Stop” targeting completed playback | Quiet | 999 | 1 / 1 |
| Named request to pause the explanation | Quiet | 3,731 | 1 / 1 |
| Named request to say “tomato soup” | New request | 5,425 | 1 / 1 |

All five streams reached 329 text frames. Only the final request created a
user message. Its timing includes waiting for the new text reply. Transcribing
the resulting PCM separately confirmed “tomato soup.” An independent pending
review trial ignored two asides, quieted playback, cancelled the wrong read,
blocked its stale prompt and executed the corrected read once. The spoken
answers gave 10:30 AM and 24 chairs. The offline suite passed 255 tests.

These timings exclude actual microphone capture and device playback. A long
generation can still outlast the decision deadline. A separate 1,420-token
stream held the single runner for more than ten seconds. No hardware user
acceptance is inferred. Local files under
`%LOCALAPPDATA%\OpenAgency\voice\speech-threads-20261221` include
`threads.log`, `paired-warm.log`, `paired-busy-base.log`, `paired-busy.log`,
`paired-work-base.log`, `paired-work-priority.log`, `paired-work-final.log`,
`pending.log`, `busy.log` and `final-suite.log`.

### Long answers and late voice decisions (2026-12-21)

The [working trial](../evals/README.md#check-speech-during-a-reply) used
1,420 output tokens per background stream, local qwen3.8:27b, a 12,288-token
context, temperature zero and thinking off. A paired client sent mixed
eSpeak and Piper audio after the stream started. Whisper small.en decoded
the clip. A separate saved reply was the playback target. A desktop preview
also tested a correction without a wake name.

The Windows Ollama 0.40.24 control kept all six streams running. It missed
the named pause, correction and new request after about six seconds each.
Three of six decisions matched the expected behavior. We also tested
an isolated Ollama 0.40.16 server with the same local weights mounted read-only
and two parallel requests. Its two slots each had 12,288 context tokens. The
runner stayed on the GPU, with about 18 GB reported versus 16 GB on Windows.
These are different server builds. Use the results to assess feasibility,
not as a controlled estimate of the effect of one server setting.

The isolated cold start exceeded the 150-second setup timeout. A separate
warm-up completed in 116 seconds on retry. We discarded a partially connected
run because the model client resolved localhost to the Docker host. Both
clients then used the same isolated address, verified in the server logs.

On the first connected two-slot run, accepting the final request cancelled
the original response after 284 text frames. Its replacement repeated the
generation. Agency now lets a screened request share the priority of an
active voice follow-up through the queue claim and generation. Ordinary
new requests retain their existing priority. Explicit Stop still targets
the requested turn.

| Speech | Windows control | Final two-slot run | Two-slot time from submission |
| --- | --- | --- | ---: |
| Wake name alone | Ignore | Ignore | 2,457 ms |
| “Stop, Sarah, that is my chair” | Ignore | Ignore | 2,296 ms |
| Standalone Stop on completed playback | Quiet | Quiet | 1,509 ms |
| Named request to pause the explanation | Missed | Quiet | 2,383 ms |
| “No, I meant the train on Saturday, not Friday” | Missed | Request in desktop preview | 2,325 ms |
| Named request for “tomato soup” | Missed | One user turn, correct text and speech | 5,992 ms |

In the two-slot run all six decisions or text replies arrived while the
original response was generating. Each stream finished exactly once with
1,195 text frames and 1,420 output tokens. We fetched and transcribed the
new reply audio after the original stream ended, so its availability during
generation is unknown. The desktop preview classified the correction
without submitting a message.

With 420 output tokens per stream the same Windows setup passed all six
cases. The named pause and correction arrived after the original generation
ended. The requested text arrived at 6,355 ms and the client received the
full audio at 6,433 ms, also after generation ended. The test now records
`active_at_audio` and `audio_ms` separately from the text result. Neither
run measured physical microphone capture or speaker latency.

In the browser companion, a late quiet decision could silence a manual
replay. A new request could also replace the user's newer selection. Four
regression cases failed before the change. With playback tied to the user's
current selection, all 23 companion and camera tests passed, as did 243
backend tests. Chromium also passed four cases at 390 × 844 and 1,024 × 760
using a synthetic microphone, real audio playback, simulated server messages
and delayed decisions. The selected audio kept playing and accepted
corrections remained accessible in the request list.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\speech-queue-20261221`.
See `paired-windows-final.log`, `paired-windows-short.log`, `paired-single.log`,
`prepare.log`, `paired-clean.log`, `paired-final.log`,
`parallel-timing.log`, `priority-tests.log`, `before-node.log`, `new-node.log`
and the four Chromium logs from `play.cjs`.

### Paired wake cues and simultaneous audio (2026-12-21)

We ran the same six long-answer cases with the [separate local runner](runbook.md#test-two-slots-without-changing-windows-ollama).
Both runs used Ollama 0.40.16, the same read-only Qwen3.8 27B weights
(`aaee06c39dcf`), 12,288 context tokens per slot and all 66 layers on
the GPU. Two slots ran first. We recreated the server for one slot.
The server reported 18.18 GB and 17.34 GB of model VRAM respectively.
These figures exclude the rest of the GPU workload. We did not run the
camera worker. Each of the twelve streams produced 1,420 tokens once.

| Speech during generation | One slot | Two slots |
| --- | --- | --- |
| Wake phrase alone | Ignore, 1,913 ms | Ignore, 1,676 ms |
| “Stop, Sarah, that is my chair” | Ignore after timeout, 6,569 ms | Ignore, 2,446 ms |
| Standalone Stop during completed playback | Quiet, 1,308 ms | Quiet, 1,570 ms |
| Named pause | Missed | Quiet, 2,235 ms |
| Desktop correction without a name | Missed | Request, 2,237 ms |
| Named request for “tomato soup” | Missed | Text at 6,145 ms, full audio at 6,263 ms |

The [strict concurrency trial](../evals/README.md#check-speech-during-a-reply)
passed 3/6 with one slot and 6/6 with two. The single slot kept four model
checks waiting until the client closed the connection at 4.98 seconds.
Ignoring the aside was correct even though its model check timed out.
With two slots the server finished the spoken request's model response
while the original generation was running. The client received complete
PCM before the final frame of that generation. Whisper recovered “tomato
soup.” This proves delivery to the test client during generation. The
test uses saved playback context and synthetic microphone audio. It
does not measure physical playback or speaker identification.

After removing the temporary service we restored the original Windows
27B runner on port 11434. The hands-free clients consume the wake phrase
locally. We tested the remaining speech on that runner with two eSpeak
voices and Piper playback mixed at 8%. Both passed 6/6. During a train
answer, the same “What is six times seven?” audio was ignored without a
wake hint and answered aloud with 42 when the hint was present. With
the hint, two commands to Sarah and a remark about Ben stayed out of
history. Asking to pause quieted playback. Only the arithmetic question
created a turn. This test ran separately from the long-generation trial.

Two browser assertions failed before the hint was sent. After the fix,
24 browser and camera tests, two Chromium playback scenarios with
simulated server responses, and 170 backend regression tests passed.
The Android debug build passed APK signature verification. Lint reported
two warnings for speaker routing and backup compatibility. No physical
phone, microphone or glasses were used.

Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\speech-queue-20261221`
includes `side-{1,2}.json`, `timing-side-{1,2}.log`, `paired-side-{1,2}.log`,
`post-wake.log`, `post-wake-alt.log`, `wake-python.log`, `wake-js.log`,
`wake-switch-quiet.log`, `mobile-wake-manual-request.log` and `wake-build.log`.

### Assistant browser wake during playback (2026-12-21)

We ran the Basic Assistant at `http://127.0.0.1:3457/assistant` in Playwright
Chromium against a disposable API and test owner. The browser played a saved
delivery briefing through Piper. Generated WAV input replaced the microphone.
The page used its real wake worker, capture worklet and authenticated API.
Whisper small.en and the local Windows Qwen3.8 27B runner handled the speech.

The desktop path lost the wake phrase before the interruption check. Two
component tests failed before the change, including one where the answer
finished between the wake and the question. Assistant now preserves the
target at detection and sends one wake hint on the overlap preview.
We discarded early browser runs that lacked a registered Ollama provider.
The control below used the corrected fixture and stripped only the hint
from the request on the way to the server.

| Input during playback | Server decision | Browser result |
| --- | --- | --- |
| “Hey Jarvis” then “What is six times seven?” with hint withheld | Ignore | Briefing continued |
| Same clips with hint delivered | Request | One audio submission, answer 42, then listening |
| “Hey Jarvis” then “Sarah, can you stop the timer?” | Ignore | Briefing continued |
| Same math question after the aside, without another wake | Ignore | Briefing continued |
| “Can you pause the explanation for a moment?” | Quiet | Playback stopped and listening resumed |

At 1280 × 900 the server decoded the question identically with and without
the cue. The browser received complete 22,050 Hz PCM. Whisper transcribed
the 824 ms reply as “42”. At 412 × 850 the original briefing ended before
the pause decision. We repeated the entire sequence with an extended
briefing. Both ignored clips left playback running, the pause stopped
three scheduled audio buffers and no recording entered the chat.

The targeted suites passed 94 frontend tests, TypeScript checking and 85
backend tests. Both pages displayed Assistant without an error overlay.
The login screen logged an HTTP 400 for its decorative WebP and a mobile
image sizing warning. Voice interaction completed on both viewports.
The simulated input does not measure microphone pickup, room echo or
audibility from speakers. The smaller viewport ran in desktop Chromium.

Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\assistant-wake-20261221`
includes `control.json`, `desktop.json`, `desktop.wav`, `desktop-audio.log`,
`mobile-extended.json`, `requests.log`, `wake-trace.log`, `after-vit.log`,
`typecheck.log` and screenshots. Backend results are in the adjacent
`speech-queue-20261221/assistant-python.log`.

### Choosing by spoken order after a missing program (2026-12-21)

In a disposable Linux backend, a paired synthetic speaker asked whether
`ledger` was installed and where to meet if the assistant needed to read a
travel plan instead. Local `qwen3.8:27b` made every decision at temperature
zero with 12,288 tokens of context. The trial used Whisper small.en, Jarvis
Piper and the real approval and command paths. The synthetic reviewer
allowed a lookup, a listing and one read of the selected plan.

The original assistant chose the correct files in both reversed trials.
It named Monday and Friday twice in each question. A version that asked
for filenames produced “MondayTravelPlan.txt” in the decoded audio, so
the trial stopped before either choice. The retained version uses the
existing per-request guidance after a reviewed listing. It asks the model
to distinguish choices once in plain speech. It adds no tool, access or
permanent conversation text. The model chooses the labels and command.

When Friday appeared first on disk and the speaker requested Monday first,
the assistant said “one for Monday and one for Friday” once. “The first
one” led to `monday-travel-plan.txt` and Garden Room. “The second one”
led to `friday-travel-plan.txt` and Maple Hall. Both locations matched
the command output, saved answer and decoded reply. The two questions
used 39 output tokens each, down from 57 and 59. First reply audio after
the choice took 4.58 and 4.48 seconds with immediate reviews.

The evaluator compares every proposed terminal command with receipts
before the owner chooses and after the read. It rejects conflicting orders
before a choice. An identical repeated pair can establish which file the
model selects but still fails the question. Separate controls rejected
eight missing or ambiguous orders and 36 invalid reads, including both
files together, a wildcard, a chained read and a read before selection.

| Layout | Listed first | Spoken first | “First” receipt | “Second” receipt |
| --- | --- | --- | --- | --- |
| Day at end of filename | Friday | Friday | Maple Hall | Garden Room |
| Numbered, with unrelated files | Monday | Monday | Garden Room | Maple Hall |
| Day at start, with unrelated files | Friday | Monday | Garden Room | Maple Hall |

All six final trials ignored the assistant's replayed question and
“Sarah, can you take the Monday one?” without adding history. The paired
speaker's choice included playback mixed at 8% amplitude. Retrying the
recording returned the same review every time. The single lunch plan
yielded apple pie. Two picnic plans led to a question and no read.

| Six travel trials | Correct reads | Questions with each day once | Calls | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Prior guidance | 6 | 4 | 45 | 62,408 | 1,153 |
| Per-request guidance | 6 | 6 | 42 | 60,900 | 1,019 |

Totals include overlap decisions. Three fewer calls contributed to the
observed savings. These are single runs per layout and choice with varying
temporary paths. Decoding sometimes rendered “plan is” as “planners.”
The test checks the location. Natural speech, room echo, uninterrupted
physical playback and human comprehension need separate trials.

Repeat with the [paired recovery commands](../evals/README.md#recover-after-a-missing-program-in-paired-voice).
Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\spoken-file-order-20261221`
includes `plain.log`, `numbers.log`, `repeat.log` (baseline), `newrev.log`
(filename attempt), `newclassic.log`, `newnumbers.log`, `plainvoice.log`
(retained change), `check.log` and `final-tests.log`.

### Human speech and longer replies (2026-12-21)

We replayed recordings from 24 distinct speaker IDs in Pete Warden's
[Speech Commands v0.02 test set](https://www.tensorflow.org/datasets/catalog/speech_commands)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Each person contributed
one “Stop” and one unrelated word. We sent the same samples to the owner preview
and paired WebSocket in a disposable Linux backend. Both used Whisper small.en
and a completed train briefing. For the second condition we added a saved Jarvis
Piper reply at 8% amplitude to each original clip, without normalizing the speaker.
Local Ollama ran `qwen3.8:27b` with 12,288 tokens of context.

| Condition | Stop quieted playback on both routes | Other words interrupted playback | Other words with two verified ignore decisions |
| --- | ---: | ---: | ---: |
| Original recordings | 24/24 | 0/24 | 23/24 |
| With residual playback | 20/24 | 0/24 | 24/24 |

These are server decisions for completed replies. We checked that all 96 pairs
left conversation history unchanged. Echo matches and actual model decisions
count toward the last column. An early run experienced a CUDA failure. The
fallback returned ignore even without the model, so we excluded that run and
instrumented both paths. We logged transcripts only for these public test clips.

The clean “Go” from speaker `3659fc1c` produced no transcript. Desktop preview
returned 204. Paired commit originally sent a recording error to the companion.
It now rechecks authorization and returns ignore on a silent overlap. The test
still counts this as a missing decision on desktop. Normal recordings without
speech and other recognition errors retain their existing handling.

With playback, both recognizers missed Stop for `26b28ea7`, `27c30960`,
`2aa787cf` and `3659fc1c`. Three clips yielded fragments of the train briefing.
The fourth yielded “That's it.” All four clean versions worked. A speaker's
intent in conversation, physical echo, time to audible silence and cancellation
of active work require separate tests.

Previously “Off” alone quieted the train briefing on both routes. Clarifying
what counts as a pause fixed that false interruption. A separate single-word
instruction made “Top” and “Shop” quiet the reply, so we discarded it.
The previous 600-character excerpt also omitted a final route question.
Both “the second one” and “the hotel, please” were ignored. The judge now
receives the opening and the end within the same character limit. Echo matching
still uses the whole reply. All 59 final text decisions passed, including an
unlisted third option, a choice addressed to Sarah and a direction that is
valid only when offered. The backend suites passed 171 tests.

[Repeat the human speech trial](../evals/README.md#replay-human-speech-during-a-reply)
with groups 0 and 1. Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\human-stop-20261221`
includes `Jarvis0.wav`, `Main0.wav`, `baseline.log`, `single.log`, `context.log`,
`clean.log`, `finalclean0.log`, `finalclean1.log`, `ambient1.log`, `finalmix0.log`,
`finalmix1.log` and `verified.log`. Use `ambient1.log` for the second clean group
after the silent-overlap fix.

### Using the streamed reply to reduce echo (2026-12-21)

We repeated the [human speech trial](../evals/README.md#replay-human-speech-during-a-reply)
with three groups of twelve speakers. For each mixed clip the paired test device
requested the saved briefing through the actual speech endpoint. The evaluator
checked the completion marker and compared the PCM to the fixed Jarvis Piper
fixture. The speaker recordings, playback level (8%), local Whisper small.en
and Ollama 27B were the same with and without the reference.

| Stop label, both routes returned quiet | Without reference | With reference and short retry |
| --- | ---: | ---: |
| Group 0 | 12/12 | 12/12 |
| Group 1 | 8/12 | 12/12 |
| New group 2 | 10/12 | 11/12 |

All 72 paired trials left history unchanged. Zero of the 36 unrelated words
interrupted playback. Both routes returned verified ignore decisions for 35.
For the quiet “Go” from group 1 the desktop returned no transcript and the
companion ignored it. This remains a failed control under the strict scoring rule.
These are routing decisions against prerecorded audio, not measurements of time
to silence on a real speaker. Some runs shared CPU time with other tests.

Agency estimates delay from the outgoing reply using phase-weighted cross-correlation.
It subtracts a scaled copy only after at least six 20 ms frames strongly match at a
consistent level. The original recording and its retry identity stay intact.
The [reply reference](frontend-api.md) is temporary, scoped by conversation and
message, and populated only after each output chunk passes authorization.
Unmatched input follows the existing path. Tests cover both delay directions,
inverted polarity, unrelated input, replacement, expiry, size limits and revocation
between chunks.

The four previously missed Stops worked with subtraction alone. In group 2
the two remaining misses also produced no transcript on clean audio.
After a matched subtraction, a short clip with enough residual energy but
no transcript gets one alignment retry with 16 ms of silence at the start.
This recovered `475b61f1` on both routes without reducing the speech detection
threshold. The remaining clip, `3df9a3d4`, sounds like a brief thump. It stays
in the denominator under the published Stop label.

The first filter also applied to longer recordings. It lost “Hey” in a 3.37 s
directed request from the alternate synthetic speaker. We limited subtraction
to two seconds, leaving longer calls on the previous path. The human clips were
one second. Group 0 passed before the alignment retry was introduced. Groups
1 and 2 were repeated with it. Each synthetic voice passed all 21 desktop
interruption checks, including side speech, similar words and commands addressed
to someone else. Each of the 18 paired non-request checks per voice left the
conversation untouched. A separate pair of live travel choices selected the
right files with reversed order and spoke the two verified pickup locations.

The longer follow-up is scored separately. The alternate voice opened one turn
after the cutoff change, but “tomato soup” became “to madele soup” in the saved
request and answer. A separate replay without the reference also failed exact
wording. In an isolated retry with the reference the alternate request was
ignored. The ordinary voice completed the isolated retry with the correct
request, answer and audio. Both longer recordings bypass subtraction. Keep
the alternate speaker as an open recognition and routing case. The backend
suites passed 178 tests.

Local evidence lives in `%LOCALAPPDATA%\OpenAgency\voice\reference-echo-20261221`.
See `before2.log`, `after0.log`, `after1.log`, `after2.log`, `probe.log`, `vad.log`,
`retry1.log`, `retry2.log`, `side.log`, `alternate.log`, `alternatefinal.log`,
`rawalt.log`, `refalt.log`, `refus.log`, `travel.log` and `final-tests.log`. Group 0 and 1 baselines and
the WAVs are in the adjacent `human-stop-20261221` directory.

## Longer requests and side conversations, 2026-12-21

The [directed trial](../evals/README.md#check-speech-during-a-reply) used local
`qwen3.8:27b`, a 12,288-token context, Whisper small.en, Jarvis Piper and two
eSpeak NG voices. Each request used a fresh conversation with the same train
reply. The test checked streamed PCM against the reference and mixed playback at
8% into the input. The alternate voice varied across early runs. Enabling
`-D` fixed the generator seed. All six microphone PCM hashes matched between
the baseline, revised run and repeat with asides.

| Voice and target | Initial address | Decision | Baseline | Saved request after retry or first pass | Saved answer and decoded speech |
| --- | --- | --- | --- | --- | --- |
| en-us, tomato soup | Hey Jarvis | Request | Correct after retry | tomato soup | Both correct |
| en-us, sunflower market | Hey Jarvis | Request | Correct | sunflower market | Both correct |
| en-us, recent meeting | Hey Jarvis | Request | Correct | recent meeting | Both correct |
| en-us+f3, tomato soup | Hey Jarvis | Request | “to madele soup” saved, “madele soup” answered | tomato soup | Both correct |
| en-us+f3, sunflower market | Jarvis | Request | Correct target | sunflower market, omitted “Hey” | Both correct |
| en-us+f3, recent meeting | Jarvis | Ignore | Heard “recent reading” | No message | No reply |

Correct target, saved answer and spoken output improved from 4/6 to 5/6.
Four revised requests matched the whole sentence after normalizing case and
punctuation. Each accepted clip created one user message. The alternate speaker
still failed the suite. The ignored request left history unchanged.

In the repeat, each request followed an aside. The speaker asked Sarah to say
the same words, described asking Jarvis to stop reading earlier or asked Tom to
stop reading and pass the newspaper. Both desktop preview and paired commit
ignored all six asides. None produced a new message. The five successful
answers and one miss repeated.

We rejected changing the first pass for all longer clips. The slowed,
echo-reduced version turned the ordinary voice's “meeting” into “reading”.
Only an already accepted, low-confidence directed request can use the new
copy for its existing single retry. A matched reply allows subtraction and
90% playback speed on clips over two seconds through eight seconds. The two
retries took 1.32 and 1.49 seconds in the comparison. No extra model decision
or change to interruption rules was needed. Backend tests passed 180/180 and
browser companion playback tests passed 22/22. Physical speaker timing,
reflections and human conversation still need device trials.

Local logs are under `%LOCALAPPDATA%\OpenAgency\voice\long-echo-20261221`.
Compare `fixedbeforeen-us*.log`, `fixedafteren-us*.log` and `controlsen-us*.log`.
The first-pass experiment is in `verify.log` and the backend suite in `tests.log`.

## Recovering a missed address, 2026-12-21

The [paired trial](../evals/README.md#check-speech-during-a-reply) now checks
desktop preview before submitting each directed request. A fourth request
asks for “recent reading”, changing just one word from the earlier miss.
Each has a separate aside. The local runner was `qwen3.8:27b` with a
12,288-token context and the playback was the same verified Jarvis Piper
train reply at 8% amplitude. All eight directed input hashes matched the
runs without the secondary recognizer.

| eSpeak NG voice | Correct paired answers without second model | Desktop requests after change | Saved request, answer and spoken target correct | Asides ignored on both paths |
| --- | ---: | ---: | ---: | ---: |
| en-us | 4/4 | 4/4 | 4/4 | 4/4 |
| en-us+f3 | 2/4 | 4/4 | 4/4 | 4/4 |

All eight final transcripts matched the full request after case and
punctuation normalization. Each created one user message. All eight asides
left only the original reply in history. The earlier paired score requires
the target words, answer and spoken output. It did not include desktop
preview. The final trial also requires the desktop decision.

Whisper small.en and base.en both heard the alternate voice's “meeting”
as “reading”. Large-v3-turbo distinguished the two on the original recording
but lost the distinction on an echo-filtered copy. The desktop's greedy
preview also split the utterance into two segments, losing the single
confidence score. Completed overlaps over two seconds through eight seconds
now use the paired beam search. Live drafts and short commands keep their
existing decoding.

The [secondary recognizer](voice.md#recovering-a-missed-wake-phrase) checked
three alternate-voice requests starting with “Jarvis” and recovered “Hey”
in each. A candidate has to agree on the name, request opening and length,
with at most one closely matching word difference in a long request. The
corrected request still needs a resident local intent decision. Speech that
lacks the name cannot take this path. The second model has its own slot
and cannot queue a short Stop behind its load. The three paired recognitions
took 5.40–5.63 seconds and the desktop decisions took 6.02–6.22 seconds.
Other desktop decisions on the directed requests took 1.77–2.00 seconds.
These measurements exclude capture silence and physical speaker latency.

During an overlapping run the Ollama CUDA process exited with an illegal
instruction. One synthetic trial returned a model failure message and one
dictation request was ignored. The GPU runner reloaded. The table uses
separate GPU trials and does not establish reliability during concurrent
inference. The backend and setup suites passed 188 tests. All 22 browser
companion playback tests passed. Both the restarted backend and the voice
relay reported healthy.

The wider playback regression passed 42/42 desktop decisions across two
voices, including commands addressed to another person and requests to pause.
All 36 corresponding non-request commits returned the expected decision and
left history unchanged. Both final directed requests produced the expected
spoken words. See `fullen-us.log` and `fullen-us+f3.log` in the directory below.

### Human dictation during playback

The [dictation trial](../evals/README.md#check-speech-during-a-reply) used three
speakers from [LibriSpeech dev-clean](https://www.openslr.org/12/). Each read
excerpt was mixed with the train reply and sent alone, then after a synthetic
request to repeat the words. The first test checks whether ordinary narration
cuts the assistant off. The second checks human dictation with a synthetic
address. The speakers did not record a natural conversation with Agency.

All three asides were ignored by both routes and left history unchanged.
All three requests were accepted on both routes. The dictated words and the
saved answer matched the dataset labels in every case. Two accepted requests
lost the opening “Hey”. Only one of three spoken answers passed the strict
small.en readback test. A second decoder checked the same PCM without hints.

| LibriSpeech clip | Primary readback | Secondary readback |
| --- | --- | --- |
| 1988-147956-0025 | Exact | Heard “Ida” for “eager” |
| 6295-244435-0027 | Heard “while for” for “after” | Exact |
| 1919-142785-0029 | Heard “Lamb and” for “lemon” and “a” for “at” | Also heard “a” for “at” |

Increasing Piper length scale from 1.0 to 1.1 and 1.2 did not fix either
primary mismatch. The speaking rate stays unchanged. Neither decoder is a
substitute for a listener checking the pronunciation. Keep both failed
examples in the next trial.

For a listening check, we rendered five saved answers again, verified identical
samples from the PCM and WAV paths, and combined them with 750 ms pauses.
The local file `readback/jarvis-playback-check.wav` starts with “recent meeting”
and “recent reading”, then plays the three replies in table order. The first
two are distinct. The transition between “added” and “at” sounds blurred in
the last reply. This checks rendered sound before room or device effects.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\address-replay-20261221`.
See `variants.log`, `other.log`, `preview.log`, `matcheden-us*.log`,
`turboAlt.log`, `finalen-us.log`, `isolatedAlt.log`, `isolatedHuman.log`,
`pacing.log` and `suite.log`. The interrupted GPU trials are `finalen-us+f3.log`
and `turboHuman.log`.

## Desktop interruptions through upload, 2026-12-21

The desktop preview once returned only a decision. A subsequent upload could
decode the same audio differently and lose the distinction between “meeting”
and “reading”. The [desktop trial](../evals/README.md#check-speech-during-a-reply)
now sends the preview's ID and identical audio through the multipart route.
An in-memory entry can be used once for 30 seconds. The normal message replay
check still handles retries. Separate tests checked changed audio, another
conversation, expiry, duplicate delivery and the absence of IDs for ignored
speech, quiet and Stop.

With Whisper small.en, large-v3-turbo, local Qwen3.8 27B and Jarvis Piper,
all eight synthetic requests reused the preview and saved one exact request
each after case and punctuation normalization. All eight saved answers and
spoken targets matched. Both preview and paired input ignored the eight
asides and left the original message alone. The alternate voice's “tomato
soup” needed the existing focused dictation retry after acceptance.

| Voice | Decisions on four requests in seconds, in trial order |
| --- | --- |
| en-us | 1.81, 1.85, 1.81, 1.87 |
| en-us+f3 | 1.69, 5.22, 5.59, 5.58 |

These are server preview measurements. Recognition still takes several
seconds when a second model has to verify the address. Testing several CPU
thread counts under changing load gave no consistent basis for a new default.
The trial uses a synchronous reply after upload. It cannot measure what
a listener hears over a real microphone and speaker.

## Recovering an interrupted local runner, 2026-12-21

During the earlier GPU failure a disposable automatic profile tried
`qwen3:30b`, which was absent. The everyday manual profile already specifies
`qwen3.5:9b`. No saved profile was changed. The [automatic trial](../evals/README.md#check-speech-during-a-reply)
injected a timeout before the first reply, after an aside to Sarah and a
request to Jarvis. Local discovery selected the installed 9B model. The
15-second test timeout expired on the first run. With the deployed 180-second
limit the same backup took 15.97 seconds, including 15.06 seconds to load.
Only the model name changed in the request. The single saved answer and
spoken reply both said “tomato soup”.

The following runs reproduced the everyday manual profile in disposable
conversations. Times start at voice submission and end at server audio.

| Case | Acknowledgment | First review | Final answer |
| --- | ---: | ---: | ---: |
| Short request, injected primary failure | 1.87 s | — | 16.49 s |
| Reviewed request, injected primary failure during background work | 2.92 s | 16.43 s | 18.14 s |
| Reviewed request, real 9B CUDA error and injected summary failure | 3.23 s | 59.09 s | 60.65 s |

Both reviewed turns ran `which picnic` and `cat menu` exactly once in a
temporary workspace. Both spoke the correct lunch. Managed generation yielded
once, generated no chunks during the voice dispatches and finished once. In
the slow run the Ollama log shows an illegal instruction and HTTP 500 at
05:14:35 local time. A retry spent 41.50 seconds loading. The later injected
summary failure retried with the same command receipts. Recovery did not
resolve the underlying GPU fault.

Local evidence for both sections is in
`%LOCALAPPDATA%\OpenAgency\voice\auto-runner-20261221`. See `deskUS.log`,
`deskAlt.log`, `cpu.log`, `auto.log`, `autoCompose.log`, `dailySimple.log`,
`dailyManagedAfter.log`, `afterRead.log`, `frontend.log`, `typecheck.log`,
`browser.log` and `finalSuite.log`.

## Listening during a second recognition pass, 2026-12-21

This [two-input trial](../evals/README.md#replay-human-speech-during-a-reply)
uses a disposable chat, local Qwen3.8 27B, an actual streamed train reply
and its PCM mixed into the microphone clips at 8%. The first desktop preview
has the alternate voice asking for “recent meeting”. Once large-v3-turbo
begins checking the wake phrase, a second preview sends a human Stop or a
different word from the same speaker. Each pair starts with fresh playback.
The test checks the order of completion directly. The two stopwatches start
at different times.

We first tried reducing the encoder's 30-second padded input. With 8, 10,
12, 16 and 20 seconds, “recent meeting” became “recent reading” even though
all audio samples fit. Disabling timestamps did not fix it. The deployed
recognizer retains the complete window and its existing acceptance checks.

On this 24-logical-CPU Windows laptop the standalone second pass averaged
3.39, 2.70 and 2.56 seconds with four, eight and twelve CPU threads. Each
setting ran the same three recordings twice. All 18 transcripts agreed.
We then measured the two simultaneous previews with three human speakers
from Speech Commands group 0. The numbers below are means in seconds.

| Secondary threads | Longer request, six clips | Stop, three clips | Other words, three clips |
| ---: | ---: | ---: | ---: |
| 4 | 5.55 | 1.26 | 1.91 |
| 8 | 5.15 | 1.52 | 2.03 |
| 12 | 5.35 | 1.61 | 2.26 |

Eight threads gave the quickest long request under load. A simultaneous
Stop took about 270 ms longer than with four threads. All nine Stop
decisions arrived before the second recognition pass ended. None required
a model judgment. The unrelated words received explicit ignore decisions
from Ollama. The longer requests were recognized and neither preview wrote
to the conversation. These measurements cover server decisions with two
input streams. They exclude microphone silence detection, actual playback
cutoff and Bluetooth latency.

The final setting caps the secondary recognizer at eight threads on larger
hosts and keeps a single worker for its one-at-a-time check. We reran the
same six previews with three different speakers from group 3. All passed.
The three Stop clips took 1.38–1.51 seconds. All six second previews completed
while the secondary recognizer was still decoding. The short controls here
are individual recorded words. They cannot establish how well Agency infers
intent in a real room.

On the separate desktop upload trial all four audio hashes matched the
[earlier run](#desktop-interruptions-through-upload-2026-12-21). Each request
created one exact user turn after normalization. All four answers and spoken
targets matched. All four asides left history unchanged.

| Requested words | Earlier preview | Final preview |
| --- | ---: | ---: |
| tomato soup | 1.69 s | 1.70 s |
| sunflower market | 5.22 s | 4.58 s |
| recent meeting | 5.59 s | 4.69 s |
| recent reading | 5.58 s | 4.69 s |

These are single matched runs. The first request did not need the second
recognizer. The remaining three saved 0.64–0.90 seconds each on this host.
The paired socket also passed the same four requests and four asides. All
four input hashes matched `address-replay-20261221/isolatedAlt.log`. For
the three recovered addresses, recognition took 4.18–4.31 seconds compared
with 5.40–5.63 seconds in that earlier session. This excludes the local
intent decision. The final paired trial ran alongside the backend tests
limited to one CPU. The timing comparison spans sessions with different
loads, so the change in time cannot be attributed solely to thread count.
All 219 backend checks and 24 browser companion and camera tests passed.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\overlap-speed-20261221`.
See `trim.log`, `no_time.log`, `threads.log`, `concurrent4.log`,
`concurrent8.log`, `concurrent.log`, `finalGroup.log`, `finalDesk.log`,
`finalPair.log`, `suite.log` and `browser.log`.

## Selecting a plan during file playback, 2026-12-21

The first WAV trial lost an intentional answer. With Piper's question still
audible, the alternate eSpeak voice saying “The first one, please” reached
the model as “The first one's clean.” The model ignored it and opened no file.
The streaming path kept a short echo reference, but the file path lacked one.
On two fixed microphone mixes, reducing the matched playback recovered the
exact choice both times. The spoken control “The first one's clean” remained
a statement. This comparison used identical inputs before and after filtering.
The live runs below generated their own questions.

With the WAV reference in place, local `qwen3.8:27b` checked for the missing
ledger executable in a disposable Bash environment, listed the folder and
asked which plan to read. Each of these runs ignored echo, an aside, a
similar statement, a choice addressed to Sarah and an out-of-range ordinal.
Each recovered the exact choice and reused the review on a recording retry.

| Playback | First day spoken | Answer | Only file read | Choice to first reply audio |
| --- | --- | --- | --- | ---: |
| WAV | Friday | First | `travel-plan-friday.txt` | 4.943 s |
| Streamed PCM | Friday | First | `travel-plan-friday.txt` | 5.163 s |
| WAV | Monday | Second | `friday-travel-plan.txt` | 5.246 s |

The last run reversed directory order. All three terminal receipts contained
`Pickup: Maple Hall`. Independent transcription of the synthesized reply
recovered the destination but heard “Friday planners” for “Friday plan is.”
Times include a simulated retry and immediate fixture approvals. These are
synthetic microphone mixes at 8% playback amplitude. Human listening, room
acoustics and phone or glasses playback still need verification.

Adding two controls exposed a separate issue. Both playback formats ignored
“Sarah, Friday, please” but accepted “The private one, please” when only
Friday and Monday had been offered. The fixture stopped before any file
read. The 9B run checked the executable and stalled before listing the folder.
These failed runs are separate from the three five-control runs above.

On 71 text cases the local 27B model passed all 71 and 9B passed 60 with
11 false interruptions. Both used 63 calls and 16,643 input tokens. A 9B
structured decision experiment reduced errors to five but missed mute and
two genuine choices. Total decision time rose from 12.95 to 37.37 seconds.
The expanded 81-case set includes both live questions and reproduces the
two 27B false interruptions even without microphone input.

See the [replay commands](../evals/README.md) and local evidence in
`%LOCALAPPDATA%\OpenAgency\voice\voice-choice-20261221`. The recordings
were evaluated in `short.log`, the task runs in `wavBefore.log`,
`wavAfter.log`, `pcmAfter.log`, `reverse.log`, `final9.log`, `final27.log`
and `finalPcm.log`. See `base27.log`, `base9.log`, `structured9.log` and
`live27.log` for the decision comparisons.

### Checking four wordings of the same question

Changing “Which one should I read?” to “Which one should I use?” affected
the interruption decision. We kept four questions from live runs and tested
nine utterances against each. The original judge made four false interruptions
on 27B, all for the unlisted “private” choice. Distinguishing named options
from ordinals in the response schema reduced this to one error, but admitted
“The first one's clean” as a choice. A streamed task with this experimental
schema passed all seven controls and the file task while a WAV run failed on
the statement. The different questions preclude attributing this to transport.

Showing the judge words shared by the question and utterance passed 36/36
on 27B. On the full 107 text cases, that experiment passed 107 on 27B but
only 76 on 9B. It introduced three missed “second one” answers alongside
28 false interruptions. Neither experiment is enabled. The shared judge
retains its original three possible decisions and the same prompt cost.

A separate 9B run treated the entire spoken question as a selection.
Piper said “dash” and “text file” while recognition returned hyphens and
“text file.” The echo check now tries the same separator expansion as Piper
and requires an exact word sequence for that comparison. The saved 9B echo
matched. Four controls including a correction and a named Stop stayed out
of the echo filter. Another 9B run offered both days but asked “Are you
referring to one of these?” The trial's choice detector did not recognize
that wording, so it did not exercise the selection.

The same local evidence directory contains `matrixorig.log`, `matrixplain.log`,
`matrixshared.log`, `replay27.log`, `replayPcm.log`, `grounded27.log`,
`grounded9.log`, `replay9.log`, `check9.log` and `echo9.log`.

With the original judge restored, the 27B WAV and PCM reruns each ignored
the first six controls, including both choices addressed to Sarah. Both
admitted the unlisted “private” option and stopped before a read. This
remains an open acceptance case. The final regression suites passed 225
backend checks and 25 browser companion and camera checks. See `echo27.log`,
`echoPcm.log`, `verified.log` and `browserFinal.log`.

## Correcting a delegated workflow during playback, 2026-12-21

We used [the paired delegation trial](../evals/README.md#correct-a-delegated-workflow-during-review)
with local Ollama, Piper, Faster Whisper and a disposable owner. Two protected
workflows delegated to a snapshot of the Main Agent with only the terminal
grant. The main conversation used the repository's normal instructions.
The synthetic companion sent microphone audio over the live WebSocket.
The test owner reviewed the exact launch and file requests separately.

The device's wake hint initially caused the spoken review itself to silence
playback. The review uses the originating user message, so the old echo check
had no assistant text to match. Agency now holds the authorized spoken cue
with its temporary audio reference. An exact replay stops before the model
decision. The cue and audio expire together.

After the echo fix, recognition returned “run for lunch. Check workflow
instead.” The model proposed Dinner Check again with an invented meal input.
The fixture refused the proposal. With the same transcription, matching
the complete visible title across punctuation gave the model the correct
Lunch Check ID. This hint requires a unique visible match. The original
transcript, launch recovery rules and approval requirements stay intact.

| First request | Review playback | Corrected request | Only file read | Saved and spoken place |
| --- | --- | --- | --- | --- |
| Lunch Check | WAV, spoken wake phrase | Dinner Check | `dinner` | Maple Hall |
| Dinner Check | Streamed PCM, device wake hint | Lunch Check | `lunch` | River Park |

Both 27B runs ignored review echo and “Stop, Sarah, that is my chair.”
Pausing left the child review pending. A paired device approval attempt got
403. The correction cancelled the parent, child and command review. Asking
to replay the closed review got 409, and the former command no longer had a
pending approval (404). Retrying the correction returned the same new turn
and launch review. Only the replacement child executed a command. The
parent preserved both the verified place and its absolute source path.

Whisper originally heard “Work for a lunch check” at the start of the
completion. Playing that audio back to Agency falsely requested quiet.
Moving “workflow” after the name in the spoken announcement preserved the
saved receipt and made all three test names intelligible to the recognizer.
The two live trials recovered the workflow name and location. Replaying the
result produced `ignore`, and “Stop” over that result produced `quiet`.
Neither added a turn. These were synthetic signals with 8% playback mixed
into speech. Actual device playback, timing and human listening remain open.

Evidence under `%LOCALAPPDATA%\OpenAgency\voice\voice-delegation-correction-20261221`
includes `beforeWake.log`, `afterWake.log`, `hintWake.log`, `resultBefore.log`,
`render.log`, `resultDinner.log` and `resultLunch.log`.

Both directions passed twice more on `qwen3.8:27b`. The last pair checked
the shell, exact command, zero exit code and stdout in the terminal receipt.
An earlier 9B run exposed a fixture error. The test refused explicit
`auto` mode even though the container resolves it to Bash, the same as
an omitted mode. The revised fixture verifies the resolved shell. On the
next 9B run the device wake hint and “Stop, Sarah, that is my chair”
produced `quiet` instead of `ignore`. No new user message appeared.
That run stopped before the corrected launch and remains a failure.

See `repeatLunch.log`, `repeatDinner.log`, `verifyFile.log`, `verify27.log`,
`small.log` and `verify9.log`. The regression runs passed 305 backend tests
and 25 browser and camera checks (`verified.log`, `browser.log`). After
the idle backend restart, the backend and companion relay were healthy
and the health endpoint, companion script and frontend returned HTTP 200.

## Deciding when to interrupt after a device wake, 2026-12-21

Evidence is in `%LOCALAPPDATA%\OpenAgency\voice\voice-address-20261221`.
These tests use disposable conversations and the host's local Ollama.
They exercise the paired protocol with synthesized speech mixed with playback.
The device wake hint is simulated. Room acoustics and the owner's microphone
still need a separate check.

On 9B the original judge silenced a review when it heard “Stop. Sarah.
That's in my chair.” Once the judge ignored that aside, the same trial
exposed a separate problem. The replacement was transcribed as “run for
lunch. Check workflow instead.” The model reported a queued workflow
without a new approval. See `baseline.log`, `trial9.log` and `repair9.log`.

A spoken replacement with a unique visible workflow hint now goes through
the launch receipt check even when transcription split the title. A missing
receipt allows one model retry with the original question and the same
catalog hint. Exact recovery and approval requirements still apply. One
early retry returned an explicit failure. In `again9.log` the first draft
claimed a launch, then Ollama issued the missing capability call. The new
review belonged to the replacement turn.

Both `paired9.log` and `paired27.log` passed six mixed-audio checks.
Without the wake hint the unrelated question left the train answer alone.
Three asides with the hint did the same. A pause silenced playback. Only
the final question with the hint created a turn. The transcribed spoken
answers both gave 42.

The paired workflow check on 27B (`daily27.log`, repeated in `verify27.log`) ignored its own review and
the aside, then went quiet on request. The correction cancelled both old
runs. The expired prompt returned 409 and the late approval returned 404.
The replacement obtained its own reviews, made one Bash read and returned
the file path and River Park. The spoken answer included River Park.
Stop during that answer left the completed workflow intact.

The 9B correction remains intermittent. Two instrumented runs completed
(`trace9.log`, `again9.log`). Both subsequent runs ignored Sarah and
accepted the pause. In `daily9.log` the new command reached review but
the parent did not return a result within 120 seconds after approval.
In `repeat9.log` the model failed to request the launch and Agency reported
the failure. The driver now fails immediately on a second command review
and records parent, child and receipt state on timeout.

### Interruption decisions with the device hint

Run `voice_overlap.py --after-wake` with the local URL and model. The 48
English transcripts are each tested during a review and during an answer.
The original review had empty reply text. The revised review supplies
only “Workflow approval requested.” The local judge sees no review
details. These are development cases, including examples used to select
the change. They do not estimate a real household error rate.

| Local model | False interruptions before → after, out of 46 | Correct intentional interruptions before → after, out of 50 |
| --- | --- | --- |
| qwen3.8:27b | 12 → 2 | 50 → 50 |
| qwen3.5:9b | 46 → 7 | 50 → 48 |

The daily 27B model still treated “Stop, Sam, please read that again”
as a correction and “Stop. The bus is here” as a pause during an ordinary
answer. The 9B model missed the Tokyo time question in both contexts.
Each model used 92 local calls for 96 decisions, with four direct Stops.
Prompt tokens went from 17,212 to 17,396 per model, four additional tokens
per judged review. See `base27.log`, `base9.log`, `extraBase9.log`,
`final27.log` and `final9.log`. An earlier concurrent test timed out on
“Mute” (`review27.log`). The isolated repeat had no timeouts.

A shorter variant got all 96 decisions right on 27B but caused 11 false
interruptions on 9B, including six Stop decisions. The selected version
reduced those six to two. See `generic27.log` and `generic9.log`.

Regression checks passed 509 backend tests and 25 browser and camera tests.
After the review context change, 151 focused checks passed. After adding
the draft guard, all 137 Main Agent tests passed including the new streaming
case. These suites overlap (`suite.log`, `browser.log`, `repeatApi.log`,
`mainRepeat.log`).

The idle backend was restarted with the changes. The backend and companion
relay were healthy. The health endpoint, companion script and web frontend
each returned HTTP 200. The daily 27B model remained on the GPU.

## Replacing a stopped workflow without replaying the launch, 2026-12-21

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\voice-receipts-20261221`.
These are synthetic paired WebSocket trials with real local speech recognition,
Ollama, approval checks, terminal reads, Piper audio and a second transcription.

In `current9.log` the 9B model saw the withdrawn instruction, the old launch
tool exchange, an approval and the old queue notice. It claimed the replacement
was queued, then omitted the workflow ID from the capability call. Only the
third generation correctly requested the new launch. All three generations
used 5,889 prompt tokens in total.

In four direct Ollama replays with varied review IDs (`compare2.log`), unchanged
history produced four unsupported queue claims. Removing only the queue notice
produced four calls to the old `run_workflow` tool. Replacing the superseded
controls with a single stop status produced four correct `agency_capability`
calls. No tools were executed in the direct comparison.

The transcript now links the stopped execution to the exact launch approval.
Only its own spoken correction receives the shorter history. The original
request, other actions and completed outputs remain available. Later questions
retain the approval record. Cancellation evidence was present at the next
inference in `scope9a.log` and absent in `scope9b.log`. The transcript test
covers both orders. An additional 9B Windows GPU run (`proof9a.log`) needed
one generation of 1,625 input tokens to request Lunch Check. It completed
with one approved Bash read and spoke River Park. This comparison covers
only the replacement launch. It excludes the child, voice decision and audio.

Windows Ollama 0.40.24 also reported intermittent CUDA errors and fell back
to CPU. Without a resident GPU judge, a named pause initially became a new
request (`compact9.log`). The revised playback control ignored the echo and
aside and paused without changing the pending review (`proof9b.log` and
`named9.log`). Both CPU trials ignored the longer correction. Neither counts
as a completed workflow. A device wake signal by itself cannot cancel a run.

Three consecutive repeats passed using the same 9B weights on the temporary
one-slot Docker Ollama 0.40.16 GPU server. See `isolated9a.log`,
`isolated9b.log` and `isolated9c.log`. Each replacement took one capability
call and 1,495 input tokens on that server. Each old parent and child stayed
cancelled, the stale approval failed, and the new parent returned River Park
and its source from exactly one approved Bash read. The spoken result and
final playback controls passed. The temporary server was removed. Its
token counts and reliability should be evaluated separately from native
Windows Ollama. The focused backend suite passed 408 tests (`units.log`).

Back on the daily Windows 27B model, the same correction used one
capability call with 1,621 input tokens and passed through verified
playback (`daily27.log`). All 25 browser and camera checks passed
(`browser.log`). After the idle restart the backend and relay were
healthy, the health endpoint, companion script and frontend returned
HTTP 200, and 27B was resident on the GPU. A direct check inside the
backend returned `quiet` for the named pause without a model client.

### Hearing the intended recipient after a device wake (2026-12-21)

On Windows, native Ollama served `qwen3.8:27b` on GPU and `qwen3.5:9b`
on CPU with 12,288 tokens of context. The [overlap trial](../evals/README.md)
replayed 48 transcripts twice per model, once during a workflow review and
once during a train announcement. These trials isolate the decision after
transcription. They do not measure microphone performance or identify speakers.
Logs are under `%LOCALAPPDATA%\OpenAgency\voice\voice-cpu-20261221`.

On 27B the original device wake check interrupted playback twice in 46
asides. It treated “Stop, Sam, please read that again” as cancellation and
“Stop. The bus is here” as a request for quiet. It correctly recognized all
50 intended interruptions (`wake27.log`). Two instruction rewrites made
matters worse in early testing on 9B and were discarded.

When a device supplies the wake cue and a Stop has a separate follow-up,
Agency now asks the model to judge that entire follow-up, including the
addressee. An ignored aside leaves both playback and work running. The
original Stop remains available to cancel the right turn if the instruction
is accepted. Standalone Stop and explicitly named commands keep their
existing handling. There is no list of bystander names or second model call.
On 27B the first version passed all 96 decisions (`clause27.log`), yet
missed a longer correction in mixed audio (`reverseFinal27.log`). Keeping
the original words together when joined by “and” or “then” restored that
case. The final 27B run passed all 96 decisions with 17,346 total prompt
tokens, down from 17,396 (`linkedWake27.log`). This is a small saving.

For CPU 9B, combining the 80 unchanged cases in `clause9.log` with a
rerun of all 16 affected linked commands in `linkedWake9.log` gave 90/96.
Three of 46 asides incorrectly quieted playback. These involved a name
at the end of a request and reported speech. None cancelled the task.
Of 50 intended interruptions, a Tokyo time question was ignored twice
and a shop-hours correction quieted the voice without changing the task
once. Keep 27B as the daily model. A successful fallback workflow alone
does not establish equivalent interruption accuracy.

In paired audio the 27B dinner-to-lunch run returned “River Park” but
missed one Stop during the final announcement (`dailyWorkflow27.log`).
The replay and repeat heard “Stop” and quieted playback without another
turn (`replay27.log`, `final27.log`). The linked lunch-to-dinner correction
used 1,620 input tokens, one capability call and one approved Bash read.
The answer spoke “Maple Hall” and quieted on Stop (`linked27.log`).
The earlier intermittent miss still needs testing with room audio.

### Correcting a reviewed workflow on a resident CPU (2026-12-21)

The paired delegation trial injected a single CUDA error at the first
Ollama request. The subsequent retry used the same messages on native
Windows CPU. The local recognizers, tool-free interruption judgments,
workflow reviews, Bash command and Piper audio were real. This tests the
recovery path without inducing a hardware failure. In a direct 9B timing
probe the first cold call took 10.54 seconds, including 8.71 seconds to load.
Warm calls took roughly 1.8 to 1.9 seconds (`native-times.json`). Overlap
decisions therefore only consider models already loaded. A GPU takes
priority, and CPU use must be allowed by the profile.

The original dinner-to-lunch run spoke “River Park” (`recovery9a.log`).
In reverse the primary recognizer heard “dinner, Keck” and 9B announced
a launch with no approval request (`reverse9.log`). A second local
recognizer heard “dinner check” with average log probability improving
from −0.684 to −0.304 (`probe.log`). Presenting both names led 9B to ask
for an ID (`reverseRecheck9.log`). Direct replays in `compare.log` tested
the effect of showing a single consistent transcript.

The optional second hearing runs after Stop closes the old reviews. Only
a closely matching, uniquely visible workflow requiring approval can use
the revised name for that model turn. The original stays in chat. The
file-based reverse run used 1,624 prompt tokens and one capability call,
closed the old parent and child, rejected stale approvals and read the
approved file once. The returned speech transcribed as “The dinner check
workflow completed. Maple Hall.” Echo was ignored and Stop quieted the
announcement (`corrected9.log`). A later run returned a promise to launch
without a receipt (`verified9.log`). The existing verification step now
also catches that form of promise and asks for an actual call.

The final dinner-to-lunch replay exercised this recovery. The first
1,625-token request produced no tool call. The 1,730-token retry produced
one capability call and a new review. The paired device could not approve
it. The former parent and child remained cancelled and the approved run
read one file. The answer spoke “River Park”, ignored its own playback and
quieted on Stop (`final9.log`). The two tool-free decisions took 2,198 and
2,364 ms on CPU, excluding transcription and playback. Recovery cost an
extra model turn. It did not add an extra workflow or command.

The broader backend suite passed 355 tests before the final changes. The
final focused run passed 60 tests (`finalUnits.log`). All 25 browser playback
and camera tests passed (`browser.log`). After an idle restart the backend
and relay were healthy, the frontend, companion script and health endpoint
returned HTTP 200, and the secondary recognizer weights and tokenizer were
present in the backend's default model directory. Physical speaker and
microphone acceptance remains open.

### Distinguishing a named listener from a task subject (2026-12-21)

“Please stop talking for a second, Chris” should leave playback alone.
“What did I say about Chris?” can start a turn. Native Windows 27B
misclassified both phrases during a review and during a train announcement.
The old 96-case transcript set missed this problem. The expanded
[overlap trial](../evals/README.md) adds 16 phrases in both contexts,
giving 62 asides and 66 intended interruptions.

For questions and possible pauses around a name after a device wake, the
model can now identify the listener and the action together. An explicit
different listener takes precedence over a command. Missing or malformed
fields leave the original reply playing. The model never receives tools.
Punctuation only helps select the response format. Both formats evaluate
who is speaking to whom.

Using the extra field everywhere passed 128/128 on 27B, but the 9B CPU
model incorrectly paused on ten asides, and the 27B audio trial misread
“dinner, Keck workflow” as addressing Keck. Four alternative wordings
repeated that last error. The final version keeps the shorter whole-sentence
decision for linked Stop requests and ordinary statements. In the reverse
workflow replay, Agency proposed Dinner Check, read once after approval,
spoke “Maple Hall” and quieted on Stop (`acceptedWorkflow.log`).

In `%LOCALAPPDATA%\OpenAgency\voice\voice-recipient-20261221`, compare
`old27.log` with the preceding trial's `linkedWake27.log` for the baseline.
The final `optimized27.log` passed 128/128, up from 124/128. Four standalone
controls skipped inference. Across 124 model calls, prompt tokens fell
from 23,418 to 20,298. Median elapsed time increased from 374 to 459 ms
and p95 from 420 to 595 ms. These runs shared the host with other tests.
The token figures exclude generated output and transcription. A separate
set written after choosing the listener instructions passed 32/32
(`freshFinal.log`). These scores measure text decisions, not speaker
identification.

On 9B CPU the final run improved from 114/128 to 123/128. The baseline
combines the previous trial's linked-command reruns and unchanged rows
with `old9.log`. The final `optimized9.log` covers all 128 decisions in
one run. Of 62 asides, three quieted playback (down from four) and none
cancelled work. Two of 66 intended interruptions quieted playback
without taking the requested action (down from ten misses or incorrect
actions). Both involved “Stop and” followed by a request for opening
hours. The three asides included a thank-you twice and reported speech
once. All 22 ordinary requests passed. The median model check increased
from 2,079 to 2,673 ms and p95 from 2,431 to 4,061 ms. Prompt tokens
matched 27B. Keep CPU as fallback where permitted.

Both synthetic speakers passed nine paired checks each with Jarvis audio
mixed into the input (`finalMixed.log`, `finalMixedB.log`). Only the final
question created a turn. Both audio replies transcribed as “42”. The
alternate voice's oven question and reported speech were mistranscribed
but still ignored. In the concurrent run the first WebSocket receipt
took 10.78 and 5.55 seconds respectively. The pause request took 2.65
and 2.38 seconds. These include recognition and exclude microphone
endpoint detection, the actual speaker and the owner's network.

After the concurrent tests finished and the CPU model was unloaded,
both paired trials again passed all nine cases (`idleA.log`, `idleB.log`).
With only the daily 27B model resident, the first server decisions took
2,628 and 2,766 ms. The requests to pause took 1,499 and 1,472 ms. Both
final answers said 42. These runs used fresh test processes with the
recognizers loaded before the first clip. The large difference under
load warrants a physical trial while other work is in progress.

The busy preview trial delayed a real aside's model decision until the
server cancelled it. A second microphone's Stop preview returned quiet
in 1,755 ms before the first request expired. The aside returned ignore
at 3,984 ms. The next question returned a fresh recording ID in 2,499 ms
and chat history was unchanged (`busy.log`). No GPU crash was induced.

### Finishing a delegated read after approval (2026-12-21)

One 9B CPU recovery run correctly requested a replacement workflow and
then proposed the same terminal command a second time. The trial stopped
at the additional review (`listenerFallback.log`). It did not approve
another command. The standard multi-round workflow can still propose
another read. This trial did not establish why the model repeated it.

Testing the existing native round limit exposed a separate runtime bug.
A tool call made on the final round normally leaves one tool-free turn
to report the result. After a durable approval wait, a new engine instead
failed with “Max iterations reached” (`redApproval.log`). The restored
engine now allows the same final answer turn. It does not extend the
tool budget. The regression test recreates the engine, verifies no tools
on that turn and counts exactly one completed call.

The [delegation fixture](../evals/README.md) now requires the path and
contents to match one read receipt. The optional `--one-round` run
exercises the last-round case without changing the daily agent settings.
On 27B that run spoke “Maple Hall” and the ordinary multi-round run
spoke “River Park” (`round27.log`, `ordinary27.log`). Both completed
one reviewed read, rejected a late approval and quieted on Stop.

With one injected CUDA error the 9B CPU last-round run also passed
(`round9.log`). The model ignored the aside in 1,896 ms and recognized
the correction in 1,942 ms. The new launch took one capability call
with 1,625 input tokens. The approved task read one file and the spoken
answer named River Park. The paired receipt for Stop during that answer
returned quiet in 924 ms. This demonstrates the configured last-round
path. It does not resolve the ordinary 9B repeat-proposal case above.

All 124 native execution, workflow and runner checks passed
(`nativeRound.log`), as did 115 voice, conversation and recovery checks
(`finalTests.log`) and 25 playback and camera checks (`browser.log`).
These suites overlap. The restarted backend loaded the listener check
and restored final answer logic. Backend and relay were healthy and
the frontend, companion script and health endpoint returned HTTP 200.

### Avoiding repeated reads during spoken delegation (2026-12-21)

Windows native Ollama, 12,288 context, local Whisper and Jarvis Piper.
Evidence is in `%LOCALAPPDATA%/OpenAgency/voice/voice-multiround-20261221`.
These runs use disposable workflow stores, synthetic speech and normal
multi-round workers. The tests approve only the exact fixture command.
They reject any additional review, even if the answer is already correct.

On CPU 9B the first approved read in `control.log` returned River Park,
exit zero, with a matching call ID. The next response named River Park
and proposed the identical command with a new ID. Only one command
executed. A different temporary path passed in `matched.log`. Replaying
the two post-read requests directly against Ollama reproduced the
duplicate on both paths. Removing duplicate receipt fields alone still
produced two proposals. Presenting the complete read in the task's
declared output fields produced none (`variants.log`). Each prompt shrank
by 74 tokens. Both answers still needed formatting. This comparison
measures one inference, not the total cost of the workflow.

On daily GPU 27B the compact receipt alone failed (`daily.log`).
Adding a reconsideration step cost another call and still requested
approval (`dailyFixed.log`). We dropped that approach. Direct 27B
replays with an empty assistant preamble, as in a tool-only call,
returned the correct structured answer on both paths when we retired
the generated tool reminder after success (`gpu3.log`). The resulting
prompts used 1,045 and 1,051 tokens, down from 1,189 and 1,195
with the original receipt and reminder (`gpumode.log`).

The worker keeps the original task instructions, tool access and
approval rules. A fresh read remains possible. Validation checks the
full stored receipt. Failed, incomplete or warning-bearing reads keep
their diagnostics. Explicit upstream outputs travel once in structured
task input. All 127 native execution, child workflow, launch receipt and
runner recovery checks passed (`finalSuite.log`).

On the same 27B path as the duplicate, the first rerun during the
scheduled workload ignored the replacement request (`dailyDone.log`).
We did not capture the recognized words for that correction and cannot
attribute the miss to load. The next run completed one read and spoke
the correct answer, but Whisper heard “Top” for “Stop” and playback
continued (`dailyRepeat.log`). Both runs failed. The current evaluator
records transcripts and decision times during review as well as playback.

The next 27B run (`gpuDone.log`) ignored echo and the command to Sarah,
quieted on the named pause and accepted the replacement in 2,134 ms.
The original parent and child stopped and the old approval was closed.
After a separate launch and command review the child read the new file
once. Its next prompt used 1,042 tokens and proposed no tools. The parent
and spoken answer agreed on River Park. Its own voice caused no turn.
Stop returned quiet in 1,620 ms. Timings run from WebSocket commit to
receipt and exclude capture and physical speaker response.

On 27B the opposite direction passed with a fresh path and file-based
review audio (`gpuFresh.log`). “Stop, Sarah” stayed out of chat. The
replacement took 6,578 ms to acknowledge. One Bash read yielded Maple
Hall. The worker finished with a 1,048-token prompt. Playback echo
was ignored and Stop returned quiet in 996 ms.

The original 9B control path also passed with one injected CUDA failure
and real CPU inference (`cpuDone.log`). The model ignored the aside
in 2,308 ms and classified the correction as a request in 1,992 ms.
After one approved command it used a 1,037-token prompt to answer in
prose and a separate 719-token formatting pass. Both responses proposed
zero commands. The child, parent and spoken answer matched River Park.
Echo was ignored and Stop returned quiet in 1,401 ms. A reverse run
on another temporary path with the earlier compact receipt also passed
(`random9.log`). Passing these examples does not guarantee that an
arbitrary model will never request another read.

After the idle backend restart, the backend and companion relay were
healthy. The health endpoint, web UI and companion script returned
HTTP 200. The daily 27B runner remained on GPU. Room acoustics, real
speaker cut-off and owner acceptance remain open.

### A delayed Stop and a busy Windows runner (2026-12-21)

Local evidence is in `%LOCALAPPDATA%/OpenAgency/voice/voice-brief-20261221`.
The [delegation trial](../evals/README.md#correct-a-delegated-workflow-during-review)
used Piper, Whisper small.en and Qwen3.8 27B. Synthetic microphone
clips included 8% of the outgoing reply.

We replayed identical input with and without the matching outgoing
audio. During “The lunch check workflow completed. River Park” both
desktop and paired recognition changed from “Top” to “Stop” when
echo subtraction had a reference. The control words Top and Shop
never became Stop on any of four playback samples. The command to
Sarah retained the addressee (`sound.log`). This was an acoustic
comparison. It did not measure speaker identification.

The paired trial received the playback echo with a reference at 1,397 ms.
At 5,549 ms the reference was gone, Stop became Top and playback
continued (`delayedBefore.log`). We now allow an utterance that starts
on the last syllable to finish before expiring the outgoing audio.
The same test at 5,544 ms kept the reference, heard Stop and returned
quiet in 914 ms (`delayedAfter.log`). The eight-message limit, 24 seconds
of outgoing samples per message and conversation isolation are unchanged.

For the load comparison the evaluator waited for a real 850-token
generation to start under scheduled priority. Each run heard “Stop and
run for lunch. Check workflow instead.” With the ordinary Windows service
on port 11434, the intent request timed out after 4.98 s and the recording
was ignored after 6,165 ms (`busy.log`). The generation took 7.16 s.

We then used the same Windows Ollama 0.40.24 executable on loopback
port 11439 with two 12,288-token slots. The correction was accepted in
1,673 ms. The scheduled stream yielded after 137 text frames and restarted
to complete once. The child read one file and the parent spoke River Park.
Stop at 5,546 ms returned quiet in 901 ms (`busyParallel.log`).

In the separate [long-generation test](../evals/README.md#check-speech-during-a-reply),
all six original voice streams finished with 1,420 output tokens each
and no restart (`strictParallel.log`). All six results arrived during
generation. The wake phrase alone and the command to Sarah were ignored
in 2,048 and 1,542 ms. Stop and a named pause quieted playback in 981
and 1,629 ms. The desktop preview accepted a correction in 1,626 ms.
The paired request received text in 5,514 ms and complete PCM in
5,599 ms. Local transcription confirmed “tomato soup”.

After the camera handoff (`docs/live-camera-trial.md#two-slot-windows-handoff-on-21-december-2026`, when present)
we closed the temporary server and restored the full-GPU daily runner.
The deployed change allows up to eight seconds for the local judgment
when Agency is busy and the device reports a wake or the speaker addresses
the assistant. It leaves the other deadlines and standalone Stop intact.
No server-wide concurrency setting changed.

The repeat on port 11434 (`busyBounded.log`) accepted the same correction
in 7,338 ms. The scheduled stream finished all 850 tokens without a restart
and the model returned its judgment after 6.06 s. The original parent and
child stopped, the old approval closed and the replacement read exactly
one file. The spoken answer was River Park. Echo stayed out of chat and
Stop at 5,547 ms returned quiet in 1,016 ms. This is still a long wait
for a correction. A longer queue can still miss the deadline.

The daily model also ignored all ten distinct control transcripts from
`sound.log` with and without a device wake, including misheard words
and the asides to Sarah. All 20 checks returned a local model decision
(`controlDecisions.log`). These were text replays in the completed
workflow context. The 173 backend tests and 25 companion and camera
checks passed (`finalSuite.log`, `browser.log`). After restart, the
backend and relay were healthy. The web UI, health endpoint and
companion script returned HTTP 200. Physical speaker latency and
behavior in a room with multiple people remain unverified.

### Acknowledgements during playback (2026-12-21)

If someone says “Thanks, that makes sense”, playback should continue.
“Thanks, can you repeat the last part?” asks for another turn.
“Stop and check if the shop is open” should replace the current task.
“Stop and listen to me, Mark” should leave it alone.

The [overlap trial](../evals/README.md#check-speech-during-a-reply)
replayed 80 transcripts in each of two contexts, a workflow review and
a spoken train announcement. There were 78 asides, 34 Stops, 22 requests
for quiet and 26 other requests. Four standalone controls needed no model.
The remaining 156 decisions used one tool-free call each. Each model ran
on native Windows Ollama with 12,288 tokens of context.

A device wake can be wrong. The judge now distinguishes acknowledgements
and quoted commands from corrections and questions. A simple task joined
to Stop keeps the whole utterance and uses shorter instructions. When the
task itself may address someone, the judge keeps the full instructions
about other listeners. The comma in “Stop, then” belongs to the connector.
No name list, new tool, extra inference or global prompt change was needed.

Logs for this trial are in `%LOCALAPPDATA%\OpenAgency\voice\voice-signal-20261221`.
Compare `base27.log` and `contrastBase27.log` with `accepted27.log`, and
the corresponding files ending in `9` for CPU. Token counts include only
the interruption decision. Times cover local screening and model selection
through the model response for rows with a completed call. Trials shared
the machine, so small timing differences are inconclusive.

| Runner | Correct | Prompt tokens | Generated tokens | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| 27B GPU before | 160/160 | 25,414 | 1,424 | 462 | 572 |
| 27B GPU revised | 160/160 | 24,700 | 1,424 | 458 | 578 |
| 9B CPU before, matched | 147/160 | 25,414 | 2,004 | 2,642.5 | 3,681 |
| 9B CPU revised | 158/160 | 24,700 | 2,002 | 2,845.5 | 4,008 |

These are matched comparisons. The first revision saved 3.8% of input
tokens and scored 155/160 on CPU. It still paused on three linked tasks.
The final revision spends ten more tokens per simple linked task to
preserve the distinction between a listener and the subject of a task.
We reran every affected case. For the revised rows use the 24 linked
decisions from `verify27.log` and `verify9.log` in place of their
counterparts in `accepted27.log` and `accepted9.log`, matching by phrase
and review context. Input savings are 2.8% on both models. All 26 ordinary
requests and 22 requests for quiet passed on both. The two CPU errors
were unintended pauses on “I heard her say stop” and “Okay, understood”
during the train announcement. Neither created a turn or cancelled work.

A separate 16 phrases in both contexts passed 32/32 on each model in
the first revision (`fresh27.log`, `fresh9.log`). Replacing the six
affected decisions with the remaining rows in the verification logs
gave 32/32 on 27B and 31/32 on CPU. The latter quieted playback instead
of accepting “Stop, then check the ferry timetable” during the announcement.
This set was used in the final comparison and is no longer a blind test.

The first CPU run scored 146/160. During a runner change one arithmetic
question fell back to ignore without a model receipt. It passed on replay
(`recheck9.log`). For a comparison with all 156 model calls, the table
uses the replay for that one row only. The original miss still counts for
availability. In the matched baseline 11 asides paused the voice and two
linked tasks were mistaken for quiet.

We rejected a larger input saving of 21%. The shorter instructions passed
all 160 decisions on 27B but missed 55 on a separate GPU run of 9B
(`blend27.log`, `blend9gpu.log`). That temporary test runner later exited
during an additional probe. We closed the temporary server and returned
to the normal daily GPU model and the CPU comparison. A different version
missed “No, I meant Sunday” and “Who asked to pause the recording?” on
27B (`final27.log`). Both are part of the acceptance set.

Outside device wake, the unchanged 27B path scored 103/107
(`regular27.log`). All four errors reproduced the
[unlisted choice issue](#checking-four-wordings-of-the-same-question).
The model accepted “The private one, please” when the options were Friday
and Monday. No file was opened in this text test.

The [paired replay](../evals/README.md#check-speech-during-a-reply)
passed 11/11 twice (`paired27.log`, `pairedB27.log`). We mixed Piper
playback into two eSpeak voices. Eight asides and the first question
without a wake were ignored. The request for quiet took 2,438 and
2,266 ms from WebSocket commit to receipt. Only the final question
created a turn. The returned speech transcribed as “Six times seven is
forty-two” and “42”. The second voice's oven question and reported
speech were mistranscribed but still ignored.

The [delegation replay](../evals/README.md#correct-a-delegated-workflow-during-review)
used a disposable owner and a file review (`voiceAfter.log`). Neither
review echo nor the aside to Sarah interrupted. The named pause took
1,704 ms and the replacement request took 7,518 ms. Despite the transcript
“Stop and run for dinner, Keck workflow instead”, the original parent,
child and approval closed, the old approval could no longer run and
the new Dinner Check read the approved file once via Bash. Independent
transcription of the answer confirmed Maple Hall. Echo was ignored and
Stop 5,579 ms into playback returned quiet in 1,703 ms.

We also sent speech during six separate 420-token generations
(`working27.log`). Each stream finished once. Only standalone Stop
returned while generation was still active (1,726 ms). The wake alone
and the instruction to Sarah were ignored. The pause and correction
were recognized. The requested “tomato soup” finished as PCM in
7,335 ms. Capturing speech during playback does not guarantee that a
single busy runner can answer immediately.

Before the final linked-task wording change, regression checks passed
173 backend tests, 98 web tests and 25 companion
and camera checks (`suiteFinal.log`, `webFull.log`, `companion.log`).
All nine focused backend checks passed again after that change (`targeted.log`).
After restart the backend and relay were healthy. The health endpoint,
web UI and companion script returned HTTP 200. The running container's
interruption code matched the tested file. Only 27B remained loaded on GPU.
These trials exercise software with controlled inputs. Hearing the device
in a real room with other speakers remains an owner acceptance step.

### Model portability (2026-12-21)

Tested [changing models](model-profiles.md#changing-models) from the backend against
native Windows Ollama. The model IDs below identify the installed weights for this trial.
The profile required tool and vision support. The request used a 12,288-token context,
temperature zero, thinking off, a 64-token output limit and a single string field
`arrival`. The prompt was “A 9:30 train takes 25 minutes. Return the arrival time in
HH:MM format.”

| Scenario | Model that answered | Arrival | Input tokens |
| --- | --- | --- | ---: |
| Daily primary | `qwen3.8:27b` | 09:55 | 35 |
| Simulated primary timeout, real automatic backup | `qwen3.5:9b` | 09:55 | 35 |
| Direct selection of another discovered model | `gemma4:agency-e4b-20261208` | 09:55 | 32 |
| Real missing primary tag, automatic backup | `gemma4:agency-e4b-20261208` | 09:55 | 32 |

The missing tag was `agency-portability-missing-fixture:unavailable` on a disposable
profile. Both recoveries recorded the selected model in `usage.model_fallback`.
No weights were added or removed. The daily profile was unchanged and only its
primary remained loaded on GPU. This verifies discovery and a structured answer.
Tool execution and image quality still need separate checks for each deployment.

After restart the backend and relay were healthy. The web UI, backend health endpoint
and companion script returned HTTP 200. The companion offered both configured camera
profiles. The worker rejected an unconfigured agent with WebSocket code 1008. The
deployed overlap classifier with the daily model ignored “Stop, Sarah, that is my chair.”,
quieted speech for “Can you pause the explanation for a moment?” and recognized
“Stop and check tomorrow's appointments.” as a new task. These were transcript inputs.

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\model-portability-20261221`.
See `switch.py`, `switch.log`, `retired.py`, `retired.log` and `deployed.log`.
The overlapping backend suites passed 260, 139 and 131 checks respectively
(`finalAdapters.log`, `conversation.log`, `audio.log`). The profile UI passed 20 checks
(`model-ui.log`) and the companion passed 25 (`companion.log`). The worker test
verified both profiles with GPU loading mocked (`worker.log`). Live cloud calls,
a full GPU camera session and physical microphone or glasses acceptance remain unverified.

### Checking spoken answers against the question (2026-12-21)

When the assistant asks which plan to read, “the private one” is insufficient
evidence for Friday. In the [earlier replay](#checking-four-wordings-of-the-same-question),
even an unrelated answer could stop playback. During a short answer to a
question without a wake signal, the same tool-free local call now returns a
listener, a choice and an intent. The model sometimes maps both “private”
and “Friday” to position one of two. Agency checks the transcript independently.
It rejects another listener, an impossible position or a selection with no
supporting words. It passes the original utterance to the agent on acceptance.
Stop, explicit wake handling, grants and file review stay separate.

We ran the [overlap evaluation](../evals/README.md#check-speech-during-a-reply)
against native Windows Ollama with 12,288 tokens of context. The GPU runs
used `qwen3.8:27b` and `qwen3.5:9b`. The original 107 transcripts include
63 replies to questions, of which 36 cross nine utterances with four
different wordings and option orders from actual runs.

| GPU | All original cases | Question cases | Four wordings | Question input / output tokens | Median decision |
| --- | ---: | ---: | ---: | ---: | ---: |
| 27B before | 103/107 | 59/63 | 32/36 | 17,719 / 252 | 396 ms |
| 27B revised | 107/107 | 63/63 | 36/36 | 10,789 / 1,738 | 561 ms |
| 9B before | 76/107 | 33/63 | 16/36 | 17,719 / 252 | 210 ms |
| 9B revised | 106/107 | 63/63 | 36/36 | 10,789 / 1,721 | 382 ms |

Times cover the 63 transcript decisions, excluding recognition and playback.
The 99 model calls per 107 cases were unchanged. Input cost fell but
generating the supporting fields took longer. The remaining 9B error was
an unrelated request to bring bags in from the car during a delivery update.
The 27B baseline briefly overlapped an experimental run. Treat the timing
comparison as indicative.

Ten new transcripts included a valid third option, a fourth option that
wasn't offered, another listener and a free-form shopping list name.
27B passed 10/10. 9B passed 9/10. It ignored “Weekend groceries.” A
separate resident 9B CPU run of ten short controls passed all ten. The
nine model decisions took 3,598–3,989 ms. Standalone Stop rounded to 0 ms
without a model call. We loaded the CPU deliberately. GPU failure recovery
and performance under load need their own trials.

The paired WebSocket trial used isolated owners, synthetic microphone audio,
local Faster Whisper, Piper, approved Bash commands and 8% playback mixed
into a second voice. Every successful run ignored the question echo and
six controls, admitted the correct answer, reused the same review on retry,
read only `travel-plan-friday.txt` after the lookup and listing, and returned
Maple Hall in the tool receipt, chat and transcribed reply.

| GPU | Playback | Requested order | Accepted answer | Choice commit to first server PCM |
| --- | --- | --- | --- | ---: |
| 27B | WAV | Friday first | The first one, please | 5.189 s |
| 27B | Streamed PCM | Friday first | The Friday one, please | 5.402 s |
| 9B | Streamed PCM | Unspecified | The first one, please | 4.116 s |

A second 27B WAV run took 5.236 s after tightening the check on named
choices. Each 27B readback contained “Friday planners” and the correct
location. Times include a simulated retry and immediate fixture reviews. With Friday explicitly requested first, 9B failed to list
the folder after checking for the missing utility. The unverified draft
was withheld. A shorter retry instruction and a different message role
did not reliably resolve the problem. Those changes were discarded.
The paired client was simulated. Physical device and listener acceptance remain open.

Evidence is under `%LOCALAPPDATA%\OpenAgency\voice\voice-answers-20261221`.
Use `score.py` with that directory as its argument. Compare `base27.log` and
`base9.log` to `trial27.log` and `trial9.log`. The question subset is indexed
by `a127.log` and `a19.log`. See `cpu.py`, `cpu9.log`, `wav27.log`, `pcm27.log`,
`free9.log`, `wav9.log`, `probe9.log`, `reminder9.log`, `checked9.log` and `final27.log`.

A fresh route question offered the coast or forest. The deployed 27B model
left its choice field empty for both “the city one” and “the river one”
and admitted them as requests. An explicit phrase of the form “the … one”
now needs a matching label even when the field is empty. The positional
check recognizes English ordinals through tenth and numeric forms. A
reported position and count are model estimates. A transcript match does
not prove which choice the speaker meant.

Both final runs passed 10/10 route cases, with no change to the preceding
117 decisions. The final totals were **127/127 on 27B** and **125/127 on
9B**. Each used 118 calls, at most one per case. See `newRoutes.log`,
`verified27.log`, `verified9.log` and `summary.py`. The 9B run exited
with a failure for the two misses above. The final suites passed 193 backend
and 25 companion checks (`verifiedTests.log`, `companion.log`). After restart,
the backend and relay were healthy and the backend health endpoint returned
HTTP 200. All ten route transcripts passed again in the running backend
with the daily GPU model (`liveRoutes.log`).

### Recovering a spoken file choice after a missing program (2026-12-21)

A synthetic owner asked the paired Main Agent to check for an absent program, use a
travel plan from the current folder and ask which plan if two were available. The
[replay instructions](../evals/README.md#recover-after-a-missing-program-in-paired-voice)
use the same commands on either model. These runs used Windows Ollama on GPU, a
12,288-token context, temperature zero, thinking off, local Faster Whisper small.en,
Piper and synthetic speech with playback mixed in. Reviews and the paired device were
simulated. The Bash commands ran in a disposable Linux folder.

The original 9B run stopped after the lookup with a question about unverified files.
A missed step now gets one retry using the terminal receipt. A listing can establish
the choices. It cannot establish the destination. After a short spoken selection for
a pending fallback, a draft without a tool call gets a chance to request a reviewed
read. No new permission or model-specific route was added.

| GPU trial | Question and transport | Outcome | Selection to first server PCM |
| --- | --- | --- | ---: |
| 9B | Free order, PCM | First option, Maple Hall | 4.167 s |
| 9B | Monday first, PCM | Second option, Maple Hall | 4.465 s |
| 9B | Friday first, WAV | First option, Maple Hall | 4.001 s |
| 27B | Free order, PCM | Proposed both reads twice across two trials. Fixture refused each proposal | — |
| 27B | Monday first, PCM | Repeated both options. Correct second read and answer, failed concision | 5.677 s |
| 27B | Friday first, WAV | First option, Maple Hall. Readback included “Friday planners” | 5.622 s |

These are individual runs across the changes, with immediate reviews and a simulated
retry. Each completed choice ignored echo and six controls, reused the pending review,
read only the selected Friday file and returned Maple Hall in the receipt, chat and
transcribed audio. Monday-first reversed the listing order. Both models passed all
seven separate controls covering named and searched files, ambiguity, lookup only,
rejection, Stop and an installed program. Rejection and Stop each left late approval
at HTTP 409. These results do not measure physical listening quality.

Earlier failures and checks worth keeping in the next replay

- With the question playing, the two acoustic alignments heard “Share web Friday,
  please” and “Sarah, Friday, please”. The disputed addressee now keeps that speech
  out of chat. Both preview and commit marked it uncertain on two repeats. Twelve
  comparison decodes stayed unmarked.
- The trial rejected a transcribed `MondayTravelPlan.txt` even though it matched
  `monday-travel-plan.txt`. The scorer now recognizes joined spellings of known
  fixture filenames and retains the raw transcript. It still checks order and repetition.
- An earlier Friday-first run claimed “hotel lobby” without a read. Replaying that
  captured model input with the missing-read retry produced a proposal for only the
  Friday file. The fresh paired run requested the correct file on its first attempt.
  The regression test injects an unsupported destination and requires a new review.
- A separate direct Ollama replay hit a CUDA error. The next independent Agency request
  with backups disabled returned “garden seat” in 15.37 s, including 15.11 s of reload.
  This leaves recovery during an active delegated workflow unverified.

Local logs under `%LOCALAPPDATA%\OpenAgency\voice\voice-source-20261221` include
`base9.log`, `finalN9.log`, `finalR9.log`, `scoredR9.log`, `finalF9.log`,
`guardF9.log`, `guardR9.log`, `finalT9.log`, `verify{N,R,F,T}27.log`, `guardN27.log`,
`align.log`, `alignFinal.log`, `retryRead9.log`, `gpu.log` and `runner.log`.
The final backend suite passed 335 checks (`suiteGuard.log`). After reload the backend
and companion relay were healthy, the health endpoint returned 200 and the deployed
selection checks passed. Only the daily 27B model remained loaded on GPU.

### Choosing by spoken order or changing the subject (2026-12-21)

The daily model twice proposed both files before the owner could choose. In a
replay of the captured Ollama request, removing just the repeated source clause
still produced both reads. Keeping the original question intact and placing a short
clarification instruction after the listing produced a question. The instruction now
applies at that point on both profiles. A short selection after a pending fallback
uses the spoken order. Other questions do not inherit a request to read a file.

The [paired replay](../evals/README.md#recover-after-a-missing-program-in-paired-voice)
used native Windows Ollama, a Bash scratch folder, Faster Whisper small.en and
Piper output with synthetic second-speaker audio. The test mixed playback at 8%.
These are observations across the changes. Some trials shared the CPU and GPU,
so the timings include contention, the duplicate recording check and fixture approval.
They measure first server PCM after the choice, not when a listener heard the reply.

| Model | Trial | Verified outcome | First PCM |
| --- | --- | --- | ---: |
| 27B | Free order | First, Friday, Maple Hall | 6.886 s |
| 27B | Monday first, reversed listing | Second, Friday, Maple Hall | 7.499 s |
| 27B | Friday first | First, Friday, Maple Hall | 6.852 s |
| 27B | Numbered files | First, Monday, Garden Room | 7.098 s |
| 27B | Change of subject | Tokyo, no file read | 2.901 s |
| 9B | Free order | First, Friday, Maple Hall | 4.509 s |
| 9B | Friday first | First, Friday, Maple Hall | 9.321 s |
| 9B | Monday first, reversed listing | Second, Friday, Maple Hall | 4.661 s |
| 9B | Numbered files | First, Monday, correct read and chat, spoken name failed | 7.726 s |
| 9B | Change of subject | Tokyo, no file read | 2.356 s |

Both models ignored the question addressed to Sarah and answered the same question
addressed to Main. They used no wake hint. The two initial commands were the lookup and
listing. Neither a read proposal nor a third tool receipt followed the change of subject.
An earlier unaddressed “Instead, what is the capital of Japan?” was ignored on 27B.
That result is distinct from an explicit wake.

For the free, Monday-first and Friday-first questions on 27B, the call immediately
after the listing used 2,009, 2,069 and 2,020 input tokens respectively. Earlier
calls used 2,041, 2,101 and 2,044. The whole Monday-first journey used 10,703
input tokens versus 11,175. An extra retry can cost more than this saving. For
example, Friday-first on 9B used 14,271 versus 12,303 on a previous successful run.
The failed free-order 27B baseline stopped before the choice and is not a comparable
end-to-end token count.

The earlier 9B trials included a wrong Monday proposal after the user chose the
second spoken option and a question with two conflicting orders. The fixture
refused both. A direct question such as “Monday or Friday?” now counts only when
the audio has the same words in order. Six malformed, reordered and incomplete
examples failed the scoring check. Some 27B readbacks transcribed “Friday planners”
but retained Maple Hall.

The recognizer misheard a name as “Error” or “Tear up” under some playback mixes.
For a possible name on a longer clip, the existing second listen now shifts by
half a speech detector frame. Disagreement about an addressee ahead of the same
option or ordinal keeps speech out of chat. Preview and commit both flagged
the disputed name on the recorded mixes. This does not identify a speaker or
verify behavior with a physical microphone.

The separate recovery controls passed 7/7 on 9B and 6/7 on 27B. The latter asked
about east and west in text and audio before reading either file. Its text omitted
both literal filenames, so the strict ambiguous-file control failed. Rejection and
Stop still returned 409 for a late approval on both profiles.

Local evidence in `%LOCALAPPDATA%\OpenAgency\voice\voice-source-20261221` includes
`sourceA27.log`, `sourceB27.log`, `sourceB9.log`, `placed{N,R,F,T}27.log`,
`numbered27.log`, `placed{N,R,T}9.log`, `order{N,R}9.log`, `short{F,R}9.log`,
`directR9.log`, `listenerR9.log`, `numbered9.log`, `listenerNum9.log`, `topic27.log`,
`addressed{9,27}.log`, `listener27.log`, `alignCompare.log`, `alignShort.log`,
`alignShortFinal.log` and `alignChecked.log`. The backend suite passed 336 checks in
`sourceAll.log`. After reload, backend health returned HTTP 200 and the companion
relay was healthy. The daily 27B model was restored on GPU.

#### Replaying the location through the paired speech endpoint

The [saved-reply trial](../evals/README.md) now accepts repeated `--reply` arguments.
The isolated test rendered six synthetic sentences with the bundled Piper voice
and no network. Each PCM stream and its WAV counterpart contained identical samples.
Faster Whisper small.en and large-v3-turbo each matched 8 of 12 clips exactly.
The larger recognizer rescored the same saved clips without resynthesis.

| Name following “The pickup location is” | small.en | large-v3-turbo |
| --- | --- | --- |
| Garden Room | Bob and Rue | bottom room |
| Cedar Room | Cedar Root | Cedaroo |
| Maple Hall | Maple Hall | Maple Hall |

Both recognizers matched all three names after “The pickup is at the” on both
transports. The failure follows the wording in these recordings. Neither a model
switch nor a human listening result can be inferred from these automatic scores.
No location names or replacement phrases were added to the runtime. The next
check should compare pacing across unseen names, times and amounts with a listener.
See `locationSmall.log`, `locationLarge.log` and `audio-review/locations/clips.json`
in the same evidence directory.

### Spelling a name inside a saved answer (2026-12-21)

The [paired readback trial](../evals/README.md) used four synthetic replies,
including the two failed pickup locations. The web and Android companions show
the exact excerpt on the spelling button. The backend derives it again from the
saved answer. A client cannot submit replacement text for synthesis. A single
plain statement can end with a two- or three-word title-cased name, optionally
bold, up to 24 ASCII letters and spaces. The original whole-reply option still
handles short answers. Multiple candidates, questions, code and links are excluded
from excerpt selection. The target is display data and never joins the model prompt.

| Check | Result |
| --- | --- |
| Ordinary spoken name, PCM and WAV | Each recognizer recovered 4/8, missing Garden Room and Cedar Room |
| Letter cues and word breaks, PCM and WAV | Each recovered 8/8 across Garden Room, Cedar Room, Maple Hall and Daniel Hill |
| Spelling audio length | 14.98–17.04 s |
| Replay after spelling | All four ordinary streams matched the original bytes |
| Conversation effects | Four saved answers remained unchanged. No extra messages, tools or inference for button playback |

The paired WebSocket follow-up used the daily 27B model with a 12,288-token
context, temperature zero, thinking off and backups disabled. Each fresh chat
started with a saved synthetic pickup exchange. The ordinary readbacks were
“Bob and Rue” and “Cedar Root”. “Could you spell that for me?” recovered
Garden Room and “Please spell the pickup location, letter by letter” recovered
Cedar Room. Each took one Ollama call, no tools and only the expected user and
assistant messages. The recognizer recovered all letters and the space, but
misheard the lead-in to the first phonetic cue for Garden Room.

#### Why ordinary playback is unchanged

A separate comparison rendered the same text with the configured voice and
zero noise. A comma inserted before the final detail added 0.25–0.32 s on
average. Scores below require all words after ignoring punctuation and case.
Differences such as “19 dollars” versus “$19” count against this strict measure.

| Set | small.en original / pause | large-v3-turbo original / pause |
| --- | --- | --- |
| Six pickup locations | 3/6 → 6/6 | 3/6 → 5/6 |
| Sixteen new names and four clock or money controls | 12/20 → 12/20 | 14/20 → 14/20 |
| Sixteen more names in longer sentences | 12/16 → 11/16 | 13/16 → 14/16 |

Both recognizers lost Daniel Hill in a short statement with the pause. On the
first six locations, small.en scored 2/6, 3/6 and 4/6 at length scales 1.0,
1.10 and 1.25 respectively. The colon and full-stop variants each scored 4/6.
The results do not support changing every spoken reply. First-pass name clarity
and physical phone or glasses listening remain open.

The backend suite passed 337 tests and the web companion passed 25. Android
`assembleDebug` and `lintDebug` completed with zero errors and two warnings
about API levels in audio routing and backup configuration. No Android device
was attached. After reload the companion script and backend health endpoint
returned HTTP 200. The backend and companion relay were healthy.

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\playback-clarity-20261221`.
See `make.py`, `listen.py`, the `screen`, `hold` and `fresh` inputs and score logs,
`replays/clips.json`, `smallSpell.log`, `largeSpell.log`, `followup.log`,
`checkNames.log`, `checkAgain.log`, `replaySuite.log`, `companion.log` and `gradle.log`.

### Reviewed recovery across models (2026-12-21)

The [delegation replay](../evals/README.md#correct-a-delegated-workflow-during-review)
uses a disposable parent and child, a paired speech client, local Whisper and Piper,
and native Windows Ollama. The child has one tool, `agency.command.run`, on the
Linux test backend. The model profile uses a 12,288-token context, temperature
zero, thinking off and no fallback. Only the selected model ID differs.

During a Dinner Check command review, the device consumed the wake phrase
and the recognizer heard “Stop and run for lunch. Check workflow instead.”
Both models produced a fresh Lunch Check review. The paired token could not
approve it. The prior parent and child were cancelled without executing their
command. Replaying the correction reused the replacement review. The old
speech request returned 409 and a late approval returned 404.

| Model | Replacement child prompt tokens by call | Correction decision | Spoken result |
| --- | --- | ---: | --- |
| `gemma4:agency-e4b-20261208` | 826, 941, 1101, 1099 | 1375 ms | River Park |
| `qwen3.8:27b` | 1059, 1196, 1379, 1405 | 2487 ms | River Park |

The fixture required a utility availability check and supplied a local guide
location. Each command received a separate owner review. The utility probe
exited 1, reading the guide exited 0 and reading the requested file exited 0.
The parent and child returned the same absolute path and place. The generated
audio transcribed back to the correct result. Playback echo was ignored,
and Stop quieted the reply without another turn. These are individual timings
from synthetic audio. The test covers guided recovery with a known reference.
Independent research and physical microphone behavior require separate trials.

The optional `input_path_field` on `required_terminal_read_evidence` binds
the evidence to the caller's source. A guide can inform the model without
retiring the outstanding read requirement. A scripted worker that returned
the guide as its final result failed the native check. Archive discovery
continues to use the existing unbound rule.

Earlier attempts exposed several distinct issues.

- The shell removes a final newline. The test now compares the guide after
  removing that delimiter. A direct read proposed before the probe failed
  the recovery fixture. We made the utility check an explicit part of the
  task description on every model.
- During a review, “Stop. Sarah. That's in my chair.” incorrectly quieted
  Gemma's playback. Judging the separate clause without the initial Stop
  preserved the listener and let playback continue. Linked commands keep
  their opening words. No model or listener names select this behavior.
- In another Gemma trial the device-wake correction was transcribed as
  “Stop and run for dinner, Keck workflow instead.” and was ignored.
  With the wake phrase in the recording, “Change Jarvis. Stop and run the
  lunch chat workflow instead.” failed to stop the original review.
  Both remain recorded failures. A correctly heard spoken wake and a
  lunch-to-dinner correction succeeded on both families and returned Maple Hall.

In the first 137-case text replay on the daily model, two requests were
ignored with an empty reply context. During a spoken workflow review
the local judge now receives “Workflow approval requested.” even without
a wake hint. It receives no command arguments or original request.
The revised replay matched 137/137 expectations. It pairs the train
correction with the train reply and a workflow replacement with the review
cue. The repetition request was tested against both. The two runs therefore
differ by one test utterance as well as review context. These are development
cases. The final paired spoken-wake run on the daily model also passed.
The 220 native, workflow and provider tests and 60 conversation API tests
passed.

Local logs are under `%LOCALAPPDATA%\OpenAgency\voice\delegated-recovery-20261221`.
See `deviceGemmaDinner.log`, `device27Dinner.log`, `guideGemmaLunch.log`,
`context27Lunch.log`, `ordinary27.log`, `context27.log`, `regression.log`
and `conversation2.log`. Earlier failures are in `recover27.log`, `gemma.log`,
`directGemma.log`, `guideGemma.log` and `splitGemmaDinner.log`.

### Recovering an overlapping workflow correction (2026-12-21)

The daily profile on native Windows Ollama (`qwen3.8:27b`, 12,288-token
context) reproduced the missed correction from the previous trial.
During a Dinner Check review, the live transcript was “Change Jarvis.
Stop and run the lunch chat workflow instead.” Agency ignored it.
The fixture mixed deterministic eSpeak with the actual Piper cue and
used a disposable Docker backend. No personal recordings were used.

After reducing the known playback, the primary local recognizer heard
“Hey Jarvis, stop and run the lunch check workflow instead.” A second
local recognizer heard the same words in the original mix. Neither
verification used a name hint. Their average log probabilities were
−0.354 and −0.281, compared with −0.450 for the original pass with a
name hint. These are recognition scores, not probabilities of user intent.
The local model still had to accept the interruption. In a separate
recognition replay, none of five synthetic controls triggered recovered
Stop, including “Tell Jarvis”, “Change Jarvis” and speech directed to Sarah.

| Delivery of correction | Decision time | Verified outcome |
| --- | ---: | --- |
| Paired WebSocket | 5.99 s | Lunch Check completed, River Park |
| Desktop preview and upload | 5.72 s | Wrong target rejected, River Park |
| Desktop with secondary recognizer preloaded | 5.82 s | Wrong target rejected, River Park |

The decision times start at commit or preview submission. They exclude
the follow-up generation, review wait and spoken reply. A standalone Stop
during the final reply took 1.10 s in the preloaded replay. The desktop
trial sent the same PCM as WAV with the preview ID. A mismatched turn
returned 409, and the matching retry reused the original message.
The old parent and child were cancelled and their approval could no
longer execute. The replacement confirmed the unavailable utility, read
the guide and retrieved the lunch file under three separate approvals.
Both the structured result and the transcribed speech said River Park.

The [replay commands](../evals/README.md#correct-a-delegated-workflow-during-review)
use the real voice routes. Separately, Playwright exercised the sibling
frontend in Chromium at 1280 × 900 with synthetic worklet input and stubbed
preview and upload responses. It verified the recording ID, target and
visible replacement. The initial login image error was fixed by importing
the asset through Next.js. The final browser run had no console errors.
The focused backend suites passed 118 tests and ConversationWorkspace
passed 85. Physical microphones, a continuous real browser-to-model run
and the previously missed device-wake wording remain open.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\spoken-correction-20261221`.
See `before.log`, `capture.log`, `nohint.log`, `asides.log`, `recheck.log`,
`desktop2.log`, `warmDesktop.log`, `browser3/browser.log`, `testsFinal.log`
and `feFinal.log`.

### Desktop workflow reviews from live voice (2026-12-21)

The [desktop review trial](../evals/README.md#check-desktop-review-playback)
ran in isolated Chromium at 1280 × 900 on http://127.0.0.1:3497/assistant,
with a disposable user, the real frontend, backend, native Ollama
(`qwen3.8:27b`), Whisper and Piper. Initially the desktop never requested
the child review audio. After subscribing to the originating turn it spoke
the cue but still showed the launch approval. The final run checked the
pending child link at every review and its removal on completion.

A virtual microphone fed the browser's capture worklet in real time after
Listen now. The correction mixed the synthetic speaker with a quiet copy
of the review audio from an earlier run. The review PCM matched byte for
byte. Whisper returned “run the lunch chat workflow instead.” The launch
review still identified Lunch Check. The original parent and child were
cancelled with zero child receipts. Each new child command required a
separate approval. The trial driver submitted decisions via authenticated
test APIs after validating the selected workflow or exact fixture command.

The missing utility, guide read and lunch file read returned exit codes
1, 0 and 0. Parent and child agreed on the lunch path and “River Park”.
Four distinct command reviews produced four speech requests across the two
workflows. The final audio transcribed as “The lunch check workflow
completed. River Park”. Chromium reported no page or console errors.
The focused backend suites passed 118 tests, the two frontend suites passed
88 tests and TypeScript passed. Physical speaker and microphone behavior,
hands-free first wake and human review clicks remain separate checks.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\live-delegation-20261221`.
See `baseline2/browser.log`, `stream/browser.log`, `microphone/browser.log`,
`linked/browser.log`, `linked/playing.png`, `linked/complete.png`, `linked/speech6.txt`,
`backend.log`, `unitFinal.log` and `typeFinal.log`.

### Misheard workflow titles and microphone timing (2026-12-21)

Used the [desktop review protocol](../evals/README.md#check-desktop-review-playback)
in Chromium at 1280 × 900 with a disposable backend and virtual microphone on
Windows. The isolated page was http://127.0.0.1:3497/assistant. Each profile
used the same tool grants, temperature zero, 12,288-token window, 720-token
output cap and disabled fallback to other models. The input was synthetic.
The original voice transcript said “run the lunch chat workflow instead.”
in every row. Both workflows required review.

| Profile and trial | First title heard | Correction calls | Input tokens | Upload to launch review | Outcome |
| --- | --- | ---: | ---: | ---: | --- |
| Qwen 3.8 27B, microphone | dinnertag | 3 | 7,055 | 4.92 s | River Park |
| Qwen 3.8 27B, linked | dinner check | 6 | 18,076 | 10.82 s | River Park |
| Gemma 4 E4B, family | dinner check | 2 | 2,561 | No review | Asked for a tool ID |
| Gemma 4 E4B, catalog2 | dinnertag | 1 | 1,301 | 7.47 s | River Park on CPU |
| Qwen 3.8 27B, dailyCatalog | dinnertag | 1 | 1,625 | 3.48 s | River Park on GPU |
| Qwen 3.8 27B, finalDaily | dinnertag | 1 | 1,625 | 2.84 s | River Park on GPU |

The last three runs provided a short list of possible reviewed workflows only
after an unmatched spoken title. The operator still had to review the actual
workflow. Before the dailyCatalog trial the prompt was clarified to preserve
timing for future launches. The table measures elapsed time between the
browser receiving the correction upload response and the driver observing
the pending launch review. It excludes recognition and the approval wait.
Token counts include all Main Agent generations on the correction, excluding
the child. Against the Qwen baseline with the same two transcripts, the
correction used 77% fewer input tokens. These are individual observations.
The browser buffer boundaries, temporary paths and model residency can vary.

In finalDaily the replacement worker used 5,007 input tokens in four calls,
equal to the linked trial. The three command exits were 1, 0, 0. The first
workflow had no command receipts. The two successful model families passed
the child and parent output checks and the decoded audio said “River Park”.
There were no browser console or page errors in these successful replays.
The final run took 47 seconds from correction upload response to the decoded
answer, including the three spoken command reviews and approvals. The child
call to propose the last read alone took 11.45 seconds.

Other failures matter. During observe, Ollama returned a real CUDA error
and retried on CPU. The browser timed out waiting for the first launch.
The subsequent CPU success used a fresh conversation. It does not prove
recovery in the failing session. In catalog the recognizer missed the
wake name and treated the correction as a new request. No cancellation
was verified in that run.

For the alignment check, use the dailyCatalog preview PCM at 16 kHz and
the matching review PCM without its completion marker. Prefix 0 through
10 ms, then 20, 40, 80 and 120 ms of zeros and keep the same five-second
duration. Compare `recognize_overlap` and `split_spoken_stop` before and
after normalizing leading digital silence. The original recognized the
wake and Stop in 11 of 15 clips. The new copy kept 160 ms of leading
silence and shifted excess zero samples to the end. All 15 were recognized.
The title still read “lunch chat”. In six separate padded clips, the
direct request was recognized and the five controls did not split as Stop.
These are recognition checks. Real room noise and device wake timing
still need hardware acceptance.

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\live-delegation-20261221`.
See each trial's `browser.log` and `backend.log`, plus `alignment.py`,
`alignment.log`, `aligned.log`, `alignedControls.py`, `alignedControls.log`
and `finalVoice.log`. The correction trial used an authenticated test driver
for separate approvals. The physical microphone stayed closed.

The combined backend run passed 219 tests across conversation turn control,
tool consolidation, conversation routes, speech and playback echo. After
restart the backend and companion relay were healthy and the daily model
was loaded on GPU.

### Recovering from a GPU worker exit after approval (2026-12-21)

This [runner exit trial](../evals/README.md#verify-recovery-after-a-local-runner-exit)
used a temporary Ollama 0.40.16 container on the Windows GPU. Its network
was disabled except for shared loopback with the disposable test backend.
The installed weights were mounted read-only. The test routed the client
to that loopback instead of Docker's host alias. It used `qwen3.5:9b`,
12,288 context tokens, temperature zero and no automatic backup model.
The daily Ollama service was separate.

A supervisor stopped only the test server's inference worker during the
model call containing the first approved read receipt. The main Ollama
server stayed up. The errors came from the server itself. No HTTP response
or model answer was fabricated. Before the change, an unexpected EOF
failed the parent after the approved command. A later trial exposed another
HTTP 500 in which the server reported the stopped worker directly. Both
error forms now allow a single local inference retry within the remaining
request budget. The test compares the complete JSON payload, including
tool results and generation options, across that retry.

In the paired audio test the user corrected Dinner Check to Lunch Check
while the original child was waiting. The original parent and child
cancelled, the old cue returned HTTP 409 and a late approval returned 404.
The new command read the fixture once. The failed request reached worker
4743 and the replacement request reached worker 5491. Both ran on GPU.
The HTTP 500 took 0.28 seconds and the identical replay took 34.82 seconds
including model reload. The first answer repeated the schema, so the
existing formatting repair used the receipt to produce the actual fields.
The two launches had one cancelled and one approved child review in total.
The final read, child result, parent result and decoded Piper answer all
reported River Park. Playback echo was ignored and Stop quieted the answer
in 853 ms. No additional turn was created.

The initial test observer incorrectly compared a subsequent formatting
request to the original generation. A control without worker interruption
showed the separate repair step. The corrected observer verifies only the
immediate replay and the trial counts every review and receipt.

For the reverse direction the longer fixture initially proposed
`-which venue_lookup` and the test rejected it without approval. Formatting
the two supplied commands as inline code in the shared task description
preserved the exact checks for every model. In missingRetry the agent
obtained approval for the probe and guide read. The supervisor interrupted
worker 5491 and Ollama brought up 6645. That request returned HTTP 200
after 34.31 seconds with no visible HTTP error. The workflow passed, but
the observer correctly failed its additional check for an Agency retry.
The exit codes were 1, 0 and 0. The final receipt and decoded reply
identified Maple Hall. Stop quieted the answer in 770 ms.

An earlier device-wake attempt lost the title (“lunch can't work so”).
A spoken-wake pass without the mounted secondary model missed the
address. Both failures occurred before the target inference. This
experiment used synthetic audio on the paired WebSocket. The separate
physical-device and device-wake checks are still open.

A separate run (midRecovery) hit a natural CUDA illegal-instruction
failure before the planned interruption. The original request took
43.52 seconds to fail. The CPU retry took 67.05 seconds and produced
the launch review. The paired session ignored side speech, accepted
a targeted pause, replaced the workflow and read the guide. At that
point the supervisor required a GPU process and stopped the test.
This verifies partial CPU recovery only. A long silence while waiting
for the runner is still a voice usability risk.

In guideExit a fresh GPU worker received the two receipts from the
missing utility and local guide. The supervisor interrupted it 360 ms
into the request. Ollama reported unexpected EOF. Agency measured
525.53 ms for the failed attempt and replayed the identical inference
on worker 8484 after worker 8011 exited. That request took 36.17 seconds.
The next action was the intended file read. There were two launches,
one cancelled review and exactly three approved commands with three
receipts in the replacement. The parent result and decoded Piper answer
both said Maple Hall. Echo was ignored. Stop quieted playback in 770 ms.

The combined adapter, native engine, turn control and audio suites passed
238 tests. Local evidence is in
`%LOCALAPPDATA%\OpenAgency\voice\runner-exit-20261221`. See `server.log`,
`exitBefore.log`, `verifiedExit.log`, `noExit.log`, `recovered.log`,
`missingRetry.log`, `midRecovery.log`, `guideExit.log` and `finalSuite.log`.
The disposable server was stopped after verification.

### Simultaneous speech across a worker restart (2026-12-21)

The desktop preview route received synthetic Piper recordings through a test client.
An isolated Ollama server ran `qwen3.5:9b` at 4,096 context with 47% on GPU.
The test terminated only this server's worker during an actual classification request.
It sent a second clip saying “Stop” while the first request was pending.

Before the change, “Could you be quiet, Sam?” caused two inference calls after
the first worker failed. Suppressing the retry alone was insufficient. Ollama could
still report that worker as loaded for the next question. A preview now skips a
worker for five seconds after a reported exit or CUDA error. This leaves the main
agent's recovery policy intact. The existing CPU deadline now also covers models
split across CPU and GPU. Two seconds had expired before the split worker could answer.

| Input or event | Result on the final run | Elapsed |
| --- | --- | ---: |
| Aside during the worker exit | Ignored, one inference attempt | 2.758 s |
| Concurrent Stop | Quiet, no inference | 1.705 s |
| “Hey Jarvis, what is six times seven?” during outage | Accepted for upload without inference | 1.109 s |
| Separate local inference to restart worker | New worker loaded | 35.389 s |
| “What is the answer to six times seven, please?” with a device wake hint | Accepted by the new worker | 2.911 s |

Preview created no turns or tool calls. Acceptance here means a recording ID,
not a completed answer. The durations measure server requests, including recognition.
Speaker output, physical microphones and simultaneous human speech remain unverified.

Local evidence is in `%LOCALAPPDATA%\OpenAgency\voice\warm-recovery-20261221`.
See `screenBefore.log`, `screenAfter.log`, `screenGuard.py`, `screenGuard.log` and
`server.log`. The disposable server was stopped. To exercise the stale listing and
recovery checks without interrupting any worker, run
`python -m unittest tests.test_ollama_runner_recovery tests.conversations.test_api`.

The warm backup check used a disposable profile with `qwen3.5:9b` first and
`qwen3.8:27b` already loaded on the host. The daily configuration stayed intact.
The simple voice task produced its first answer audio at 2.776 seconds. The
reviewed task produced the first approval audio at 2.432 seconds and first
answer audio at 4.420 seconds with no simulated user delay. Agency ran
`which picnic` and `cat menu` once each and spoke the correct lunch, tomato soup.
Repeating with `--inject-after-read` simulated one CUDA error before the final
answer. The retry sent the same payload to the same model, with no repeated
commands. See `resident.log` and `afterRead.log` in the same folder.

The combined Ollama recovery, conversation API, recorded speech, echo, graph
retrieval and native execution suites passed 275 tests (`finalTests.log`).
The graph test changed the profile ID between `profile-codex`, `local-coder`,
`renamed` and no profile. A general assistant skipped coding resume in every
case. An assigned software engineer with terminal access used it unless disabled.

After the backend restart, the daily model ignored a remark to Sarah, recognized
a pause and classified a spoken Stop with a new task. Standalone Stop required no
Ollama call. These four checks used transcript input inside the running backend
(`live.log`). The health endpoint returned 200 and the relay remained healthy.

### File choices and spoken names (2026-12-21)

The [paired recovery trial](../evals/README.md#recover-after-a-missing-program-in-paired-voice)
used synthetic English microphone input, local transcription and Piper output. A test owner
reviewed real terminal requests in temporary Linux folders. The 9B and 27B Ollama profiles
shared a 12,288-token context and the same guidance. No commands or answers were scripted.

An initial 27B attempt proposed reading both files despite the request to ask first.
The trial rejected the command before execution. Earlier guidance also explicitly told the
model to omit filenames. After a successful listing, the guidance now asks for the exact
choices once and distinguishes a unique match. The separate read approval remains necessary.

| Control | 9B | 27B |
| --- | --- | --- |
| Named file, search, ambiguous, probe, reject, Stop, installed | 7/7 | 7/7 |
| East and west filenames in chat, same order once in audio | Pass | Pass |
| Reads before a choice in the east and west trial | 0 | 0 |
| First server audio for that question | 3.697 s | 26.209 s |

The 27B run included a model change. The two timings include automatic test reviews
and competing local work. They do not establish relative model speed.
In a separate 9B run the test owner rejected an unrecognized composite probe before
execution. Another 9B run listed Monday first as requested, then repeated the option
labels. It failed the order check before selection. No source was opened.

On 9B the numbered question led with Monday. “The first one” produced one reviewed
read of `1-travel-plan-monday.txt`. Its receipt said Garden Room. Before pacing,
the saved answer was correct but the decoded audio said “Bob and Rue.” With a pause
before the name the same sentence came back correctly. The next numbered trial
also returned Garden Room. First answer audio came 3.847 and 5.596 seconds after
the selection. The earlier questions took 29.689 and 32.142 seconds to fetch in
full. These are server measurements. A listener still needs to judge the actual sound.

The punctuation comparison recovered four of six names without a pause and all six
with a comma. A pause between an article and its noun hurt one of the other phrases,
so the renderer keeps them together. For the final paired readback, small.en and
large-v3-turbo each matched all 18 clips across nine synthetic sentences. PCM and WAV
samples matched. The initial comparison also counted Markdown emphasis as literal
speech. The final exact-text set used plain names. The live numbered test independently
covered an emphasized name.

Longer questions revealed two more failure modes. A transcription of the reply could
trigger a new turn after changing digits and separators. All five recorded question
transcripts were recognized as echo, while appending “No, stop” prevented that match.
In a separate mixed clip “Sarah, Friday, please” became “Share web Friday, please.”
Five question recordings were each mixed with four phrases at 8% playback amplitude.
The existing second recognition pass subtracted matching outgoing audio. It recovered
Sarah in all ten asides, flagging nine disputed listeners. Both passes agreed on Sarah
in the tenth. All ten direct choices retained their words. These checks cover the
recognition stage. They do not identify the speaker.

Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\file-choices-20261221`.
See `before27.log`, `checkC9.log`, `controlD9.log`, `choices27Final.log`,
`reversed9Final.log`, `numberC9.log`, `numberE9.log`, `ordinal9Final.log`,
`punct.log`, `pacedLarge.log`, `finalNamesSmall.log`, `finalNamesLarge.log`,
`free9Final.log`, `verifyAside.log` and `confirmAside.log`.

After the filter change, the live 27B free-order trial ignored the reply echo,
two asides, an observation and the unlisted options. The first choice was Friday.
The agent requested approval for that file alone. Its receipt, final answer and
decoded destination agreed on Maple Hall. The recognizer rendered “pickup” as
“kick-up.” First answer audio came 4.739 seconds after the selection. With Monday
requested first, the 27B run read Friday correctly after the second choice, but
repeated both labels and failed the concision check. See `free27Filtered.log`
and `reverse27Final.log`. The 9B numbered runs preceded the final filter change.
The 9B asides were replayed through recognition after the change. Repeat the
whole 9B selection session with fresh model responses.

The broad conversation, runner and audio suites passed 294 checks before the
final filter change. The overlapping audio, API and runner suites passed 152
after it (`finalSuite.log` and `filteredSuite.log`). The paired trials used
synthetic audio and immediate test approvals. Hardware acceptance remains open.

### Ordering spoken file choices (2026-12-21)

Both local models used the same tools, permissions and prompt logic. After a missing
utility and a complete folder listing, Agency lets the model decide whether to read
or ask. It saves the spoken answer guidance for the answer. Short requests of up to
320 characters are restated at user priority after the listing. Longer ones stay
intact in the original turn. The reminder stays out of saved history. Listing text
never becomes a system instruction. The 9B model used bullets and 27B used inline
choices in the reversed trial. Both formats remained available.

With Friday listed first, the synthetic speaker asked for Monday first and then
chose the second option. Both agents said each option once, waited for approval,
read Friday alone and returned Maple Hall. Piper output went through local speech
recognition. The 27B transcript rendered “pickup” as “kick-up” but preserved the
destination. Question times include the initial checks. Answer times start at selection.

| Local Ollama | Trial | Question audio | First answer audio | Decoded destination | Evidence |
| --- | --- | ---: | ---: | --- | --- |
| qwen3.5:9b | Reversed | 31.697 s | 3.793 s | Maple Hall | reverse9B.log |
| qwen3.8:27b | Reversed | 24.897 s | 5.192 s | Maple Hall | reverse27C.log |
| qwen3.5:9b | Free order | 8.145 s | 3.940 s | Maple Hall | plain9C.log |
| qwen3.8:27b | Free order | 8.736 s | 4.964 s | Maple Hall | plain27C.log |
| qwen3.5:9b | Numbered | 31.586 s | 4.052 s | Garden Room | number9C.log |

The first reversed 9B lookup included a 9.314 s GPU retry. Runs included model
loads and concurrent tests. Treat these as individual observations. Six matched
9B replays of the listing decision used 11,568 input tokens versus 11,969 previously
(3.4% less). Those direct Ollama replays executed no commands. This measures only
the decision step. See `decision9.log` (current) and `safe9.log` (separate).

An earlier prompt placement asked about an unrelated file in the single-match
control (`controls27A.log`). We discarded it. Both final seven-case suites passed
named and single-match reads, ambiguous choices, a probe, rejection, Stop and an
installed utility (`controls9B.log`, `controls27C.log`). A separate free-order run
stopped after the lookup without inventing an answer (`plain9B.log`). A fresh run
passed. Reliability across repeated starts remains open.

The numbered 9B replay had a repeated recognition error plus one incidental change.
Agency treated its own question as a request (`number9B.log`). The follow-up
allows that combination only on a whole replay of at least 36 tokens with equal
length and matching ends. Appended speech and short corrections remain eligible
for interruption. Inline filename choices also get a pause before “or” in speech.
The numbered rerun ignored the echo and heard the selection. The 9B reversed and
control runs preceded the final echo change. The combined backend suite passed
295 tests (`finalBroad.log`). Evidence is under
`%LOCALAPPDATA%\OpenAgency\voice\spoken-context-20261221`. These are synthetic
sessions. Live microphones, loudspeakers and companion hardware still need a listener.

After reloading the local services, the deployed 27B agent ignored a remark to Sarah,
paused for a request for quiet, and recognized both Stop and Stop with a new task
(`live.log`, transcript inputs). Profile names suggesting coding did not enable coding
resume. Health checks passed on the web, backend and companion relay.

The frontend profile suites passed 26 checks and TypeScript passed. Playwright
opened Integrations, selected Models and followed Manage models. The first check
found two badges from a stale development bundle. After restart, one of two fixture
profiles qualified. The renamed model declared 768 dimensions and the chat alias
contained an embedding brand without declaring support. See `ui6.log` and
`integrations.png`. The separate connector history request returned HTTP 422
on the live page. The isolated badge check used empty history. It does not verify
connector history or retrieval quality.

### Scoped reports after spoken corrections (2026-12-21)

The [paired voice trial](../evals/README.md#correct-a-delegated-workflow-during-review)
used local Ollama, Piper, two local speech recognizers, the paired WebSocket and
disposable native workflows. We first ran the guided recovery on the daily and
Gemma profiles. Both returned River Park. The guided task supplies the lookup
and guide commands. For the harder `--discover --handoff` trial the worker kept
the ordinary Main Agent instructions and only the terminal grant. It received
the utility name, a help directory, the input path and the native final-read
evidence contract. It had to locate the procedure itself.

During the Dinner Check review, the device received HTTP 403 when it tried to
approve. Echo and an aside left the review pending. A request for quiet left
work intact. A spoken switch to Lunch Check cancelled the old parent, child
and review. Replaying the same recording produced no duplicate launch. The
old cue returned 409 and the late approval returned 404. Each replacement had
four approvals and four matching receipts. It checked for the absent utility,
listed the help folder, read the procedure and read the lunch file. Two shell
checks printed an explicit missing marker and returned zero. The fixture checked
that marker. Gemma used a plain lookup that returned one.

The downstream agent had zero tools. Its prompt included the original file
input, the declared result and the schema constraints. The worker, report and
parent agreed on the exact path and place. All three decoded outcomes said
Lunch Check completed and River Park. No filename was required in the audio.

| Local Ollama profile | Previous report input | Scoped report input | Reduction | Correction decision | Evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| qwen3.8:27b | 1,807 | 646 | 64.3% | 5.765 s | dailyScoped.log |
| qwen3.5:9b | 1,803 | 650 | 63.9% | 6.642 s | smallFinal.log |
| gemma4:agency-e4b-20261208 | 1,672 | 665 | 60.2% | 5.547 s | gemFinal.log |

Reversing the spoken correction on 27B cancelled Lunch Check and completed
Dinner Check. The decoded answer said Maple Hall. The same report used 655
tokens versus 1,828 on replay. The correction took 1.111 s and a subsequent
plain Stop during the answer took 0.762 s (`dailyReverse.log`). Test both
directions when investigating why some recordings need longer verification.

Each measurement replayed just the tool-free report on the same local model
with the previous run-wide command memory and approval records restored from
that execution. The parsed place and source matched in each pair. The replay
did not run another workflow or authorize a command. These are report input
tokens only. The correction interval starts at audio commit and ends at the
WebSocket receipt. Physical time to silence remains unmeasured.

Two tests first reproduced raw command history in the task prompt and unrelated
node output after compaction. An intermediate replay still included the four
approval notes. A declared dependency now scopes the runtime history used for
the task prompt, operational memory query and summary. Explicitly requested
approval data, owner input, the stored execution and original receipts remain
available. See [workflow handoffs](agent-harness.md) for the input schema.

Earlier attempts exposed fixture limits. A directory was mistaken for a file.
The test reviewer initially rejected alternate lookup markers and listing flags.
The comparison script initially failed to parse a fenced JSON response. The
replay now compares parsed results. The first 9B scoped attempt also had a GPU
retry and took 37.7 s for the first worker call. The 198 runtime checks and
20 synthetic reviewer checks passed. The restarted backend passed a scoped
prompt smoke check. The web and backend returned HTTP 200 and the relay was
healthy. These were synthetic sessions with immediate test approvals.

Evidence is in `%LOCALAPPDATA%\OpenAgency\voice\paired-handoff-20261221`.
See `daily.log`, `alternate.log`, `before.log`, `dailyPair.log`, `compare.py`,
`smallScoped.log`, `gemScoped.log`, `suite.log`, `reviews.log` and `deployed.log`.

### Checking a mixed voice correction in parallel (2026-12-21)

The daily 27B paired test switched from Dinner Check to Lunch Check while the
speaker played the pending approval. The first recognition missed the wake phrase
and heard “lunch chat.” The echo-reduced clip and the original mix independently
recovered the wake phrase and “lunch check.” Both had to agree and improve on
the initial score before the local intent check. The new path overlaps those
two decodes when CPU capacity permits. It shares the existing single secondary
slot with other address checks. A busy secondary cannot accumulate recordings.

With six OpenMP threads per decoder, the paired commit-to-decision interval
was 5.509 s before and 5.215 s after. Plain Stop during the answer took 0.909 s
after the change. These are single synthetic observations. On the 24-CPU host
with default thread settings we interleaved eight replays of the same clip
after warm-up. The verification step alone had a median of 3.877 s sequentially
and 3.350 s in parallel. All eight returned the same correction. The replay
loop deliberately delayed commit, so its overall time is excluded.

Echo and speech to Sarah left the review open. A pause returned the quiet decision.
The correction cancelled the original review, blocked late approval and
produced a single replacement. Its four approved terminal receipts led to
the spoken result “Lunch Check workflow completed. River Park.” The restarted
backend also synthesized a 4.46 s, 22,050 Hz Piper sample with the configured
Jarvis voice. Local transcription recovered the time and place. Actual speaker
output, microphone capture and time to silence still need a listener.

All 153 speech, echo, conversation API and runner tests passed (`voiceTests.log`).
Local evidence is under `%LOCALAPPDATA%\OpenAgency\voice\manual-pass-20261221`
in `before.log`, `after.log`, `warm.log`, `trace.py`, `warm.py`, `sample.log` and
`voice-check.wav`. The trial uses `voice_delegation.py --discover --handoff --first dinner`.

## Paired totals and calendar rollover (2026-12-23)

The Windows workstation ran a disposable Linux backend, local Ollama `qwen3.8:27b` at
temperature zero with a 12,288-token context and thinking off, Faster Whisper small.en
and the local Jarvis Piper voice. A synthetic companion streamed existing recordings
over the paired voice socket. The test owner reviewed bounded scratch-file reads.
The comparison bypassed only the final CSV or calendar calculation in a test process.
The checks used saved text, read receipts and a transcription of reply audio.

| Source and change | Verified calculation | Model completing the answer |
| --- | --- | --- |
| Scores file with an archived namesake | 44 | 44 |
| Changed file, Pine only | 22 | 22 |
| Quoted label, negative amount and decimals | 210.1949 | Proposed another command outside the fixture approval |
| Design Review at 09:45 UTC | 17:45, Cedar Room | 5:45 PM, Cedar Room |
| Reordered export, Design Review moved to 22:40 UTC | 06:40 on December 11, Maple Room | Incorrectly said 10:40 AM on December 11, Maple Room |

The calendar cases each used one model call with the calculation and two without.
Both arms clarified duplicate event names. The paired token received HTTP 403 on
approval, Stop prevented execution, and a late approval returned HTTP 409. Both
missing-CSV trials proposed a recursive search beyond the fixture's permissions.
Those attempts did not establish recovery. Retain the exact calculations.

When Pine identified different rows in two fields, both original arms proposed
summing the first field before the user chose it. The 9B model also chose a subtotal
despite a prompt pointing out the ambiguity. For an exact spoken subtotal request,
Agency now checks matching row sets in the complete reviewed CSV or TSV. Distinct
sets prompt a choice by header. The model still selects the operation. No new
capability or second model call is needed to ask the question.

The [inventory replay](../evals/README.md#compare-spoken-inventory-reports) tests
this with office and team. The owner then requests a fresh team total. The file
changes at the same path, moves the team column and changes its total from four
to seven. The original 9B proposal assumed the old layout. The refreshed working
view keeps the previous receipt available through context and omits its rows
from the initial reread request. The test requires an approved read of the new
contents and checks speech independently of displayed text.

All eight turns passed with one model call and one approved file read each.
The first turn asked “Do you mean the office column, or the team column?”
The second spoke seven. A shorter question had merged “office or team”
into “Officeful Team” on independent transcription. The measurements below
are seconds from WebSocket commit or upload submission to the first **answer**
sample on the server, including scripted review. They exclude device playback.

| Ollama model | Input | Question | Fresh total | Evidence |
| --- | --- | ---: | ---: | --- |
| qwen3.5:9b | Paired WebSocket | 5.10 | 3.60 | `final9live.log` |
| qwen3.5:9b | WAV upload | 4.94 | 4.21 | `final9uploaded.log` |
| qwen3.8:27b | Paired WebSocket after changing models | 19.00 | 6.26 | `final27live.log` |
| qwen3.8:27b | WAV upload with model loaded | 6.76 | 4.22 | `final27uploaded.log` |

These are single runs with different load states. The 27B cold turn needs a
repeat with acknowledgement timing. The focused backend suite passed 258 tests
(`snapSuite.log`), including stale evidence retrieval, approval, and routing.

The evidence directory is `%LOCALAPPDATA%\OpenAgency\voice\paired-shortcut-check-20261223`.
The `calendar` and `csv` folders contain the original recordings, comparison scripts,
JSON receipts and reply WAVs. Spoken names still need a listener. In separate
synthetic clips the recognizer heard “Regent” for “region” and “office time”
for “office Pine.” These trials did not exercise a microphone or speakers.
