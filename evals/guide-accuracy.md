# Exact values and reply budgets, December 26, 2026

The goal was paused for owner testing during this comparison.
See the [current checklist](../docs/ollama-voice-assistant-uat.md#verify-answers-against-evidence)
and [physical voice checks](../docs/ollama-voice-assistant-uat.md#owner-session-in-assistant).
This comparison starts from
[the preceding guide trial](pinned-guides.md), including the same local collection,
private owner fixture and 280-token limit. The earlier section-selection change
was already present. Both models saw the same two tools.

## Results

Each matched set repeats five questions three times, in fresh conversations.
The counts include failed turns, punctuation and all model calls.

| Model | Version | Input tokens | Output tokens | Calls | Tokens for the 15 turns |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Before | 39,354 | 1,232 | 15 | 40,586 |
| Gemma 4 26B | After | 37,893 | 1,079 | 15 | 38,972 |
| Qwen 3.8 27B | Before | 43,959 | 1,425 | 15 | 45,384 |
| Qwen 3.8 27B | After | 42,543 | 1,194 | 15 | 43,737 |

Both models returned **150 DPI and `slide-01.jpg` in 3/3** runs with 12
slides. Previously Gemma gave the unpadded name all three times. Gemma's
explanation still referred confusingly to the under-ten rule, so score the
requested fields separately from the explanation. Both models correctly
described the two loads and the macro-preserving save. Gemma used 113–114
output tokens and Qwen used 191, down from three Qwen cutoffs at 280.
Each call stopped naturally. The other three original cases kept their target
values. No command, approval or follow-up call was needed.

The aggregate input fell by 3.7% on Gemma and 3.2% on Qwen. Total usage
fell by 4.0% and 3.6%, respectively. This is a small repeated sample.

## What changed

- The 12-page question already had the correct Markdown section. Gemma
  picked a different example. The transfer test found a second issue.
  A definition filter suppressed even a format named *before* a question
  containing “what are”. Discovery now considers the subject first. The 99/100
  question previously triggered a blocked command attempt on both models.
- Qwen often gave the correct workbook advice before listing unrelated tips.
  A word target alone still hit the limit twice in three repeats. When a long
  guide's automatic preview selects one section made entirely of individually
  labelled bullets, Agency scores the whole entries with its existing relevance
  weights. The workbook excerpt now supplies three entries. The complete guide
  remains available via the same full lookup. Mixed prose, ordered steps and
  nested lists keep their context. No new execution permission is involved.
- The closing voice cue gives a soft target of one word per four available
  output tokens, capped at 70 words, with requested formats and lengths taking
  priority. This is a pacing estimate. It replaces existing wording.
  Calculation and procedure cues stay intact. The provider limit stays unchanged.
- A provider length stop on a partial direct reply sets `output_truncated`
  in the saved metadata. The response text stays available. This does not infer
  a cutoff from token counts, silently shorten the text or retry the request.
  In the early Qwen replay both confirmed cutoffs had the marker and the natural
  stop did not.

## Transfer checks

Both models got the 9/10-page pair right in three repeats. Both sometimes
included explanatory text or labels when asked for names alone. On the
99/100-page pair Qwen returned `slide-01.jpg, slide-001.jpg` three times.
Gemma returned `slide-99.jpg, slide-001.jpg` three times, despite having
the correct examples. That is a remaining error. No runtime code rewrites a
model's filename.

Both preserved the mixed-case badge code, selected the two PDF split
commands and gave the workbook load option and both drawing locations.
Both gave eight tips when asked for a longer answer. Gemma met the word
range and Qwen returned some nine-word tips instead of ten to twelve.

| Output cap | Gemma filename / workbook tokens | Qwen filename / workbook tokens |
| ---: | ---: | ---: |
| 160 | 68 / 74 | 74 / 160 (cut off and marked) |
| 280 | 84–99 / 113–114 | 58 / 191 |
| 600 | 91 / 113 | 58 / 191 |

The two extra caps use one run each. The same two tools remained available.
No trial raised the configured limit automatically. Across all 58 final
transcript turns there were no attempts to run commands. Each took one call.
In the separate speech loopback, both models passed 6/6 checks covering
recording upload and paired WebSocket audio. This used synthesized input and
local transcription of the reply. Physical microphone and speaker checks remain open.

## Regression checks

The final focused run passed 447 tests across conversations, tool consolidation,
the pinned library, voice decisions and recorded speech. Full discovery on an
earlier working snapshot ran 3,051 tests with 22 skips, five failures and five
errors. All ten were rerun on the final changes and on `032ef60`. Moving from
`/app` to a normal nested checkout fixed the absolute-path check. Providing the
local ignored camera document and a test SQLite URL resolved four more in both
copies. These reruns used disposable containers with external networking off.

| Test | Result on both copies |
| --- | --- |
| `test_reviewed_docs_do_not_contain_local_absolute_paths` | Passed in the nested checkout |
| `test_reviewed_markdown_links_resolve` | Passed with the local camera document |
| `test_sse_route_rejects_bad_stream_key` | Passed with SQLite |
| `test_websocket_connects_and_receives_live_event` | Passed with SQLite |
| `test_websocket_filters_by_workflow_and_agent` | Passed with SQLite |
| `test_documented_backend_python_files_have_module_docstrings` | Missing module docstring in `app/llm/ollama.py` |
| `test_local_onboarding_can_bootstrap_admin_model_and_main_agent` | Onboarding fixture ran out of input |
| `test_onecli_http_request_merges_an_explicit_ca_bundle` | OneCLI disabled by default, fixture host outside allowlist when enabled |
| `test_run_summary_not_written_when_feature_flag_disabled` | Unexpected run summary |
| `test_conversation_stop_before_review_prevents_draft_creation` | Non-pending approval error instead of expected stopped state |

The follow-up documentation pass added the Ollama client module description.
All seven documentation checks then passed in the nested checkout with the
local camera document present. The other four failures remain open.

## Reproduction

From the repository root, set `$trial` in PowerShell to the local directory containing
the [private replay fixture](evidence-check.md#method). The command mounts only the two
fixture files and the pinned collection read-only alongside the application code.
It uses Docker Desktop and local Ollama. The replay disables thinking and uses a
12,288-token context. Run [the paired audio checks](README.md#pinned-guide-questions-by-voice)
separately. Keep raw output local.

```powershell
$repo = (Get-Location).Path
$collection = "skill-sources/agency-20261225/prepared"
$pin = Join-Path "$HOME/.codex" $collection
if (-not $trial) { throw "Set `$trial to the private replay directory first" }
$owner = (Resolve-Path -LiteralPath "$trial/owner.json" -ErrorAction Stop).Path
$original = (Resolve-Path -LiteralPath "$trial/original.json" -ErrorAction Stop).Path
if (-not (Test-Path "$pin/manifest.json")) { throw "Missing pinned collection" }
$matched = @("slide_preview","word_reply","sheet_copy","page_turn","late_train") * 3
$transfer = @("slide_pair","slide_large","copy_risks","split_ranges","badge_label","long_reply")
$cases = $matched + $transfer + (@("slide_large","slide_pair") * 2)
foreach ($model in "gemma4:26b","qwen3.8:27b") {
    foreach ($cap in 280,160,600) {
        $selected = if ($cap -eq 280) { $cases } else { @("slide_preview","sheet_copy") }
        docker run --rm -e APP_ENV=test -e PYTHONPATH=/app:/ -e CODEX_HOME=/codex `
            -e MAIN_AGENT_TERMINAL_FIRST=true -e MAIN_AGENT_ROUTER_ENABLED=false `
            -e MODEL=$model -e TRIAL_MAX_TOKENS=$cap -v "${pin}:/codex/${collection}:ro" `
            -v "${owner}:/trial/owner.json:ro" -v "${original}:/trial/original.json:ro" `
            -v "${repo}/app:/app/app:ro" -v "${repo}/docs:/app/docs:ro" -v "${repo}/evals:/evals:ro" `
            open-agency-backend:latest python -B -u /evals/voice_decisions.py current @selected
        if ($LASTEXITCODE) { throw "Replay failed for $model at $cap tokens" }
    }
}
```

Check `events[].done_reason`, `events[].output_limit`, `output_truncated`, the
answer, section receipt, attempted calls and approvals separately. Some trial
variants produced correct answers with contradictory reasoning or requested
commands on the audio path. Those variants were discarded. The repeated
cases informed development and cannot estimate general accuracy.
