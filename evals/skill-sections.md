# Section retrieval on local Ollama

December 24, 2026. The wider goal remained paused.

## What changed

The [main agent](../app/services/conversations/core.py) still decides whether to look up a skill.
Once it requests one, the [reader](../app/services/conversations/skill_discovery.py) uses the
owner's active request to select complete Markdown sections. It ranks overlapping words and
phrases locally and retains multiple strong matches in document order. The introduction always
travels with an excerpt. A weak match, a match to every topic or unsupported formatting
returns the full guide. No additional classifier, model-specific branch or tool is involved.

Five bundled guides now have independent sections. They cover connector setup, execution
evidence, browser verification, source inspection and voice reliability. The others keep their
original loading behavior. [Authoring and full-guide access](../docs/agent-harness.md#writing-a-guide-for-section-retrieval)
describe how to add another. The standing profile and tool grants did not change.

## Results

| Model | Baseline calls | Final calls | Baseline tokens | Final tokens | Saving |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 41 | 36 | 71,449 | 57,189 | 20.0% |
| Qwen 3.8 27B | 44 | 43 | 95,349 | 86,626 | 9.1% |

Excluding the broad overview, savings were **8.5% on Gemma and 6.5% on Qwen**.
Gemma's original overview spent five calls searching again and said it could not retrieve
the skill. The final version used one call and described the full guide. This case alone
accounts for 9,132 of Gemma's 14,260 saved tokens.

The table counts all input and output tokens reported on every call, including tool round trips.
A change in total tokens can reflect a different model decision. Compare the first-call input
for matched explicit requests to separate the amount of context supplied from subsequent calls.

On the eleven explicit requests that received excerpts, the first input shrank from
19,420 to 16,854 tokens on Gemma (13.2%) and from 22,701 to 20,283 on Qwen (10.7%).
Both models used exactly as many calls as before across those eleven requests. Total tokens
fell 12.7% and 12.8% respectively. The broad overview and the short revision question received
complete guides. Each added a small amount of first-call context from the new structure.

All fourteen ordinary-language requests had identical initial message and tool fingerprints
to their baselines on both models. The six controls used ten calls each before and after.
Gemma's controls stayed at 14,246 tokens and Qwen's changed from 17,593 to 17,596.
The savings come from what happens once the skill is in play.

A separate check compared the same restructured guide using the explicit `/full` override.
On the notification question, the excerpt used 1,503 initial tokens against 1,992 for the
full guide on Gemma, and 1,816 against 2,277 on Qwen. On the combined question the counts
were 1,636 against 1,987 and 1,938 against 2,272 respectively. All eight replies took one call.

## Capability checks

- The installation plus delivery question selected two connector sections in one read.
  Both answers covered resuming the existing session, checking status and verifying delivery
  separately from credential health. Both used the personal provider and rejected sharing
  QR data in chat. No external account was touched.
- Both models retained the operator-review requirement for missing workflow revisions.
  Both distinguished run read access from live viewing or mutation and recommended a
  validation plan, approval and rollback for improvements.
- The controls kept file evidence for the pickup time, the fallback code and the independent
  part of the mixed Observatory request. Neither model claimed the unconfirmed window opened.
  Gemma returned the requested catalog ID without searching in both versions.
- A smaller read can still cost more. Qwen requested the full guide after three explicit
  excerpts. On the remote-source question it spent 2,079 extra tokens. Its answer ended
  mid-sentence, as did the combined answer, at the short 280-token output budget.
- Gemma skipped the unchanged workflow-readback skill once and suggested that a historical
  run could prove an edit was saved. Its initial input matched the baseline exactly. On a
  separate replay it chose the skill and asked for a persisted receipt. Both models also
  gave that correct check with the explicit full-guide override.
- These results support retaining the full-guide option. They do not establish universal
  capability parity. Section selection uses vocabulary overlap, which can miss a dependency
  written in different language.

## How to read the trials

Both models used the [disposable voice replay](lean-voice-comparison.md) with the same
713-character profile, a fresh conversation per request, a 12,288-token context,
temperature zero, thinking off and a 280-token generation cap. The first fourteen questions
used ordinary language. Eight involved specialist knowledge and six were controls. Thirteen
requested a named skill directly. The four follow-ups ran separately. Only fixture file reads
were eligible for execution. Instructions for desktop, browser, connector and workflow tasks
were assessed as advice. These tests did not link accounts, send notifications or edit live workflows.

[Per-request data](skill-sections.csv) records the original snapshot as `before` and the
deployed version as `final`. The two intermediate runs explored section retrieval alone
(`sections`) and labeling the already supplied skill as loaded (`loaded`, explicit cases only).
They include development misses. Counts in the main comparison use the two complete runs
only. The final version also consumes a successfully resolved slash prefix before presenting
the task to the model, preserving the stored request for history and authorization.
The labels in the CSV identify code snapshots, not settings in production.

Run [voice_decisions.py](voice_decisions.py) once per snapshot and model, with `MODEL` set
to `gemma4:26b` or `qwen3.8:27b` and the same private fixtures mounted at `/trial`.

```bash
python -B /evals/voice_decisions.py current \
  revision channel layout permissions holdout_run holdout_voice readback desktop \
  original mixed pickup backup workflow correction \
  notify pending binding personal combined access repair render remote delegate broad verify_skill run_skill
python -B /evals/voice_decisions.py current readback full_readback full_notify full_combined
```
