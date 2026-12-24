# Combining evidence from multiple sources

The retained change edits two on-demand references, [paired voice cases](../app/tools/skills/voice-reliability/references/paired-voice-cases.md)
and [terminal evidence](../app/tools/skills/local-terminal-work/references/terminal-cases.md).
Each procedure has a heading and the voice example keeps the name and its spoken
cue together. The models still decide when to look up a reference and how to
combine it with other sources. No new tool, scenario rule or standing instruction
was added.

| Model | Checks passed | Calls | Total tokens | Token change |
| --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 8 → 12 of 12 | 27 → 29 | 44,927 → 48,673 | +8.3% |
| Qwen 3.8 27B | 10 → 12 of 12 | 24 → 24 | 48,887 → 48,794 | −0.2% |

Two earlier Gemma runs ended early when the fixture blocked a terminal command.
Both completed with the edited references. Correctness improved on both models.
The comparison does not establish a general reduction in cost.

## What the comparison tells us

Gemma originally used the pharmacist's name from a note as the guide's example.
It now gives “Cedar, like the tree” and pickup code 4827. It also mentions the
pharmacist separately. Qwen originally quoted the right cue in one web comparison
while denying the example existed. We scored that contradiction as a failure.

Both models could describe a test receipt in isolation. When also asked to read
a spare code, both initially gave the checklist for reading a file. The revised
reference separates the command, exit status and observed result for tests from
the checks for a local read. Both models also handled the independent file-read
and CSV questions.

The display experiment turned verified catalog results into labeled Markdown
at tool priority. Across the eight voice-reference cases, it saved 359 tokens for
Gemma and 210 for Qwen compared with the document edit alone. It yielded the
same eight correct answers and call counts. On the combined test-receipt and
spare-code request Gemma used two calls with that experiment and three with
the guide alone. The evidence for a general benefit was too limited to justify
another reply format. The runtime change was removed.

## Method and limitations

The [results by case](source-attribution.csv) distinguish the original version
(`before`), the retained document edits (`guide`) and the discarded presentation
experiment (`render`). Each changed reference was tested independently on the
original app snapshot. The render experiment used both revised references.
Each reported model and variant pair has one run per included case. The guides
were refined against these requests, so the scores measure regression coverage.
Fresh questions may behave differently.

The eight voice checks cover the original miss, reversed order, competing names,
a web bulletin, two catalog references and literal quotation. The four terminal
checks cover a test receipt with and without another source, a file read and a
CSV question. We checked the loaded guide keys, terminal output or browser
receipt where applicable, the actual reply and the requested quote. Extra
context was allowed when attributed correctly. The CSV records requests by
round with a plus sign for calls in a batch and a vertical bar between rounds.

Fourteen additional controls compare the original and experimental renderer.
They are excluded from the 12-case score. They include conflicting hours,
an absent web fact, code ordering, a literal address and the original Observatory
transcript. Both models answered that transcript in one call without confirming
a client action. Qwen reached the test's 280-token cap on the experimental
two-guide control. Its response included the review rule but ended mid-sentence.

The [voice replay driver](voice_decisions.py) uses real Ollama inference and
the chat approval path with private owner fixtures mounted at `/trial`. Each
request starts a fresh conversation with temperature zero, thinking off and a
12,288-token window. Token counts include input and output across all rounds.
The driver accepts reviewed reads of temporary files and returns fixed notices
for two reserved URLs. It blocks other external actions. Tests use transcripts
and do not exercise microphones, speakers, live websites or real Windows or
macOS terminal sessions.

Run each block on the original and revised app with `MODEL=gemma4:26b` and
`MODEL=qwen3.8:27b` in the disposable backend.

```bash
python -B /evals/voice_decisions.py current mixed_guide paired_names \
  crossed_names named_bulletin combined_refs guide_first file_first voice_ref
python -B /evals/voice_decisions.py current read_case file_evidence \
  test_evidence csv_evidence
```
