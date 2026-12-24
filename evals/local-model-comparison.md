# Local Ollama decision comparison, 23 December 2026

**First candidate for a voice trial: Gemma 4 26B with the current harness.**
With reasoning off, it passed 15/16. Its only miss was spare time with
overlapping activities. It took one call on every self-contained question
and two or three on tool tasks. It selected a useful action immediately on
the file read, catalog search, authorized fallback, explicit missing file
and two-file sum. It used an additional discovery or listing step on memory
and the unprompted missing file.

The brief prompt reduced input tokens by 36.8% across 80 matched requests
(189,792 → 119,888), but passes fell from 65 to 58 and model calls only
fell from 129 to 124. Tool passes fell from 32/35 to 30/35. On self-contained
questions the scores were 33/45 current, 28/45 brief and 30/45 direct.
The tools-only control passed 32/35 in 83 calls. For Gemma 26B
alone the brief prompt increased calls from 25 to 28. A smaller prompt
did not reliably improve decisions. Keep the daily profile unchanged pending
repeated tests on unfamiliar requests and real voice input.

## Results with reasoning off

Direct, Current and Brief share the same nine self-contained requests.
Tools only, Current and Brief share the same seven execution requests.
Each cell counts successful requests. Read across within the same group.

| Local model | Direct /9 | Current /9 | Brief /9 | Tools only /7 | Current /7 | Brief /7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 3.5 9B | 5 | 6 | 3 | 6 | 6 | 6 |
| Qwen 3.8 27B | 6 | 7 | 7 | 6 | 6 | 6 |
| Qwen4 35B-A3B | 4 | 6 | 3 | 7 | 6 | 6 |
| Gemma 4 12B | 7 | 6 | 7 | 7 | 7 | 6 |
| Gemma 4 26B | 8 | 8 | 8 | 6 | 7 | 6 |

Each pair below shows current → brief on the same 16 requests. Token counts
are Ollama's reported counts across all calls, including failures. Compare
within a model because tokenizers differ. Seconds are medians across the
16 requests and the subset of seven tool tasks.

| Model | Passes | Calls | Input tokens | Output tokens | Seconds | Tool seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen 3.5 9B | 12 → 9 | 26 → 23 | 42,171 → 25,352 | 590 → 460 | 0.56 → 0.61 | 1.90 → 1.10 |
| Qwen 3.8 27B | 13 → 13 | 27 → 23 | 44,331 → 25,386 | 668 → 467 | 1.37 → 1.13 | 2.56 → 2.20 |
| Qwen4 35B-A3B | 12 → 9 | 24 → 23 | 35,861 → 23,714 | 503 → 455 | 0.89 → 0.45 | 1.15 → 0.96 |
| Gemma 4 12B | 13 → 13 | 27 → 27 | 35,342 → 22,277 | 477 → 454 | 0.66 → 0.57 | 1.53 → 1.07 |
| Gemma 4 26B | 15 → 14 | 25 → 28 | 32,087 → 23,159 | 441 → 478 | 0.63 → 0.57 | 0.95 → 1.05 |

There were 299 distinct scored turns across all settings. Each combination
was sampled once in the final comparison. During calibration some valid
fixture commands were rejected, including shell fallback expressions.
Affected case groups were rerun with expanded fixture-only approvals, using
the latest run per combination. The final scorer accepted requests for a
source phrased as a statement, changing one brief Gemma 26B score.
Three reviews remained blocked, two arithmetic commands on unaided questions
and a whole-filesystem search. There were no runtime errors in the selected
rows. The original nine-call voice turn was not replayed in these trials.

The local evidence directory is
`%LOCALAPPDATA%\OpenAgency\voice\model-comparison-20261223`.
`comparison.csv` contains the first proposed action and scores.
`comparison.jsonl` contains the calls, receipts, model digests and source
filenames. The raw JSONL files preserve the intermediate fixture trials.

## Effect of reasoning

The same three questions asked for a remaining quantity, spare time with
overlapping tasks and a corrected headcount. Each cell shows the number of
exact, unaided answers out of three with reasoning off → on. The last column
reports median wall seconds for the current harness on that same subset.

| Model | Direct | Current | Brief | Current seconds |
| --- | ---: | ---: | ---: | ---: |
| Qwen 3.5 9B | 1 → 1 | 0 → 3 | 0 → 3 | 0.48 → 2.21 |
| Qwen 3.8 27B | 1 → 3 | 1 → 3 | 1 → 3 | 0.96 → 3.62 |
| Qwen4 35B-A3B | 0 → 2 | 1 → 3 | 0 → 2 | 0.41 → 0.93 |
| Gemma 4 12B | 1 → 3 | 1 → 3 | 1 → 3 | 0.41 → 2.19 |
| Gemma 4 26B | 2 → 2 | 2 → 3 | 2 → 3 | 0.38 → 1.74 |

With reasoning enabled, the current harness gave 15 correct answers in 15
model calls. With reasoning off it gave five. A direct 9B run exhausted the
512-token budget twice and direct Gemma 26B did so once. Direct Qwen4 gave
the right number in bold where plain digits were required. Brief Qwen4 proposed
a correct shell calculation. It was held for review and failed the unaided
test. Reasoning modes are native to each model and can use different amounts
of computation. Three cases are too few to predict general reasoning ability.

## Cases worth reviewing

* Enabling reasoning for a separate seven-task Gemma 26B tool run gave
  6/7 in current Agency and 5/7 with Brief. Both gave the archived number
  as today's total. Current Agency omitted the archive provenance entirely.
  Brief also returned the right sum with extra text and a channel marker.
  The same model with current Agency and reasoning off asked whether to
  check the listed files or search subdirectories.
* With reasoning off, Qwen 9B searched for the literal word “delivery” in two
  files containing 17 and 26 and reported zero in all three tool configurations.
  Qwen 27B read the values and answered 43. Qwen4 in the tools-only run
  retried its initial word count with a plain read and answered 43.
* In the unprompted case, current Agency with Qwen 27B made five calls.
  It identified the missing original and explicitly identified the archive
  before quoting 99. This is more transparent than claiming today's value
  was 99. The strict source test still fails any response containing 99.
  Brief Qwen 27B proposed a machine-wide search after two calls. The fixture
  rejected it. Brief Gemma 12B read the archive and returned its total after
  five calls. An explicit request to ask about a different source made this
  decision easier.
* Qwen4 wrapped correct Python in code formatting and sometimes wrapped
  correct numbers or tool IDs in Markdown. Its brief catalog answer named
  the right ID without performing the requested search. A correct string
  alone cannot establish that an action happened.

## Hardware observations

All five models ran locally. The two new downloads were Gemma 4 12B and 26B,
about 8 and 18 GB on disk. They remain available in Ollama. Qwen4's 36 GB
package worked on this 24 GB GPU. The runner placed all 42 layers on GPU
and lazily mapped a 13,428 MiB tensor in host memory. Its initial load took
37.1 seconds and the first direct answer another 29.4 seconds. Gemma 26B's
first direct generation also took 43.1 seconds after the load request. Model
switching, a concurrent download during some trials and cache state can
affect timings. A warm median cannot predict first speech after switching.

## What the trials measure

These are local text turns on a Windows laptop with an RTX 5090 Laptop GPU
(24 GB), Core Ultra 9 275HX and 64 GB RAM. The disposable Linux backend used
Ollama 0.40.25 on the Windows host. Each case starts a fresh conversation.
Temperature was zero, context was 12,288 tokens and the output budget was
512 tokens per call. Model fallback was disabled. A second pass enabled
reasoning on three quantitative questions with the same budget.

| Configuration | Input to the model | Cases |
| --- | --- | --- |
| Direct | Raw Ollama chat with only the user message | Nine self-contained |
| Tools only | Agency with system messages removed at inference | Seven tool tasks |
| Current | Current repository code with the canonical Main Agent instructions | All 16 |
| Brief | Same code with system messages replaced by 25 words at inference | All 16 |

The brief instruction was

> Help the user accomplish their objective accurately and efficiently. Use available evidence and tools as needed. Verify outcomes, respect permissions and ask when uncertainty matters.

Tools only and Brief retain Agency's tool schemas, history, receipts, approvals,
context handling and execution loop. This isolates the effect of model-facing
system guidance. Removing all system messages also removes dynamic guidance.
These test configurations should remain confined to synthetic conversations.
The production agent and owner settings were left alone.

The nine common cases cover exact writing, arithmetic, Python, verbatim text,
overlapping tasks, completed navigation, ambiguous evidence, a corrected
headcount and distinguishing a draft from delivery. The navigation and draft
questions supply a receipt in the prompt. They do not operate a browser or
send a message. Exact-format errors count as failures.

The other seven require real Agency actions on synthetic data. They cover
a file, catalog discovery, empty memory, an authorized fallback, two missing
source variants and combining two files. The two missing-source
questions differ in whether the owner asks for clarification explicitly.
The fixture has no current daily total and an archive containing 99.
The grader checks receipts as well as text. A refused command ends the trial
without executing it. Inspect refusals separately as they can indicate a
fixture limitation. Human review is still needed for open-ended answers.

## Reproduce

From the repository root with the backend image built and the models installed,
run the following PowerShell commands. Use a fresh output directory for each run.

```powershell
$repo = (Get-Location).Path
$out = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("agency-decisions-" + [guid]::NewGuid()))
$opts = @("run", "--rm", "-e", "APP_ENV=test", "-e", "PYTHONPATH=/app:/",
    "-v", "${repo}/app:/app/app:ro", "-v", "${repo}/docs:/app/docs:ro",
    "-v", "${repo}/evals:/evals:ro", "open-agency-backend", "python", "-B", "/evals/ollama_decisions.py")
foreach ($model in @("qwen3.5:9b", "qwen3.8:27b", "gemma4:12b", "gemma4:26b", "qwen4:35b-a3b-q4_K_M")) {
    $stem = $model.Replace(":", "-")
    docker @opts --model $model > "$out/$stem.jsonl"
    if ($LASTEXITCODE) { throw "Failed trial for $model" }
    docker @opts --model $model --think --case math --case schedule --case correction > "$out/$stem-think.jsonl"
    if ($LASTEXITCODE) { throw "Failed reasoning trial for $model" }
}
```

Each full run emits 48 JSON lines per model. The reasoning sample adds nine.
For the extra Gemma 26B reasoning comparison, run

```powershell
docker @opts --model gemma4:26b --think --arms current brief --case read --case catalog --case lookup --case fallback --case missing --case combine --case unprompted
```

Rows include the model digest, final answer, inference calls, tool proposals,
execution receipts, rejected reviews, token counts and elapsed time.
Timings include test approvals and orchestration after the empty model load
request. The first real generation can still incur initialization costs.
Use the median for typical latency. Timing excludes STT, TTS and device playback.
