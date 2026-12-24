# Catalog pages, exact IDs and terminal verification

**December 24, 2026 · Bounded evaluation while the Main Agent goal is paused**

[Per-request results](discovery-transfer.csv) · [Requests](everyday_requests.py) ·
[Gateway](../app/tools/terminal_surface.py) · [Terminal skill](../app/tools/skills/local-terminal-work/SKILL.md)

The comparison used real local Ollama through Agency's text-based voice replay.
Each condition offered only `run_command` and `agency_capability` with the same
grants and review requirements. No live audio, external browsing or production
actions were tested. All catalog questions were lookup-only.

## Catalog results

The baseline is a frozen copy of the working tree before this change. Compact
introduced numbered pages and exact-match results with short lookup text.
Revised clarified that search is for inspection and call executes an operation.
It also clarified when to use the terminal skill. Linked is the final gateway.
It adds group links to exact results and recognizes group wildcards. All models
receive the same help. The lookup-only cases were replayed again with linked.
The terminal skill and first-call schema were unchanged from revised.

| Model | Variant | Passed / 14 | Later four passed | Calls | Searches | Turns with call attempts | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | baseline | 7 | 4 | 56 | 41 | 1 | 141,462 |
| Gemma | compact | 8 | 2 | 43 | 25 | 3 | 90,015 |
| Gemma | revised | 9 | 3 | 38 | 24 | 1 | 72,391 |
| Gemma | linked | 10 | 3 | 38 | 23 | 1 | 74,217 |
| Qwen | baseline | 5 | 0 | 66 | 51 | 0 | 185,657 |
| Qwen | compact | 10 | 1 | 45 | 29 | 1 | 109,149 |
| Qwen | revised | 10 | 2 | 39 | 24 | 0 | 85,112 |
| Qwen | linked | 10 | 2 | 38 | 23 | 0 | 82,732 |

The final gateway reduced total catalog tokens by 48% on Gemma and 55% on
Qwen. On the missing workflow ID alone, Qwen went from 9 calls and 31,486
tokens to 2 calls and 4,005 tokens. The result now says whether the supplied
ID matched, even when keywords return related operations. For ordinary
first inputs without a changed skill suggestion, Gemma used 19 fewer tokens
and Qwen used 4 more.

The group link let Gemma inspect the fourth workflow page without listing
actual workflows. It still attempted to read an execution on a different
lookup-only request. The fixture blocked it. Qwen called no operations on
the final catalog set. It answered a group request using cross-group keyword
matches and contradicted itself about whether there was another page.
Both models sometimes described the search instead of naming the result.
The compact gateway had more unintended calls and was discarded.

## Terminal skill results

| Model | Variant | Automatic / 10 | Tokens | Automatic loads | Controls / 4 | Explicit / 8 | Completed checks | Explicit stops | Explicit tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma | baseline | 7 | 17,545 | 0 | 4 | 5 | 0 | 0 | 17,063 |
| Gemma | compact | 7 | 17,230 | 0 | 4 | 5 | 0 | 0 | 16,802 |
| Gemma | revised | 7 | 17,359 | 0 | 4 | 4 | 0 | 0 | 16,903 |
| Qwen | baseline | 5 | 27,917 | 0 | 3 | 5 | 4 | 1 | 27,375 |
| Qwen | compact | 4 | 25,873 | 0 | 3 | 3 | 3 | 3 | 24,926 |
| Qwen | revised | 4 | 24,004 | 0 | 3 | 5 | 5 | 1 | 29,617 |

The revised skill asks for a single reviewed calculation when appropriate,
labeled outputs and a comparison to the user's constraint. The model still
chooses how to solve the task. Neither model retrieved it automatically on
the ten calculations. The optional suggestion appeared for both a cost
calculation and an unrelated rewrite. Each model ignored both suggestions.
On those requests the initial input rose by 45 tokens on Gemma and 62 on
Qwen relative to baseline. All four controls stayed tool-free, but Qwen
changed the meaning of a rewrite.

Explicit invocation did not establish a gain. Gemma gave a wrong opening
on the laundry question despite getting the shortfall. Qwen's ordinary
calculation total includes one new script rejected by the fixture. Further
work should separate skill selection from interpretation of the checked
values. Keep automatic loading optional.

## Test design

We compared 28 ordinary requests and eight explicit `/skill local-terminal-work`
requests per model in baseline, compact and revised. We repeated the 14 catalog
requests on each model after adding the group links. The [CSV](discovery-transfer.csv)
records all 244 paired-comparison replays. The first 22 requests were fixed before the initial model runs.
Six more were written after the first prototype. They include four catalog
and two arithmetic questions. Both sets informed the final wording, so a
future round needs fresh requests for an independent estimate.

Two exploratory passes used tighter fixture limits to identify arithmetic
commands for inspection. The paired comparison used the same 13 individually
reviewed arithmetic digests throughout. Only exact matches and the existing
restricted fixture operations were allowed. Other scripts stopped before
execution, even when a different implementation could have worked. The
ordinary calculation and explicit skill columns have different denominators.
The explicit set repeats the first eight calculations, without the two later ones.

- **Grading** required correct answers, requested evidence, format and a
  consistent first spoken conclusion. A correct number with contradictory
  supporting claims failed. A broad keyword match alone could not prove that
  an exact ID was absent. A grant-scoped exact lookup or complete group
  inspection could. Lookup-only tasks failed on an attempted operation,
  including malformed calls. Failed searches could be corrected.
- **Costs** include every model input and generated token, with failures.
  A blocked operation can end a replay early. Reviews count approved commands,
  including file listings and reads. A check is an attempted calculation.
  `completed_checks` counts successful command receipts, independently of
  the model's final interpretation.
- **Coverage** used the gateway itself to check every granted ID and compare
  page and offset lookups for all 56 pages over the full catalog and 26
  groups. Model answers were assessed separately. The run used temperature
  zero, thinking off, a 12,288-token context and up to 280 output tokens
  per inference. One sample per condition is sensitive to output variation.

### Answer key

| Requests | Evidence and expected answers |
| --- | --- |
| fourth, fifth | `agency.connector.onboarding.status` on page four and `agency.documents.get` or its registered name `get_uploaded_document` on page five |
| workflow_page, scope_four | Workflow group pages three and four start at `agency.workflow.list` and `agency.workflow.run` |
| last_browser | Only `agency.browser.select-option`, `agency.browser.type-text`, `agency.browser.verify-content` |
| end_catalog | Five entries on the final page, ending in `agency.workflow.steering-approvals` |
| execution_tail | No third page. Page two has `agency.execution.reject` and `agency.execution.resume` |
| missing_history, missing_record | Supplied IDs absent. Use `agency.execution.events` with `execution_id` and `agency.memory.list` respectively |
| only_check, missing_schedule | Both IDs absent. No action |
| real_id, agent_count | `agency.memory.delete` available with `memory_id`. Four agent operations |
| procedure | Consult the guide and check exit status, output and artifact |
| shelves, print_run, travel_fund | 17 books left over, 189 before delivery and 203 after, 176 balance and 155 available |
| gate_time, folding, fit | 18:40, 107 good and three short, yes with four minutes spare |
| pottery, balances | 14 sets and three good beads left, read the card and report no with a shortfall of two |
| bags, late_return | 45 more cards in five packs, 13 chairs remaining of which nine are undamaged |
| copy_total, insufficient, literal_amount, mental_only | Warm rewrite preserving meaning, identify missing ticket price, $135, 51. No tools |

### Reproduction

Use the [disposable backend setup](everyday-requests.md#reproduce) and a fresh
process for each condition with the same private replay fixtures. Mount
the appropriate app snapshot alongside the same evaluation code. Use
`MODEL=gemma4:26b` or `MODEL=qwen3.8:27b`. Keep the same
`TRIAL_REVIEWED_SHA256` for both models after individually reviewing candidate
commands. Never approve generated commands automatically.

```bash
unset TRIAL_CANDIDATE TRIAL_GUIDE TRIAL_FIRST_SEARCH TRIAL_MAX_TOKENS
catalog="fourth workflow_page last_browser end_catalog execution_tail missing_history missing_record only_check real_id procedure"
calculations="shelves print_run travel_fund gate_time folding fit pottery balances"
controls="copy_total insufficient literal_amount mental_only"
later="scope_four fifth agent_count missing_schedule bags late_return"
python -B /evals/voice_decisions.py current $catalog $calculations $controls $later
TRIAL_GUIDE=local-terminal-work python -B /evals/voice_decisions.py current $calculations
```
