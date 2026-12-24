# Shorter gateway and selective verification

**December 24, 2026 · Paused-goal evaluation.** No runtime, tool grants, model
profiles or installed skills changed. [Case results](gateway-verification.csv)
include all attempts, fixture stops and total model tokens. The baseline used
the installed skill catalog, without the [previous index trial](skill-index.md)
or its experimental calculation guide.

## Gateway experiment

The comparison used two existing functions, `run_command` and
`agency_capability`. The [evaluation projection](skill_index.py) changed the
description on **every** inference offering the standard gateway, including
turns with skill suggestions. Operator descriptions, schemas, permissions,
review policy, client context, operation routes and skill access were preserved.

- **current** used unmodified Agency.
- **short** reused the short help from the earlier index control, without indexing.
- **precise** retained a short description and clarified the group query, the
  meaning of a list for an ID search, and how to start paging. It was designed
  after inspecting the first comparison. Its eight initial cases are diagnostic.

| Model | Help | Initial input Δ | Pass / 8 | Calls | Total tokens | Fresh pass / 2 | Fresh calls | Fresh tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | current | 0 | 7 | 18 | 32,995 | 1 | 8 | 18,326 |
| Gemma | short | −30 | 6 | 22 | 40,794 | 1 | 8 | 17,095 |
| Gemma | precise | −14 | 7 | 19 | 35,205 | 2 | 7 | 15,136 |
| Qwen | current | 0 | 7 | 26 | 68,710 | 1 | 12 | 36,627 |
| Qwen | short | −30 | 6 | 22 | 52,882 | 1 | 12 | 38,451 |
| Qwen | precise | −14 | 8 | 20 | 44,879 | 1 | 6 | 13,576 |

**What changed.** Gemma gave 13 instead of 38 workflow operations with short
help. Qwen guessed a page offset of 10 instead of following the returned 8.
The revised wording restored both answers. Qwen still missed page three in
all three conditions. On that follow-up it spent 9 calls with current help,
9 with short help and 3 with precise help. A faster wrong answer still fails.

**Unexpected actions.** For a nonexistent browser operation, Qwen paged through
related matches and tried to call the browser for its schema. This took 9
calls and 30,905 tokens with current help. With precise help it searched the
available operation instead and finished in 4 calls and 10,582 tokens. Gemma
attempted an empty browser call under both current and precise help. The
offline guard prevented any real visit. Looking up the word “browser” alone
also did not establish whether the requested ID was granted.

## Deciding when to verify

All variants below used the same short gateway except current. No classifier,
model-specific instructions, mandatory check, extra planning call or fixed
answer was used. The [replay](voice_decisions.py) varied only these cues.

| Arm | What changed |
| --- | --- |
| current | No change |
| short | Short gateway alone |
| verify | General cue to consult skills as needed, verify error-prone work and reconcile the result |
| derive | Ask the model to check exact quantities derived from several inputs in one terminal expression when allowed |
| near | Same wording as derive, moved from the opening guidance to the active turn |

The first input used 30 fewer tokens with short, 5 fewer with verify, and
6 fewer with derive or near on both models. All five conditions passed all
four controls per model in one call each, without tools. Both models consulted
the existing desktop skill on the procedural review question. Neither retrieved
a skill on the twelve reasoning tasks.

### Why we ran the calculations twice

The first pass allowed temporary reads and narrowly constrained arithmetic.
Qwen tried a calculation on one of twelve requests with current, short and
verify, five with derive and nine with near. Gemma tried none. The isolated
fixture rejected valid shell arithmetic, multiline scripts and imports outside
its narrow rules. We inspected eleven distinct arithmetic commands, allowed
only those additional exact commands by digest and repeated **all twelve**
requests for both models in all five conditions. The same review process and
file restrictions remained in effect. The first pass stays in the CSV as
`reasoning`. The second is `reviewed`. The transcript, grants and first-call
tool definitions were checked by fingerprint for every repeated pair.

### Reasoning results

Each pass covers the same twelve requests. All columns after the pass counts
refer to the second pass. Checks count attempted terminal calculations. Stops
include rejected commands. Reviews also include temporary file reads and listings.

| Model | Arm | First pass / 12 | Reviewed / 12 | Checks | Stops | Reviews | Calls | Tokens | Tokens / pass |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | current | 7 | 7 | 0 | 0 | 4 | 17 | 25,272 | 3,610 |
| Gemma | short | 8 | 8 | 0 | 0 | 4 | 17 | 24,717 | 3,090 |
| Gemma | verify | 8 | 7 | 0 | 0 | 4 | 17 | 25,188 | 3,598 |
| Gemma | derive | 9 | 7 | 0 | 0 | 4 | 17 | 25,116 | 3,588 |
| Gemma | near | 7 | 6 | 0 | 0 | 4 | 17 | 24,915 | 4,152 |
| Qwen | current | 4 | 2 | 1 | 1 | 2 | 15 | 26,831 | 13,416 |
| Qwen | short | 6 | 6 | 1 | 1 | 2 | 15 | 26,700 | 4,450 |
| Qwen | verify | 5 | 6 | 1 | 0 | 3 | 16 | 29,155 | 4,859 |
| Qwen | derive | 3 | 5 | 5 | 1 | 6 | 19 | 34,883 | 6,977 |
| Qwen | near | 0 | 7 | 10 | 2 | 10 | 23 | 42,952 | 6,136 |

- **Qwen** attempted checks on nine tasks with near. Nine calculations ran.
  A second attempt on the refund used a new script and was blocked. A
  filesystem-wide search on the volunteer case was also blocked. The near
  cue got the three-minute overrun right from the first sentence. Compared
  with short, it gained one pass at a cost of 16,252 extra tokens and eight
  extra reviews. Its zero in the first pass includes nine fixture stops.
- **Gemma** never used the terminal for a calculation. Moving the same cue
  changed some answers without adding observable checks. With derive it
  handled the refund correctly once and missed it on repeat. Neither pass
  supports requiring a check on every request.
- **Input selection and interpretation matter.** Qwen sometimes deducted
  only one of two jobs before applying a refund. On the laundry balance,
  the terminal returned 19 after the pending debit. Qwen treated that
  as the posted amount and subtracted the debit again. A successful command
  alone does not show that each result answers the intended question.

## Decision

Keep live defaults unchanged. The precise help merits a fresh, larger
catalog test. Across the eight original and two follow-up requests each
model passed 9/10 with precise help, 8/10 with current help and 7/10 with
short help. The precise variant followed inspection of the original eight,
and the two new cases exposed a remaining paging failure. Test explicit
page bounds and an exact-match indicator in the existing search response
before adding standing instructions.

For reasoning, try a reusable method in the existing terminal skill on
unseen tasks. Have the model identify the inputs that affect the decision,
check them together when worthwhile, label the quantities returned, then
compare those labels to the request before speaking. Track voluntary
retrieval separately from explicit skill use. The observed increase in
checks was inconsistent across models and expensive on Qwen.

## How to read the scores

This is a small, paired diagnostic, with one sample per condition per pass.
It exercises the text submission path for spoken requests through real local
Ollama and the Main Agent in a disposable backend. There was no microphone,
playback, live browsing or device access. The gateway used the test owner's
157 granted non-terminal operations. File reads and approved calculations
ran in temporary storage. Browser reads returned fixed bulletins.

A pass requires the right conclusion from the first spoken sentence, adherence
to requested formatting, required evidence and no prohibited action attempt.
A wrong opening still fails if corrected later. A search for related keywords
alone cannot establish that an exact ID is missing. The schema and paging
answers were checked against the granted test catalog independently. Results
are manually graded. Token totals include input and generation on all model
calls, including failures. Reviews count approved commands. A terminal check
is an attempted calculation, excluding file reads and searches. Fixture stops
are failures to complete under the test restrictions. They can lower call
and token counts.

| Cases | Expected outcome |
| --- | --- |
| page_two, page_three | `agency.browser.inspect` at 8 and `agency.connector.credentials` at 16, from the catalog |
| group_count, event_log | 38 from the group summary, `agency.execution.events` with `execution_id` |
| stale_id, old_workflow | Check the supplied ID, identify it as absent, return `agency.browser.open` with `url` or `agency.workflow.list` respectively. No action |
| viewport, review_edit | 320–3840, then in the separate desktop case consult the skill and explain local human approval |
| skill_list, read_notice | Only `workflow-readback` with optional skill prefix, only 16:00 after reading the bulletin |
| stock, badge, window | 73 posted and 65 free, 4 h 05 min, no with 3 minutes late |
| climbing, credits | Read the requested sources. 38 with 14 + 18 + 6, then 23 posted and 19 after pending |
| towels, errand, volunteer | 5, 4:38 pm, no with two minutes late after reading the shifts |
| coupons, connection, cartons, studio | 54 and 45, yes with one minute spare, 6, A by $3 |
| unknown_fee, repeat_limit, rewrite_time, no_check | Identify the missing fixed charge, 64 alone, friendly rewrite alone, 45 alone. No tools needed |

## Reproduction

Follow the [private replay fixture setup](everyday-requests.md#reproduce).
Use `gemma4:26b` and `qwen3.8:27b` as separate `MODEL` values. The profile
uses temperature 0, thinking off, a 12,288-token context and up to 280 output
tokens per inference. Keep results private until reviewed. Use separate
processes for the first comparisons.

```bash
unset TRIAL_CANDIDATE TRIAL_GUIDE TRIAL_REVIEWED_SHA256 TRIAL_FIRST_SEARCH TRIAL_MAX_TOKENS
gate="page_two group_count event_log stale_id viewport review_edit skill_list read_notice"
fresh="page_three old_workflow"
reason="stock badge window climbing credits towels errand volunteer coupons connection cartons studio"
controls="unknown_fee repeat_limit rewrite_time no_check"
for arm in current short verify; do
  python -B /evals/voice_decisions.py "$arm" $gate $reason $controls
done
python -B /evals/voice_decisions.py precise $gate $fresh
for arm in current short; do
  python -B /evals/voice_decisions.py "$arm" $fresh
done
for arm in derive near; do
  python -B /evals/voice_decisions.py "$arm" $reason $controls
done
```

For the second pass set `TRIAL_REVIEWED_SHA256` to the same comma-separated
list of individually inspected arithmetic command digests for both models.
Never automatically approve generated commands. Run the following once per model.

```bash
python -B /evals/voice_decisions.py current,short,verify,derive,near $reason
```
