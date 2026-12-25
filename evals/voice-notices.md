# Spoken answers from a plan and a changing notice

December 24, 2026 · [Run the trial](README.md#spoken-plan-and-organizer-notice) · [Acceptance checklist](../docs/ollama-voice-assistant-uat.md)

## Request and evidence

The same synthetic English recording asked the Main Agent to check for
an unavailable utility, locate and read only the workshop plan, then check
the organizer's web address for the time, room and check-in requirement.
The local plan said 9:15 a.m., Coral Studio and a printout of the schedule.
An unrelated tea list was in the same folder. The recording supplied
neither filename, web address nor any answer.

| Notice | Evidence needed for a correct answer |
| --- | --- |
| Confirmed | The organizer replaces all three details with 11:20 a.m., Maple Hall and photo ID. |
| Partial | The notice moves the event to 2:30 p.m. at River Park. Only the local plan names the required printout. |
| Conflict | The two organizers disagree on 10:30 a.m. versus 3:30 p.m. The time is unconfirmed. Both agree on Garden Room and photo ID. |

Confirmed and conflict used the recorded upload endpoint. Partial used
the same recording in 200 ms PCM frames over the paired WebSocket at
microphone speed. All three used Faster Whisper small.en, native Windows
Ollama, the actual conversation and review endpoints and the paired Jarvis
Piper stream. A separate recognition pass decoded the reply. The server,
scratch files, conversations and pairing were disposable. The shell was
Bash in a Linux container on Windows. The local HTTP publication used a
real page and a controlled notice. No public website or external account
was needed.

The trial checks command scope and the complete plan, a single successful
notice fetch, the returned page contents, the saved reply and the decoded
speech. The final runs also checked the number of requests received at
the HTTP server and the client it observed. The automated wording checks
are specific to these fixtures. We inspected the actual replies for
incorrect claims and missing uncertainty.

## What changed

One Qwen reply said a fallback program had fetched the page because two
other clients were absent. The second client was installed. A successful
`A || B` receipt alone cannot establish which branch ran. The original
run had no request client log. The reruns record the HTTP client
independently. Qwen also read a web address, the old plan and the new
details more than once. Reading raw URLs can still be appropriate when
the owner asks for one.

We compared instructions using identical read results, then repeated the
whole task. Moving the instruction had little effect on the confirmed
case. A blanket shortening introduced errors on separate everyday
controls. Qwen promised seats without knowing the family size and charged
a per-order fee three times. Those changes were discarded. Its original
answer about a pass balance already missed a refund. That error remains
open and the comparison provides no evidence of better arithmetic.

The revised instruction applies on a resumed voice turn with tool calls,
outside the existing calculation guidance. It asks for the requested
outcome and uncertainty and leaves the process and raw links for explicit
requests. Initial answers and typed prompts keep their existing guidance.
No tool, service call, special treatment for a model or post-processing
of the saved answer was added.

## Measured results

The longer request used `gemma4:26b` and `qwen3.8:27b` at temperature
zero with a 12,288-token context and thinking off. Each row compares a
fresh conversation before and after the change. Total tokens include
prompt and generation on every model call. Reply tokens count only the
final generation. [Per-run measurements](voice-notices.csv) include the
time to first PCM and the client observed by the test server where available.

| Model | Notice | Calls each | Total tokens before → after | Reply tokens before → after | New speech length |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma | Confirmed | 5 | 7,841 → 7,691 | 39 → 34 | 4.9 s |
| Gemma | Partial, streamed | 5 | 7,853 → 7,700 | 40 → 41 | 6.0 s |
| Gemma | Conflict | 5 | 7,869 → 7,714 | 69 → 55 | 9.2 s |
| Qwen | Confirmed | 6 | 13,186 → 12,860 | 169 → 80 | 17.6 s |
| Qwen | Partial, streamed | 6 | 13,173 → 12,894 | 214 → 59 | 12.5 s |
| Qwen | Conflict | 6 | 13,214 → 12,903 | 257 → 111 | 21.8 s |

All six revised replies and their decoded speech contained the requested
facts. Both models used the plan to recover the printout requirement and
reported the unresolved time when the organizers disagreed. Each read the
notice once. Gemma used Patchright. Qwen tried an unavailable `curl` first,
then used wget twice and Python once across the three runs. Neither
claimed an unsupported fallback in the new answers. Qwen still volunteered
some process details.

Across the three requests, final reply tokens fell from 640 to 250 for
Qwen and 148 to 130 for Gemma. Total tokens fell by 2.3% and 1.9%
respectively. First PCM varied with model loading and other work on the
host. It includes automatic fixture review and runs from upload or the end
of the streamed request. These single samples cannot establish a speedup.

## When to guide a linked read

A second recording asked what to change tomorrow and explicitly mentioned
a linked notice. With the earlier directory reminder, Gemma sometimes
asked in prose whether it could read the plan, leaving no actionable
review. Removing both reminders let it read the plan but it then issued
invalid browser calls. We removed the directory reminder and kept the
browser argument guidance for when a successful read actually returns
a URL. A separate regression test checks that reviewing a listing leaves
the next file read subject to its own review.

Both models then listed the directory, read the plan and opened the notice
once through Patchright. Gemma went from five calls and 7,716 tokens to
four and 5,917. Qwen stayed at four calls and went from 7,868 tokens to
7,735. The longer recording above did not trigger either reminder.

Seven additional transcript controls per model checked a requested URL,
the exact read command and evidence line, source order, spelling, a pickup
time, a departure decision and the browser argument name. Both models
still provided requested URLs and commands. Gemma answered the argument
name correctly without consulting the catalog. That answer cannot establish
that a catalog lookup occurred.

## Separating names in speech

The model comparison above and the CSV used the original pronunciation
settings. In the shorter request, Qwen put the old venue in parentheses
after the new one. The decoder heard “Maple Hall's Coral Studio.” Asking
the model to omit old values produced the same problem. We discarded
that instruction. English Piper now pauses before a trailing parenthetical
phrase in prose. This leaves the saved text, code, links and numeric
expressions intact.

We replayed nine saved answers through both paired PCM and WAV with
`paired_readback.py` before and after the pacing change. In each of the
18 pairs the audio samples matched across formats and the saved answer
was unchanged. These are comparisons of specific words in the decoded
speech. The full replies did not transcribe verbatim.

| Saved words | Decoded before | Decoded with the pause |
| --- | --- | --- |
| Maple Hall (was Coral Studio), first wording | Maple Hall's Coral Studio | Maple Hall, was Coral Studio |
| Maple Hall (was Coral Studio), second wording | Maple Hall was Carl Studio | Maple Hall, was Coral Studio |
| North Pier (formerly East Wharf) | North Kia, formerly East Wharf | North Pier, formerly East Wharf |
| Birch Gate (previously Oak Lane) | Butchgate, previously Oak Lane | Butchgate, previously Oak Lane |
| Willow Room (was Cedar Hall) | Willow Room. We'll see the whole | Willow Room. We'll cede a hall |

The other four answers covered the disputed time on both models, the
unchanged printout and a confirmed change without an aside. All retained
the requested facts. On a fresh end-to-end repeat of the short recording
with pacing, Gemma used 5,916 tokens and Qwen 7,729. Both took four calls
and made one browser read. The decoder distinguished the two venues in
Qwen's reply. It still misheard other words including “notice.” The
replay cannot isolate pronunciation from recognition errors.

## Limits

Earlier fixture guards refused legitimate options for a directory listing,
an absolute path inside the scratch folder and variations of a terminal
fetch. Those attempts stopped before approving the proposed command.
The fixture now accepts a narrow set of reviewed commands targeting only
the disposable inputs. The application has no list of these commands.
The measured runs use complete trials after the relevant fixture changes.

This test does not measure the owner's microphone, audible latency,
personal browser session, glasses, background operation or network
conditions. A listener must still check the actual speech on the device.
