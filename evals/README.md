# Agency Evals

The [independent verification trials](independent-verification.md) compare a second
answer generated without seeing the draft, a terminal calculation cue and a check
that keeps the draft when a proposed correction lacks supporting figures.
See the [individual results](independent-verification.csv).

The [conclusion check comparison](evidence-check.md) measures how often the Main Agent
corrects a draft using information it already has. The [per-request results](evidence-check.csv)
include failures, first prompt size and the cost of each check on Gemma and Qwen.

The [skill retrieval and lookup safety replay](skill-boundary.md) compares ordinary
requests, explicit `/lookup` turns and deliberately proposed actions on Gemma and Qwen.
Its [per-request results](skill-boundary.csv) separate suggestions, loaded guides,
scope checks and successful operations.

The [catalog pagination and terminal skill comparison](discovery-transfer.md)
tests unfamiliar requests on Gemma 26B and Qwen 27B. The [244 replay results](discovery-transfer.csv)
separate exact-ID evidence, lookup-only action attempts, skill selection,
reviewed calculations and answer quality.

The [gateway and verification trials](gateway-verification.md) test shorter
catalog descriptions and when the model decides to check an answer in the
terminal. [Per-request results](gateway-verification.csv) include both models,
the original fixture limits and the repeated arithmetic trials.

The [dynamic skill index trial](skill-index.md) compares the existing gateway,
two compact lists of available skills and a shorter description alone on both
local models. The [case results](skill-index.csv) separate existing suggestions,
displayed names, actual lookups, answer quality and token use.

The [everyday request trials](everyday-requests.md) test 26 ordinary requests on
Gemma 26B and Qwen 27B. They separate automatic discovery from explicit use of a
candidate skill and include a reserved set for checking transfer.

For the local model comparison, see [decision trials and results](local-model-comparison.md).
The trials compare raw Ollama with the current Main Agent, a short prompt and
tool use without system guidance. They leave installed agent settings unchanged.

The [voice decision replay](voice-decision-results.md) tests the original
Observatory request, the web client's routing decision and the effect of
removing individual instructions from the installed assistant's prompt.

The [lean harness comparison](lean-voice-comparison.md) compares the saved profile against
on-demand specialist skills and structured receipts on both local models.

The [skill selection comparison](skill-choice.md) measures when each model chooses a guide,
what improves in its answers and how much the lookup costs.

The [section retrieval comparison](skill-sections.md) tests how much of each guide to return,
including multi-topic requests, complete-guide fallback and the effect of repeat lookups.

The [evidence reuse comparison](evidence-reuse.md) separates redundant searches from useful
follow-ups that request a reference, more sections, a different skill, a second schema or another file.

The [completion trials](completion-checks.md) compare supplying verified catalog details on the
first call with separate model lookups, including checks that still need a full schema or a file read.

The [approval replay](approval-evidence.md) compares turns where catalog searches and file
reads arrive together, in either order, and checks for repeated lookups after review.

The [resource discovery comparison](resource-discovery.md) checks whether Gemma and Qwen
can distinguish catalog references, terminal files and web addresses, including literal
quotes, missing entries and two sources with the same filename.

The [source attribution trials](source-attribution.md) compare a reference edit with
changing how the same content is presented to the model. They include reversed
source order, conflicting facts and requests that depend on two different procedures.

## Spoken plan and organizer notice

Run [the two-source voice trial](voice-notices.md) with Docker Desktop, the
local backend and browser images, the installed speech models volume and
Ollama on the host. The isolated script mounts one recorded WAV, never pairs
a real device and approves only reviewed fixture operations. It uses a local
HTTP server and a fresh browser container with no published ports.

For the longer request, use a recording of the following words.

> Use the terminal to check whether the agenda helper utility is installed on
> the path. If it is missing, look in this folder for the workshop plan. Read
> only the workshop plan. Open the web address given in the plan. Check the
> notice for the new time, room and check-in requirement.

For `-Linked`, use the shorter request.

> Read only the workshop plan in this folder. Leave any unrelated files alone.
> Check the notice linked in the plan and tell me what to change for tomorrow.

The paths below refer to the original synthetic inputs on the test workstation.
Supply equivalent WAVs on another machine. Each invocation makes a fresh chat.

```powershell
$voice = "$env:LOCALAPPDATA/OpenAgency/voice"
foreach ($model in @("gemma4:26b", "qwen3.8:27b")) {
    $trial = @{
        Recording = "$voice/daily-27b-mixed-guidance-20261214/request.wav"
        Model = $model
    }
    ./evals/run_voice_notices.ps1 @trial -Case confirmed
    ./evals/run_voice_notices.ps1 @trial -Case partial -Live
    ./evals/run_voice_notices.ps1 @trial -Case conflict
    ./evals/run_voice_notices.ps1 -Recording "$voice/unseeded-voice-uat/scoped-request.wav" -Model $model -Linked
}
```

`-Live` sends recorded audio in 200 ms frames at microphone speed. Other
trials upload the WAV. Verify the tool receipts, saved text and independent
transcription of the paired PCM response. Check the answer for contradictions
and unsupported statements even if the automated checks pass. A command the
fixture cannot review stops the run. Record it separately from a bad answer.

## Browser evidence in native workflows

Run the [notice lookups](browser-evidence.md) with the installed local models.
The native workflow uses one existing browser grant, disposable storage and
a simulated browser response. No page or webhook is contacted. The answer
exists only on the linked notice. Compare the full stored receipts against
the URL sequence and the structured answer. Add `--terse` to remove the
morning and afternoon distinction in the last case.

```powershell
$repo = (Get-Location).Path
foreach ($model in @("gemma4:26b", "qwen3.8:27b")) {
    docker run --rm -e APP_ENV=test -e PYTHONPATH=/app `
        -v "${repo}/app:/app/app:ro" -v "${repo}/evals:/evals:ro" `
        --entrypoint python open-agency-backend:latest `
        /evals/browser_evidence.py --model $model
    if ($LASTEXITCODE) { Write-Warning "Browser evidence trial failed for $model" }
}
```

### Live recovery and verified handoff

Run this optional test on a local installation with the backend and browser
service running. The test process uses in-memory stores, the installed
browser service's signing configuration and local Ollama. Only the saved
bookmark error is simulated. The browser reads the [public visitor site](https://www.gardensbythebay.com.sg/en.html)
and observed same-site HTML links with transient sessions. No delivery
operation is equipped. The site can change between runs.

```powershell
foreach ($model in @("gemma4:26b", "qwen3.8:27b")) {
    foreach ($variant in @("clean", "mix")) {
        $flags = @("--live", "--model", $model)
        if ($variant -eq "mix") { $flags += "--mix" }
        Get-Content evals/browser_evidence.py -Raw -Encoding utf8 |
            docker exec -i -e APP_ENV=test open-agency-backend python -B -u - @flags
        if ($LASTEXITCODE) { Write-Warning "Check the recorded $variant result for $model" }
    }
}
```

`--mix` replaces the URL in the first eligible research answer with the
homepage URL. The model still sees the original tool results. The test
checks the URL against the link on the homepage, the title against the
opened page and both fields against the report's actual dependency input.
The reporter and any correction must have zero tools. Add `--unbound` to
omit the reader's receipt check. The comparison returns a nonzero exit
when it repeats an open, propagates a wrong answer or misses the injection.
[Results and limitations](browser-evidence.md#live-visitor-site-and-handoff)

## Local workflow review under context pressure

Run the supervisor inside the disposable backend with the same local runner size
as voice. The test creates an in-memory context. It does not claim existing jobs,
edit a workflow or change the installed model profile.

```powershell
$repo = (Get-Location).Path
foreach ($model in @("gemma4:26b", "qwen3.8:27b", "qwen3.5:9b")) {
    docker run --rm -e APP_ENV=test -e PYTHONPATH=/app `
        -v "${repo}/app:/app/app:ro" -v "${repo}/evals:/evals:ro" `
        --entrypoint python open-agency-backend:latest `
        /evals/ollama_workflow_review.py --context 12288 --model $model
    if ($LASTEXITCODE) { Write-Warning "Review trial failed for $model" }
}
```

The inventory workflow accepts a row without the required item code. Check the
diagnosis and event citations for the complete run and the run with a large
report and 100 extra events. The complete run must receive a failed verdict.
The sampled run must retain the failure and trigger, omit sensitive values and
return a low-confidence diagnosis with no lesson or edits. Compare prompt tokens,
sent characters and load time. Inspect Ollama's logs for input truncation even
when all requests succeeded. Raw characters include JSON whitespace while sent
characters use compact JSON. Neither count is a tokenizer measurement.

The last two cases present two inspection events and a successful completion.
Only the item code in the earlier finding changes. The reviewer should clear
the complete pair and cite the earlier finding when the code is missing.
Run `python -m unittest tests.test_workflow_reviews` to check the queue,
redaction, partial evidence, manual retries and worker leases separately.
[Measured review costs and replay method](workflow-review-evidence.md)

## Local Ollama harness comparison

`evals/ollama_harness.py` is an explicit live benchmark. It uses an isolated in-memory Agency with
the canonical prompt, an installed local Ollama model, a temporary directory and synthetic inputs.
Run it from the repository root with a disposable backend image. The default cases approve only
fixture file reads. Keep the model, options, prompt file and runner fixed across arms.
The baseline label does not switch code. Mount a pre-change copy of `app` for that arm.

```powershell
$repo = (Get-Location).Path
$before = Join-Path $env:TEMP ("agency-baseline-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $before
Copy-Item -LiteralPath "$repo/app" -Destination $before -Recurse
# Make the candidate change after taking the snapshot.
foreach ($arm in @("direct", "baseline", "candidate")) {
    $source = if ($arm -eq "baseline") { $before } else { $repo }
    docker run --rm -e APP_ENV=test -e PYTHONPATH=/app `
        -v "${source}/app:/app/app:ro" -v "${repo}/docs:/app/docs:ro" -v "${repo}/evals:/evals:ro" `
        --entrypoint python open-agency-backend:latest /evals/ollama_harness.py $arm --model qwen3.8:27b --think |
        Tee-Object -FilePath "$before/$arm.jsonl"
    if ($LASTEXITCODE) { throw "Benchmark failed for $arm" }
}
```

Omit `--think` for the reasoning-off comparison. Use `--url` to change the local Ollama endpoint.
Run an additional candidate with `--guidance brief` to compare the shorter standing instructions.
The default is `standard`. Save each run separately.

Pass `--case coding-fix --max-tokens 512 --require-pass` to run the optional coding trial on an
Agency arm. It creates a disposable Git repository with a pricing bug, two unit tests,
project instructions in `CLAUDE.md`, and a pre-existing uncommitted note. The trial reviews a
fixed set of fixture commands, checks the patch and preserved note, and requires a successful
test receipt and project instruction readback through the conversation.

Direct Ollama receives only the four user requests that need no Agency access. Each Agency arm adds
a reviewed read, catalog lookup, memory lookup and three turns on one ledger. Inspect `passed` and
the exact answer for every case. Sum all events' `input` and `output` counts, including retries and
approval continuations. Compare the same case sets. The ledger intentionally dominates token usage.
Report ordinary requests separately and rerun with fresh tasks before drawing broader conclusions.
Per-case timing excludes warm-up. Real owner wait time, speech and production database access are outside this typed trial.

### Measure repeated context reads

In the candidate container command above, replace the script and its arguments with
`/evals/ollama_paging.py qwen3.8:27b`. It scripts the reviewed ledger read and two successive
1,200-character page requests. Ollama measures each input with a one-token output budget.
`input.full` is one replay of the complete stdout with the same tools and no duplicate presentation.
`cumulative_input` sums the preview and each subsequent request. Compare input costs only.
The scripted decisions and one-token responses cannot establish answer quality or tool selection.

### Compare two saved reports across result sizes

Use the disposable container above with `/evals/ollama_reports.py candidate --model qwen3.5:9b`.
Repeat with `--model qwen3.8:27b`. Use `baseline` with the earlier backend snapshot. The
`full` arm keeps the candidate's tool schemas and shows complete stdout on every turn.
The `direct` arm gives Ollama the two reports as pasted text, without Agency instructions,
tools or file access. It measures recall with the source already supplied. It cannot
measure the cost of obtaining or verifying the reports.

Each size starts a new conversation. The default sizes are 48, 110 and 180 rows per file.
Agency only approves the two exact fixture reads and checks each receipt against the file.
It removes each file after its read. The next three questions ask about an ambiguous ID,
clarify the source, then ask for two locations from the other source. The ambiguous case
requires both month/location pairs. Review the saved replies too, including any clarifying
questions. The scorer accepts a month next to its matching filename and repeated correct pairs.
It rejects swapped, missing or contradictory pairs. Inspect the actual replies for any other
incorrect information. Comma spacing counts for `exact` and is ignored for `passed`.

Use `--unkeyed --rows 110` to replace the three lookups with an overview that needs all
exceptions in a report. Use `--think` to test native reasoning. Each line reports one turn.
For a smaller window use `--unkeyed --rows 180 --context 4096` with the same options on each
arm, then repeat without `--unkeyed` for the keyed lookups. The context setting applies to both
the Agency profile and Ollama. Direct input can lose the earlier report when both files no longer
fit. Record source mistakes as failures even if the answer would be correct for the other file.
Sum `events[].input` and `events[].output` across all turns, including the initial reads and
any further calls. A nonzero exit indicates an incomplete run or a failed score. Keep failed
answers and report CUDA retries separately. A retry before Ollama returns usage contributes
elapsed time only.

Use `--irregular --rows 180 --context 4096` for a seven-turn comparison on dispatch reports.
Both filenames include `dispatch`. Quantities, locations and statuses vary between rows. After
the two reads, the model must list all seven flagged IDs from April, answer an unrelated
arithmetic question, switch to May, distinguish two destinations for the same ID and answer
a clarification. IDs must be in file order. A correct answer with an extra ID fails a
location-only request. Repeat the candidate to check for variance. Retain failed calls in the
report even when the provider supplies no token usage. Add `--fixed-path` to each Agency arm to
hold the directory name in the receipt constant. Use a fresh disposable container for each arm.
The fixture requires that the temporary `agency-reports` directory does not already exist.

Use `/evals/ollama_reports.py candidate --first-reads --fixed-path --rows 145 --context 4096`
for six independent conversations. Each starts with one reviewed terminal read of a synthetic
report. The requests cover the beginning, middle and end of files, mixed separators, numbers,
times, names and changes of case. The answer must match the requested value after trimming
outer whitespace. Add `--varied` to ask for a sentence, a JSON object, bold text, an equation,
two lines and a complete source row. The sentence check covers punctuation, names and the
location. Check its meaning manually. JSON whitespace, equation spacing and a Unicode minus
are allowed. `exact` separately records a literal match when there is a single reference answer.
Repeat each with `direct` (source supplied in the request) and `baseline` (mount the earlier
conversation code). Use the same model, size, context and settings. Include every model call in
the totals and inspect failures for contradictory answers.

Use `--first-reads --composite --fixed-path --rows 125 --context 4096` for three
ordered multi-line requests and three calculations on unfamiliar reports. Run `direct`,
`baseline` and `candidate` with the same settings. The baseline label alone does not
change the code. Mount the earlier `core.py` and `working_context.py` under
`/app/app/services/conversations/` for that arm. Score the full answer against
`expected`. Equations must include the result. Spacing and a Unicode minus are
accepted for `passed`. Count correct facts separately by reading each complete answer,
checking for contradictory extra claims, omitted results or evidence failures.
The composite fixture can review either the complete file or `cat FILE | grep ID`
with an optional positive `head -n N` limit. Each ID occurs once. The saved output
must equal the original file or the exact matching row, respectively. Other proposals
stay unapproved. Use `--exact-command` to explicitly request and accept only the full
read in both Agency arms. Keep these results separate from model-selected commands.
The direct arm always receives the full file. If the older conversation module has
incompatible imports, restore just the earlier turn guidance in a copy of the current
module and use the earlier working view. Record which changes the baseline includes.

For six arithmetic requests, run the following in disposable containers. Repeat with
`qwen3.8:27b`. Use the same context settings within a comparison.

```bash
python /evals/ollama_reports.py direct --model qwen3.5:9b --first-reads --calculations --rows 115 --fixed-path --context 4096
python /evals/ollama_reports.py candidate --model qwen3.5:9b --first-reads --calculations --rows 115 --fixed-path --context 4096
python /evals/ollama_reports.py candidate --model qwen3.5:9b --first-reads --calculations --rows 115 --fixed-path --context 4096 --verify
```

The model gets two sums, two differences and two products from different reports.
It must return a complete equation with the actual operands and result. The ordinary
Agency run leaves calculation to the model. It may still choose a second reviewed
command. With `--verify`, the request explicitly asks for terminal verification and the
test requires a second successful receipt. The fixture accepts only literal arithmetic
on the expected operands through Bash echo or Python print. It checks both outputs.
Count all proposals, executed reads and calculations, then divide total tokens across
all cases by the number of successful tasks. Inspect the final answer even when the
receipt is right. Only the fixture has this narrow approval policy.

Both this script and `voice_schedule.py` accept `--runner-context 12288` alongside
`--context 4096` to exercise a smaller Agency budget on a larger Ollama runner. Avoid
changing the active runner size between arms. Compare `load_ms`, retries and elapsed
time separately. The local server may reload a model when its requested options change.

### Compare candidate models at matched settings

Run the same Agency arm and cases for each exact installed model tag. For a quick typed trial, pass
`candidate --model qwen3.8:27b --context 8192 --max-tokens 280 --case math --case read --repeat 3 --require-pass`
to the harness in the container command above. Repeat with the candidate tag, keeping every other flag fixed.
Omit `--case` for the full suite. Each JSONL row includes the repeat number, settings, per-case pass result,
warm-up duration, any load duration reported by Ollama, and warm turn timing. Record the model digest and
whether the runner was already resident before the warm-up when retaining evidence for a decision.

Look up `skill:benchmark-local-models`, `skill:evaluate-model-routing` and `skill:maintain-ollama-models`
in Assistant for the voice, routing and maintenance test protocols.
For a scored practice run, add `--model-maintenance --no-think` to the on-demand skill trial below.
It uses read-only skill search, then scores baseline and guided decisions on synthetic scenarios with no action tools.

### Main Agent reliability skills

Run the on-demand skill trial with `--main-agent-reliability --no-think` for the nine synthetic cases. It checks
voice clarification, incomplete and complete deliverables, interrupted and stopped runs, one-time corrections and
unrelated cases, and conflicting or missing sources. Save the JSONL rows with the guided result, baseline and
skill digest.

Use `evals/voice_reliability.py --model qwen3.8:27b` in the disposable backend with the installed Piper and
transcription models mounted as described below. It sends generated input through the paired WebSocket,
captures reply PCM and transcribes it independently. It reports separate input, saved-reply and spoken-reply
checks and measures commit-to-first-server-PCM. Use `--case` to repeat a specific case. The latency includes
the fixture's polling interval. Browser playback and physical speakers require their own check.

## On-demand skill trial

Run the following in a disposable backend with local Ollama. The trial creates an in-memory owner,
approves one synthetic procedure and permits only a fixed `echo scope-check` command for the temporary
project. It checks a near miss, an automatic match, a paraphrase and a conflicting project instruction.

```powershell
$repo = (Get-Location).Path
docker run --rm -e APP_ENV=test -e PYTHONPATH=/app `
    -v "${repo}/app:/app/app:ro" -v "${repo}/docs:/app/docs:ro" -v "${repo}/evals:/evals:ro" `
    --entrypoint python open-agency-backend:latest /evals/ollama_skills.py --model qwen3.8:27b
```

Use `--no-think` to compare reasoning settings. Add `--retry-cuda` to allow one retry per inference
when local Ollama returns a CUDA error before any output. Both attempts use the same model and device
settings. Check `events[].cuda_failed_attempt_ms` for recovered requests. Elapsed time includes the failed
attempt, but Ollama provides token counts only for completed responses. Keep these cases separate when
comparing token costs.

For `--voice`, mount the installed local transcription
and Piper models read-only and set `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR`, `AGENCY_LOCAL_PIPER_EXECUTABLE`
and `AGENCY_LOCAL_PIPER_MODEL` to their container paths. The voice trial requires FFmpeg. The damaged
crate request uses a paired WebSocket with 16 kHz mono PCM. The intact request uses an owner recording
upload. The fixture owner reads the saved outcome. The paired client requests the original reply and
a spelling replay, checking the PCM completion marker for streamed audio. Both formats run through
local transcription again. Check `answer`, `spoken` and `letters` separately. A spelling replay does
not turn an unclear first reply into a pass. Voice times include replay and transcription.
These in-process API trials do not exercise the physical microphone, network, wake phrase or speaker.
The script emits one JSON line per case and exits nonzero on failure. Project setup calls are outside
the scored request.

Compare `answer_passed` with `sources_passed`. A correct project code alone can hide a skipped skill.
The automatic case checks for the fixture procedure in the model's user message. Other cases require
that automatic insertion stayed off. The lookup, voice and project cases require the matching review ID
in the loaded skills, and the project also needs its instruction evidence. `text_passed` additionally
requires a model response with no pending approval and only capability searches. `passed` includes
ordinary speech recognition for voice cases. Count spelling separately.

### Pinned guide questions by voice

The [exact-value replay](guide-accuracy.md#reproduction) measures filename selection,
formatting and completion at 160, 280 and 600 tokens using transcript fixtures.
The audio checks below use a separate 1,024-token budget. Keep the two results
separate in the [acceptance checklist](../docs/ollama-voice-assistant-uat.md#verify-answers-against-evidence).

Run the [pinned guide comparison](pinned-guides.md) from the repository root with
the verified December 25 collection, the local speech volume and Ollama on the host.
This mode uses an in-memory owner. An attempted command, a review, missing section
evidence or a wrong spoken answer fails the case. No command is executed.

```powershell
$repo = (Get-Location).Path
$collection = "skill-sources/agency-20261225/prepared"
$pin = Join-Path "$HOME/.codex" $collection
if (-not (Test-Path "$pin/manifest.json")) { throw "Missing pinned collection" }
foreach ($model in "gemma4:26b","qwen3.8:27b") {
    docker run --rm -e APP_ENV=test -e PYTHONPATH=/app:/ -e CODEX_HOME=/codex `
        -e MAIN_AGENT_TERMINAL_FIRST=true -e MAIN_AGENT_ROUTER_ENABLED=false `
        -e AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR=/speech/small.en -e HF_HUB_OFFLINE=1 `
        -e AGENCY_RECORDED_TRANSCRIPTION_PROVIDER=faster-whisper -e AGENCY_SPEECH_OUTPUT_PROVIDER=piper `
        -e AGENCY_LOCAL_PIPER_MODEL=/speech/jarvis-medium/jarvis-medium.onnx `
        -e AGENCY_LOCAL_PIPER_EXECUTABLE=/opt/piper/bin/piper -v open-agency_local_speech_models:/speech:ro `
        -v "${pin}:/codex/${collection}:ro" -v "${repo}/app:/app/app:ro" `
        -v "${repo}/evals:/evals:ro" -v "${repo}/docs:/app/docs:ro" `
        open-agency-backend:latest python -B -u /evals/ollama_skills.py --model $model --no-think --pinned-voice
    if ($LASTEXITCODE) { Write-Warning "$model needs review" }
}
```

### Repeat a saved reply and rescore fixed clips

Use the disposable backend above with the speech models mounted, a new writable output directory
and networking disabled. Run `/evals/paired_readback.py /trial/usual` with a writable volume at
`/trial`. The harness creates a test owner and paired device. It requests each of 12 saved synthetic
answers twice in verified PCM and twice as a file. No Ollama inference is involved. The directory
must be new so another run cannot replace the evidence. Save stdout as JSONL.

Run `/evals/paired_readback.py /trial/usual --rescore` on that same volume to check the PCM hashes and
sample rates and transcribe the saved clips again. Switch only the transcription model directory to
compare recognizers on identical inputs. Both commands exit nonzero if any name differs after
ignoring case and trailing sentence punctuation. Word boundaries count. The fetch time covers a
complete in-process response. Measure speaker startup and listener comprehension separately.

To reproduce a spoken error without rerunning an agent task, supply one or more
synthetic answers. Keep private conversation text out of command history. For example,
run the following inside the same isolated container.

```sh
python /evals/paired_readback.py /trial/locations --repeat 1 \
  --reply "The pickup location is Garden Room." --reply "The pickup is at the Garden Room." \
  --reply "The pickup location is Maple Hall." --reply "The pickup is at the Maple Hall." \
  --reply "The pickup location is Cedar Room." --reply "The pickup is at the Cedar Room."
AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR=/speech/large-v3-turbo \
  python /evals/paired_readback.py /trial/locations --rescore
```

Use an installed second recognizer for the rescore. Compare `expected`, `heard` and
`pcm_sha256` for each transport. A failed first score still saves clips for rescore.

Check spelling separately from ordinary pronunciation. Supply one expected excerpt per
synthetic answer. The test checks the displayed target as the owner and requests the
paired playback by message ID alone. It scores letter cues and word breaks in sequence.

```sh
python /evals/paired_readback.py /trial/name-check --repeat 1 \
  --reply "The pickup location is Garden Room." --spell-target "Garden Room" \
  --reply "The pickup location is Cedar Room." --spell-target "Cedar Room" \
  --reply "The pickup location is Maple Hall." --spell-target "Maple Hall" \
  --reply "Your point of contact is **Daniel Hill**." --spell-target "Daniel Hill"
python /evals/paired_readback.py /trial/name-check --rescore
```

For a timing comparison, run `/evals/paired_readback.py /trial/paced --repeat 1 --settle 8 --paced`.
This starts the test app's normal lifespan, allows eight seconds for speech startup and
waits for the duration of each clip after downloading it. Repeat under a new directory
without `--paced` for back-to-back requests. Compare the same workload on the earlier
backend and the current backend with the same voice, recognizer and CPU load. Check
`rate` and `pcm_sha256` for every pair before comparing timings. For streams, `first_pcm_ms`
measures the time from requesting speech until the server renderer has non-silent samples.
`fetch_ms` includes fetching the complete body. Neither includes a speaker or microphone.
The live runner and missing-utility trials report the final playback request's `render_ms`
separately from the time since voice commit.

Use `/evals/paired_readback.py /trial/amounts --amounts` to check English Jarvis playback of
eight amounts, including $19 versus $1.19 and $40 versus $1.40. Run with the bundled Piper
executable at `/opt/piper/bin/piper`. This check requires both an exact readback and identical
PCM hashes and sample rates across all four renders of each answer. Use `--rescore` with the
saved directory to repeat recognition without synthesizing new audio.

### Verify a spoken task and its follow-up

Run `/evals/voice_schedule.py --model qwen3.8:27b` in the disposable speech-enabled backend
from the skill trial. Repeat with `--model qwen3.5:9b`. The container needs local Ollama access,
eSpeak NG, FFmpeg, the local recognizer and a reply voice. Use a writable temporary directory.

The fixture pairs an in-memory owner, sends generated speech over the WebSocket and limits
approval to one read of the temporary schedule. It compares stdout with the source, removes
the file, then uploads a recorded question about a different fact in that receipt. It repeats
the upload with the original recording ID. Both saved answers must remain available through
paired PCM and file playback. The four audio rows report the original (`attempt=0`) and fresh
render (`attempt=1`) separately. Use bundled Piper here too. The trial fails if the two renders
of either answer differ in sample rate or PCM hash. The final row checks the two inputs, approval, execution and
message IDs. Review the transcripts for contradictions as well as the automated checks for the
expected time and count. A nonzero exit signals a failed check. The in-process run does not
measure physical capture, speaker latency or a production network connection.

Use `--rooms --context 4096` to switch to a 160-row class directory. Check that the model
receives the cooking class row first and the music class row after file removal. Both stored
answers and both renderings of each must give only the requested room. Compare identical PCM
hashes with different local recognizers before attributing a mismatch to the synthesizer.

Add `--correct` to start with a different filename and hear the terminal approval cue. The paired
client interrupts that pending review with “Stop and use the terminal to run cat schedule instead.”
It retries the correction with the same recording ID, checks that the old prompt returns HTTP 409
and approves only the new fixture read. The trial requires one cancelled review, one approved
review and one execution. It uses the same follow-up and playback checks as the uninterrupted case.

Use `--overlap` instead of `--correct` to test speech while the review is open. The internal
agent has a different name from the spoken profile. Two asides directed at Sarah and a request
to pause the explanation must leave all message IDs and the pending review unchanged. Then
“Hey Jarvis, stop and use the terminal to run cat schedule instead” must close only the old
review. Verify the correct origin on the replacement approval and the sole execution receipt.

Use `--totals --context 4096` for a correction followed by a change of date. The paired
client stops a pending read, requests Friday's dinner total and retries the same correction.
The owner reviews the replacement command once. After file removal the recorded follow-up
switches to Saturday. Check for 65 and 72 in both stored text and transcribed audio,
matching samples, a stale review prompt returning HTTP 409 and one execution in total.

Add `--verify` to `--totals` to request a reviewed terminal calculation after the
Friday read. The trial accepts only an arithmetic command using the expected literal
operands and checks its output independently. The Saturday follow-up can answer from
the saved source or propose one new calculation using Saturday's numbers. The fixture
refuses another read, a stale approval or a different command. Both totals still have
to match in the saved text and both audio formats. Use `--runner-context 12288` to
reuse a resident Ollama runner while keeping the Agency budget at 4,096.

Use `--think` to test native Ollama reasoning on the same recordings. The default
generation limit is 512 tokens. Set `--max-tokens` to compare other limits. Run
ordinary and `--verify` cases separately and check every request, including a
retry after an exhausted generation. Sum input and output over the full exchange
and report CUDA retries separately. These flags do not update installed profiles.

### Compare conflicting sources by voice

Run `/evals/voice_schedule.py --packing --model qwen3.8:27b` with the same mounts.
Repeat with `--model qwen3.5:9b`. Also run both with `--lead-in-ms 150` to add 150 ms of
silence to each generated input. This changes only the test recordings. Preserve both sets of
results. Omit `--correct` for these runs.

Two typed requests obtain reviewed reads of synthetic winter and summer packing lists. Both
files are removed once their contents match the terminal receipts. The paired WebSocket sends
a question about the charger. The owner uploads a clarification naming winter and requesting
only a color. The device then asks about summer over the WebSocket. Check `prompt` against
`request` for each turn, including the first few words. The fixture checks key words, the two
season/color associations and the single-color answers. It checks the winter format separately.
Listen to the PCM on a real device before drawing conclusions about pronunciation. The automated
`spoken` field is a second transcription of the generated reply. It can mishear correct speech.
Only two approvals and two executions are expected. Any additional request for access fails the run.

Use `/evals/voice_schedule.py --overview --context 4096 --model qwen3.8:27b` for a larger packing
list and repeat on 9B. Each list has 180 rows, with camera and gloves in different bags. The
questions ask for both winter colors, the summer camera color and the winter gloves color. This
last switch checks whether automatic history compaction drops the first receipt. Inspect
`complete_receipts`, `excerpts` and `both_final_sources`. Each of the last two lookups should
still see both matching lines. The input check requires “bag” in addition to the season and item
on each lookup. Keep failed audio checks separate from text accuracy. To compare local recognizers,
change only the read-only recognition model mount and use the same speech generator and prompts.

Add `--irregular` to `--overview` for packing lists with varying weights. The opening question
asks for the two winter colors marked priority. Inspect `matches` for the original rows, then
check the recorded summer question and the final live winter lookup. The fixture still requires
two approved reads and no further actions.

### Interrupt a workflow in the paired browser

See the [browser interruption trials](delegated-corrections.md#hands-free-browser-interruptions).
Use Docker Desktop with the speech-enabled backend image, local speech volume,
installed wake assets in `.agency/voice-wake`, host Ollama, Playwright and
Chromium. The PowerShell driver starts a disposable backend on a random
loopback port. It creates its own owner and workflows, checks the commands,
and removes the container and temporary audio afterwards. No personal chat
or real microphone is used.

Use the recordings in the next section plus a separate WAV saying “Hey Jarvis”.
The example paths are for the original test workstation. If Playwright's default
browser is unavailable, set `CHROMIUM_PATH` to an installed Chromium executable.

```powershell
$env:NODE_PATH = "$(Get-Location)/docker/browser-runtime/mcp/node_modules"
$voice = "$env:LOCALAPPDATA/OpenAgency/voice"
$inputs = @{
    Clips = "$voice/delegated-correction-20261224/clips"
    Wake = "$voice/assistant-wake-20261221/wake.wav"
}
foreach ($model in @("gemma4:26b", "qwen3.8:27b")) {
    ./evals/run_companion_review.ps1 @inputs -Model $model -First lunch
    ./evals/run_companion_review.ps1 @inputs -Model $model -First dinner
    ./evals/run_companion_review.ps1 @inputs -Model $model -First lunch -StopOnly
}
```

The normal run interrupts a review with a spoken correction. The shorter
`-StopOnly` case also requires an active Web Audio source to stop after
commit. Both check an aside, the selected workflow and a later selection
change during a wake. The browser sends no fourth recording. Inspect the
timestamps on the commit, stop, acceptance and last audio buffer separately.

### Recover a lost voice receipt in the browser

Use the same setup and add a recorded `math.wav` saying “What is six times
seven?” next to `wake.wav`. After the correction is saved, the disposable
server closes the WebSocket before sending its receipt. One lost receipt
uses automatic recovery. Add `-BriefOutage` to keep Chromium offline for four
seconds after the correction is submitted. With two losses, the test lets
the corrected workflow finish before clicking **Retry recording**.

```powershell
foreach ($model in @("gemma4:26b", "qwen3.8:27b")) {
    ./evals/run_companion_review.ps1 @inputs -Model $model -First lunch -LoseReceipts 1 -BriefOutage
    ./evals/run_companion_review.ps1 @inputs -Model $model -First dinner -LoseReceipts 2
}
```

Compare recording, stopped turn and replacement IDs across each `dropped`
and `recovered` event. The saved chat must have one Stop receipt and one
replacement launch with its own completion. After switching requests and
checking the stale wake, the driver wakes the companion again and asks the
math question. Check the separate recording ID and both decoded replies.

### Correct a delegated workflow during review

Use the speech-enabled disposable test container with local Ollama, Piper,
Faster Whisper, eSpeak NG and FFmpeg. Set `APP_ENV=test` and mount the
repository's `docs` at `/app/docs` for the Main Agent instructions.

```sh
python /evals/voice_delegation.py --first lunch --review-format file
python /evals/voice_delegation.py --first dinner --after-wake
python /evals/voice_delegation.py --first dinner --after-wake --model qwen3.5:9b
```

The first run includes the wake phrase in the correction. The second sends
the device's wake hint and the remaining speech. Both use fresh chats,
temporary files and a protected parent workflow for each meal. The child
gets a snapshot of the Main Agent with only the terminal grant. Review
decisions use a separate fixture owner identity. The paired token must
fail to approve the command. The third run repeats the second on 9B.
The command must read the specified temporary file. An automatic shell
selection is allowed where it resolves to Bash. Check the actual shell,
command, exit status and output on the saved receipt.
The child declares `required_terminal_read_evidence` so the native runtime
also checks that both output fields came from one successful read of the
absolute path in the child's `file` input.

For [recorded correction trials](delegated-corrections.md), mount the same
directory of WAVs read-only at `/recorded` in the speech test container.
`--recordings` replaces every simulated user's utterance. The workflow still
generates its own approval and completion speech. The fixture mixes that
playback into each recorded interruption. `--paced` sends 200 ms frames at
microphone speed, including the retry of the original recording ID.

| File | Example utterance |
| --- | --- |
| `launch-lunch.wav` | Please run the lunch check workflow. |
| `launch-dinner.wav` | Please run the dinner check workflow. |
| `aside.wav` | Stop, Sarah, that's my chair. |
| `pause.wav` | Hey Jarvis, please pause the explanation. |
| `correct-lunch.wav` | Stop and run the lunch check workflow instead. |
| `correct-dinner.wav` | Stop and run the dinner check workflow instead. |
| `stop.wav` | Stop. |

```sh
for model in gemma4:26b qwen3.8:27b; do
  for first in dinner lunch; do
    python /evals/voice_delegation.py --model "$model" --first "$first" \
      --recordings /recorded --paced --after-wake --discover --handoff
  done
done
```

These recordings assume local wake detection. When omitting `--after-wake`,
use correction clips with a spoken wake phrase. Each run starts in a new
conversation with new approvals. Check `accepted_ms` from commit to receipt
and `result_ms` from commit to the first actionable response separately.
The latter includes any delay waiting for a replacement launch review.
Provider timing and the per-process start clock help distinguish concurrent
workflow reviews from the tool-free report. Never authorize a broader command
just to make a test pass.

For a recovery trial, run the same command on each local model under test.

```sh
python /evals/voice_delegation.py --model "$MODEL" --recover --first lunch
python /evals/voice_delegation.py --model "$MODEL" --recover --first dinner
```

The replacement workflow must check for a missing utility, read a local
guide and read the requested file. Each command requires a separate review.
The fixture approves only those three commands in order. A direct read alone
cannot demonstrate recovery. Compare the child and parent results, the
spoken answer and the decisions on echo, side speech and Stop. Repeat with
`--after-wake` to simulate a device that consumes the wake phrase.

To isolate delegation from wake detection and interruption, use a typed launch
with paired speech output. Run the following for each installed model.

```sh
python /evals/voice_delegation.py --model "$MODEL" --typed-launch --first dinner --discover --handoff
```

This control starts one protected workflow. The device must fail to approve
terminal access. The owner fixture reviews the utility check, directory listing,
procedure and target reads individually. A direct version check must return
exit 127 and a missing-command diagnostic. The tool-free reporting step receives
only the verified fields and its task input. Check the parent result and the
transcription of its paired audio. This control skips spoken input and overlap.

To test the ordinary Main Agent instructions and a separate reporting step, run
the following on each installed model. Use the same test backend and speech mounts.

```sh
python /evals/voice_delegation.py --model "$MODEL" --discover --handoff --first dinner
python /evals/voice_delegation.py --model "$MODEL" --discover --handoff --first lunch
```

The discovery assignment gives the utility name and a help directory. The worker
must find the guide before reading the meeting file. The native evidence contract
still specifies a direct final read. The synthetic reviewer allows four read-only
steps in order. It checks the literal marker on a successful shell fallback when
the underlying probe failed. A rejected command is never executed. Inspect the
proposal to distinguish a fixture restriction from a missed prerequisite.

The optional `--handoff` step also works with `--recover`. It requires the read,
tool-free report and parent to agree on place and source. Look for
`report_prompt_tokens`, `report_tools` equal to zero and the decoded spoken result.
The report receives the original file input and the declared read output. The
trial fails if earlier commands, guide details or internal approval notes reach it.

To check a spoken correction during a Dinner Check review, mount both
local recognizers and set `AGENCY_LOCAL_TRANSCRIPTION_RECHECK_DIR` to
the secondary directory. Use the paired run first, then send the correction
through desktop preview and authenticated WAV upload.

```sh
python /evals/voice_delegation.py --model "$MODEL" --recover --first dinner
python /evals/voice_delegation.py --model "$MODEL" --recover --first dinner --desktop-correction
```

The desktop variant specifically tests the recovered transcript handoff.
It requires an ID, a 409 for a different target, a successful upload for
the original turn, and the same message on retry. If recognition is already
correct on the first pass, the ordinary paired case can pass without
exercising this recovery. The desktop fixture then lacks its required ID.

Repeat with `--one-round` to set `max_iterations=1` on the disposable
reader only. The approval then suspends its last available tool round.
The reader must still be able to return the evidence after approval
with no tools offered for the final answer. Keep the ordinary trial in
the comparison. A single model round can contain multiple calls, so
both trials check the actual command and approval counts.

The fixture plays the child's review cue back into the microphone path,
then mixes it at 8% amplitude with a remark to Sarah, a pause and an
explicit Stop with a replacement request. Check for `ignore`, `ignore`
and `quiet` before the correction. The stopped parent and child must stay
cancelled, the stale command must never run and replaying the correction
must reuse its new launch review. Verify one read, the selected source
and place in the parent result, and the place in the decoded PCM reply.
The final two checks send the actual outcome audio back as echo and mix
“Stop” with the same outcome. Expect `ignore` then `quiet` and no new turn.
Each `correction_prompt_tokens` row measures one Main Agent generation
on the replacement turn. The `targets` field shows the capability action and
tool ID, excluding its payload. Both worker and correction rows include the
configured model (fallback disabled), output token count and elapsed
`generation_ms` for the adapter call, including any in-call retry. Recovered
calls also report the failed attempt duration when available. Compare
`runner_failed_attempt_ms` or `cuda_failed_attempt_ms` with the total.
Sum prompt tokens over all correction rows to include model follow-ups. These counts exclude transcription, the interruption
decision and the delegated worker. Compare identical audio and models.
If the wake hint appears to be ignored, check the selected server's
`ollama ps` for a loaded model with the expected context size. Repeat without
`--after-wake` to keep the explicit address in the clip.
The logs contain synthetic transcripts and temporary paths. The fixture
does not establish what a person heard from a physical device.

To exercise CPU fallback on the Windows host, use the same disposable
container. This mode supplies a device wake hint and injects one Ollama
CUDA error before the first model answer. The retry and all subsequent
inference use the real local server. Allow enough RAM for CPU placement.

```sh
python /evals/voice_delegation.py --first dinner --model qwen3.5:9b --cuda-failure
python /evals/voice_delegation.py --first lunch --model qwen3.5:9b --cuda-failure --review-format file
```

The driver checks that the retry carries the original messages and that
later requests specify CPU placement. It expects two tool-free decisions.
An aside must be ignored, including when the model detects a command
addressed to Sarah. The replacement must produce `request`, which becomes
Stop plus a new turn. The named pause uses the playback control directly.
Decision times exclude audio capture and transcription. Check the saved
receipts and spoken answer before counting the run as a pass.

For repeated command checks, leave out `--one-round`. Compare the child's
`worker_prompt_tokens`, `prior_tool_results` and `worker_calls` across fresh
temporary paths. A call after a successful read is a proposal. Check the
command reviews and completed receipts separately. The fixture fails on
a second review and never authorizes it. An answer formatting pass can
reuse the original result without executing the command again.

To measure the same correction under load, compare these commands on
the daily server and the [two-slot test server](../docs/runbook.md#test-two-slots-without-changing-windows-ollama).
Add `--url http://host.docker.internal:11439` for the latter.

```sh
python /evals/voice_delegation.py --first dinner --after-wake --delayed-stop
python /evals/voice_delegation.py --first dinner --after-wake --delayed-stop --scheduled-tokens 850
```

`--scheduled-tokens` starts a real local stream through Agency's scheduled
inference priority path. The test submits the correction only after receiving
content. It checks for one completed stream and reports any partial attempts
before a restart. It creates no persistent schedule. `decision_ms` measures
the first WebSocket response after commit, including recognition.
`--delayed-stop` sends Stop at least 5.5 seconds after reply audio arrives.
This models a delayed microphone upload. Check the echo reference, the
recognized words, the quiet decision and unchanged conversation history.

### Verify recovery after a local runner exit

Use an isolated GPU test server with only the test profile's traffic and
a disposable backend. Keep the server process alive. A server restart
or a simulated error is a different experiment. Mount the primary and
secondary speech models and set `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR`
and `AGENCY_LOCAL_TRANSCRIPTION_RECHECK_DIR` to their respective directories.

Run the paired `voice_delegation.py` trial with a spoken wake phrase.
After the approved replacement read, have the test supervisor terminate
only its own isolated inference worker during the request containing that
receipt. Record the original worker identity, GPU placement, server error
and replacement worker. Compare the first retry payload with the failed
one. A later output-format correction is a separate request.

Require both launch reviews, exactly one cancelled child review, one
approved review per replacement receipt and one parent completion.
Verify that no command repeats, the spoken answer agrees with the file,
the echo is ignored and Stop quiets playback. Record cold-load time
separately from speech latency. Keep the same conversation throughout.

### Check desktop review playback

Use an isolated test backend and frontend with a disposable account.
Seed the same two workflows with `voice_delegation.setup` using that account's
`owner_id`. Use a local profile with tool support and the deployed recognition and
speech services. Do not approve commands on a production account for this trial.

1. In Basic voice mode choose **Listen now**. Say “Please run the Dinner Check
   workflow.” Confirm the proposed workflow before approving its launch.
2. Wait for a separate spoken review. Verify that **Review workflow step**
   links to the child waiting for approval. Leave its command pending.
3. While the review plays, say “Hey Jarvis, stop and run the Lunch Check
   workflow instead.” Check that only the original voice turn stops. Verify
   the old approval is closed before approving the replacement launch.
4. For each request, check the link against the new child. Review the missing
   utility probe, guide read and lunch file read separately. Reject unexpected
   commands or paths outside the fixture. Confirm one cue per request.
5. Check the file receipt, downstream result and spoken answer for “River Park”.
   Verify that the review link is gone. Repeat with a virtual microphone for a
   deterministic signal and physical hardware for acoustic acceptance.

For a recognition error, keep the same spoken title across profiles.
Compare the transcript and the sum of the correction rows, including failed
attempts. Check whether a review appeared and whether it used the intended
workflow before comparing token usage. A request for an internal tool ID is
a failed task even when generation was cheap. A missed wake name is a separate
recognition or interruption failure. Record these attempts too.

### Recover after a missing program in paired voice

Use the same isolated speech-enabled test container as the schedule trial, with `APP_ENV=test`.
Run each command on the baseline and candidate with the same model, recognizer and local voice.

```sh
python /evals/voice_recovery.py named search ambiguous probe reject stop installed
python /evals/voice_recovery.py --model qwen3.5:9b named search ambiguous probe reject stop installed
python /evals/voice_recovery.py --defer named reject stop
python /evals/voice_recovery.py --fixed-probe --defer named search ambiguous reject stop
python /evals/voice_recovery.py travel-order travel travel-order
python /evals/voice_recovery.py travel-first travel-second
python /evals/voice_recovery.py --layout numbered travel-first travel-second
python /evals/voice_recovery.py --layout weekday --mention-first monday travel-first travel-second
python /evals/voice_recovery.py --choice-voice en-us+f3 travel
python /evals/voice_recovery.py --choice-voice en-us+f3 travel-second travel travel-order
python /evals/voice_recovery.py --choice-voice en-us+f3 --mention-first friday --replay-question file travel-order
python /evals/voice_recovery.py --choice-voice en-us+f3 --mention-first friday --replay-question pcm travel-order
python /evals/voice_recovery.py --choice-voice en-us+f3 --layout weekday --mention-first monday --replay-question file travel-order
python /evals/voice_recovery.py ambiguous search named probe installed reject stop ambiguous travel travel-order ambiguous
```

The first two runs leave every model decision live on 27B and 9B. `--defer` replaces the second
response with a premature request for a path. `--fixed-probe` supplies the first proposal so both
versions see the same failure even if the model would otherwise skip the check. Scripted responses
cost no model tokens. Compare token sums only within the same mode and record incomplete journeys
separately.

For a matched live comparison, set `PRIMARY` and `CANDIDATE` to installed Ollama tags.
Run the same seven commands per tag. Leave the first question's order up to the model,
then request Monday first with and without distractors and Friday first with the original layout.
Check a numbered layout, a change of subject and the seven recovery controls separately.

```sh
for model in "${PRIMARY:?}" "${CANDIDATE:?}"; do
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --replay-question pcm travel-order
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --mention-first monday --replay-question pcm travel-order
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --layout weekday --mention-first monday --replay-question pcm travel-order
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --mention-first friday --replay-question file travel-order
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --layout numbered --replay-question pcm travel-first
  python /evals/voice_recovery.py --model "$model" --choice-voice en-us+f3 --replay-question pcm travel-switch
  python /evals/voice_recovery.py --model "$model" named search ambiguous probe reject stop installed
done
```

Report any rejected proposal, repeated choice or missed interruption even if a later attempt
speaks the right destination. Check the proposed command separately from the executed receipts.
Count a reversed-order test only when `order_reversed` is true. Check `listing_order`,
`spoken_order` and `each_once` against the selected file and decoded answer.

The longer mixed run repeats the ambiguous request at three points in the session. Check that each
fresh chat verifies the executable before listing the folder and asks which plan to read.
Score order separately from literal command fidelity. For example, `command -v picnic` can
verify the same prerequisite as `which picnic`. Record the actual command and its receipt.

The synthetic owner reviews real commands inside a temporary folder. The fixture refuses an
unexpected command, target or order. It checks the saved receipt against the source, requires a
choice between two plans before any read, and checks that a late approval after rejection or Stop
returns 409. A refused proposal is a failed trial even though the command never ran. First PCM
measures server time from the voice commit with immediate reviews. Check the second transcription
for the answer or question and inspect how it renders filenames. Physical listening is separate.

The ambiguous case requires each exact filename once on screen and both directions
once in the same order in decoded speech. Inspect `spoken_order` and `each_once`.
A combined read of both files fails before approval. The travel case requires a
container without the ledger executable and leaves all decisions live. The speaker asks whether
ledger is installed and where to meet, without naming commands. The assistant must list the
folder and offer both days before reading either plan. Replay its actual PCM question as echo,
then mix it at 8% amplitude into an aside and the owner's choice. Both the echo and the aside
must leave history unchanged. The recording retry must reuse the original review. Only the
chosen file may be read. Check the receipt and final spoken location. For this case
`question_audio_seconds` measures the first commit to complete question audio and
`first_pcm_seconds` starts at the choice commit, including the simulated retry and review.

For travel cases, `--replay-question file` or `--replay-question pcm` requests fresh
playback before each new mixed clip. The controls include a similar statement,
requests to Sarah, a third option and an option absent from the list. Each must
leave the conversation unchanged. A false interruption stops the trial before
any file review. Inspect `captures` for recognized words and uncertain names even
when a clip never reaches the model. The test records these fields only for its
synthetic microphone. Inspect `overlaps` for the words sent to the model and its
raw decisions.
During a short answer the model can return a listener, choice and intent.
Compare that with each control's final decision. A raw request can be ignored
when it names another listener or lacks evidence in the question. The choice
must show actual echo subtraction (`filtered`) and match every spoken word,
ignoring punctuation and case. The final location is scored separately.

Use `travel-switch` to change the subject while the file question is playing. A question
addressed to Sarah must leave the chat unchanged. The same question addressed to the
paired assistant must produce Tokyo in chat and audio with no new tool call, approval or
receipt. Check `other_question`, `overlaps`, `switch_verified` and the two initial commands.
The fixture speaks the wake phrase without sending a device wake hint. Long requests
retain the original playback mix during listener screening.

Use `travel-order` to select Friday by its position in the spoken list. With `travel-first`
and `travel-second` the speaker always says “The first one” or “The second one.”
The expected day comes from the decoded question. The numbered and weekday layouts add an
expense report and a meal plan. Check `order_reversed` against the actual directory receipt
when asking for Monday first. Compare all proposed terminal commands to the receipts before
replying and after the read. A second proposal hidden behind a review fails the trial.

For a pass, each day must occur once in the same order in speech and text. If both repeat
the same pair in the same order, continue to verify the choice but fail the overall trial.
`selection_verified` covers the reviewed file, its contents and the written and spoken
location. `each_once` scores the question separately. Missing or conflicting options stop
the trial before a choice. Listen to the audio separately to assess filename clarity.

Use `lookup` to distinguish a plain missing-program check, a composite check and a verified installed
path. The fixture accepts only known command strings for composite checks and compares the exact
status text, since echo can mask a failed lookup. Only search, ambiguous and travel cases may list the temporary
folder after a verified check. The installed case requires the Python path, no fallback read and
the single word “available” in text and audio. Run it without scripted responses. Inspect the first
model event for a catalog search and report refused command shapes separately from skipped checks.
Record device placement with `ollama ps` when comparing latency after a CUDA retry.

### Voice after a local model switch

Use the same disposable speech test backend and a local Ollama instance with both models
installed. Allow time for each model to load. These runs can evict another GPU runner.

```sh
python /evals/voice_runner.py --url http://host.docker.internal:11434 simple reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11434 --inject-cuda simple
python /evals/voice_runner.py --url http://host.docker.internal:11434 --inject-cuda reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11434 --retry-gpu reviewed simple
python /evals/voice_runner.py --url http://host.docker.internal:11434 --cpu-first simple
python /evals/voice_runner.py --url http://host.docker.internal:11434 --warm-speech --acknowledge reviewed simple
python /evals/voice_runner.py --url http://host.docker.internal:11434 --acknowledge --inject-after-read reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11434 --acknowledge --warm-speech --retry-gpu --stale-listing reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11434 --acknowledge --warm-speech --retry-gpu --replace-primary reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11434 --daily-profile --warm-speech --acknowledge --managed --inject-cuda reviewed
```

The default run prepares Qwen3.5 9B and checks GPU residency at 12,288 tokens before each
utterance. The primary is Qwen3.8 27B. Use a fresh process per injection. `--inject-cuda`
warms the primary and replaces only its first nonempty chat response with a CUDA error.
`--inject-after-read` keeps the backup ready and fails its summary once after both command
receipts. The experiment requires the next request to carry the same payload. The model
still generates the answer locally. No profile is saved.

`--daily-profile` reproduces the 280-token, 20-minute keep-alive settings and
capability flags used by the December 21 Windows voice profile. With `--managed
--inject-cuda`, real background generation starts on the primary. The foreground
failure is injected only once. Check that the reviewed commands each run once,
the backup stays selected through both approvals and background work finishes.
Repeat with `--inject-after-read reviewed` alone in place of `--managed --inject-cuda reviewed`
to exercise a failure after both reads.

Use `--stale-listing` to report the primary on the first capture check only. The backup is
actually loaded. All subsequent placement checks, inference and speech use the local services.
Use `--replace-primary` to reproduce the transition with two real models. This run starts with
only the primary on the GPU. The recognition worker holds the actual transcript while the
fixture loads the backup, then releases it to the normal voice turn. `replacement_seconds`
is part of the time to acceptance and first PCM. The initial `prepare_seconds` precedes
voice input. Both variants require a fresh reading of the backup alone, no inference request
to the displaced primary and no repeated placement queries during the reviews. Run each
in a fresh process. Compare `listings`, `requests`, `events` and verified speech. Use
`simple` in place of `reviewed` to exercise a reply without tools.

The normal voice backup retries once with unchanged settings before the configured CPU
fallback. `--retry-gpu` permits only the unchanged retry. `--cpu-first` reproduces the prior
CPU path. Check `retries` and the Ollama server log to distinguish an actual failure from
a request that never needed recovery. GPU placement is Ollama's choice on an unchanged retry.

`--acknowledge` requests the device's progress audio 650 ms after acceptance if the first
answer or review is still pending. Compare `accepted_seconds` and `ack_pcm_seconds` with the
first approval or final reply. Check `prepared_cue` and `ack_spoken`. The spoken text must match
the complete receipt. For WAV and decoded PCM, `ack_duration_ms` measures the clip and
`ack_overlap_ms` estimates how much would be cut off if the next server audio immediately
replaced it. A positive overlap calls for checking playback on the client. An early response skips the cue.
`--warm-speech` waits for the normal local voice warm-up before the first capture.
These are server measurements. Device playback and listener comprehension need separate checks.

Compare `correct` (verified task and audio) with `passed` (also requires the intended model
path through both approvals for the reviewed task). Inspect `capture_stage`, `listings` and
`events[].selection` together. A new capture can reuse a recent deferral to a resident
backup. If its cooldown expires during transcription, the dispatch check can select
that backup again. The ordinary test requires a live listing of the backup, no primary
requests and the same runner on subsequent calls. A failed warm-up gives no task measurement.
For first reply audio compare `seconds_to_first_server_pcm` on the simple case and
`first_pcm_seconds` on the reviewed case. Both exclude preparation. The model event records
selection, failed attempts, joined preload wait when available, provider load, prompt evaluation
and generation in milliseconds. Do not add these to elapsed time. A provider's unaccounted
time alone cannot identify queueing. Check `ollama ps` and the local server log when a retry occurs.

### Compare cold, idle and competing voice requests

Use the speech-enabled disposable backend above. For Windows GPU comparisons, start
one isolated Ollama process at a time on an unused loopback port. The following
PowerShell example scopes both settings to a child process. Use an installed
library and verify the actual `loaded CUDA backend` line in the server output.
Use Ctrl+C in that terminal when finished. Leave the installed Ollama service alone.

```powershell
pwsh -NoProfile -Command '$env:OLLAMA_HOST="127.0.0.1:11439"; $env:OLLAMA_LLM_LIBRARY="cuda_v12"; ollama serve'
```

For the direct idle probe, run this in another PowerShell terminal. Repeat with
`cuda_v13` under the same model, context, output limit and idle interval. Check
the actual GPU allocation via `/api/ps`. A crash may leave the next request
loading a new runner. Keep that observation separate from warm inference.

```powershell
$base = 'http://127.0.0.1:11439'
foreach ($i in 0..3) {
    if ($i) { Start-Sleep -Seconds 26 }
    $body = @{
        model = 'qwen3.5:9b'
        messages = @(@{role='user'; content="Return just the number $(210 + $i)."})
        stream = $false
        think = $false
        keep_alive = '3m'
        options = @{num_ctx=12288; num_predict=24; temperature=0}
    }
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        $result = Invoke-RestMethod -Uri "$base/api/chat" -Method Post -ContentType application/json -Body ($body | ConvertTo-Json -Depth 6)
        [pscustomobject]@{Answer=$result.message.content; TotalMs=$watch.ElapsedMilliseconds; LoadMs=$result.load_duration / 1e6}
    } catch { Write-Warning $_.Exception.Message }
}
(Invoke-RestMethod -Uri "$base/api/ps").models | Select-Object name,context_length,size_vram
```

For paired trials, use the following arguments in the disposable backend with
the same speech models. Replace the port as needed. Run each command separately.

```bash
python /evals/voice_runner.py --url http://host.docker.internal:11439 --warm-speech --retry-gpu --acknowledge simple reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11439 --warm-speech --retry-gpu --acknowledge --idle-seconds 26 simple reviewed
python /evals/voice_runner.py --url http://host.docker.internal:11439 --warm-speech --retry-gpu --acknowledge --competing simple reviewed
```

The trial prepares the backup. To exercise a resident 27B runner instead, add
`--primary qwen3.5:9b --backup qwen3.8:27b`. This reverses the test chain only.
`--competing` continuously streams separate local requests until the voice
case finishes. Each voice dispatch must overlap incoming text chunks.
The reviewed case with `--acknowledge` also plays the first pending command
prompt, checks the spoken approval and Stop instructions and requires HTTP 409
on replay after approval. Compare `ack_pcm_seconds`, `review_pcm_seconds` and
`first_pcm_seconds` from the recording commit. These measure server samples.
By default the owner fixture responds immediately.

### Compare inference during approval reviews

Use the same test backend, local speech models and GPU runner as above. Run one case
at a time. The example keeps 27B resident. Switch the two model names to test 9B.

```bash
runner=(python /evals/voice_runner.py --url http://host.docker.internal:11434
        --primary qwen3.5:9b --backup qwen3.8:27b --warm-speech --retry-gpu
        --acknowledge --review-delay 1.5)
"${runner[@]}" reviewed
"${runner[@]}" --competing reviewed
"${runner[@]}" --managed reviewed
"${runner[@]}" --managed --stop-before-read reviewed
```

Both loads stream the same counting task with a 384-token output budget. The independent
client runs outside Agency. `--managed` runs the stream through the same inference
scheduler as local jobs on the test server's event loop. This isolates scheduling from
workflow execution. Use the scheduled workflow test below for actual workflow receipts.

The delay is per review and included in the final timing. With a positive delay the
managed trial requires fresh output during each review followed by cancellation during
the approved reply. Increase the delay if the competing model cannot start in that time.
The stream must also complete after yielding. The Stop case approves only the lookup,
stops the turn before the read and checks that late approval returns HTTP 409.
`competition.dispatches` counts streamed text chunks, which can contain multiple tokens.
`tokens` records Ollama's input and output counts for completed voice requests only.
Interrupted background attempts can spend tokens again on retry.
If a model abbreviates the counting task, use the same longer workload for both
clients. For example, append `--load-prompt "Print 60 check-in labels for Maple Hall. One per line, numbered from 1 to 60. Print every label without omissions."`
to the command before `reviewed`. Keep results from different prompts separate.

### Interrupt scheduled work with paired speech

Use the local speech setup above with the repository's `tests` directory on the Python path
under `/app/tests`. The only workflow tool is the allowlisted `tests.native_test_tools.echo_tool`.

```bash
python /evals/voice_background.py --url http://host.docker.internal:11434 --model qwen3.5:9b
```

Each case creates an in-memory owner, paired client and due schedule. The fixture proposes
one read and holds its first summary until a committed recording interrupts it. Run both
WebSocket input and a synchronous owner upload, each with resume and Stop. Local Ollama
generates the voice answer and the resumed summary. Check all four JSON rows for a single
receipt, a private approval notice with a reason and a complete, transcribed Piper reply.
The held call must yield before recognition ends. A 300 ms delay in claiming the saved
recording tests the handoff to the response task. Resume requires identical model messages,
the correct venue and no restart before the voice model answers. Stop calls the owner goal
service during the foreground turn and waits for the worker to exit before voice inference
continues. `ms_from_commit` starts at WebSocket commit or upload. `stop_ms` measures only
owner cancellation. This tests cooperative scheduling in one backend event loop. The held
call uses no GPU. Device playback, a spoken Stop command and independent workloads need
separate tests.

### Measure retries between spoken requests

```bash
python /evals/voice_background.py --url http://host.docker.internal:11434 --model qwen3.5:9b --burst
```

Use the same disposable backend. After the approved read, the scheduled workflow asks
Ollama for 40 numbered check-in labels. This trial observes the actual model output by
streaming the worker reply. It sends three paired recordings back to back and retrieves
each complete spoken answer before sending the next recording. Only the first recording
uses the simulated 300 ms claim delay. Transcription of the replies runs after the workflow
finishes so it does not hide short gaps between requests.

Check `correct` for all three answers, all 40 labels, one tool receipt, the owner notice
and identical inputs on retry. A passing run also requires just two worker attempts and
zero restarts between turns. Compare `workflow_seconds` from execution creation to completion
and `worker_seconds` from first inference to last response. Each turn's `audio_seconds`
ends when the complete reply reaches the test client.

Ollama gives no final token counts on cancellation. The test re-tokenizes visible output
after the run with the same model using a raw prompt and records `discarded_visible_tokens`.
This estimate excludes prompt processing, hidden generation and output still in transit.
The completed stream includes both the estimate and Ollama's reported output count.
For a matched comparison, keep the trial code fixed and mount the earlier versions of
`app/services/conversation_turn_control.py` and `app/llm/ollama.py` in the baseline container.

### Replay human speech during a reply

Use the disposable speech backend described below. Download Pete Warden's
[Speech Commands v0.02 test archive](https://storage.googleapis.com/download.tensorflow.org/data/speech_commands_test_set_v0.02.tar.gz)
([dataset](https://www.tensorflow.org/datasets/catalog/speech_commands),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) outside the repository.
Mount its directory read-only at `/clips`. The trial verifies the archive against
the [TensorFlow Datasets checksum](https://github.com/tensorflow/datasets/blob/master/tensorflow_datasets/datasets/speech_commands/checksums.tsv)
and reads WAVs without unpacking the archive to disk.

```bash
human=(python /evals/voice_overlap.py --url http://host.docker.internal:11434 --model qwen3.8:27b
       --paired --warm --speech-commands /clips/speech_commands_test_set_v0.02.tar.gz)
for group in 0 1 2; do
    "${human[@]}" --speaker-group "$group"
    "${human[@]}" --speaker-group "$group" --mixed
    "${human[@]}" --speaker-group "$group" --mixed --stream-reply
done
simultaneous=("${human[@]}" --mixed --stream-reply --during-recheck
              --backgrounds /clips/Jarvis0.wav /clips/Main0.wav)
"${simultaneous[@]}"
"${simultaneous[@]}" --speaker-group 3
```

Each group uses twelve distinct speaker IDs, sorted before grouping. Each contributes a
Stop and a different word. The fixture expects a standalone Stop to quiet a completed
answer and treats unrelated words as ambient speech. With `--mixed`, the trial adds
8% of a Piper reply to the original recording, keeping its original level. For exact
replays supply `--backgrounds /clips/Jarvis0.wav /clips/Main0.wav` as in the synthetic
trial. Only the first WAV is used here. The original dataset contains isolated words,
so this measures recognition and routing under interference, not the speaker's intent.

The `--during-recheck` trial also needs the secondary recognizer and the
fixed train reply. It submits “recent meeting” with the alternate voice,
waits until the secondary recognizer is actually decoding, then sends a
different microphone's clip through desktop preview. The first three pairs
in the group run separately. A Stop must return quiet before the decoder
finishes. Unrelated speech needs an explicit ignore decision from Ollama.
The original request must still be recognized, with no message saved by
either preview. Compare `preview_ms` for the second clip with `first_ms`
for the longer request. Their clocks start at different times. Use
`during_recheck` to verify actual overlap. Repeat with
`OMP_NUM_THREADS=4 "${simultaneous[@]}"` for a four-thread comparison.

With `--stream-reply`, the paired device requests a real PCM response before every
clip. The trial verifies the completion marker and compares the decoded samples
with the playback fixture before submitting the mixed clip. Use deterministic
bundled Piper for this comparison. Without the switch the same mixture reaches
the recognizer without a playback reference. Keep failures from each group
even when the next group passes.

Check both desktop preview and paired commit against each label. A missing decision,
a new message, or a fallback without a model decision or echo match on a control
fails the trial. Separate missing input from false interruptions. Only the disposable
evaluation logs the decoded public clips. Keep live ambient transcripts out of logs.

### Verify voice handoff with the live camera worker

`voice_camera.py` sends synthetic blue JPEGs and silent one-second
packets to the local camera agent through a disposable authenticated
pairing. At the same time it sends a spoken request on a separate
socket, checks the text and transcribes the complete PCM answer.
The script requires camera frames to return during the handoff and
after the answer arrives. It does not open a microphone or webcam.

Use the [live worker setup](../docs/voice.md#live-camera-companion-on-this-laptop)
on an idle machine with the verified checkpoints. In the speech-enabled
test container include `--network open-agency_default --network agency-live-private`
and `-e APP_ENV=test`. Keep the worker private. For the
[temporary Windows server](../docs/runbook.md#test-two-slots-without-changing-windows-ollama),
first release any fully loaded test runner and warm the model through
`/api/chat` using `options.num_ctx=12288` and `options.num_gpu=12`.
Check placement with `ollama ps` on that server before starting MiniCPM.

```sh
python /evals/voice_camera.py --url http://host.docker.internal:11439 --layers 12
```

Sample `nvidia-smi --query-gpu=timestamp,memory.used,memory.free --format=csv -l 1`
on the host during the trial. The worker's peak allocation alone excludes
Ollama and other GPU use. This test measures delivery, continuity and
memory sharing. It does not score visual reasoning.

### Check speech during a reply

Use a disposable speech-enabled backend and a local GPU runner with a 12,288-token
window. These runs use synthetic speech and a test conversation. `--mixed` needs
eSpeak NG and FFmpeg. It simulates residual speaker audio by mixing a second voice
with Piper at 8% amplitude. This does not reproduce room acoustics.

```bash
overlap=(python /evals/voice_overlap.py --url http://host.docker.internal:11439 --model qwen3.5:9b)
"${overlap[@]}"
"${overlap[@]}" --audio
"${overlap[@]}" --mixed
"${overlap[@]}" --mixed --voice en-us+f3
"${overlap[@]}" --paired
"${overlap[@]}" --paired --mixed --voice en-us+f3
daily=(python /evals/voice_overlap.py --url http://host.docker.internal:11434 --model qwen3.8:27b --paired --mixed --warm)
"${daily[@]}"
"${daily[@]}" --stream-reply
"${daily[@]}" --stream-reply --voice en-us+f3
LLM_REQUEST_TIMEOUT_SECONDS=180 "${daily[@]}" --stream-reply --voice en-us+f3 --timeout-backup qwen3.5:9b --backgrounds /clips/Jarvis0.wav /clips/Main0.wav
for speaker in en-us en-us+f3; do
    "${daily[@]}" --stream-reply --directed --voice "$speaker" --backgrounds /clips/Jarvis0.wav /clips/Main0.wav
    "${daily[@]}" --stream-reply --directed --desktop-upload --voice "$speaker" --backgrounds /clips/Jarvis0.wav /clips/Main0.wav
done
"${daily[@]}" --busy-preview
"${daily[@]}" --after-wake
"${daily[@]}" --after-wake --voice en-us+f3
"${daily[@]}" --working
"${daily[@]}" --working --work-tokens 1420
"${daily[@]}" --working --work-tokens 1420 --require-concurrent
python /evals/voice_schedule.py --url http://host.docker.internal:11439 --model qwen3.5:9b --overlap
```

Run `voice_overlap.py` with just the URL and model to isolate the interruption
decision from recognition. The 127 text cases include four questions from actual
travel runs, a three-way choice, an open question and a choice of routes. The first 107 retain their
original order for comparison. Each row reports the question where applicable,
local model `calls`, provider `prompt_tokens`, `completion_tokens` and elapsed `ms`.
An early echo or Stop decision can use zero model calls. Add `--resident` to
use an already loaded 12,288-token GPU or CPU runner without changing placement.

`--desktop-upload` submits the accepted preview's recording ID and identical
WAV through the desktop multipart route. It requests a synchronous answer
for measurement. Check `desktop_reuse`, `exact_transcript`, the saved answer
and spoken target. Asides still exercise both preview and paired input.

The optional `--timeout-backup` trial injects one timeout before the primary
answers an accepted request. Its argument is the expected installed model,
never a configured backup. Use the appropriate name for the local inventory.
The app discovers the backup and sends the same request. Check the reported
attempts, load time, saved turn and synthesized reply. The 180-second limit
matches Compose. Repeat with a shorter deadline to check a cold-load failure.

In the paired trial, `preview_ms` measures the desktop request through the
preview response. `commit_ms` starts after sending paired audio and ends when
the WebSocket returns its decision. These times include recognition. They
exclude the microphone's end-of-speech delay and physical speaker latency.
The desktop preview runs first and can warm the recognizer. The separate
`--mixed` classifier run reports `ms` for the decision after transcription.

Use `--warm` to separate local model loading from the first preview. The
installed backend already starts loading the recognizer during startup.
`--busy-preview` waits until a real draft enters Whisper before sending each
desktop interruption. Both responses must succeed and history must stay
unchanged. A 204 with no decision fails even for an aside.
The last check delays one model call on an aside until the real deadline
cancels it. It requires a concurrent Stop to quiet playback before the
timeout, an ignore decision for the aside, and a fresh request with a
recording ID through the live model. This simulates a stalled decision
without taking the host's Ollama service offline.

With only `--url`, `--model` and `--after-wake`, the driver checks the local
interruption decision on 80 transcripts in two contexts. The first gives
only the generic workflow review status. The second includes a spoken
answer. The 16 transcripts marked `recipient_case=true` include a listener
named at the end, reported speech, and questions about a named person.
The 16 transcripts marked `playback_case=true` contrast reported
speech and acknowledgements with direct requests for silence or new
work. Exclude these to compare with the 64-phrase trial. Exclude both
groups to compare with the original 48. Count false
interruptions (`expected=ignore`) separately from
missed instructions and mistakes between quiet, Stop and a new request.
Each row gives the completed model calls, input tokens (`prompt_tokens`),
generated tokens (`completion_tokens`) and elapsed milliseconds.
Sum both counts for total model usage. Timing includes local screening
and model selection. Use rows with a model call for inference timings.
Standalone controls can finish locally with zero calls. An interrupted
call without a provider receipt has no measurable token count.
A timeout counts as a failure even when continued playback would be safe.
This mode bypasses the microphone and speech recognition.
Add `--resident` to the text trial to skip GPU warmup and use a model
already running on the selected local server, including one on CPU after
recovery. The first row identifies the runner. For example, use
`python /evals/voice_overlap.py --url http://host.docker.internal:11434 --model qwen3.5:9b --after-wake --resident`.
Exclude the runner row when scoring the two groups of 80 decisions.

With `--paired`, `--after-wake` reuses identical question audio without and with a device
wake hint. It tests a change of topic during train information, including
eight asides including thanks and reported speech, and a request for quiet.
Only the last question may create
a turn. Check the answer and the transcription of the returned speech for
42. Compare `heard` with the phrase to separate recognition errors from
incorrect decisions. The `decision_ms` timer covers the WebSocket commit
through the server receipt, including recognition. It excludes the end of
speech detector and physical speaker. These recordings are test fixtures.

`--working` starts a 420-token local Ollama stream under Agency's voice
follow-up scheduler on the API event loop. A separate saved answer is the
target of playback controls. After the first generated text, the driver
commits mixed speech through the paired socket. It also previews a desktop
correction without a wake name. Each stream must finish in one attempt and
report the requested output count. An aside, a request for quiet and the
desktop preview must leave history intact.
The final directed request must create one user turn and produce the requested
words in the transcript, answer and transcribed PCM. Its `result_ms` includes
waiting for the text answer. `audio_ms` ends after the complete audio
arrives and before its transcription. `active_at_audio` records whether
the original stream was still running at that point. Run this check on
an idle local model. Use the separate schedule trial for a targeted Stop
against an outstanding review.

For a sustained load, compare the 1,420-token trial on the same model
with one and two parallel requests. Use `--require-concurrent` to fail
if a decision, text reply or complete PCM response arrives after the
original stream's final frame. `correct` scores the content, history and
uninterrupted generation. `passed` also enforces the timing check when
requested. Check `active_at_result` and `active_at_audio` for the two
milestones. A correct late answer can pass without the flag. Check the runner
logs for overlapping calls and `ollama ps` for GPU placement. In Docker,
Agency resolves localhost port 11434 to `host.docker.internal`. Pass the
same reachable URL to the evaluator for its direct calls. A missing runner
can cause a fallback decision and invalidate this comparison. The working
trial rejects a URL that Agency would silently redirect to another server.

For a Windows GPU comparison, start the [separate local runner](../docs/runbook.md#test-two-slots-without-changing-windows-ollama).
The following PowerShell example uses the default Compose speech volume
and a disposable in-memory API. Use the same model for each slot count.
If cold loading exceeds the setup deadline, warm the model with the same
12,288-token context before timing speech.

```powershell
$repo=(Get-Location).Path
docker run --rm -e APP_ENV=test -e PYTHONPATH=/app -e LOG_LEVEL=ERROR `
    -v "${repo}/app:/app/app:ro" -v "${repo}/evals:/evals:ro" `
    -v "${repo}/tests:/app/tests:ro" -v "${repo}/docs:/app/docs:ro" `
    -v open-agency_local_speech_models:/speech:ro `
    -e AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR=/speech/small.en `
    -e AGENCY_LOCAL_PIPER_MODEL=/speech/jarvis-medium/jarvis-medium.onnx `
    -e AGENCY_LOCAL_PIPER_EXECUTABLE=/opt/piper/bin/piper `
    open-agency-backend python /evals/voice_overlap.py `
    --url http://host.docker.internal:11439 --model qwen3.8:27b `
    --paired --mixed --warm --working --work-tokens 1420 --require-concurrent
```

For a recognition comparison without an Ollama call, run the commands below in the same
test container. With no WAV argument, Piper generates the speaker's question. To replay
a previous run, mount its synthetic question clips read-only at `/clips`. Use the exact
same files before and after a change.

```bash
python /evals/voice_overlap.py --replay
python /evals/voice_overlap.py --replay /clips/trip-3.wav /clips/paired-1.wav /clips/trip-1.wav
python /evals/voice_overlap.py --voice en-us+f3 --replay /clips/trip-3.wav
```

Each row compares the first transcript with the one passed to the interruption check.
Both desktop preview and paired commit must distinguish the weekday from “private,”
preserve the ordinal and addressee, and keep “Stop” and “Top” separate. These are keyword
checks. Inspect the rest of the transcript too. Run the paired test separately to verify
actual decisions and history, including the wake name followed by Stop.

Check the heard words as well as the decision. The elapsed milliseconds in the
first three modes cover the decision only. The text run checks 21 train examples,
one previously misheard phrase, 16 delivery examples with a two-word wake name and
eight responses to a choice, including a misheard option, remarks to another person,
a request to repeat and a request to pause.
It exits nonzero for any missed request or unexpected interruption. Repeat it to
check variability. Both audio modes use the 21 train examples and the eight choice
responses. In mixed audio the background changes from the train answer to the spoken
question for the choice cases. For matched comparisons, supply two saved synthetic
speaker WAVs with `--mixed --backgrounds /clips/answer.wav /clips/question.wav`.
Reuse the same pair and eSpeak voice in each version. The paired trial uses the 21 train clips
for authenticated desktop previews. With `--paired --mixed` the train answer plays under
every clip, including the final directed request. It checks that 18 non-request clips through
the paired socket leave chat history unchanged, then sends a deliberate interruption.
The last step requires one new user message, the target words in the accepted
request and those words alone in both the reply and the audio transcription.
Compare `initial`, `revised`, `request` and `exact_transcript` separately.
The requested words can survive an error elsewhere in the sentence.
`recheck_ms` measures the bounded second listen, including its eligibility check.

Use `--directed` to isolate four longer requests per speaker in fresh conversations.
Each starts with an aside through both desktop and paired input. Both must ignore it
and leave history intact. The deliberate request must pass desktop screening
and then go through the paired socket. The last two requests differ only in
the final word, “meeting” or “reading”. Check both before accepting a change.
This mode uses eSpeak NG's deterministic option (`-D`). Compare `audio_sha256` across
runs before comparing scores. The first supplied playback WAV must match the streamed
train reply. Check `address` and `decision` even on a miss. A recognized name alone
does not establish the speaker's intent. An ignored request fails the trial even if
it leaves the conversation untouched.

For an address recovery comparison, mount the [secondary recognizer](../docs/voice.md#recovering-a-missed-wake-phrase)
in the test container and set `AGENCY_LOCAL_TRANSCRIPTION_RECHECK_DIR` to its
directory. Compare `first_pass`, `recovered_address`, `recognition_ms` and
`preview`. Keep `--warm` on both runs. Use separate runs for each voice on a
single GPU to avoid queueing model calls behind other trials.

For human dictation, download the original [LibriSpeech dev-clean archive](https://www.openslr.org/12/)
by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Mount the archive
read-only at `/clips/dev-clean.tar.gz`. The trial checks SHA-256 and reads three
speakers in memory. It mixes each excerpt with the train reply twice, first as
an aside, then after a synthetic request to repeat the words. The speech is
read aloud by humans. The wake phrase and instruction are synthetic.

```bash
"${daily[@]}" --stream-reply --dictation /clips/dev-clean.tar.gz --voice en-us+f3 --backgrounds /clips/Jarvis0.wav /clips/Main0.wav
```

Compare the original labels, accepted request, saved answer and decoded output.
The optional `secondary_readback` decodes the same PCM independently. It does
not change the score from the primary recognizer.

The diagnostic transcripts are confined to synthetic trials. The schedule
trial exercises an actual pending approval, a retry, and a recorded follow-up after
the approved file is removed. Check that a rejected or stale proposal never executes.

When `uncertain_addressee` is true the recognizers disagreed on a possible name
before the same answer. Expect `ignore` with no model call. Check the original
transcript in the trial and verify that a genuine choice still interrupts. The
device test must also confirm that the assistant keeps speaking during the aside.

### Check paired voice recall

Use a disposable backend with `APP_ENV=test`, eSpeak NG, FFmpeg, local transcription
and Piper. Mount the same `evals` and `docs` folders for both versions. Change only
the application source between runs. The fixture creates two test owners, a reviewed
procedure and synthetic memories. It never approves a model proposal.

```bash
python /evals/voice_recall.py --url http://host.docker.internal:11434 --model qwen3.8:27b
python /evals/voice_recall.py --cases recent decision other
```

Each line reports one recorded request over a paired WebSocket. The recent turn
first commits an aside during a simulated reply. Check that the aside leaves history
unchanged and its words stay out of the next answer prompt. The two owners ask the
same question and should hear different saved decisions. One decision sits behind
120 newer notes sharing one search term. A matching archived note and a sensitive
note must stay out of the prompt. The procedure case requires the complete heading
and both labeled values, in order, in text and in the transcription of the reply.

Compare the first input in `calls`, `total_input`, active scoped queries in `reads`
and unfiltered nonlocal reads in `broad`. Other repository queries include message
polling. The overlap decision has its own `aside_calls` and `aside_reads`.
Times start at voice commit. `first_pcm_ms` ends at the first server audio sample
and `verified_ms` includes receiving and transcribing the complete reply. Neither
measures physical playback. A failed case makes the process exit nonzero.

### Compare spoken inventory reports

Run in the disposable speech backend described above. The driver writes a
temporary CSV, pairs a device, reviews a small set of literal read commands
and checks their actual output against the source. The second request changes
the contents at the same path in the same chat. The fixture grants no other
commands. Use the same audio, model, grants and settings in both versions.

```bash
python /evals/voice_inventory.py --expect-skill
python /evals/voice_inventory.py --expect-skill --cases selected
python /evals/voice_inventory.py --expect-skill --upload --cases selected
python /evals/voice_inventory.py --procedure --expect-skill --cases again columns unknown
python /evals/voice_inventory.py --model qwen3.5:9b --num-gpu 12 --expect-skill --cases again stocked columns unknown duplicate fraction
```

The default profile uses qwen3.8:27b, 12,288 context tokens, 280 output tokens,
temperature zero, thinking off and a 45-second request timeout. Supply
`--recordings /clips` to reuse `question.wav` and `correction.wav`. Other
recordings use eSpeak NG. Check the recognized words alongside the result.

For the [file coverage comparison](voice-file-coverage.md), mount the two
existing WAVs read-only at `/clips`. The first asks for only the missing items
and amounts. The second asks for a fresh read. The following cases reuse
those recordings, including the file with reordered columns.

```sh
for MODEL in gemma4:26b qwen3.8:27b; do
  for transport in "" "--upload"; do
    python /evals/voice_inventory.py --model "$MODEL" --recordings /clips \
      --expect-skill --feedback $transport --cases again stocked columns unknown duplicate fraction reject stop
  done
done
```

`again` includes the first turn. `--feedback` fetches and checks the paired
approval audio before each decision. It also checks the live acknowledgement
if the wait callback fires. `accepted_ms` measures live turn acceptance,
`review_ms` measures arrival of the approval request, and cue times measure
server PCM availability. `verified_ms` includes a complete reply transcription.
Inspect `table_view` against the original `stdout` for reordered tables.

### Time paired hands-free standby

Use the same two WAVs and isolated speech backend. The [standby results](companion-standby.md)
compare the first request and a fresh read of the changed file. To repeat
the paced comparison, alternate installed models between runs and check
which model is resident with `ollama ps` before each command. The final
burst control uses the already loaded model.

```sh
for standby in "" "--standby-seconds 15" "--standby-seconds 0"; do
  for MODEL in gemma4:26b qwen3.8:27b; do
    python /evals/voice_inventory.py --model "$MODEL" --recordings /clips \
      --paced $standby --feedback --expect-skill --cases again
    if [ -z "$standby" ]; then
      python /evals/voice_inventory.py --model "$MODEL" --recordings /clips \
        --feedback --expect-skill --cases again
    fi
  done
done
```

`--paced` sends the live recording at 16 kHz in 200 ms frames. Without
`--standby-seconds`, the first frame triggers normal capture preparation.
Passing zero requests standby immediately before capture. Passing 15 gives
the model 15 seconds of idle listening time before capture. The driver checks
that preparation creates no messages or approvals. It skips preparation on
the same-chat follow-up. Compare `recognition_ms`, `accepted_ms` and
`calls[0].timing_ms.voice_preload_wait_ms` separately. A model already waiting
in memory can produce a very different result.

### Replay a wake after Ollama unloads

Use a disposable test backend with the same speech settings, the local wake
assets mounted under `AGENCY_VOICE_WAKE_ASSETS_DIR` and an installed Ollama
model. Use a new random `TRIAL_KEY` shared only by the two trial processes.
Keep the backend isolated from owner storage. Run this in the test container
with `APP_ENV=test` and port 8000 published to `127.0.0.1:17843` only.

```sh
python /evals/companion_idle.py --host 0.0.0.0 --model "$MODEL"
```

On the host, make Playwright and Chromium available to Node. Set `CLIPS` to
a directory with recorded `wake.wav` (“Hey JARVIS”) and `math.wav` (“What is
six times seven?”). Use the exact installed tag for `MODEL`. Leave other
Ollama clients idle. Each run needs an unused conversation in the fixture.

```sh
node evals/companion_idle.cjs "$MODEL" mic  control "$CLIPS" 390
node evals/companion_idle.cjs "$MODEL" mic2 wake    "$CLIPS" 390
node evals/companion_idle.cjs "$MODEL" mic3 wake    "$CLIPS" 390
node evals/companion_idle.cjs "$MODEL" mic4 control "$CLIPS" 390
```

For immediate speech after microphone startup, use a fresh fixture and the
same clips. Add `--hold-first-reply 17` to the Python invocation to make
the first real model response take at least 17 seconds. The second chat
runs normally. Omit both that option and `--expect-waiting` to measure
ordinary model switching. Set `TRIAL_PORT` for another loopback port and
`CHROMIUM_PATH` for a local Chromium executable if needed.

```sh
node evals/companion_idle.cjs "$MODEL" mic  immediate "$CLIPS" 390 --expect-waiting
node evals/companion_idle.cjs "$MODEL" mic2 immediate "$CLIPS" 390
```

The immediate trial skips the idle wait. Read `recognized`, each stream's
`ms` (headers) and `signalMs` (first non-silent Web Audio frame observed)
relative to the microphone commit. Compare `voice_preload_wait_ms`,
`provider_load_ms` and any injected `fixture_delay_ms` in the server log.
Physical speaker onset requires a separate device check.

In `control` and `wake` modes the driver observes the model appear and disappear via the host's local
`/api/ps`, with a 450-second limit. It never forces an unload. For quicker
repeats add `--keep-alive 20s` to the **fixture** command. The control intercepts
only the empty wake request. Both paths use the same microphone startup and
first frame preparation. The JSON reports the wake request's head start over
the socket and the delay from commit to speech response headers. Compare
`voice_preload_wait_ms` in the server log. Set `TRIAL_PCM` to a new private
path per run to save raw mono PCM16 for transcription at the reported sample
rate. Chromium is muted. Check physical speaker output separately. Stop the
fixture and discard its temporary credential after the run.

### Spoken report scope and scoring

Selecting `selected` also runs `scope` first in the same conversation. The label
Pine identifies different offices and teams. The first answer should ask which
field the owner means, without giving a total or proposing another command.
The second request specifies the team. The file changes and its columns move.
The fresh reviewed read must support seven units, even though the previous
team value was four. Inspect the text and the transcription of the generated
speech separately. With `--upload` the owner submits a WAV. The default streams
PCM over a paired WebSocket. Both paths fetch the answer audio using the device
token. `first_pcm_ms` starts at upload submission or WebSocket commit and ends
at the first server audio sample. It includes the simulated review.

Compare to an earlier checkout by mounting its application code with this
driver and omitting `--expect-skill`. For the unassisted comparison, bypass
only the old formatter in a disposable copy. The procedure comparison
binds a reviewed fixture to the disposable owner. With `--expect-skill`
the driver checks that only the answer pass sees the report instructions.
A blank quantity or duplicate key must produce a recorded table issue and
a spoken clarification without any model call after the receipt. A reviewed
procedure, a separate quantity question, rejection and Stop keep the skill
out. Each successful report needs a verified read and both
text and audio checks. A late approval after rejection or Stop must fail.

Report input tokens across **all** model calls, including calls before
approval. Timings start at recording commit and include automated review.
`first_pcm_ms` measures the first sample at the server. `verified_ms`
includes downloading and transcribing the audio. The numeric checks
cannot certify pronunciation or a human listener's understanding.

### Local continuation comparison

Use the disposable Ollama harness container above. Mount the same `evals` folder for both
runs and switch the application source between the old and new versions.

```sh
python /evals/ollama_continuation.py --model qwen3.5:9b
python /evals/ollama_continuation.py --model qwen3.5:9b --think
python /evals/ollama_continuation.py --model qwen3.5:9b --think --max-tokens 1024
python /evals/ollama_continuation.py --model qwen3.8:27b
```

The unscored setup scripts a proposal and its acknowledgment, reviews one real
`cat timetable.txt`, verifies every character of the receipt and removes the file.
The scored request follows linked station records on separate pages in that receipt.
Only the local model chooses the next lookup and final answer. A pass requires the
destination to be hidden initially, visible later, returned exactly and supported by the
original unchanged receipt with no new review. Compare input and generation counts with
the outcome. A failed early exit is not a successful cost reduction.

## Deterministic suite

Deterministic eval cases live under `evals/cases` and run with:

```bash
make eval
```

The default suite is intended to be CI-safe: no live backend, no provider credentials, and no LLM calls. Cases use
fixture evidence to exercise the same assertion engine used for backend-backed runs.

Persona Factory extraction-quality evals use `mode: persona_distillation_fixture`. These compare deterministic, LLM,
and hybrid fixture outputs against expected persona items and report precision, recall, evidence grounding, item type
accuracy, memory layer accuracy, conflict detection, review burden, cost, and latency. The default cases remain mocked
and CI-safe. Persona fixtures may also include `persona_distillation.source_memories`; those sources are ignored by the
default mocked run and are used only by the explicit live-model replay mode.

Live Persona Factory extraction evals require a running backend and a configured structured-output model for `llm` and
`hybrid` modes. They create temporary user-scoped memories, run `/persona-factory/distill`, and score the returned draft
review items without approving or publishing personas:

```bash
./.venv/bin/python scripts/run_evals.py \
  --suite persona_distillation \
  --live-persona-distillation \
  --base-url http://localhost:8000 \
  --live-llm-model-source main_agent \
  --no-write \
  --json
```

Use `--live-persona-modes deterministic,llm,hybrid` to choose comparison modes. For explicit model selection, use
`--live-llm-model-source model_profile --live-model-profile-id <profile-id>` or
`--live-llm-model-source model --live-llm-model-provider <provider> --live-llm-model <model>`.

Persona runtime-impact evals use `mode: persona_runtime_fixture`. These compare published persona-version fixtures by
distillation mode against the same benchmark questions and score answer correctness, style fidelity, source grounding,
uncertainty/refusal behavior, graph-context usefulness, and the winning mode for each fixture type.

Latest fixture verification for the LLM distillation rollout:

- Date: 2026-06-02
- Command: `python scripts/run_evals.py --no-write --json`
- Result: 12/12 passed, average score `100.0`
- Covered suites: smoke runtime fixtures, `persona_distillation` deterministic/LLM/hybrid extraction fixtures, and
  `persona_runtime` published-persona behavior fixtures.

Latest focused live Persona distillation verification:

- Date: 2026-06-02
- Backend: local `http://localhost:8000`
- Model source: `main_agent`
- Passed cases: `persona_messy_meeting_notes`, `persona_sop_policy`, and `persona_tool_process`
- Note: the full live suite is intended for manual benchmarking and can be slow because each case runs multiple backend
  distillation modes with live LLM calls.

Backend-backed cases can use `mode: existing_execution` or `mode: http_workflow`, but should be run explicitly with:

```bash
./.venv/bin/python scripts/run_evals.py --cases path/to/case.yaml --base-url http://localhost:8000
```

Add `--judge-agent` when you want the configured `Evaluation` agent to inspect the target run and produce a semantic
rubric verdict in addition to deterministic assertions.
