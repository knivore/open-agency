# Verifying a numerical answer before delivery

December 24, 2026 · [Per-request results](independent-verification.csv) · [Earlier evidence check](evidence-check.md) · [Requests](everyday_requests.py)

## Which verification method helped?

A correct calculation can still answer the wrong question. In one trial the model subtracted two fares and omitted the refund. Python evaluated that expression accurately. The missing term determined the wrong verdict.

| Experiment | Gemma 26B | Qwen 27B | Observation |
| --- | ---: | ---: | --- |
| Draft-free second answer, 13 requests each | 9/13 | 9/13 | Five good drafts became wrong and two bad drafts improved |
| Existing Agency on eight calculations each | 8/8 | 7/8 | 29,541 total tokens and no command approvals |
| Same eight with a terminal cue | 8/8 | 6/8 | 40,747 total tokens and seven reviewed commands |

**Keep terminal use optional.** The terminal cue raised token use 37.9% on this sample.
Gemma invoked Python twice, Qwen five times. Qwen omitted a refund in one expression
and a repeated duration in another. The cue did not force a call. The usual review
and result handling still applied.

**Keep the draft available for comparison.** In the draft-free pilot, the verifier received the
request and any complete file text and generated a calculation and answer. Its proposed
answer replaced the draft when present. It sometimes repaired an omission, but also
replaced a correct two-minute delay with 22 minutes to spare. Both models missed the same
reversed entry. The pilot also used shorter first-turn wording, so the direct evidence
for the replacement policy is the change from each pilot's own draft to its final answer.

## What changed in Agency

- A numerical revision needs a link from an original input to the proposed calculation
  and from that calculation to the replacement. A check that only returns commentary
  such as “The draft is correct” keeps the user's answer intact. The runtime records
  `check_inconclusive` when it declines a proposed revision. It adds no retry or tool.
- Numerical text requests use the existing active-turn instruction to put the
  calculation before the decision. The requested format still takes priority.
- The existing terminal description suggests trying workspace-relative files first
  for bare filenames. A missing sibling of a granted catalog ID supplies no file
  hint. An explicit path remains a file. The tool list, schemas and approvals stay
  the same. This is guidance. Only the isolated fixture blocked broad file searches.

## Main comparison

| Model and channel | Passes before → after | Calls before → after | All tokens before → after |
| --- | ---: | ---: | ---: |
| Gemma 26B voice transcript | 42/44 → 42/44 | 95 → 95 | 121,693 → 121,437 |
| Gemma 26B text | 6/6 → 6/6 | 10 → 10 | 9,085 → 8,560 |
| Qwen 27B voice transcript | 38/44 → 40/44 | 82 → 87 | 119,730 → 125,844 |
| Qwen 27B text | 4/6 → 4/6 | 10 → 10 | 11,378 → 11,104 |
| **Total** | **90/100 → 92/100** | **197 → 202** | **261,886 → 266,945** |

The measured gain came from file access. Qwen read the requested volunteer schedule,
admission rules and collection notice in the workspace. The earlier broad searches
were stopped by the fixture. Across both models there were 28 reviewed commands,
up from 25. The new three were the requested file reads. There were zero fixture
blocks in the final candidate. Qwen also regressed on a seat count despite an
identical first model input. Both models passed 11/12 additional voice requests.

The checks took 13,261 tokens across 51 candidate turns. Six drafts changed.
Five errors were repaired (Gemma travel, allowance, firing duration and transit
balance, and Qwen firing duration). One Gemma balance remained wrong. The check
kept 44 drafts and declined one proposed change as inconclusive. These numbers
measure draft-to-answer changes within the candidate. The previous build already
checked drafts, so they do not establish an improvement in numerical accuracy.

The total cost grew 1.9%. First inputs increased by four tokens on ten file
requests per model and one token on four text requests per model. All other first
input sizes were unchanged. Average growth was 0.88 token per request. No new
tools, model name branches or extra review rounds were added.

### Open failures

- Gemma counted a reversed entry and mishandled a pending debit on `card_ok`.
  The intended purchase leaves two credits. On `unpriced` it applied a per-order fee
  three times. The pass price was unknown and the correct ceiling was 19.
- Qwen voice omitted a refund on `allowance`, answered `unknown_rate` with an
  unsupported opening refusal and added punctuation to the number on `literal`.
  On `guest_list` it found two unused seats when every seat was taken.
  The request supplied only two distinct values in digits,
  below the threshold for review. A separate replay of the reviewer with this
  draft still accepted the wrong answer.
- Qwen text continued to omit one travel leg in the main verdict on `fit` and gave
  conflicting verdicts on `equal_limit`. It handled both correctly in voice.
  Matching digits do not prove a sound interpretation. In particular the check
  cannot verify signs, units, or whether a change has already been counted.

The next acceptance step is a fresh owner-led trial with real speech, measuring
time to first audio and checking the resulting action receipts separately from the
spoken conclusion. These results support continuing UAT. They do not justify
autonomous action on an unverified calculation.

## Method and limits

Local Ollama served `gemma4:26b` and `qwen3.8:27b` through a disposable Agency backend.
The profile used temperature zero, thinking off, 12,288 context tokens and at most
280 generated tokens per call. Every case started a fresh conversation. The main
comparison uses 32 earlier voice requests, 12 additional voice requests and six text
replays per model. The baseline reuses the earlier candidate logs including the
single post-adapter rerun for `short_fact`. The additional 12 ran against a frozen
copy of that application. The folder included three extra synthetic files for this
investigation, so directory listings can differ from the older logs.

The CSV includes 200 main results, 26 draft-free pilot turns and 16 terminal-cue
turns. `reviews` counts command approvals and `check_tokens` includes input and output
for the verification call. Scores are manual. Incorrect first verdicts, wrong margins,
unqualified certainty, disallowed operations and failure to honor exact output all
count as misses. A conditional answer with a correct threshold can pass. A later
self-correction does not erase an incorrect opening.

Use the [disposable setup](evidence-check.md#method) with the same private owner and
page files. Run the [replay](voice_decisions.py) with `current` and the relevant
case IDs. Use `terminal` to repeat the terminal-cue comparison. The discarded
draft-free prototype is documented here and has no runtime switch. Additional
prompt experiments were exploratory and excluded from the paired totals.

These development requests were seen during iteration. One replay per case cannot
establish a general accuracy rate. Synthetic transcripts exercise voice routing.
The replay did not measure microphone recognition, first audible speech, device
playback or behavior on real external sites. No running profile was changed.
