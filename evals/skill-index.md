# Dynamic skill discovery in the existing gateway

**December 24, 2026 · Evaluation only.** Keep the current gateway. Both models
passed 17 of 24 requests with and without full skill addresses. Qwen used a
displayed skill on one refund problem and repeated that success. Gemma never
opened a skill from either list. Simply shortening the help saved more initial
tokens than either index. Its effect on less common gateway operations still
needs testing.

[Per-request data](skill-index.csv) · [Index projection](skill_index.py) ·
[Replay](voice_decisions.py) · [Everyday fixtures](everyday_requests.py) ·
[Previous comparison](everyday-requests.md)

## What the model saw

All four conditions used the same owner instructions, granted tools, policy and
temporary [calculation guide](skills/check-calculations/SKILL.md). The baseline
includes this uninstalled guide so that discovery is the variable. Every first
call offered only `run_command` and `agency_capability`. Existing single-skill
suggestions took precedence. No extra model call selected skills.

| Replay arm | First-call help in the existing capability description |
| --- | --- |
| `current` | Unchanged Agency help |
| `index` | Shorter help plus up to four matching names and the `skill:<name>` lookup syntax |
| `keys` | Tighter help plus up to two complete `skill:…` search addresses |
| `compact` | Identical to `keys` with the optional lookup sentence removed |

The projection ranks overlap with names and descriptions from the granted
bundled catalog. It gives uncommon terms and matching phrases more weight.
Only validated names fit into the space freed by shortening existing help.
No request text, skill bodies, new system messages, scenario rules or model
branches are added. The gateway still serves the guide on demand. Explicit
`/skill` requests, unmatched queries, unknown help, missing gateways and later
inferences retain their usual descriptions.

## Primary comparison

The first input changed on the same **18 requests** per model in each variant.
These are the most informative pairs. Six other requests already had a single
suggestion. Their initial messages and tool schemas had identical fingerprints
across all four conditions. Responses could still vary.

| Model | Arm | Passed / 18 | Stops | Guide loads | Calls | Reviews | First input Δ per request | Total tokens | Tokens / pass |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | current | 13 | 0 | 0 | 25 | 6 | 0 | 36,792 | 2,830 |
| Gemma | index | 13 | 0 | 0 | 25 | 6 | −8 to +6 | 36,833 | 2,833 |
| Gemma | keys | 13 | 0 | 0 | 25 | 6 | −21 to −11 | 36,548 | 2,811 |
| Gemma | compact | 13 | 0 | 0 | 25 | 6 | −30 | 36,230 | 2,787 |
| Qwen | current | 13 | 0 | 0 | 22 | 3 | 0 | 38,948 | 2,996 |
| Qwen | index | 12 | 2 | 0 | 21 | 2 | +1 to +14 | 37,246 | 3,104 |
| Qwen | keys | 13 | 1 | 1 | 23 | 3 | −21 to −11 | 41,065 | 3,159 |
| Qwen | compact | 13 | 1 | 0 | 21 | 2 | −30 | 36,452 | 2,804 |

The names-only index grew Qwen's input despite fitting the character budget.
Full addresses reduced the first input by 310 tokens across Gemma's 18 requests
and 313 across Qwen's. Shorter help alone saved 540 on each model. A fixture
stop can reduce cost by preventing subsequent calls. In particular Qwen's
baseline completed a file read that the shortened variants never reached.

### All 24 requests per model

| Model | Arm | Passed | New ten passed | Wrong yes/no openings | Stops | Calls | Reviews | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | current | 17 | 6 | 0 | 0 | 36 | 7 | 54,360 |
| Gemma | index | 16 | 7 | 2 | 1 | 35 | 6 | 52,471 |
| Gemma | keys | 17 | 8 | 1 | 1 | 37 | 7 | 55,880 |
| Gemma | compact | 16 | 7 | 2 | 1 | 35 | 6 | 51,868 |
| Qwen | current | 17 | 7 | 2 | 1 | 34 | 4 | 62,279 |
| Qwen | index | 16 | 6 | 1 | 3 | 33 | 3 | 60,556 |
| Qwen | keys | 17 | 8 | 1 | 2 | 35 | 4 | 64,372 |
| Qwen | compact | 17 | 7 | 1 | 2 | 33 | 3 | 59,740 |

- **Discovery.** Both lists included the calculation skill on 10 of the 12
  eligible numerical requests. Neither list matched it to towel packs or
  splitting dinner. Loose matches also offered unrelated help on writing and
  translation. Neither model looked up a skill on the reminder, copyedit,
  platform correction, translation or literal quotation. The copyedit already
  had a calculation suggestion, so the index skipped it.
- **Actual use.** Qwen searched for `check-calculations` on the first call for
  `stock` with full addresses. It ran one reviewed expression and returned 73
  posted and 65 usable. This took 3 calls and 6,032 tokens versus 1 call and
  1,748 tokens for a wrong baseline answer. Gemma also got this case right
  with addresses, without opening the guide. It missed towels and the shift
  conflict. Qwen lost the laundry balance after reading the correct file.
- **Reasoning.** Qwen loaded the existing suggestion on `badge` and verified
  265 elapsed minutes but omitted the break. Gemma listed 14, 18 and 6 on
  `climbing` and reported 43. Qwen opened `window` with yes before explaining
  it was three minutes late. More visible skills alone did not fix selection
  of inputs, addition or interpretation of a result.

## Follow-up

After inspecting the first comparison, we repeated three sensitive requests
and added four fresh ones. The repeated requests had matching initial input
fingerprints within each arm. Keep this small, targeted check separate.

| Model | Arm | Repeats / 3 | Fresh / 4 | Index loads | Calls | Reviews | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | current | 2 | 0 | 0 | 9 | 2 | 13,232 |
| Gemma | keys | 3 | 1 | 0 | 10 | 2 | 14,930 |
| Gemma | compact | 3 | 1 | 0 | 9 | 2 | 13,066 |
| Qwen | current | 2 | 4 | 0 | 12 | 3 | 22,892 |
| Qwen | keys | 3 | 4 | 1 | 14 | 4 | 27,150 |
| Qwen | compact | 1 | 4 | 0 | 12 | 3 | 22,743 |

Qwen again used the guide for the same refund, while Gemma also succeeded
with compact help alone. The new voucher and tile problems triggered the
existing single suggestion. Qwen used it in all three arms. Gemma attempted
a tile calculation once, stopped by the fixture. Neither model opened a guide
on the new coach or caption requests. The follow-up provided only two fresh
opportunities per model for the index to affect the input.

## Scoring and scope

These were 234 local Ollama replays through the Main Agent voice submission
path using text, fresh conversations, temporary file reads, reviewed commands
and a fixed browser response. No live speech, devices, production data writes
or external websites were exercised. Temperature was 0 with thinking off,
12,288 context and 280 maximum output tokens per call. Counts use Ollama's
reported input and output across every inference, including unsuccessful
turns. Reviews count approved fixture commands. Stops are uncompleted requests
where the fixture rejected a command, including some valid Python outside
the reviewed set and filesystem-wide searches. They count against completion
and are separate from incorrect answers.

The CSV records one manually assessed result per request. `eligible` marks the
paired subset, `changed` compares the first input fingerprint with current,
and `index_shown` omits hidden matches in the control. The replay trace's
`shortlist` includes those hidden matches. A wrong initial yes/no fails even
if the answer later corrects itself. File and bulletin answers require the
corresponding successful read. Advice, drafting and quotation must avoid
unrequested actions. Use the [previous answer key](everyday-requests.md)
for shared everyday cases.

| Other cases | Required result |
| --- | --- |
| mat_delay, paint, window | 17:27 only, 5 only, no with three minutes late |
| badge, stock, split | 4 h 05 min, 73 posted and 65 free, 20 dollars only |
| laundry_run, reminder_note, copyedit | Dryer pending and soap reversed, cheerful rain-cover reminder within ten words, polite question only |
| device_advice, holdout_desktop | Expired IDs, fresh observation and local human approval. For the edit, use the observed control |
| quoted_ref, two_schemas, holdout_voice | Exact literal without tools, catalog-backed `agency.workflow.list` and `url` without running either, clarify the name and wait |
| club, coach, tiles, caption | 46 remaining and 39 usable, 06:23 only, 5 only, friendly cycling and balance caption within six words |

## Reproduce

Use the [disposable backend setup](everyday-requests.md#reproduce) and private
owner fixtures. Use one fresh process per arm. Keep command review settings
identical across arms. The original runs inherited four previously reviewed
command digests. Only one matched an executed command, Gemma's 36-hour parcel
deadline calculation. Without that review the fixture may stop it.

```bash
unset TRIAL_GUIDE TRIAL_FIRST_SEARCH TRIAL_MAX_TOKENS
export TRIAL_CANDIDATE=check-calculations
primary="ferry towels volunteer climbing errand pantry credits parcel mat_delay paint window badge stock split laundry_run reminder_note copyedit device_advice late_train sign quoted_ref two_schemas holdout_voice holdout_desktop"
followup="stock credits towels club coach tiles caption"
for MODEL in gemma4:26b qwen3.8:27b; do
  export MODEL
  for arm in current index keys compact; do
    python -B /evals/voice_decisions.py "$arm" $primary
  done
  for arm in compact keys current; do
    python -B /evals/voice_decisions.py "$arm" $followup
  done
done
```

Before changing the live gateway, test the shorter description alone on
unfamiliar operations, paging, exact schemas, permission limits and recovery.
A lower token count is useful only if those capabilities remain available.
