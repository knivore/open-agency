# Correcting a delegated task while the approval is playing

December 24, 2026 · [Replay instructions](README.md#correct-a-delegated-workflow-during-review) · [Acceptance checklist](../docs/ollama-voice-assistant-uat.md#5-let-workflows-delegate-and-consume-results)

## A correction hidden by the speaker

In the first Qwen trial, switching Lunch Check to Dinner Check succeeded.
In the other direction, the recorded correction reached the recognizer as
“Approval requested. Stop and run the lunch check workflow instead.”
The opening words came from Agency's speaker. The system treated this as a
new request and did not cancel the pending dinner task. Gemma reproduced
the same mixed transcript. No original command executed in these trials.

When a complete opening sentence matches the current spoken cue and the
remaining words contain a Stop with a follow-up, Agency checks the audio
again. The existing echo filter must first find the outgoing waveform in
the capture. The second transcription, without name hints, must agree on
the complete remaining instruction in the same language. A mismatch stays
out of chat. The local model must still decide who is being addressed.
The selected review must belong to the target turn. No additional tool,
prompt example or workflow name is needed.

The saved failing mixture gave the same result through final transcription
and desktop preview. With the playback reference both recovered the full
correction. Substituting a silent waveform left both uncertain. Neither
could act without a local judge. The additional recognition takes time.
The single replay took 2.89 s for final transcription and 1.98 s for preview,
including the original pass. These numbers exclude intent and workflow work.

## What the workflow could see

The disposable owner approved the protected launch. A separate execution
reviewer could approve each command. The paired device got 403 when it
attempted to approve a command. During review the recorded speaker echo
and “Stop, Sarah, that's my chair” both left the command pending. A spoken
pause quieted playback only. The explicit correction cancelled the parent,
child and pending review. The old prompt returned 409 and late approval
returned 404. Resending the recording used the same replacement request.

The replacement had only the existing terminal grant. It had to verify
that the named executable was missing, list the authorized help directory,
consult its procedure and read the requested file. The two output fields
had to match one complete receipt. A downstream model received the file
input, verified place and source, with no tools or intermediate commands.
The parent had to agree. A separate transcription of Jarvis Piper audio
had to contain the selected place and exclude the previous one.

The first fixture wording left “installed” ambiguous. Gemma proposed a
Python package check. Other early proposals included searching directories
on PATH or piping help text. The reviewer did not authorize these. The
updated fixture requests executable lookup and the original status.
Qwen printed the status of a failed lookup with a successful `echo`.
The fixture verifies the exact printed failure and empty stderr for that
form. It accepts no additional shell expansion. This test-only change does
not affect Agency's execution policy.

## Model contention

In an early Qwen trial the tool-free report took 14.63 s to return 21
tokens. Ollama logged a concurrent 13.92 s chat call. Those logs do not
identify its caller. A controlled test separately reproduced a priority
gap. After chat dispatch, a background review held the runner during a
voice-launched workflow model call. The native executor now marks that
call as part of the voice response, including after a human approval.
The existing background mechanism releases the model and permits later
review. It never repeats the command or holds priority across a review
wait. The focused test failed before the change and passed afterwards.
This coordination applies within one backend event loop.

## Reusing the evidence already in the turn

On the first paired rerun after fixing overlap and priority, both Gemma
directions and Qwen lunch to dinner finished with four approved commands.
Qwen dinner to lunch cancelled the right review but proposed reading the
same file a second time. The reviewer refused the fifth request. The
workflow had a complete, verified read and still had its terminal grant.

We replayed each model's actual final worker request from a typed run
against local Ollama. Each variant used the same tools, messages, command
receipts and output contract. Twelve fresh path substitutions per model
included four changes of both file and place. The two variants in each
pair alternated order. Only an exact JSON object with both fields and no
tool call counted. No proposed command ran. These are controlled variations
of one assignment, not twelve independent user tasks.

| Last worker call | Gemma 4 26B exact | Qwen 3.8 27B exact |
| --- | ---: | ---: |
| Original | 12/12 | 9/12 |
| Omit completion status | 9/12 | 12/12 |
| Send the mirrored agent prompt once | 12/12 | 12/12 |
| Also omit the terminal display text | 12/12 | 11/12 |

The compatibility layer fills both `system_prompt` and `instructions`
when only one was supplied. The native workflow executor now sends
identical text once, saving 162 Gemma or 161 Qwen input tokens per
measured worker call. Distinct instructions, task requirements, the
completion status, shell results and authority stay intact. No forced
final answer or extra inference step was introduced. Removing the status
had looked promising in an earlier six-path Qwen pilot. The Gemma
regression ruled it out.

## Full voice reruns

Both switches passed with each model. Each trial used fresh paths and
reviews. The agent found the procedure and read the requested file once.
Gemma used `which`. Qwen used `command -v` and printed its status.
In all four runs, the final answer and the decoded speech named the
corrected place, the original task executed zero commands, and retrying
the correction reused the same review within 6–7 ms.

| Model and switch | Heard in reply | Correction accepted | New review ready | Report call | Stop decision |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma dinner → lunch | River Park | 3.31 s | 4.35 s | 0.34 s | 0.96 s |
| Gemma lunch → dinner | Maple Hall | 1.91 s | 2.74 s | 0.38 s | 0.99 s |
| Qwen dinner → lunch | River Park | 3.39 s | 4.83 s | 0.70 s | 0.94 s |
| Qwen lunch → dinner | Maple Hall | 2.22 s | 3.45 s | 0.76 s | 1.00 s |

Correction times start at the same audio commit. Stop is measured from a
separate commit during outcome playback to the server's quiet decision.
Switching to Gemma added 10.67 s of preload wait to the initial launch.

| Foreground model input tokens | Before removing duplicate | After | Output tokens after |
| --- | ---: | ---: | ---: |
| Gemma dinner → lunch | 10,583 | 9,486 | 289 |
| Gemma lunch → dinner | 10,600 | 9,466 | 289 |
| Qwen dinner → lunch | 12,640 (incomplete) | 12,131 | 374 |
| Qwen lunch → dinner | 13,233 | 12,183 | 391 |

The three comparable completions used 34,416 input tokens before and
31,135 after, down 9.5%. These are single runs, with small differences
in paths, shell output and model responses. Each successful run included
11 Ollama calls for the two launches, the interruption checks, the
cancelled worker, five replacement worker calls and the report. The
incomplete run stopped at ten calls. Only the replacement ran commands.
The Gemma dinner → lunch rerun also recorded two background workflow
reviews after the report, adding 10,908 input and 588 output tokens
(20,394 input total). The other runs recorded no completed background
reviews within the measurement window. Later reviews are outside it.

The automated checks passed in the backend test environment and on the
Windows host, respectively (312 Python tests and 29 playback tests).

```sh
python -m unittest tests.test_recorded_speech tests.test_playback_echo \
  tests.conversations.test_api tests.test_native_execution_engine \
  tests.test_workflow_reviews tests.test_llm_registry tests.test_ollama_runner_recovery
node --test tests/voice_companion_playback.test.mjs
```

## Scope

The tests used a disposable FastAPI backend in Docker on Windows, native
Windows Ollama, Faster Whisper small.en, Jarvis Piper, and the native
workflow engine with Bash in the container. The same synthetic English
WAVs made with Sound went through the paired WebSocket at real-time
speed. The driver supplied a device wake hint and mixed outgoing speech
at 8% amplitude. It did not run a physical wake detector, microphone or
speaker. Commit times exclude the duration of the recording. Owner
acceptance, actual time to silence and battery behavior are still open.

## Hands-free browser interruptions

[Repeat the paired browser trial](README.md#interrupt-a-workflow-in-the-paired-browser)
on a disposable backend. In this second series, a 390 × 844 Chromium
page ran the shipped capture worklet, wake detector, WebSocket client,
request picker and Web Audio player. We fed recorded “Hey Jarvis” and
request WAVs through a microphone stream. Chromium ran muted. A second
local recognition pass decoded the actual final PCM response fetched
by the page. These trials used clean input without simulated speaker
leakage. The earlier mixed-audio trials cover that separate condition.

The test owner approved the chosen workflow. While the delegate waited
for its first command review, a new wake and an aside addressed to Sarah
left that review intact. We replayed the review and spoke a correction.
In all four completed corrections the original parent and child were
cancelled with zero completed commands. Only the replacement received
command approvals. It probed for the missing executable, listed the help
folder, read the procedure and read its own file. The tool-free report
and parent output matched the place and source. The browser fetched one
final reply. Each decoded reply identified the corrected workflow and place.

| Model | Changed request | Accepted after commit | Final speech response after commit | Decoded place |
| --- | --- | ---: | ---: | --- |
| Gemma 4 26B | Dinner → lunch | 1.38 s | 6.52 s | River Park |
| Gemma 4 26B | Lunch → dinner | 1.43 s | 7.77 s | Maple Hall |
| Qwen 3.8 27B | Lunch → dinner | 1.46 s | 9.51 s | Maple Hall |
| Qwen 3.8 27B | Dinner → lunch | 1.97 s | 10.49 s | River Park |

Each row is one local run. Final response time includes simulated reviews.
It measures the browser receiving the speech response headers. The first
Gemma and Qwen trials started the replay before the next wake. Subsequent
trials replayed it just after the wake to increase overlap.

The long correction could outlast the spoken review. An intermediate Qwen
trial failed our cutoff assertion when the last buffer ended naturally
264 ms before correction acceptance. We stopped that trial before completing
the replacement. The four rows above measure acceptance and completion.
Only the shorter Stop trial below tests an explicit playback cutoff.

| Spoken Stop during review | Browser called stop | Review audio ended | Server acceptance received |
| --- | ---: | ---: | ---: |
| Gemma, Dinner Check | 963 ms | 971 ms | 965 ms |
| Qwen, Lunch Check | 993 ms | 1,000 ms | 994 ms |
| Qwen, Dinner Check | 1,033 ms | 1,040 ms | 1,034 ms |

Times start at the browser's recording commit and exclude speech and
endpoint detection. All three runs cancelled the parent and child, left no
pending launch and executed no command. The browser fetched a separate
confirmation. The decoder heard “Stop requested, completed actions are
retained.” Web Audio source events cannot establish physical silence or
latency on a paired phone, a Bluetooth speaker or glasses.

## Switching requests during a wake

The request picker remained usable after a wake while the microphone
was confirming speech. A regression test switched the request after
the first 80 ms frame. Before the fix the second frame opened a recording
with the new review's message and Stop target. Now a selection change
rearms the wake detector and clears the pending audio. A new wake can
address the selected review. The normal transition from a progress cue
to the answer on the same turn still works.

On both models we also switched from the completed reply to the stopped
request during a fresh wake and fed a recorded Stop. The paired page
kept the selection and sent no fourth WebSocket or recording. The
automated test covers switching to a still-pending review. Repeat both
selections with the owner's devices before signing off.

## A lost recording receipt

[Run the reconnection cases](README.md#recover-a-lost-voice-receipt-in-the-browser)
with the same disposable owner and the paired browser. A test wrapper
closed the real WebSocket after the service saved a Stop and replacement,
before the acceptance frame was sent. The fixture checked that the next
submission retained the recording ID, stopped turn and replacement ID.
The owner could still approve the corrected workflow while the companion
was disconnected.

**Four-second outage.** Before the change, Chromium opened another socket
while offline, exhausted its automatic retry and displayed “Recording
ready to retry.” After the change, an offline browser waits for its existing
connection signal before spending that retry. The original 12-second
fallback used by the event stream bounds the wait. No extra attempt, model
call or tool is required. Discarding the clip or forgetting the pairing
cancels the wait. Hiding the page or muting a hands-free recording leaves
the clip for manual retry. These controls cannot undo a request already
accepted by Agency.

**Two lost receipts.** The browser used its one automatic retry. Both
responses were dropped. The driver waited for the replacement's completion
in the owner's chat before selecting **Retry recording**. It checked the
one saved Stop, the original and replacement launch counts, one completion
for the replacement and one final speech response. It also checked a
separate question after recovery using a fresh recording on the same pairing.

An early follow-up trial used an older recording named `math.wav`. The
question was “What is two plus two?” and Gemma answered 4 correctly. The
test expected 42 and rejected the run. We verified the recordings and
now check the transcribed question before scoring the answer.

The four matched trials used independent disposable chats on Windows,
the same recorded inputs and the production browser companion in muted
Chromium. Each corrected workflow used four approved commands and passed
the place and path to a tool-free report. We observed one execution of
the replacement and one final speech response for it. A separate recognition
pass checked the place and the answer to the new question.

| Model | Interruption | Same receipt after resend | Final response after first commit | Decoded place | Next spoken answer |
| --- | --- | ---: | ---: | --- | --- |
| Gemma 4 26B | 4 s offline, automatic retry | 11 ms | 7.76 s | Maple Hall | 42 |
| Qwen 3.8 27B | 4 s offline, automatic retry | 13 ms | 11.45 s | Maple Hall | 42 |
| Gemma 4 26B | Two losses, manual retry | 8 ms | 7.52 s | River Park | 42 |
| Qwen 3.8 27B | Two losses, manual retry | 21 ms | 9.85 s | River Park | 42 |

The resend column measures only the recovery exchange. The next column
starts at the original correction commit and ends at the browser's final
speech response headers. It includes the outage or the wait for the
workflow to finish and the simulated reviews. It excludes the time spent
speaking, which varied by clip. The four-second case used Chromium's
offline mode. The second case dropped only the acknowledgments. Neither
measures audible output on physical hardware.

One Gemma startup in the outage series took 30.29 seconds for the first
launch model call, including 29.01 seconds reported as Ollama model load.
The corrected request used the already loaded model. Keep that startup
cost separate when testing an owner who speaks immediately after pairing.
The [Ollama timeline and immediate replays](companion-standby.md#first-speech-after-a-model-switch)
separate that wait from recognition, decoding and output.

In a repeat with the browser audio analyser, both companions ignored the
aside and recovered the correction after four seconds offline. The original
command never executed. Both replacements checked for the missing utility,
found and read the local guide, and verified the correct file. Whisper
recovered the corrected location and then 42 from the next independent answer.

| Model | Receipt | Launch review | Workflow review | Corrected answer | Readback |
| --- | ---: | ---: | ---: | ---: | --- |
| Gemma 4 26B | 2.37 s | 9.42 s | 12.73 s | 8.52 s | River Park |
| Qwen 3.8 27B | 1.93 s | 3.17 s | 6.56 s | 9.89 s | Maple Hall |

Times end at the first non-silent Web Audio sample observed for each
stream. The corrected answer starts its clock at correction commit, before
the outage. The other columns start at the original request commit.
Gemma waited 6.46 s for preloading on its initial request. Qwen was already
resident. Neither run played an extra waiting message over an approval.

### Final check before manual verification

On December 24, 2026, both [browser replays](README.md#recover-a-lost-voice-receipt-in-the-browser)
used `-LoseReceipts 2` with a disposable owner and recorded microphone input.
The original workflow reached review. The companion ignored the aside and
accepted a spoken Stop with a replacement. After both confirmations were lost,
the test let the corrected workflow finish before selecting **Retry recording**.

| Model | Correction | First receipt | Correction to answer | Retry to answer | Independent readback |
| --- | --- | ---: | ---: | ---: | --- |
| Gemma 4 26B | Lunch to dinner | 2.27 s | 7.63 s | 0.25 s | Maple Hall |
| Qwen 3.8 27B | Dinner to lunch | 2.71 s | 13.79 s | 0.74 s | River Park |

Each clock ended at the first detected Web Audio signal. The first two
start at the respective recording commits. The last starts just before
selecting Retry. These are two individual observations with muted output.
In both cases the old command ran zero times. The replacement performed
four reviewed commands, completed once and returned one spoken result.
The next question used a new recording and both replies transcribed as 42.

The local companion served all six wake assets. Its hands-free listener
ignored a recorded aside and detected one wake. No audio socket or POST
was opened in this separate wake-only check. Stopping the listener released
the simulated microphone. All 48 browser checks and 233 backend checks
passed. [Physical verification remains open](../docs/ollama-voice-assistant-uat.md#owner-session-in-assistant).
