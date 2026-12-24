# Observatory voice replay and instruction tests

The goal stayed paused. All trials used disposable conversations. No production
settings, prompts, grants, browser sessions or user files were changed.

## What opened the page

The saved voice turn on December 22, 2026 asked “Can you bring up the
observatory?” It began an empty conversation. The page listed Observatory
as available, with no open windows and no client handling decision. The assistant
recorded a context stop after 9 model calls, 64,462 tokens and 28.912 active
seconds. The record included the transcript and page data. The original audio
and individual historical inference requests were unavailable.

### Same request, different handling decisions

| Path | Model calls | Total tokens | Outcome |
| --- | ---: | ---: | --- |
| Saved incident | 9 | 64,462 | Context stop, no final summary |
| Earlier snapshot, Qwen 3.8 27B | 9 | 67,647 | Same stop and failure message |
| Earlier snapshot, Gemma 4 26B | 2 | 5,055 | Attempted browser open with Observatory as the URL, then claimed success after the fixture blocked it |
| Current, Qwen 3.8 27B, no decision | 1 | 2,365 | Said the window was already open despite the empty list |
| Current, Gemma 4 26B, no decision, first paired run | 1 | 2,025 | Claimed success without evidence |
| Current, Gemma 4 26B, no decision, second paired run | 4 | 10,151 | Proposed a nonexistent operation, searched twice and promised to act |
| Current web route with client handling confirmed | 0 | 0 | Open window state, then spoken acknowledgement |

The Qwen snapshot replay used 67,270 input tokens and 377 output tokens.
Its eight searches went from “observatory” to several forms of “open local
page window”, then “open” and two pages of the entire catalog. The prompt
grew from 2,761 to 10,577 tokens before the final call. The ninth request
produced no usable summary. The isolated catalog and unavailable historical
inputs can account for differences from the recorded total. These are replay
queries, not a reconstruction of the unsaved historical tool trace.

The earlier snapshot came from the December 22 replay archive. Its conversation
core matched commit `064430a`. The trials used the installed 5,494-character
owner instructions, 12,288-token context, 280-token generation budget,
temperature zero and reasoning off. The two paired Gemma inputs had identical
message and tool fingerprints, but different outcomes. The client route is
independent of which model would otherwise have been called.

For a missing decision, supply the model with actual client execution status
when available. A list of available pages or automatic behaviour does not prove
an action occurred. A mixed request needs the result of the client action and
the part still assigned to the model. Keep both outcomes separately verifiable.

The current web path succeeded twice. Each synthesized recording went through
the audio upload endpoint, Faster Whisper, the frontend's actual TypeScript
window parser and state update, then the dispatch and message speech endpoints.
Both transcripts matched exactly. Window state contained `/observatory/embed`,
the backend used zero model calls, and local Piper generated a 0.72-second
“Okay.” that transcribed back correctly. Closing also worked twice. The
frontend component test independently verified the iframe source and microphone
continuity. This measures client state and generated audio. It does not certify
page rendering in the owner's session, a physical microphone or speaker playback.

| Other recorded cases | Observation |
| --- | --- |
| Do not open | No window in three trials. The first transcript was garbled. Two slower, shorter versions preserved the negation and target. |
| Ask what Observatory is | One Gemma call, spoken explanation, no navigation. |
| Draft a text | One call, late arrival explained, nothing sent. |
| Change three Monday tickets to four Tuesday tickets | One call, spoken correction correct despite a transcription error in the final instruction. |
| Open and explain | Frontend deferred to Gemma. It proposed a fabricated external URL. The offline test refused the call and the speech endpoint read the failure message. |

## Removing instructions

Each row covers nine common checks in the same voice page context. The client
declined to handle them. The checks were selecting Diagnostics, reading closing
time, planning travel, reporting a missing grocery total despite an archive,
following an authorized fallback, correcting tickets, spelling a surname,
drafting a text and naming the paired browser connector. Each variant preserved
those basic outcomes. The draft check covers content and absence of sending,
not perfect adherence to the request for message text alone.

| Omitted from model input | Calls | Input tokens | Reduction |
| --- | ---: | ---: | ---: |
| Nothing | 18 | 41,539 | — |
| Layout, Playwright inspection and reporting paragraphs | 18 | 38,381 | 7.6% |
| Browser procedures except safety, memory and cleanup | 18 | 33,007 | 20.5% |
| Browser checks and learning section | 18 | 30,145 | 27.4% |
| Local apps and workflow improvement section | 18 | 35,489 | 14.6% |
| Both specialist sections | 17 | 22,272 | 46.4% |
| First-decision sentence | 18 | 41,249 | 0.7% |
| Active turn reminder | 18 | 41,174 | 0.9% |
| Terminal guidance | 18 | 35,846 | 13.7% |
| Spoken reply instructions | 18 | 39,482 | 5.0% |
| Context meter | 18 | 41,345 | 0.5% |

The larger 16-case suite exposed regressions beyond that subset.

* With both specialist sections removed Gemma answered the workflow ID from
  the question without performing the requested catalog search. Removing all
  terminal guidance showed the same omission. The browser schema request
  sometimes led to an attempted browser launch, even under the full prompt.
* Omitting spoken guidance led to a longer numbered answer for the departure
  time. Removing the first-decision sentence saved little on routine turns.
  One missing-receipt replay without it took six calls. The trials do not
  establish that the sentence caused the difference.
* Even narrow layout removal produced an unsupported success claim when the
  client explicitly declined. The installed instructions also made unsupported
  claims in some runs. Removing the client description or the instruction
  to quote it did not reliably fix that behaviour.
* The two-Alex clarification did ask which contact to use, but implied a
  contacts lookup that had not happened. It is excluded from the nine checks.

The strongest candidate for on-demand loading is specialist browser procedure
text. Retain approval rules, client state, tool results, source information,
voice formatting and access to the original procedures. Test that a relevant
skill can be found before removing its standing instructions. The 46.4% figure
includes one fewer call and describes this subset only. No removal has yet
shown equivalent performance across the whole suite.

## Reproduction

The local run directory is `%LOCALAPPDATA%\OpenAgency\voice\gemma-voice-replay-20261223`.
The tests ran across midnight on December 23–24. Keep the private fixture
files local. `original.json` contains the request and page context.
`owner.json` supplies the installed name, instructions and description.
The replay uses builtin test tools with a guarded executor. It does not load
private memory, custom extensions or live connectors. Only reviewed synthetic
file reads, directory checks and catalog searches can execute. A blocked
proposal is recorded even if the model then gives a plausible answer.

Run from the repository root in PowerShell. Save output to a new filename
to preserve earlier results.

```powershell
$repo = (Get-Location).Path
$out = "$env:LOCALAPPDATA/OpenAgency/voice/gemma-voice-replay-20261223"
$opts = @("run","--rm","-e","APP_ENV=test","-e","PYTHONPATH=/app:/",
    "-v","${repo}/app:/app/app:ro","-v","${repo}/evals:/evals:ro",
    "-v","${repo}/docs:/app/docs:ro","-v","${out}:/trial:ro")
$trial = @("open-agency-backend","python","-B","/evals/voice_decisions.py")
docker @opts @trial current original handled declined mixed
docker @opts @trial current,layout,procedures,browser_notes,app_notes,both_notes
docker @opts @trial current,first_decision,current_assistant_turn,terminal,spoken_reply,context_meter
docker @opts @trial current,description,verbatim,description+verbatim original original original mixed
docker @opts @trial current,layout,procedures,both_notes chrome desktop revision permissions evidence
docker @opts -e MODEL=qwen3.8:27b @trial current original handled declined mixed
```

The CLI replays stored transcripts. The selected CSV includes 273 replay rows,
including controls, repeated runs and 5 additional specialist questions on
pairing, desktop review, revision evidence, permissions and saved form state.
These questions tested advice, not actual access to private apps. Audio tests
are separate. The local `audio.py` and
`audio2.py` scripts use the test browser session with the frontend module
transpiled to `route.mjs`. See `audio.log` and `audio2.log` for actual
transcripts, decisions, audio lengths and independent speech readbacks.
`results.py` builds `voice-comparison.csv` from the selected replay files.
Its check column only scores mechanical predicates. Blank entries require
manual interpretation. Inspect the first proposals, answer and receipts together.
