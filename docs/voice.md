# Voice and Transcription

The examples use a main agent named Atlas. Substitute the wake phrase shown by your paired device.

## Send an existing recording

In the browser Assistant, end live voice if the microphone is active.
Open **Voice options**, choose **Type a message** and select **Attach
document or audio** beside the text field. Pick the recording, check
the filename and press **Send**. Selecting the file alone leaves it
unsent. Use **Remove audio attachment** to discard the selection.
If the transcript changes an important detail, verify the words before
approving work. You can type the correction or use different wording.

## Approvals during live voice

In the signed-in Workspace, let the assistant finish describing the action. While the microphone is
listening, say **I approve**, **Yes, go ahead**, or **I decline**. You can also say **Read that again**
or **Why do you need that?** before deciding. Say **Stop, then …** to replace the request.
The approval card remains available. Either choice resolves the same pending request.

A spoken decision must arrive within 20 seconds of playback ending and match the only pending review
of the latest voice turn. A bare “yes”, an unclear phrase or a question leaves the action pending.
Speech does not identify who spoke. Use the card when other people can answer near the microphone.

Simple terminal reads and folder listings, fully described read-only tools and named workflow launches
without custom inputs can offer spoken approval. Complex commands, changes requiring a diff,
and delegated workflow steps still need their full review screen. Voice-only pairing does not grant
decision rights. The signed-in Android Workspace uses the same review path as the browser.

## When the browser starts speaking

For a question such as “What’s on this page?”, the browser can play a short observation from
the current view while the main agent finishes its answer. The opening can describe a visible
count, a selected tab, a dialog or a live board. Replay includes the whole answer. Tool results,
calculations and approval decisions still wait for the normal checks.

The browser keeps listening through a natural pause. On a quiet microphone the local recognizer
can start work during that pause. It reuses the result only if the entire recording and recognition
settings match. More speech, background noise or a different server worker can require a fresh
pass. A preview cannot submit a request, run a tool or approve anything.

## Faster speech during another local request

For a shared Ollama server, [test two parallel slots](runbook.md#check-ollama-concurrency-for-live-voice)
if one long generation delays voice. Two slots let the same model answer while the other job
continues. Keep the model, context per slot, reasoning settings, output limits and review rules
the same. This is a server setting, so both clients of that server share its capacity.

Check a cold launch separately. With the model warm, replay the same spoken question under the same
load. Measure from the end of speech to the first audible word of the answer, excluding progress
cues. Verify the facts in the answer, the actual model used, full GPU placement and that the original
job finished once. Two busy slots can still queue a third request.

## Local voice timeouts

With a configured local Ollama voice fallback, the short voice timeout normally triggers a switch.
When the primary is the only matching GPU model already loaded, switching can wait for eviction
behind other work. In that case the primary may use up to half of the first backup's time, capped
by its ordinary request timeout. The backup loses only the extra time actually spent. The timing
field `voice_primary_grace_ms` records the allowance. A ready backup, unknown placement or pending
preload keeps the short deadline. Typed replies keep their normal request timeout.

## Asking about the page

Ask “What's happening on this page?” from the floating assistant or with a workspace window in focus.
The assistant receives a small snapshot at submission time. It can include headings, selected tabs,
status labels, visible controls and information published by that screen. The live office reports the
current floor, roster, work, pending reviews and feed health. The snapshot does not open a camera or
grant control of another app. To ask about another window, focus it first.

## Live camera companion on this laptop

Pair a conversation with your main agent using the [companion pairing guide](runbook.md#enable-hands-free-voice-on-the-paired-companion).
On the laptop use [Voice companion](http://localhost:8000/voice-companion). A remote device needs HTTPS.
Choose a configured camera agent and select **Start live camera**.
Allow camera and microphone access when the model is ready. Keep the tab visible. Hiding it stops capture.
Use headphones to reduce feedback. Each start loads one checkpoint, which takes about three minutes here.

1. Ask about something in view. The local agent receives one JPEG and one second of microphone audio at a time.
2. Wait for the wake prompt. During a gap in playback, say the phrase shown on screen, pause briefly,
   then speak a self-contained task. Start within six seconds. About one second of silence submits it once.
   For an agent named Atlas, say “Hey Atlas”, wait for the listening prompt, say “What is twelve times seven?” and pause.
   If you say only the wake phrase, the listener times out. A spoken task that reaches 52 seconds is discarded.
3. Resume talking to the camera agent. The same microphone feeds both the camera agent and local wake detector. The
   camera stream substitutes silence for directed task audio and keeps sending frames. The paired conversation
   receives task audio by default. To include the current view, check **Share one photo with my next task**
   before speaking or recording. The companion captures one JPEG when the task ends and clears the choice.
   The main agent needs a local Ollama vision profile and saves a description in the conversation.
   A retry uses the original frame. The camera history and continuous stream stay with the camera agent.
   The companion reads the result from the main agent
   during a gap in speech. Wake detection continues during a reply from the main agent. The separate camera model
   suppresses its own speaker audio at the detector to reduce accidental self-triggering.
   The wake phrase does not identify the speaker. Nearby voices can trigger it.
   You can also record a task and send the recording to the main agent manually.
   **Discard task** cancels a manual recording. Use **Play reply** to replay a result.
4. Select **End live camera** to release capture and the model. A submitted task continues independently.

If **No microphone signal** appears, the microphone has sent four seconds of digital silence. Check
the laptop's microphone mute key and browser input selection. Speak normally and the warning clears
when samples arrive. A local wake-engine failure leaves manual recording available.

The companion, backend and private worker share [the camera deployment file](../docker/live-omni/profiles.json).
It maps agent IDs to labels, checkpoint IDs and local directories. A camera agent must be enabled and its
`duplex_model` must match both the file and the worker response before any frames are sent. Only install
reviewed local checkpoints implementing the worker's duplex interface. The worker loads checkpoint code.
After changing the deployment file, restart both services between sessions. Camera agents use their own
speech decoder. The main agent retains its normal voice. The worker mounts verified snapshots from `%LOCALAPPDATA%\OpenAgency\live-omni` and its Python environment
from `agency-live-runtime` read-only. It has no published ports. After recreating the backend container, run
`./docker/live-omni/start.ps1` from this repository to reconnect the private network. It also starts a stopped worker.

During live mode the main local Ollama runner named by `shared_ollama_model` uses at most
`shared_ollama_gpu_layers` GPU layers (12 for the 27B profile on this laptop). Other requests using the same
runner share that limit. The saved profile is unchanged. Ollama can reuse the partial runner after the camera
closes until its idle timeout (20 minutes on this laptop). To recover full speed sooner, wait for the main agent to
finish, end the camera session, then run `ollama stop qwen3.8:27b`. The next normal request reloads the main agent.
See the local test results in `docs/live-camera-trial.md` when present. If the camera reports dropped seconds, close other
GPU-intensive applications. A second live session must wait until the first worker has finished unloading.

## Local Assistant and companions

For the self-hosted Main Agent, start with the [local voice setup](runbook.md#enable-local-voice-in-assistant).
Select an installed Ollama profile, grant microphone access and enable voice in Assistant.
Use the [pairing guide](runbook.md#enable-hands-free-voice-on-the-paired-companion) for a second device.
The local speech path works without an OpenAI key. Check the model profile and its fallback
targets separately if all inference must stay local.

In the full Assistant voice workspace, the browser gets the finished transcript before
model dispatch. Only the browser interprets local window commands. If it accepts the
whole request, Agency records the turn and says “Okay.” This acknowledges the local
action without verifying that the page finished loading. Other requests continue to the
Main Agent with the usual permissions. Stop commands keep their existing priority.

For manual testing, say “Can you bring up the observatory?” and then “Close this window.”
Both should work with the same microphone session and no model calls. Ask “What is the
Observatory?” to exercise the agent. The browser sends a decision for a short-lived
transcript on the same API worker. Multi-worker deployments need sticky routing for
the upload and dispatch requests. Paired devices use their existing submission path.

On the paired browser, choose **Enable hands-free** and use the name shown on screen.
The name comes from the conversation's Main Agent profile at pairing time. If the page
says “Hey Main”, use that exact phrase. Pair again after a rename.
In hands-free mode, a short tone and **Listening for your request** confirm a wake.
Wait for that cue before speaking. After the answer, **Listening for a follow-up**
gives you ten seconds to continue with or without another wake phrase.

| Step | What to check |
| --- | --- |
| Capture | Send a recording as the multipart `audio` field to `POST /conversations/{id}/messages/audio`. A live client connects to `/conversations/{id}/voice/input` over WebSocket, waits for `ready`, sends mono 16 kHz signed 16-bit PCM and commits the recording. |
| Transcription | Look for the accepted user message and check the transcript. Faster Whisper uses `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR`. A native Windows backend can use Windows speech when the directory is unset. |
| Work | Follow the accepted turn. A pending command needs a decision. A Stop or correction can cancel the pending work. Use the same recording UUID on a network retry and a fresh UUID for new speech. |
| Playback | Request `GET /conversations/{id}/messages/{message_id}/speech` for the saved assistant reply. Use `format=pcm&verify_completion=true` for streaming or the default file response for replay. Piper uses `AGENCY_LOCAL_PIPER_MODEL` and `AGENCY_LOCAL_PIPER_EXECUTABLE`. |

If the microphone animation moves but the assistant stays silent, check these steps in order.
No accepted message points to capture, connection or recognition. A correct transcript with no
reply calls for checking the pending approval and model logs. If the text reply is present,
the companion tries to resume interrupted audio, then tries a rendered file if streaming
is unavailable. When the browser blocks playback, select **Play reply** or **Play approval
request**. This retries playback without sending the task again. A restored tab waits for
interaction before playing a result. An acknowledgment can arrive while the model is
busy. It confirms receipt only.
See the [paired voice trials](../evals/README.md) for repeatable backend checks.

## Listening while speaking

In Assistant, enable live voice and **Allow voice interruptions**. The microphone stays active
while the main agent speaks. A voice or a wake phrase alone leaves the answer playing. During an active
exchange, a correction such as “No, I meant the train on Saturday” can interrupt the answer.
“Pause the explanation” silences playback. “Stop” during active work still targets that work.
Use the playback or Stop button for immediate control.

If two people are talking, address the assistant by its configured name. For example,
“Hey Atlas, stop and read the schedule instead” cancels the current request and starts
the correction. The replacement goes through its usual approvals. “Stop, Sarah, that’s
my chair” should leave the current request alone. If the assistant misses a correction,
say the name and repeat it, or select **Stop** for the relevant request.

Once Agency accepts a Stop, it stops the targeted work and closes the
pending reviews before checking any new instruction in the same recording.
A plain Stop needs no follow-up check. If a second local recognizer is
installed, Agency checks the next instruction even when the first
recognizer was confident. This can take several seconds. A correction
already corroborated while recovering the wake name skips that extra
check. When the two readings agree, Agency uses your original words.

On a host with one recognizer, a confident reading can still go through
on its own. Low-confidence corrections still need confirmation. For
important changes, say “Stop” separately and check the receipt first.

If the readings disagree about what to do or who you addressed, Agency
asks you to repeat the instruction. It does the same when it needs a
second reading and cannot get one. Say the new request on its own.
Resending the same recording ID replays the receipt without starting
new work. If you only hear playback go quiet, check whether the task
is still running. Use **Stop** to cancel it.

Only the first accepted Stop for a turn can carry a replacement.
If you press **Stop** before a delayed voice correction is accepted,
Agency leaves that correction out of the queue and asks for a separate
request. The same applies when two devices try to replace the same
turn. To stop an already accepted replacement, select that new request.

If only an unknown workflow title differs slightly, a clearer reading
can help propose a visible workflow that requires approval. The original
stays in chat. Check the proposed name before approving. This check
grants no additional tools.

If the microphone picks up the assistant's own reply, Agency can remove
matching playback from a copy before listening. For speech over two seconds
and up to eight seconds, the echo must match closely at a steady level
across the recording. The first listen stays at the original speed.

During a choice question, two recognition passes can agree on an option but
disagree about the name spoken just before it. For longer answers, Agency
can compare the filtered copy with the original to check who was addressed.
The second listen cannot choose a different option. If the listener is
unclear, Agency can leave the question playing and wait. For example, “Sarah,
Friday, please” could be directed at a person in the room. To make your own
selection clear, say “Hey Atlas, the Friday one.”

For a short answer without a wake phrase, the local model identifies the
listener, the choice and the intent together. Agency checks the words in
the recording transcript against the question. It can reject a guess even
when the model thinks you made a choice. For example, “the private one”
doesn't establish that you said “the Friday one.” The check can miss a
free-form answer or an unfamiliar way of saying a position. If playback
continues, say the assistant's name and repeat your answer. Check the item
in the proposed action before approving a file read.

When several filenames match after a missing program check, the assistant is
prompted to show the exact choices once. You can use a distinguishing word or
the position in the question. The question can be in a different order from
the directory listing. If a filename or destination sounds unclear, check the
written answer or use the spelling control when available. Paced English Piper
replies use a short pause before a single final name, keeping articles with the
name. This affects both PCM and WAV playback and leaves the saved text intact.

For a list item like `- **East**: 17 + 8 = **25 tiles**`, paced English Piper
introduces the label and pauses before “equals”. If the amount comes first,
as in `- **East**: **25 tiles** (17 + 8)`, it pauses before the calculation.
For a plain measurement such as `- **East**: 25 tiles`, it says
“For East, 25 tiles.” This applies to short labels followed by a colon,
a number and a single unit word. Dash-separated lists retain their usual
pacing. [Playback trials](main-agent-capability-trials.md#workflow-identity-and-action-scope)
The speaker preserves the order of the supplied values without checking
the math. Items containing code, links or a sublist keep their usual rendering.
Names can still sound alike. [Equation first](main-agent-capability-trials.md#hearing-labels-and-numbers) ·
[Result first](main-agent-capability-trials.md#result-first-playback)

English Piper reads zoned clock times with seconds, with or without an ISO
date. It keeps the supplied offset and speaks up to six fractional digits as
milliseconds or microseconds. For example, `12:00:00.000100Z` becomes
“12:00 PM and 100 microseconds UTC”. No date is inferred. Higher precision,
missing or unknown offsets (`-00:00`) and fenced code keep their written
representation. The saved message preserves the original timestamps.
[Playback checks](main-agent-capability-trials.md#access-limited-run-history-and-spoken-times)

For a short interruption the recognizer lowers quiet playback still audible
after the speaker finishes. This changes only the audio used for recognition.
A quiet final word can still be missed. If the assistant keeps speaking,
try its name followed by “Stop,” or use the on-screen control.

If you address the assistant during playback and the accepted request
sounds unclear, Agency can listen once more. When the microphone picked
up a close match to the reply, Agency reduces that echo and slows down
a copy of your speech. Otherwise it tries a slightly faster copy. This
uses the same local recognizer and may add a second or two. Playback
controls and side conversations skip this step. Check important names
and amounts in the transcript before approving an action.

Agency can compare the microphone signal with the outgoing reply for both
streamed PCM and uncompressed mono 16-bit WAV files at 8–48 kHz. This
temporary reference holds up to the first 24 seconds of the assistant's
audio for that conversation and message. It contains no microphone samples
and expires after the buffered duration plus ten seconds. That gives
an utterance starting near the end of the reply up to eight seconds
to finish and two more seconds to reach the server. In hands-free
mode the browser companion requests fresh audio when replaying a finished
file. Resuming a paused file keeps your position. After a long pause or
late in a long answer the reference may have expired.

For longer overlapping speech with more than 160 ms of digital silence
at the start, recognition moves the extra zero samples to the end of
a temporary copy. This stabilizes the start of speech across microphone
buffers. It leaves quiet sounds, gaps between words and the original
audio intact. It has no effect on microphones with continuous room noise.

Agency also keeps the wording of a spoken workflow review or completion
notice with that temporary reference. This lets it
recognize its own announcement even when the device reports a wake phrase.
The interruption model receives no workflow review text from this reference.
To change the task, say “Hey Atlas, stop and run the Lunch Check workflow
instead.” Check the workflow name and requested command in each new review.
Pausing the announcement leaves the review pending. Saying “Stop” during
the final result silences playback and keeps the completed run intact.

When a spoken workflow title has no exact match, the Main Agent can
see up to three similar titles that require approval. This lookup is
available only when the launch tool is already available. It skips
ambiguous duplicates, crowded results and matches that can launch
without review. The transcript keeps the original words. Check the
proposed title before accepting, especially when two names sound alike.

During a live desktop voice session, a delegated workflow can ask for a
separate review after launch. Use **Review workflow step** to open the
run awaiting approval in a new tab. Check the proposed action there. The
voice tab keeps listening and announces each new request once. If the
request closes during playback, the cue stops. A launch approval does
not approve individual commands. The companion receives review IDs for
speech without the desktop run links or any additional permissions.

The browser companion and Android keep listening locally for the configured wake phrase.
Say it, then speak the request after the cue. During overlapping speech, Agency checks the
utterance on the self-hosted backend. Echoes, side conversation and uncertain clips stay out
of chat history. A reply or approval that becomes ready during this check can still play.
The browser companion shows **Speaking and recording** when both are active.
Recognition and the decision take time after the speaker pauses. The decision
can be wrong, particularly with a loud speaker, a busy model or multiple people. A wake phrase
does not authenticate anyone.

Checking overlapping speech leaves the current work running. A live transcript
from another microphone can run alongside the desktop interruption check.
Asking for quiet only silences playback. In the browser companion, you can
choose another answer or manually replay one during the check. A delayed
decision leaves your selection playing. An accepted correction remains in
the request list, where you can select it to hear its answer.

For a longer accepted interruption, desktop preview can return a recording ID.
The desktop uses that ID when uploading the same WAV, so the agent receives
the screened words even if the local recognizer initially missed the wake phrase.
The server keeps up to 32 accepted transcripts in memory for up to 30 seconds.
It checks the conversation and exact audio digest before reuse. A recovered
Stop with a follow-up is bound to the original turn and assistant name. The
upload must explicitly target that turn. An attempt to use the same clip
against another turn returns HTTP 409. This handoff stores no audio, ignored
speech or standalone Stop. A changed recording, a different
worker, or an expired ID goes through normal transcription. The upload still
requires conversation access. Preview alone never starts work.

For ambiguous speech, Agency checks the local Ollama models already loaded for
this agent. It prefers a GPU model and can use a CPU model if the profile allows
it. The check has no tools. If a preview encounters a worker exit or CUDA error,
it skips retries and avoids that worker for five seconds while Ollama updates its
list. Actual requests can still recover immediately.

After transcription the listener normally waits up to two seconds on a
fully GPU resident model. When Agency is busy or the model runs partly
or entirely on the CPU, the limit is five seconds, or eight with a
spoken address or device wake hint. For a combined Stop and follow-up
addressed by name or preceded by a wake hint during active work, the
listener allows up to eight seconds even when this backend appears idle.
Another client may be using the same model. The hint alone cannot stop
work or submit a request.
A timeout leaves playback running. A standalone
“Stop” skips the model decision. Use the playback or Stop control if a spoken
interruption is missed or you need an immediate response.

The hands-free browser and Android companions listen for the wake phrase
on the device. During a reply, say “Hey Atlas”, then ask a new question.
The device sends a cue with the following speech so Agency can distinguish
a change of topic from a nearby conversation. It still checks who the
question appears to address. A wake cue cannot identify the speaker.
For a new question or a pause that could introduce a name, the local model
can return the intended listener and the action together. For example,
“Could you check the oven, Maya?” should leave the answer playing, while
“When is Maya arriving?” can start a new turn. If the model identifies a
different listener, Agency ignores the request even if it sounds like a
command. The name is used for that decision only.

When you say “Stop and …” during playback, the assistant checks
whether you want it to pause speaking or change tasks. It uses the same
local check whether you say its name or your device detects the
wake phrase. A standalone “Stop” still works without a running model.
If the local model is unavailable, a combined instruction during
playback can be ignored. Say “Stop” on its own, verify the task
status and then give the new instruction.

A name inside a request can still be mistaken for a listener.
Quoted speech and requests for time can also be misunderstood.
Check the task status before relying on a cancellation.

If you say “Stop, Sarah, that is my chair,” Agency checks who the rest
of the sentence addresses before interrupting. To pause a reply and keep the task
running, say “Hey Atlas, pause the explanation.” A standalone “Stop”
during active work can cancel it. During a completed answer it only
silences playback.

If no suitable local model is loaded, a device wake hint alone cannot
authorize an interruption. Brief, explicitly addressed playback controls
such as “Hey Atlas, pause” still work when those words are in the
recording. On devices that consume the wake phrase, repeat the name
after the cue or use the playback control.

### Local speech acceleration

The backend checks for a visible CUDA device with support for
`int8_float32` when loading each local recognizer. It runs a full
silent encoder window during warm-up. This catches missing CUDA
libraries before the first request. Each model can fall back to CPU
independently. If inference fails partway through a recording, Agency
discards the partial text and retries the original recording once on
CPU. That recognizer stays on CPU until it reloads. A malformed audio
file follows the usual recording error path.

On Docker, a GPU on the host alone is insufficient. The backend needs
access to a GPU and compatible libraries. For deployments with the
local live voice runtime already installed, add
[`docker/voice-gpu.compose.yml`](../docker/voice-gpu.compose.yml) to
the existing Compose file list. It requests one NVIDIA device for
the backend and mounts only the NVIDIA library directory read-only.
The tested volume is `agency-live-runtime`. Set
`AGENCY_CUDA_RUNTIME_VOLUME` and `AGENCY_CUDA_RUNTIME_SUBPATH` if the
volume or directory differs. The directory must contain the CUDA 12
cuBLAS and runtime libraries and cuDNN 9 under their package subdirectories.
A missing volume or subdirectory prevents Docker from starting the
service. Use the normal Compose configuration on hosts without it.

Keep every existing override, environment value and project name.
For a base-only deployment, validate the combined configuration first.

```sh
docker compose -f docker-compose.yml -f docker/voice-gpu.compose.yml config --quiet
```

Adding or removing a GPU requires recreating the backend. Preserve
container-local changes first and wait for active work to finish.
To return to the earlier deployment, omit this override when recreating
the backend. After startup check the backend log for acceleration
readiness for both transcription and recheck. Verify that Ollama still
has enough memory while speaking and listening together.

If you kept the original container for rollback, check for duplicate
Compose service labels before running a project-wide update or cleanup.
A stopped container can still match the project. The two containers may
share writable volumes. Keep only one running. To restore the original,
wait for active work to finish, preserve any newer local state, check
database compatibility and stop the replacement. Give the replacement
a spare name, restore the original name and start the original. Verify
`/setup/status` through the matching frontend network, preview a short
recording and check Code Mode before accepting work. See the
[local deployment record](main-agent-capability-trials.md#installation-and-rollback).

### Recovering a missed wake phrase

When a longer interruption starts with the name alone, a second local
recognizer can check whether the speaker said “Hey” too. Short commands,
ordinary live drafts and speech that starts with someone else's name skip
this check. The local model still judges intent. A missing or busy second
recognizer leaves the first transcript in place.

When playback obscures the word before the assistant's name, Agency can
recheck a two-to-eight-second clip that already contains the name, Stop
and a follow-up. The primary recognizer listens to a copy with the known
playback reduced. The other recognizer checks the original. Neither gets
a name hint on this retry. Both must agree on the wake phrase and correction
and improve on the initial confidence. The local model then judges whether
the request was directed at the assistant. This can add several seconds.
If you need an immediate stop, say “Stop” on its own or use the Stop button.

On Linux, Agency uses the smaller of the process CPU allocation and
any readable container CPU limit at the cgroup root. A fractional limit
counts as whole CPUs rounded down, with a minimum of one. This keeps
a small container from starting two correction checks at once just
because it can see all the host's processors. If no quota is available,
Agency uses the host count and any process affinity limits.

The second recognizer runs one check at a time. The main recognizer keeps
two workers so that a live draft can run alongside an interruption. On hosts
with at least ten available logical CPUs, the second recognizer uses up to
half of them, capped at eight threads. Smaller hosts keep the speech engine's
default. An explicit `OMP_NUM_THREADS` setting in the backend takes precedence.
This setting affects other OpenMP users in the same process too.

For a possible spoken Stop followed by a correction, the two local checks can
run together on hosts with at least ten available logical CPUs. A configured
OpenMP thread count above half that capacity keeps the checks sequential.
If the second recognizer is still starting, one recording can wait up to two
seconds for that load. Decoding and the intent decision take additional time.
Other recordings never queue behind a speech check. A standalone Stop uses the
primary recognizer and can still proceed.

While deciding whether to accept a Stop, Agency can remove playback to
recover a missed wake phrase. If this changes the correction, Agency needs
independent confirmation. If the second recognizer is unavailable or
disagrees, neither disputed transcript enters chat.
The current task and any pending review stay in place. Say “Stop” on its own
to end the task, then give the new request.

Compose detects [Faster Whisper large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo)
in its speech volume and warms it in the background. To add it on a new
host, allow about 1.62 GB of disk space and additional memory for the second
recognizer. Run this once from the repository, then restart the backend when idle.

```sh
docker compose run --rm --no-deps voice-setup python /install/setup_local_speech.py /models --recheck
```

To use existing local weights, set `AGENCY_LOCAL_TRANSCRIPTION_RECHECK_DIR`
to a different complete model directory visible to the backend. The recognizer
reads local files only. A second listen can add several seconds to a decision.

If the main agent consistently misses corrections while generating long answers,
see the [local Ollama concurrency check](runbook.md#check-ollama-concurrency-for-live-voice).

## Optional OpenAI transcription

The following interfaces send audio to OpenAI when selected.

- `agency.speech.listen` is a built-in agent tool for recorded audio files, voice-note chunks, or base64 audio
  payloads. It calls OpenAI speech-to-text and returns normalized text plus optional verbose metadata.
- `POST /speech/realtime/transcription-session` creates an OpenAI Realtime transcription client secret for a
  transcription session. Clients using this provider submit completed transcript turns to the conversation API.

### OpenAI configuration

Set these environment variables on the backend:

```env
OPENAI_API_KEY=sk-...
OPENAI_API_BASE_URL=https://api.openai.com/v1
OPENAI_AUDIO_TRANSCRIPTION_MODEL=whisper-1
OPENAI_REALTIME_TRANSCRIPTION_MODEL=whisper-1
```

`whisper-1` is the default for the requested Whisper path. OpenAI also supports newer transcription models such as
`gpt-4o-mini-transcribe` and `gpt-4o-transcribe`; those can be selected through the model inputs or environment
defaults.

### Recorded Audio Tool

Example tool input:

```json
{
  "audio_base64": "BASE64_AUDIO_BYTES",
  "filename": "voice.webm",
  "language": "en",
  "response_format": "json"
}
```

Exactly one of `file_path` or `audio_base64` is required.

### Realtime Flow

1. The authenticated frontend calls `POST /speech/realtime/transcription-session`.
2. The backend returns OpenAI's realtime client-secret payload, including an ephemeral `value` and the configured
   transcription session.
3. The frontend streams microphone audio to OpenAI Realtime using that ephemeral secret.
4. Completed transcript turns are submitted to Agency conversations as user messages.

For this optional flow, keep raw microphone streaming in the browser-to-OpenAI Realtime channel.
The backend should mint short-lived sessions and keep the long-lived `OPENAI_API_KEY` server-side only.
