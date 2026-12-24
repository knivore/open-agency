# Evidence across local approvals

December 24, 2026. The broader goal remained paused.

## Paired results

Each model received 12 requests on the starting snapshot and the retained code.
The table compares the 11 cases that completed on both versions. The omitted case
failed on both snapshots and is included in the CSV and follow-up below. Counting
an early failure as a saving would overstate the improvement.

| Model | Calls before | Calls after | Tokens before | Tokens after | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 28 | 26 | 52,455 | 47,597 | 9.3% |
| Qwen 3.8 27B | 24 | 20 | 51,408 | 39,140 | 23.9% |

The first five cases combine a file read with schema details or a skill. Gemma used
13 calls instead of 15. Qwen used 10 instead of 14. The other six completed cases
covered two files, a missing file fallback, a mixed client request with a file read,
a standalone schema question, the Observatory replay and a spoken correction.
Call counts for those six were unchanged. Request hashes confirmed identical first
inputs and tools for every baseline and final pair. Token totals include both input
and output across all calls. Single local runs can vary even with temperature zero.

- Qwen requested a file read followed by a browser schema in the same response.
  Previously it repeated the search after approval. The new run used the refreshed
  `extract_mode` property, reported all six values and gave the pickup code in two calls.
- Gemma searched for the schema first, then requested a file read. It retained the
  minimum and maximum viewport widths across review and reported the pharmacist's
  name in three calls. Previously it needed four.
- Both models used the desktop guide and reported the local human review requirement
  and the pickup code in two calls. Both previously searched again after approval.
- Neither version opened a browser, changed a desktop field or claimed a client page
  was opened. The standalone Observatory replay remained one call.

## Linked-reference exception

Both natural runs missed `linked_file` on both models. The offline guard refused
filesystem searches or commands outside the allowed fixtures. On the final run
Gemma tried to read a catalog address as a file. Qwen looked up the right reference
but then tried a system-wide search for the note. Neither got to an approval in
those final attempts. The pilot Qwen run did reach review and answered correctly.

To isolate this from initial planning, we supplied the same first batch on each
snapshot. It requested the reviewed read of `note.txt` immediately followed by an
exact reference search. The fixture did not supply the reference text, the pickup
code or an answer. All decisions after approval used the real local model. The
`-controlled` rows count only those model calls and are excluded from the table.

On the baseline both models tried a blocked filesystem command and failed to finish.
On the final version each answered correctly in one call after approval. Both gave
the pickup code and explained that an isolated browser cannot verify a signed-in tab.

The controlled comparison tests recovery when the search is actually requested.
It cannot establish that a model will choose the intended source on its own.

## How the check works

In an approval-gated local turn, a file read and a catalog lookup can appear in the
same model response. When the read comes first, the service returns an approval before
processing the lookup. When the search comes first, the old approval checkpoint saved
its operation ID, but the model lost the schema or skill text. The old trace could
therefore show two identical requests even when only one search reached the catalog.

The [turn checkpoint](../app/services/conversations/turn_progress.py) keeps the four
most recent distinct addresses of eligible local searches. This includes exact searches
deferred by a review. A matching approved turn with a recorded result can read those
entries from the current grants. Named schema properties can travel alone. The model
can request the complete schema whenever necessary. The [harness guide](../docs/agent-harness.md#resuming-catalog-checks-after-approval)
describes the budget, provenance and fallback behavior.

The [conversation tests](../tests/conversations/test_working_context.py) exercise both
orderings, a changed input limit, lost access, oversized entries, a constrained context,
a second approval and a new turn. They also verify that extra actions in the original
batch cannot piggyback on the approved command.

## Method

The [per-request results](approval-evidence.csv) show model requests by round.
A plus sign joins requests in one call and a vertical bar separates calls. A model
request is distinct from an executed operation. The restored keys record successful
catalog reads supplied on resumption. The execution receipt remains the authority for
the reviewed action.

- `before` uses the working tree at the start of this pass.
- `pilot` is the first complete Qwen run, before adding the context check and correcting
  lookup order across consecutive reviews. The concurrent Gemma attempt timed out
  during live scheduled work. Its partial trace is excluded.
- `final` uses the retained version after the live workflows finished.

Use [voice_decisions.py](voice_decisions.py) in the test backend with the same private
owner and transcript fixtures mounted at `/trial`. Set `MODEL` to `gemma4:26b` or
`qwen3.8:27b`. Each request uses a fresh conversation, temperature zero, thinking
disabled, a 12,288-token window and a 280-token reply cap. Only reviewed reads of
temporary files were eligible for execution. These trials do not test live audio.

```bash
python -B /evals/voice_decisions.py current \
  source_check split_request limits_then_file field_pair guide_then_file linked_file \
  two_files backup mixed bounds original correction
```
For the controlled comparison, run the following on each snapshot and model.
Only the test driver supplies the interrupted batch.

```bash
TRIAL_FIRST_SEARCH=skill:workflow-readback/references/revision-checks.md \
  python -B /evals/voice_decisions.py current linked_file
```
