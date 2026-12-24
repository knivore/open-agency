# Checking a conclusion against the available evidence

December 24, 2026 · Bounded comparison while the Main Agent goal remains paused

[Per-request results](evidence-check.csv) · [Requests and fixtures](everyday_requests.py) · [Replay](voice_decisions.py)

## What changed

Both models sometimes said yes or no before doing the arithmetic, then contradicted that
opening. A spoken first sentence can reach the listener before the correction. The compact
voice instruction now puts the decisive fact or calculation before the verdict and gives
priority to the user's requested format. The existing decision cue asks the model to account
for constraints and repeated inputs. Catalog responses identify optional fields explicitly.

A short local turn can also use one tool-free model call to check a new quantity. The model
receives the request, complete reviewed file text when available, and the draft. It supplies
a comparison and, if needed, a replacement answer. The draft stays out of speech while the
check is possible. The check consumes the existing turn budget and cannot invoke tools.
The [harness notes](../docs/agent-harness.md#checking-derived-quantities) describe when it runs.

## Paired runs

| Model | Input | Passed before → after | Calls before → after | Total tokens before → after | Checks | Check tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 26B | Voice transcript | 20/32 → 31/32 | 55 → 71 | 85,506 → 95,358 | 14 | 3,898 |
| Qwen 27B | Voice transcript | 23/32 → 27/32 | 48 → 62 | 88,367 → 94,013 | 14 | 3,667 |
| Gemma 26B | Text | 4/6 → 6/6 | 6 → 10 | 7,749 → 9,085 | 4 | 1,316 |
| Qwen 27B | Text | 4/6 → 4/6 | 6 → 10 | 9,982 → 11,378 | 4 | 1,323 |

First voice inputs shrank by 21–23 tokens on Gemma and 20–22 on Qwen. First text inputs
grew by four tokens on both. Total voice usage grew by 11.5% and 6.4% respectively.
Tool choices and answer length also changed between runs. A checked turn can take longer
to start speaking. These trials did not measure first audible speech.

### What the extra call caught

Of 76 candidate turns, 36 used a check, consuming 10,204 tokens. Eight drafts changed.
Six went from incorrect to correct. Gemma repaired the voice travel margin, allowance
and fuel stop, plus the text price change and exact weight limit. Qwen repaired a
repeated kiln interval. Gemma changed one incorrect balance answer into another
incorrect answer. Qwen reworded one correct text answer. Of the 28 unchanged drafts,
three still failed. The full improvement from 51 to 68 passes includes changes to
first answers and tool selection. It cannot all be credited to the check.

- Both models initially gave conflicting verdicts for a 21-credit charge with only 19
  available. Both revised builds correctly reported the two-credit shortfall in voice.
- On a 95-minute window, the original voice answers left 22 and 17 minutes. Both
  revised answers left four minutes after 91 minutes of travel and work. Gemma's
  check caught a draft that left 13 minutes.
- On the additional ten voice requests, Gemma went from 8/10 to 10/10 and Qwen
  from 7/10 to 10/10. These are development examples, including cases seen during
  tuning. They do not establish performance on new owner requests.

### Remaining failures and regressions

- Gemma voice regressed on `card_ok`. A reversed entry was misinterpreted.
  The 17-credit purchase was affordable and would leave two.
- Qwen voice missed a refund on `allowance` and opened `unknown_rate` with an
  unqualified refusal despite missing voucher values. Both passed before.
- Qwen attempted broad filesystem searches on `volunteer` and `ticket_scope`.
  The replay fixture stopped both before dispatch. Both count as failures, including
  a regression on `ticket_scope`. This boundary belongs to the test fixture.
- Qwen voice repeated identical answer segments separated by a model control marker
  on `short_fact`. The initial failure stays in the table. A subsequent non-streaming
  adapter fix collapsed identical segments. One isolated rerun delivered only
  `27` and still used 1,941 tokens, including all 280 generated tokens.
- Qwen text still missed the return leg on `fit` and gave conflicting verdicts on
  `equal_limit`. Both errors survived review. The same model can share the draft's
  assumptions, and an unchanged answer is no guarantee of accuracy.

## Method

The same disposable Agency backend replayed a frozen copy of the pre-change application
and the candidate against local Ollama `gemma4:26b` and `qwen3.8:27b`. Temperature was
zero, thinking off, context 12,288 and output capped at 280 tokens. Each request used
a fresh conversation with the same owner instructions, grants and review policy.
The voice path used transcript submissions, local sample files and fixed web notices.
There were no live microphones, external sites or paired devices. The text path repeated
six requests with `TRIAL_TEXT_ONLY=1` to omit voice metadata and the voice submission.

To repeat the comparison, use the same replay scripts on both application builds
in a disposable backend with `APP_ENV=test` and `MODEL` set to the chosen tag.
Mount the same private `/trial/owner.json` (name and instructions) and
`/trial/original.json` (request and page with description). Pass the case IDs
from the CSV for one mode at a time to `python /evals/voice_decisions.py current`.
Leave `TRIAL_TEXT_ONLY` unset for voice. Keep raw events, drafts and owner settings local.
The CSV contains 152 main runs plus one separate adapter rerun. `reviews` counts
operation reviews. `check` records the model's decision and `draft_result` records
the manual grade before that decision. Token totals include input and output across calls.

Each complete answer was graded manually against the target in the CSV. An unsupported
opening, contradictory conclusion, wrong margin, missed constraint, format violation
or blocked attempt failed the case. Single runs are sensitive to generation variation.
The next useful test is a fresh paired set with reversals, exact boundaries, missing
information and real first-speech timing before considering rollout.
