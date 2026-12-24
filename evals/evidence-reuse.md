# Reusing visible skill and catalog details

December 24, 2026. The broader goal stayed paused.

Across 23 requests per model, the outcome depended on what each model actually
looked up. We counted requested evidence separately from whether the answer sounded
right. Each version is a single local run. These figures describe the replays and
do not predict an average saving for other conversations.

| Model | Calls before | Calls after | Tokens before | Tokens after | Token change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 34 | 37 | 56,605 | 62,110 | +9.7% |
| Qwen 3.8 27B | 43 | 41 | 90,802 | 84,798 | −6.6% |

Both final runs retrieved the requested linked reference, supplementary guide sections,
a second named skill and both tool schemas. Both returned the two file codes in the
requested order. The original Observatory request took one call on both models before
and after. Neither claimed the window had opened. Both handled the independent file
read in the mixed request, the missing file fallback and the spoken correction.

### Gemma

Gemma used one call on each of the ten supplied-guide questions in both runs. The
extra cost came from two follow-ups. Initially the fixture blocked a filesystem read
for the bundled reference and Gemma attributed advice to a second guide it never read.
The final run retrieved both. Without these two cases, the remaining 21 requests
cost 53,346 tokens before and 53,219 after, with 32 calls each.

The clearest improvement was a reproducible retry loop. In the intermediate `retry`
run Gemma sent the correct query and an unused target ID. Five searches failed
validation. Its answer took seven calls and 13,534 tokens. With the same initial
search in the final run, the second guide loaded successfully. Gemma gave the
local review requirement in two calls and 3,410 tokens.

Two issues remain. Gemma tried an unavailable operation before finding the reference.
It also returned the right workflow ID without the requested catalog search in the
single-ID control. The baseline did search. The first-call input and offered tools
matched across these runs. The paired-schema request still consulted both entries.

### Qwen

Following a linked reference dropped from four model calls to two. Expanding a guide
dropped from three to two. Together those cases saved 7,110 tokens. The ten requests
that started with guidance already supplied went from 15 calls and 33,111 tokens to
16 calls and 34,414 tokens. The model looked up the visible guide again on credential
binding and source inspection. The latter also asked for the full guide.

On the previous run, the same ten requests used 15 calls and 32,007 tokens. In the final run
Qwen requested the full guide on combined installation and delivery, even with an identical
first input and tool list. The model can still make a redundant request.

Four baseline and five final replies reached the 280-token output limit. We replayed the
five affected requests with a 560-token limit in the evaluation profile.

All ten replies finished below the higher cap. Both versions covered local human
review for desktop edits. The final version used 24,229 tokens and 11 calls, up from
22,513 tokens and 10 calls. Four of the five cost less individually. On combined setup
and delivery, Qwen requested the full guide and spent 2,623 extra tokens. This small
sensitivity check shows how one additional lookup can outweigh the savings elsewhere.
The installed generation limit is unchanged.

## What changed

The [turn manager](../app/services/conversations/turn_progress.py) compares successful catalog
results after context trimming. If a previous result is still intact in the same input, the next
copy can be a short confirmation. For a guide expansion, it checks the shared introduction
and whole Markdown sections. New sections with the same heading but different content survive.
The original results stay available to the harness. If the earlier copy drops out, the next
input contains the full requested detail.

An [explicit skill](../app/services/conversations/skill_discovery.py) includes the catalog address
of its linked references. An explicit search can carry a redundant string tool ID. Only its
query and optional offset direct the search. Operation arguments still cause validation to
fail. The change adds no standing instructions, model branches, task classifiers, permissions
or tools. File reads, operations, approval checks and action receipts remain separate from
catalog reuse.

## Experiment

The [per-request data](evidence-reuse.csv) include all development attempts. Each row counts
Ollama input and output across all model calls for one request. The comparison uses the
`before` and `final` rows with a 280-token output cap. Tool requests in one response can share
a single model call. A request in the trace does not prove successful execution. Check
`skills_loaded`, fixture reviews and blocked requests separately.

- `before` used the section reader in the working tree at the start of this comparison.
- `reuse` introduced visible-result reuse. Both models tried finding the bundled reference
  on disk. The fixture blocked them. Gemma also repeated malformed searches during
  guide expansion and could not finish that lookup.
- `candidate` supplied the reference address and accepted the redundant gateway name
  on searches. Both models retrieved all five follow-ups.
- `alternate` used the earlier wording with the new reference and search handling.
  Qwen spent 77,535 tokens in 38 calls. Gemma answered two requests without retrieving
  their named sources. We prioritized checking those sources over the cheaper run.
- `retry` added a safeguard for changed catalog metadata. Gemma repeated five searches
  with a different redundant ID. The gateway rejected them and the answer took seven calls.
- `final` handles redundant IDs uniformly on explicit searches. The test for expansion sends
  the extra field on both searches through the real conversation service.

The [replay](voice_decisions.py) used the same owner profile and frozen voice request in
a fresh test conversation per case. Only reads of disposable fixtures were eligible for
execution. No live account, browser or workflow was changed by these trials. This measures
decisions on transcripts, without microphone capture or speech synthesis.

Use `MODEL=gemma4:26b` or `MODEL=qwen3.8:27b`, temperature zero, thinking off, a 12,288-token
context and the same private `owner.json` and `original.json` fixtures mounted at `/trial`
in the test backend. Run each snapshot with the same evaluation script.

```bash
python -B /evals/voice_decisions.py current \
  pending binding repair remote combined access personal notify delegate broad \
  reference expand two_schemas two_files other_skill \
  revision channel readback original mixed backup workflow correction

TRIAL_MAX_TOKENS=560 python -B /evals/voice_decisions.py current \
  binding repair remote combined other_skill
```
