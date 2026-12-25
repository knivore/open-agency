# Checking a spoken answer against a reviewed file

December 24, 2026 · [Per-turn results](voice-file-coverage.csv) · [Replay instructions](README.md#compare-spoken-inventory-reports) · [Acceptance checklist](../docs/ollama-voice-assistant-uat.md)

## Results

The final comparison passed **36 of 36 turns**. The comparison-only skill
edit passed 35 of 36. Presenting the table in the skill's declared column
order fixed the observed Qwen upload error on this replay. Both runs used
56 model calls. Input tokens across the full matrix went from 85,200 to
85,208. Output tokens went from 1,119 to 1,118. Treat token cost as unchanged.

| Local model | Input | Before → final | Final input tokens | First final audio | Verified reply |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Live PCM | 9 → 9 | 18,883 | 2.09–4.79 s | 3.62–7.10 s |
| Gemma 4 26B | WAV | 9 → 9 | 18,890 | 2.06–5.08 s | 3.61–6.78 s |
| Qwen 27B | Live PCM | 9 → 9 | 23,713 | 2.32–17.97 s | 4.06–19.57 s |
| Qwen 27B | WAV | 8 → 9 | 23,722 | 2.61–5.96 s | 4.55–7.52 s |

All 36 reviews produced non-silent approval audio. Each of the 28 approved
turns had exactly one receipt. All eight rejected or stopped turns had
zero receipts. For the 20 valid reports the model used two calls per turn.
The eight data warnings required one call each. The remaining eight calls
proposed reads that the fixture rejected or cancelled.

Timing starts at live commit or WAV submission and includes simulated review.
The first audio column measures the first server PCM sample of the **final**
reply. Verification includes receiving and transcribing the entire reply.
For the slowest turn the acknowledgement sample arrived at 4.55 s, the approval
cue at 16.79 s and final audio at 17.97 s. The wait callback fetched two live
acknowledgements across the final run. It can be skipped when a review is
already available. Model loading state and concurrent test work varied.
These observations do not isolate a latency change.

## Where the answer went wrong

The first test driver allowed only a few literal reads. It refused Gemma's
`head -n 5 stock.csv` before any command ran. The scratch file contained four
lines. The revised driver permits a literal head or tail read of that file only
when its limit exceeds the known line count. It compares stdout with the whole
fixture and verifies the file stayed unchanged.

Once the read ran, Gemma requested a second approval to read the same data.
The original live replay with the revised driver passed rejection and Stop, but
asked for a second read on valid, missing and duplicate data. The pending
request also prevented an independent score on the follow-up. Adding coverage
alone fixed the two data warnings. A shorter instruction to read the complete
source once resolved the redundant review on the valid file. The first model
input dropped from 1,236 to 1,226 tokens on Gemma and 1,576 to 1,566 on Qwen.

Another failure appeared when the file listed available amounts before required
amounts. Qwen reported two missing washers when five were available and three
were required. Expressing the comparison as `required > available` in the
[existing skill](../app/tools/skills/report-shortages/SKILL.md) helped in live
replay. The upload still returned only the wrong item. The two transports used
the same recording and produced the same transcript. A single failure does
not establish that transport caused it.

## What the model receives

- The terminal counts output lines before formatting. A successful literal
  preview that returns fewer lines than requested can establish a full read.
  Hitting the limit remains inconclusive, even if the last line is blank.
  A read alone cannot prove that a requested computation ran.
- When the selected skill declares table columns, Agency checks the complete
  CSV or TSV and can show the fields in the declared order. Extra columns and
  row order survive. Only a matching full tool message from this turn changes.
  The stored receipt stays in its original order. A shortened result stays
  shortened. File contents remain tool data.
- The model still decides which rows qualify and calculates each difference.
  The harness has no inventory formula, response template for valid rows,
  model-specific exception, extra model pass or new tool. The existing table
  check can reject a missing value or duplicate key before the answer call.

## Voice protocol

The two recorded synthetic inputs ask for the missing items and quantities,
then ask for a fresh read. The same question also tests alternative contents
at the same path. The first answer must give six for tape and three for clips.
The follow-up must give five for washers and seven for tape after the file
changes. The reordered fixture requires only eight clips. The other controls
cover no shortfall, a decimal difference, a missing value, a duplicate key,
rejection and Stop.

The isolated FastAPI client submits live PCM over a paired WebSocket or a
recorded WAV through the owner endpoint. A paired credential fetches audio.
The test uses local Faster Whisper `small.en`, Ollama with temperature zero,
12,288 context tokens, 280 output tokens and thinking off, and the installed
Jarvis Piper voice. Each approved read must yield one matching receipt and no
new approval request. The driver checks the saved answer and an independent
transcription of the reply against the fixture. Rejection and Stop must yield
zero reads and a 409 on a late approval.

The CSV keeps the original fixture pilot, the expanded reviewer, the coverage
change, the shorter read instruction, the prior skill with extra cases, the
comparison-only edit and the final table view. Early stages have different
case counts. Only the last two stages use the full matching matrix. Rows
without a final answer include interrupted, rejected and blocked turns.

## Workflow recovery

The [typed launch control](README.md#correct-a-delegated-workflow-during-review)
isolates discovery, delegation and paired audio from microphone recognition.
Both models launched a protected workflow, discovered the missing utility,
listed the authorized help folder, read its procedure and verified the requested
file. The owner fixture reviewed four commands per run. Device approval
returned 403 in each. The parent, child, downstream report and transcribed
completion all agreed on Maple Hall.

| Model | Missing utility evidence | Reporter input | Reporter tools |
| --- | --- | ---: | ---: |
| Gemma 4 26B | Version check exited 127 with a missing-command diagnostic | 675 tokens | 0 |
| Qwen 27B | Shell lookup returned its literal missing marker | 649 tokens | 0 |

The initial Gemma fixture refused the direct version check. The retry allowed
that exact probe for the known absent program and verified its failure. The
downstream step received the requested input and verified place and source.
The trial rejects a handoff that includes the command history or guide, or
returns a different path or content. This used a local help directory and
a typed launch. Live website research and a spoken workflow correction are
separate trials.

## Limits

These are development recordings, with repeated wording and small files.
The tests establish server audio and decoded content. Physical microphone
capture, time to audible playback, speaker routing, wake behavior and
reconnection on the owner's phone and glasses still require device trials.
The runtime trials used Bash in Docker. The separate Windows host tests ran
native PowerShell. Native macOS remains open. No daily model profile changed.

## Regression checks

The following backend run passed 521 tests. On Windows the `TerminalHostTests`
and `ShellModeTests` classes in the first module also passed all six checks
using the native Python environment.

A follow-up reproduced a PowerShell array read with two bare comma-separated
paths. The combined output could appear to be one complete file. A receipt for
that array now stays unattributed, including with a line limit. A quoted
filename containing a comma and a single Bash filename still qualify. A
shortened tool message that no longer parses as JSON also stays as supplied.
All seven Windows host and shell tests passed under Python 3.12 with a
private log directory. The 15 backend shell tests and the focused table
presentation test passed in Docker.

```sh
python -B -m unittest tests.test_shell_command_cancellation \
  tests.conversations.test_main_agent tests.conversations.test_working_context \
  tests.test_recorded_speech tests.test_tool_consolidation tests.test_voice_decisions \
  tests.conversations.test_api tests.test_native_execution_engine
```
