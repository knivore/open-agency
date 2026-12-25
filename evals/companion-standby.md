# Paired browser startup and reply timing

December 24, 2026 · [Turn timings](companion-standby.csv) · [Replay commands](README.md#time-paired-hands-free-standby) · [File verification](voice-file-coverage.md)

## First speech after a model switch

On December 24 the [workflow outage trial](delegated-corrections.md#a-lost-recording-receipt)
recorded 29.01 s of load in a 30.29 s Gemma call. The Windows Ollama log
shows Qwen finishing a 16.16 s request at 17:56:12, then Gemma becoming
ready at 17:56:28. Only one runner was loaded at each handoff. The Gemma
turn started while Qwen was loading. Its own prompt evaluation and decoding
took 0.92 s and 0.32 s. The log identifies the models and timing but does
not identify which client requested Qwen.

The [immediate replay](README.md#replay-a-wake-after-ollama-unloads)
uses a single configured model per disposable server. In each pair the
other model was initially resident. The first question began immediately
after hands-free startup, then a new chat asked the same question with
the selected model resident. Both pairs used Chromium at 390 × 844, an
existing recorded wake and question, local Faster Whisper and Jarvis Piper.
The answer was 42 in all four trials.

| Model | Runner before startup | Accepted | Receipt | Answer | Remaining preload | Chat load | Prompt + decode |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Qwen | 1.12 s | 1.82 s | 10.99 s | 8.75 s | 19 ms | 0.86 s |
| Gemma 4 26B | Gemma | 0.94 s | — | 1.60 s | — | 16 ms | 0.45 s |
| Qwen 3.8 27B | Gemma | 1.16 s | 1.87 s | 10.98 s | 8.36 s | 16 ms | 1.23 s |
| Qwen 3.8 27B | Qwen | 0.93 s | — | 1.48 s | — | 17 ms | 0.34 s |

Accepted, receipt and answer times start at the browser's recording commit.
An analyser on the running playback graph checks for a sample above 0.005
in absolute amplitude once per animation frame. This excludes the microphone.
It detected the first signal 23–42 ms after the corresponding speech headers.
The other columns are durations inside the model call. A dash means the cue
or wait was absent. These are individual observations on a shared host.
The browser was muted. Human hearing, hardware routing and speaker delay
remain separate checks.

## A long wait before the first result

The paired browser and Android app can play one existing local waiting
phrase 12 seconds after the spoken receipt ends. A later review, answer,
request switch or Stop cancels the timer. The timer cannot initiate any
model or tool call. It leaves Ollama selection and load times unchanged.

For a repeatable handoff test, start a fresh [fixture](README.md#replay-a-wake-after-ollama-unloads)
with `--hold-first-reply 14` and run the two immediate commands. The first
call returns the real answer after at least 14 seconds. The second chat
runs without the hold. To hear the full waiting message before the answer
is ready, use 17 seconds. The fixture logs its own delay separately.

| Model | Added delay | Receipt | Waiting | Visible answer | Spoken answer | Next chat, spoken answer |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 13.23 s | 1.83 s | 15.00 s | 15.20 s | 16.81 s | 1.87 s |
| Qwen 3.8 27B | 4.49 s | 1.89 s | 15.08 s | 15.27 s | 16.94 s | 1.79 s |

All times except added delay start at the corresponding commit. Qwen
spent 8.10 s waiting for the preload, so it needed a shorter artificial
hold. On both first turns the text appeared while the waiting phrase
was audible. The browser allowed the phrase to finish. The answer signal
followed the text by 1.61 s and 1.67 s respectively. All scheduled sources
finished with no cutoffs. Neither next chat played a receipt or reminder.
The [workflow runs](delegated-corrections.md#a-lost-recording-receipt)
also verified the handoff to review and a spoken correction.

An earlier Qwen repeat reached the follow-up window but the driver could
not verify its final PCM marker. That attempt is excluded. The failure
did not recur in three warm repeats. The driver now retains a clone of the
page's own response and checks the marker alongside actual graph activity.
This change passed both pairs above and both corrected workflow trials.
The original failure's cause remains uncertain.

### Android screen off

Use the same disposable server with private HTTPS, the Android companion
and a fresh conversation. Pair, enable hands-free and switch the screen
off. Check the foreground microphone service and empty conversation.
Play the recorded wake phrase. Verify the chime before sending the
question. Record the emulator output, check one saved question, then
wake the display and mute. Verify the microphone service ends.
Compare the relay's authenticated speech requests with an independent
transcription of the captured output. Audio capture can omit silence.
Use relay timestamps for intervals between requests.

On December 24, an Android 15 emulator ran a test build with a separate
application ID and trust limited to the temporary certificate. Both
screen-off trials captured a 740 Hz wake chime, one question and a
verified answer. Mute ended the service in both runs.

- Qwen with the 17-second hold requested the waiting phrase 13.17 s
  after the receipt and its answer 3.43 s later. Offline transcription
  recovered “Request received. I'm still waiting for an update. 42.”
- Gemma with no artificial delay waited 5.43 s for preload. The answer
  request followed the receipt by 6.06 s. The capture contained the
  receipt and the correct equation. There was no waiting request through
  17 seconds of observation after the answer appeared.

The first emulator probe missed a chime with a peak of 340 on a signed
16-bit scale. Restoring the prior wake test threshold of 80 and checking
frequency resolved that measurement error. Only the fixture changed.
The tested app sources also passed the ordinary debug build, lint and APK
signature checks. Lint retained two warnings about older Android versions
and audio route and backup compatibility. The physical phone, Bluetooth
and glasses still need owner acceptance.

## What delayed the reply

The paired browser previously began preparing Ollama when speech arrived.
The desktop and Android clients already requested preparation at microphone
startup. The paired browser now sends the same empty, authenticated POST
once after successful hands-free startup. The request is scoped to the
paired conversation. Wake detection continues while the model loads.
No background timer, new tool, prompt change or model-specific logic
is required. A failed preparation leaves ordinary voice input available.

In a paced first turn, Gemma spent 7.72 seconds and Qwen 7.90 seconds
waiting for an unfinished model load after transcription. Ollama's chat
response alone reported just 16 ms of load time on each. Measuring only the
chat response would have missed the main wait.

| Model | When preparation starts | Recognition | Remaining load wait | Approval audio | First final PCM |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | First audio frame | 1.35 s | 7.72 s | 10.44 s | 10.97 s |
| Gemma 4 26B | Immediately before capture | 2.29 s | 8.80 s | 12.23 s | 12.87 s |
| Gemma 4 26B | 15 s before capture | 1.11 s | 0 s | 2.46 s | 2.96 s |
| Qwen 27B | First audio frame | 1.28 s | 7.90 s | 10.99 s | 12.12 s |
| Qwen 27B | Immediately before capture | 1.37 s | 8.11 s | 11.28 s | 12.48 s |
| Qwen 27B | 15 s before capture | 1.13 s | 0 s | 3.09 s | 4.14 s |

The clock starts at commit after a 5.87-second recording. Approval and
final PCM times include an immediate simulated review. Standby overlaps
idle listening with model loading. The 15 seconds are a trial condition,
never a delay imposed on the user. Speaking immediately after activation
was slower on both samples. Each combination ran once, with model switching,
fresh speech processes and variable host load. The trials establish the
source of the delay and the opportunity to overlap it. They cannot predict
a reliable speedup for a particular owner session.

All 16 turns passed with two model calls, one approved read and a matching
spoken report per turn. This includes a changed-file follow-up and two
additional burst-input pairs using already resident runners. The latter sent
frames immediately, so local speech initialization overlapped less of the
recording. The CSV uses `BasePaced`, `Ready0`, `Ready15` and `BaseBurst` for
the three conditions above and this extra control. An absent acknowledgement
means the review was available before the wait callback ran.

A separate CPU check used the same two recordings, one warm-up and four
interleaved repeats per configuration. The median question and follow-up
recognition times were 1,316 and 1,189 ms at engine defaults, 1,241 and
1,089 ms at six threads, 1,226 and 1,209 ms at eight, and 1,520 and 1,301 ms
at twelve. Both transcripts were stable. Two clips on a 24-CPU host are
insufficient evidence to change the decoder defaults across machines.

## Browser verification

The Browser plugin was unavailable. Playwright drove installed Chromium at
1366 × 900 and 390 × 844. The initial checks used the local companion at
`http://127.0.0.1:8000/voice-companion` with intercepted pairing and
preparation responses. The baseline sent no preparation request.
After the edit, each successful microphone start sent one authenticated
POST with the conversation ID, no body and no ambient audio socket.
The simulated 503 left listening and mute available. The configured camera
choices remained visible. The browser tests for voice-only deployments
also check that the empty camera selector is absent.

For the full trial, use an isolated backend on loopback with a disposable
owner, installed wake assets, local Faster Whisper small.en, Jarvis Piper
and one Ollama profile at a time. Open `/voice-companion`, enter a single-use
pairing code and select **Enable hands-free**. Supply existing recorded
clips through a browser MediaStream. Keep wake detection, the capture
worklet, WebSocket, approval stream and Web Audio playback running normally.
Check for an empty 204 preparation response and zero messages before wake.

- Play the recorded wake phrase, wait for the listening indicator and ask
  what six times seven is. Both models accepted one request and answered
  42. The mobile-sized Qwen run received final speech headers at 1.63 s.
  The desktop Gemma run received acknowledgement headers at 1.85 s and
  reply headers at 9.44 s. Runner residency differed. These are independent
  functional checks. A separate Whisper readback recovered 42 in both.
- For a reviewed task, use the `columns` data in
  [the inventory fixture](voice_inventory.py) and its saved question.
  Wait for the approval prompt. Check the pending request against the
  accepted turn ID and verify zero results before authorizing the literal
  read as the owner. Check the receipt against the entire file. Wait for
  the answer to finish, switch to the `again` data and submit the correction
  through the open follow-up window without another wake phrase. Check a
  new approval and new receipt. Wait for the assistant message belonging
  to that turn because approval returns before the background reply finishes.
- Check non-silent 22,050 Hz PCM and its completion marker, running Web
  Audio buffers, ended playback sources and a live input track. Verify
  **Mute microphone** ends the track. The browser uses simulated input
  and muted output. Physical speakers, microphone echo, Bluetooth routing,
  a locked phone and glasses remain open acceptance checks.

Both reviewed journeys passed. The first reply gave eight clips. After the
file changed, the reply gave five washers and seven for tape. A separate
Whisper pass decoded those quantities in all four browser reply streams.
Each conversation had one microphone capture, two committed requests, two
approved reads and no additional socket while idle. The UI returned to
listening after each answer and released the microphone on mute.

| Chromium trial | First acknowledgement | First review | First reply | Follow-up reply | Audio sources completed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B, 1366 × 900 | 1.88 s | 3.05 s | 9.04 s | 9.24 s | 11/11 |
| Qwen 27B, 390 × 844 | 2.25 s | 6.39 s | 12.78 s | 10.34 s | 13/13 |

Browser times run from each utterance commit to the response headers for
the corresponding speech stream. These runs deliberately waited 5.3 s
after each review prompt began before approving it, allowing it to finish.
The device requested audio with its paired token. A separate fixture owner
approved the commands. The two profiles used different runner states.
Neither browser reported page errors, cut-off audio sources or horizontal
overflow. The complete transcript is shown below the compact request picker.

The first browser probe tried to retrieve an already consumed short cue via
the Chromium debugging protocol. The successful checks instead measured
the audio buffers scheduled in the running Web Audio context and retained
the final stream for transcription. The first file probe also polled too
early after approval. The turn-scoped wait above addressed that test race.

Regression checks passed on Windows with Node 24 and the Docker backend.

```sh
node --test tests/voice_companion_playback.test.mjs
python -B -m unittest tests.conversations.test_api tests.test_recorded_speech
```

The first command passed 28 tests. The second passed 113 tests.

## Waking after model expiry

On December 24, 2026, ten paired Chromium sessions on Windows answered
“What is six times seven?” after Ollama had unloaded the selected model.
All ten saved answers and independently transcribed final audio streams
gave 42. Gemma repeated the result in a second sentence. Qwen gave only
the number. This is a latency and audio transport check. The question
is deliberately simple and does not test reasoning on new tasks.

The paired browser now sends an empty, conversation-scoped capture
preparation request at an idle wake. It reuses the resident runner check
and the in-flight load that the first audio frame would start. An already
running model needs no extra decode. During playback and follow-ups the
browser skips the hint. An idle false wake can still load a cold model.
There is no periodic request, longer keep-alive or change to model prompts.

Each row below is one session, in run order. Times are milliseconds.
Lead measures how far the hint preceded the audio socket. Load wait is
the time the answering call spent waiting for preparation. The last two
columns start at utterance commit and end at response headers for the
acknowledgement and final audio. They exclude the local wake sound.

| Profile | Start reload at | Idle until unload | Lead | Load wait | Acknowledgement | Final |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Qwen 27B default | Audio | 302094 | 0 | 9006 | 1793 | 11642 |
| Qwen 27B default | Wake | 301837 | 1360 | 8456 | 1875 | 11393 |
| Gemma 26B short | Audio | 38042 | 0 | 10053 | 1778 | 12421 |
| Gemma 26B short | Wake | 14927 | 1353 | 5587 | 1738 | 7924 |
| Gemma 26B short | Wake | 14902 | 1273 | 9122 | 1808 | 11473 |
| Gemma 26B short | Audio | 14579 | 0 | 6125 | 1761 | 8310 |
| Qwen 27B short | Audio | 34259 | 0 | 2794 | 1840 | 5548 |
| Qwen 27B short | Wake | 18422 | 1273 | 1675 | 1750 | 4197 |
| Qwen 27B short | Wake | 18462 | 1274 | 1839 | 1750 | 4357 |
| Qwen 27B short | Audio | 18445 | 0 | 3224 | 1742 | 5713 |

The wake request consistently started 1.27–1.36 seconds ahead of the
socket. In the five-minute pair the final answer improved by only 249 ms.
The two short Qwen comparisons averaged 5.63 s at capture and 4.28 s at
wake. The Gemma averages were 10.37 s and 9.70 s with substantial overlap.
Loading Gemma took 9.99–14.41 s across four cold captures. These small
samples do not establish a reliable speedup. A long cold wait is still
possible. Keep the early check for the overlap opportunity, and keep the
deployment's existing residency policy pending physical energy measurements.

The long pair used the original and revised browser code with default
Ollama expiry. Short trials used a disposable profile with a 20-second
keep-alive. A new listener could inherit the previous turn's remaining
residency. Each trial observed the model present and then absent via
`/api/ps` before playing the wake recording. The control suppressed only
the new hint, by removing its call in the Gemma browser fixture or
intercepting its request for Qwen. [Repeat the experiment](README.md#replay-a-wake-after-ollama-unloads)
with the checked-in driver, which uses interception for both models.

The isolated page was `http://127.0.0.1:17843/voice-companion` at 390 × 844
for Qwen and 1366 × 900 for Gemma. It used recorded microphone input,
the installed wake detector, Faster Whisper small.en and Jarvis Piper.
Silence produced no audio socket and no messages. Each request produced
one socket, one commit, one acceptance and one complete final PCM stream.
All 33 scheduled Web Audio sources ended with zero cutoffs. Mute released
each track. The browser was muted and no physical speaker, microphone or
battery measurement was involved.

All 29 companion tests and 136 backend tests passed in this follow-up.

```sh
node --test tests/voice_companion_playback.test.mjs
python -B -m unittest tests.conversations.test_api tests.test_llm_registry tests.test_ollama_runner_recovery
```

After the isolated runs the Windows development backend still advertised
only the old preparation parameter. No executions were pending, there were
no recent turns or tool starts, and the database was already at the current
revision. Only the backend was restarted. The voice relay temporarily
reported unhealthy and recovered automatically. Both services then passed
their Docker health checks. On loopback port 8000 the page returned 200,
the served script included the wake request, the API advertised `standby`
and the unauthenticated capture check returned 403. These are service
checks. The paired speech trials used the isolated backend above.
