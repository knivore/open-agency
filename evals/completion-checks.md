# Evidence for named catalog operations

December 24, 2026. The broader goal stayed paused.

Agency checks exact dotted operation IDs against the current turn's granted definitions.
A short system message supplies matches and input names before the model responds.
The model can answer, request the full schema, read a file or perform another authorized
step. The check uses the existing in-memory catalog. It adds no inference, action, tool,
standing prompt or model-specific rule. [How to inspect the evidence](../docs/agent-harness.md#verifying-named-operations)
explains the metadata and limits.

## Paired results

Each model received 26 requests on the starting snapshot and the retained code.
The set combines 22 main requests with four additional verification checks. Tokens
include Ollama input and output on all model calls. The test deliberately includes
many catalog requests. These results do not predict savings across all conversations.

| Model | Calls before | Calls after | Tokens before | Tokens after | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 51 | 44 | 93,874 | 74,894 | 20.2% |
| Qwen 3.8 27B | 52 | 48 | 111,122 | 100,946 | 9.2% |

The twelve requests that mentioned an exact catalog ID accounted for most of the
savings. They cost 20,580 fewer tokens on Gemma and 10,202 fewer on Qwen. For the other
fourteen, request hashes confirmed that the tools and first model input were identical
to the baseline. Answers still varied at temperature zero.

- Gemma originally gave the correct workflow ID without looking it up. It now received
  a current match from the local grant index and answered in one call. Qwen performed
  another search for that ID.
- Both answered the two-schema question and the two-workflow comparison in one call.
  Both investigated an unavailable ID. Neither invented access.
- Both still read the file when the owner also wanted the pickup code. The basic
  catalog and file request took two calls on each, down from four and three.
  Both repeated a quoted identifier without calling tools. The local preview added
  51 tokens on Gemma and 44 on Qwen for that quote.
- Both identified the required memory input, retrieved the browser width limits,
  combined the file code with all six extraction modes, and explained why a listing
  cannot confirm a workflow was queued. Neither attempted a browser operation in
  the retained run. Only reads of disposable files actually executed.
- Both read the requested full guide, linked reference and second skill. The original
  Observatory request remained a single call with no claim of a completed client action.

### Remaining limits

Gemma first tried an unavailable operation for the linked reference and recovered
with a search. Qwen requested the browser schema twice in the file plus extraction
modes test across an approval. Five of its replies hit the 280-token output cap
in both baseline and final runs. Some answers ended mid-sentence. The shorter
trace alone cannot prove a complete response. The added guidance is advisory.
Existing authorization and review checks still govern execution.

## Which variants ran

The [per-request results](completion-checks.csv) keep the unsuccessful pilot and all subsequent trials.
`tool_requests` records attempts. An operation request is prefixed with `call/` and a
catalog search is recorded by query. `provided_ids` and `searched_schema_ids` distinguish
local index matches from successful exact schema searches recorded on the assistant reply.
The baseline did not have these metadata fields. Audit the execution receipt separately
when the owner requested an action.

| Version | Scope | Observation |
| --- | --- | --- |
| `before` | 22 main and 4 additional | Working tree at the start of this pass. |
| `pilot` | 22 main | Matches appeared in the tool description. Remaining skill headings were listed. Gemma declined a comparison and both models skipped a requested full guide. We dropped these changes together. |
| `separate` | 22 main and 4 additional | Verified matches appeared separately. Both models read the full guide. Gemma tried an empty browser operation on the bounds question. The offline test blocked it and Gemma recovered through schema search. |
| `focused` | 12 with IDs | The evidence message now explains how to request missing details with `action=search` and reserves `action=call` for requested execution. Neither model attempted the browser call. |
| `final` | All 26 | Repeat on the retained code with the additional cases appended. |

The pilot also lost the record of exact schema reads when a local turn paused for
approval. The retained version keeps their IDs in the existing approval checkpoint.
Only the current grant index can supply new matches. The checkpoint itself cannot
authorize an operation or mark it as executed.

## Reproduction

Run [voice_decisions.py](voice_decisions.py) in a disposable test backend with
`MODEL=gemma4:26b` or `MODEL=qwen3.8:27b`. Each request starts a fresh conversation
with the same private owner and transcript fixtures mounted at `/trial`, a 12,288-token
context, temperature zero, thinking disabled and a 280-token reply cap. Run the first
22 and last four separately for the baseline, and all cases in order for the final run.
Only reviewed reads of disposable files were allowed to execute. This test covers
transcript handling and tool decisions. No live workflow, browser, memory or microphone
was used in the replays.

```bash
python -B /evals/voice_decisions.py current \
  workflow browser two_schemas named_pair verify_missing split_request quoted_id no_action \
  pending binding repair remote combined reference expand other_skill two_files \
  readback original mixed backup correction bounds memory_schema receipt_check source_check
```
