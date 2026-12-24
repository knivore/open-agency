# Unified resource discovery

Both models chose the exact registered reference in the first round on all five requests
that needed one. Neither did so on any of the five before the change. Finding the source
and interpreting its contents were scored separately.

| Model | Discovery checks passed | Calls on 11 checks | Tokens on 11 checks | Change |
| --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | 7 → 10 | 23 → 21 | 36,747 → 33,196 | −9.7% |
| Qwen 3.8 27B | 9 → 11 | 32 → 20 | 73,650 → 38,420 | −47.8% |

With the 12 controls included, Gemma used 46 calls and 75,590 tokens across 23 requests,
down from 48 calls and 79,091 tokens. Qwen used 41 calls and 80,149 tokens, down from
52 calls and 112,576 tokens. The model-facing tools stayed at `run_command` and
`agency_capability`. Neither model attempted an operation blocked by the fixture in the
retained runs. Six baseline cases did.

## What changed

[ResourceMentions](../app/tools/resource_discovery.py) reads address syntax in the
current message. The [tool surface](../app/tools/terminal_surface.py) uses those matches
for exact operation IDs. [Skill discovery](../app/services/conversations/skill_discovery.py)
checks catalog keys against live grants and provides the model with available routes.
An explicit source hint takes the place of the ordinary guide suggestion and can be
supplied again after review. A linked document returns a short reference receipt.
The user message, standing prompt, model settings and approval policy stay intact.

- Both models answered the previously blocked `linked_file` in two calls. They read the
  pickup code and explained why an isolated browser cannot verify the signed-in tab.
- Both gave the correct local and online codes in order despite identical filenames.
  Both quoted a URL and a skill address without any tool request.
- Both identified an unregistered link in one call. The baseline took three calls for
  Gemma and six for Qwen. The catalog can show registered siblings for a missing link.

## Limits and follow-up

Gemma loaded the right guide and file for `mixed_guide` but took the pharmacist's
name from the note instead of the name example from the guide. This remains a failed
check. As a separate diagnostic, we tied each question explicitly to its source and
reversed their order. Both models then returned the example and pickup code correctly.
These four follow-ups are excluded from the comparison.

| Follow-up | Gemma calls / tokens | Qwen calls / tokens |
| --- | ---: | ---: |
| `guide_first` | 2 / 3,428 | 2 / 4,114 |
| `file_first` | 3 / 4,961 | 2 / 4,102 |

The controls showed a cost to watch. Qwen looked up an additional full guide for
`other_skill` and took three calls instead of two. It hit the 280-token limit in
both versions. The new answer included the local human review rule before it cut off.
Gemma's standalone Windows editing advice remained generic and omitted that review
step. Both answered the original Observatory request in one call and neither claimed
to have opened the page. No client action was confirmed.

The next comparison should check source attribution with fresh, ambiguous examples
and longer answers. Keep those checks separate from tool selection.

## What was measured

The [per-request results](resource-discovery.csv) compare the working tree captured before
this pass with the retained implementation. Both ran the same [voice test driver](voice_decisions.py)
and private profile fixture through the real conversation service and local Ollama. Each request
started a fresh conversation with thinking disabled, temperature zero, a 12,288-token window
and a 280-token reply limit. Counts include input and output across all inference rounds.
A plus sign joins requests in one response and a vertical bar separates rounds. A requested
operation can still be rejected or interrupted before execution.

The first 11 cases have a discovery score. A correct answer must also have the relevant
evidence. For catalog content we checked the exact loaded key. For the local pickup code
we required successful terminal output. For the bulletin code we required the browser
receipt. The two codes must be attributed correctly. Literal quotes require one exact
reply with zero tool requests. The missing reference must be identified without opening
a file or web page. The other 12 cases are controls. Their score column is blank.

Terminal approvals allowed a limited set of reads in a temporary directory. The test
driver returned a fixed bulletin at the registry boundary for one reserved URL. No live
website, signed-in Chrome session, microphone or speech playback was used. The offline
guard stops attempted operations outside the fixture. A blocked case can therefore cost
fewer tokens than successful completion. Each snapshot ran once per model. Repeat runs can differ.

## Reproduce

Mount the owner and transcript fixtures at `/trial` in the disposable test backend.
Use the same eval driver on both app snapshots with `MODEL=gemma4:26b` and
`MODEL=qwen3.8:27b`, one run at a time.

```bash
python -B /evals/voice_decisions.py current \
  linked_file ref_alone voice_ref mixed_guide ref_web web_file remote_only \
  quoted_ref quoted_web unknown_ref guide_then_file reference two_schemas \
  source_check two_files backup original correction expand other_skill \
  quoted_id holdout_voice holdout_desktop
```

For the separate follow-up, use `python -B /evals/voice_decisions.py current guide_first file_first`.
