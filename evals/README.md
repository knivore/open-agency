# Agency Evals

## Local workflow review under context pressure

Run the supervisor inside the disposable backend with the same local runner size
as voice. The test creates an in-memory context. It does not claim existing jobs,
edit a workflow or change the installed model profile.

```powershell
$repo = (Get-Location).Path
foreach ($model in @("qwen3.5:9b", "qwen3.8:27b")) {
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
when both requests succeeded. Raw characters include JSON whitespace while sent
characters use compact JSON. Neither count is a tokenizer measurement.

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
in JARVIS for the voice, routing and maintenance test protocols.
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

### Recover after a missing program in paired voice

Use the same isolated speech-enabled test container as the schedule trial, with `APP_ENV=test`.
Run each command on the baseline and candidate with the same model, recognizer and local voice.

```sh
python /evals/voice_recovery.py named search ambiguous probe reject stop installed
python /evals/voice_recovery.py --model qwen3.5:9b named search ambiguous probe reject stop installed
python /evals/voice_recovery.py --defer named reject stop
python /evals/voice_recovery.py --fixed-probe --defer named search ambiguous reject stop
```

The first two runs leave every model decision live on 27B and 9B. The third replaces the second
response with a premature request for a path. The last also supplies the first proposal so both versions see the
same failure even if the model would otherwise skip the check. Scripted responses cost no model
tokens. Compare token sums only within the same mode and record incomplete journeys separately.

The synthetic owner reviews real commands inside a temporary folder. The fixture refuses an
unexpected command, target or order. It checks the saved receipt against the source, requires a
choice between two plans before any read, and checks that a late approval after rejection or Stop
returns 409. A refused proposal is a failed trial even though the command never ran. First PCM
measures server time from the voice commit with immediate reviews. Check the second transcription
for the answer or question and inspect how it renders filenames. Physical listening is separate.

Use `lookup` to distinguish a plain missing-program check, a composite check and a verified installed
path. The fixture accepts only known command strings for composite checks and compares the exact
status text, since echo can mask a failed lookup. Only the two search cases may list the temporary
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
```

The default run prepares Qwen3.5 9B and checks GPU residency at 12,288 tokens before each
utterance. The primary is Qwen3.8 27B. Use a fresh process per injection. `--inject-cuda`
warms the primary and replaces only its first nonempty chat response with a CUDA error.
`--inject-after-read` keeps the backup ready and fails its summary once after both command
receipts. The experiment requires the next request to carry the same payload. The model
still generates the answer locally. No profile is saved.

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
final reply. Check `prepared_cue` and `ack_spoken`. An early response skips the cue.
`--warm-speech` waits for the normal local voice warm-up before the first capture.
These are server measurements. Device playback and listener comprehension need separate checks.

Compare `correct` (verified task and audio) with `passed` (also requires the intended model
path through both approvals for the reviewed task). A failed warm-up gives no task measurement.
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
No human decision time is included.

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
