# Pinned guides and spoken numbers, December 26, 2026

See the [follow-up on exact values and reply budgets](guide-accuracy.md)
for the next comparison. Its baseline is the final version below.

A guide can be selected correctly and still supply the wrong page. Of 472 pinned
guides, 290 exceeded the automatic 4,800-character limit and contained both
a code fence and a second-level heading. The previous fallback could stop in
an example or before the answer. The new preview keeps the introduction and
complete matching sections in source order. When none fits, it ends at a
complete Markdown block. Exact full lookup, grants and the two model-facing
tools stay unchanged.

## Matched transcript replay

Each row covers five requests repeated three times with new chats. Counts
include failures. Tokens include all inputs and outputs across calls.

| Model | Version | Calls | Tokens | Cases with blocked command attempts | Complete correct answers |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Original | 15 | 51,188 | 0 | 3/15 |
| Gemma 4 26B | Final | 15 | 40,586 | 0 | 12/15 |
| Qwen 3.8 27B | Original | 21 | 78,357 | 9 | 3/15 |
| Qwen 3.8 27B | Final | 15 | 45,384 | 0 | 12/15 |

The final runs used 20.7% fewer tokens for Gemma and 42.1% fewer for Qwen.
Neither model attempted a tool call in the final 30 transcript turns.
Both reached the requested section on all 12 guide questions per model.
These are repeated prompts, so they measure consistency on a small set.

The control was scored separately for relevance. Both originally answered
**40** but received an unrelated pull-request guide because the compound name
contained “to”. Neither final model received it. A metadata-only scan found zero
automatic pinned selections across 136 earlier requests, including two that
named built-in guides. This checks false positives in that set only.

- **Slide preview** requires 150 DPI and `slide-01.jpg` for 12 pages. Gemma
  omitted the zero in all three runs despite seeing the rule. Qwen preserved it.
- **Comment reply** requires `comment.py` and `--parent 7`.
- **Page rotation** requires the guide’s `qpdf` and `pdftk` examples for page 1.
- **Workbook copy** requires separate cached-value and formula-preserving
  reads, macro preservation on the copy and a complete answer. Gemma
  completed all three. Qwen reached 280 output tokens on all three, so they
  remain incomplete even when the required flags appeared.

The original Gemma replies missed the relevant example or invented a helper.
Qwen tried to inspect local files. The disposable fixture refused these calls.
A separate experiment moving the excerpt into the user message helped Gemma
with the filename but reintroduced command attempts for Qwen on two requests.
That experiment was discarded. The final version keeps the original location
and identifies the loaded excerpt in fewer words.

## Speech loopback

**12/12 passed** across both models, three questions, a recording upload
and a paired WebSocket per question. Each answer took one model call with
no tool calls or reviews. From commit to first server PCM, the six WebSocket
samples ranged from 1.88 to 2.42 seconds. This excludes physical playback.
The six answers per model used 9,018 tokens for Gemma and 11,040 for Qwen.

The questions asked for the image resolution (**150**), the number of files
linked by Word comments (**6**) and the corrected platform (**8**, no guide).
A pass requires the correct saved and decoded answers, matching automatic
section evidence for the two guide questions, no calls, no pending review
and no tool effects. The paired stream also checks PCM completion.

In the first trial, extra words between heading terms pulled in general QA
instructions. The recognizer also returned “ain’t” for an isolated spoken
**8** on both transports. Adding sentence-final punctuation during English
Piper playback resolved that ambiguity. A separate check compared 16 numeric
inputs including zero, multi-digit values and a leading-zero identifier.
Saved text stays unchanged.

## Reproduction and limits

Use [the voice instructions](README.md#pinned-guide-questions-by-voice) for the
in-memory owner, Piper Jarvis, Faster Whisper small.en and the two audio paths.
The request recordings are synthetic. WebSocket frames use a test client.
The check does not cover a physical microphone, wake detection, echo,
network delay, hearing the speaker or a screen-off phone.

For the transcript trial use the [private owner fixture](evidence-check.md#method)
with the same read-only collection and terminal-first settings. Run the same
evaluation scripts against the application at `032ef60` and the modified application.
Use `gemma4:26b` and `qwen3.8:27b` in turn. Both use temperature zero,
thinking off, 12,288 context, routing off and no fallback. Transcript trials cap
output at 280 tokens. The separate audio trial allows 1,024. Do not combine costs.

```powershell
$cases = @("slide_preview","word_reply","sheet_copy","page_turn","late_train") * 3
python /evals/voice_decisions.py current @cases
```

Review the answers against the installed guides. The replay logs attempts and
usage, and its exit status alone does not grade accuracy. Keep owner data local.
Use the [manual checklist](../docs/ollama-voice-assistant-uat.md#owner-session-in-assistant)
for physical acceptance.
