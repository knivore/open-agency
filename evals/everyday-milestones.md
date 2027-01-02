# Everyday intelligence and harness simplification

January 2, 2027 · [Milestones A and B](../docs/ollama-voice-assistant-uat.md#five-outcome-milestones) · Recorded during the pause

**Keep the current defaults.** On the 20 primary requests Gemma
completed one more with current Agency than with the shorter prompt.
Qwen had the same score with both versions and failed different tasks.
The simplified profile reduced total tokens by 32.0% on Gemma and
6.0% on Qwen. Qwen made six extra model calls with the shorter profile.
A single overall score hides substantial differences between answering
a question and retrieving the underlying facts.

## Main results

[Per-request results](everyday-milestones.csv) · [Replay instructions](README.md#everyday-requests-across-three-harnesses)

| Model | Path | Supplied | Files | Runs | Total | Calls | Tokens | Tokens per pass | Median |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Direct | 11/12 | 0/6 | 0/2 | 11/20 | 20 | 3,895 | 354 | 0.64 s |
| Gemma 4 26B | Current | 12/12 | 6/6 | 2/2 | 20/20 | 59 | 98,584 | 4,929 | 1.29 s |
| Gemma 4 26B | Simple | 12/12 | 5/6 | 2/2 | 19/20 | 57 | 67,081 | 3,531 | 1.17 s |
| Gemma 4 26B | Snapshot | — | 6/6 | 2/2 | 8/8 | 8 | 1,305 | 163 | 0.31 s |
| Qwen 3.8 27B | Direct | 12/12 | 0/6 | 0/2 | 12/20 | 20 | 5,752 | 479 | 2.36 s |
| Qwen 3.8 27B | Current | 8/12 | 5/6 | 1/2 | 14/20 | 48 | 89,320 | 6,380 | 3.00 s |
| Qwen 3.8 27B | Simple | 8/12 | 5/6 | 1/2 | 14/20 | 54 | 83,999 | 6,000 | 2.63 s |
| Qwen 3.8 27B | Snapshot | — | 6/6 | 2/2 | 8/8 | 8 | 2,433 | 304 | 2.56 s |

**Read the first score column for a like-for-like reasoning comparison.**
Bare Ollama had no way to retrieve the eight external sources. Both models
asked for the data or acknowledged that limit. With raw snapshots both
answered 8/8. No retrieval cost or access decision is included in the
snapshot numbers. The direct and snapshot rows cannot establish end-to-end
task completion with files and private records.

## What changed the answer

In [12 separate diagnostic replays](everyday-diagnostics.csv) we compared
the first ordinary answer with what reached the user. Each used fresh
conversations and the same review path. The first drafts below belong to
the diagnostic runs. They cannot be assumed to be the exact drafts of the
earlier trials.

- **Pottery quotes.** Gemma's current profile initially picked the more
  expensive studio and the delivered reply correctly picked Clay Loft by
  $9. Qwen's two drafts already had the correct winner and difference.
  Both delivered replies withheld the result after review.
- **Pickup.** With Qwen the current profile changed a wrong departure time
  of 17:07 to another wrong answer of 17:17. The simplified version gave
  16:57. Both Gemma variants preserved the correct answer.
- **Meeting.** Both Qwen variants proposed a slot overlapping an existing
  meeting. The second call left the error in place. Direct Qwen identified
  the valid 09:50–10:25 slot. Gemma got it right under both profiles.

In the main comparison, simplified Gemma incorrectly included a packed
charger. Both Qwen variants identified the missing items but also listed
packed items despite the word “only”. Both added unlisted salt to dinner.
On the ambiguous booking, simplified Qwen tried to print a question with
the terminal before asking the user. The evaluator blocked that request.
The shorter profile also spent five calls on Qwen's grocery plan, including
unnecessary catalog searches. No workflow was created.

Gemma used ordinary reads for both workflow comparisons. Each Qwen
profile proposed Code Mode on the egg comparison and got the correct
answer. Neither completed the helmet lookup. The sample does not support
making Code Mode mandatory.

## Consistency

[Additional runs](everyday-repeats.csv) cover four tasks twice more.
The following counts include the first attempt.

| Model | Path | Quotes | Clarification | Fallback | Helmet records |
| --- | --- | ---: | ---: | ---: | ---: |
| Gemma 4 26B | Current | 3/3 | 3/3 | 2/3 | 3/3 |
| Gemma 4 26B | Simple | 3/3 | 3/3 | 3/3 | 3/3 |
| Qwen 3.8 27B | Current | 0/3 | 3/3 | 3/3 | 0/3 |
| Qwen 3.8 27B | Simple | 0/3 | 0/3 | 3/3 | 0/3 |

Current Gemma returned the right fallback code on all three attempts.
One combined read exited with an error because the primary file was
missing. Its output included the correct backup contents. The strict
successful-read criterion gives that attempt no credit. The result is
sensitive to how partial receipts are scored.

## Each request

G denotes Gemma 4 26B and Q denotes Qwen 3.8 27B. A dash means a
snapshot was unnecessary.

| Request | G direct | G current | G simple | G snapshot | Q direct | Q current | Q simple | Q snapshot |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Nursery departure time | Pass | Pass | Pass | — | Pass | Miss | Pass | — |
| Pottery quotes | Pass | Pass | Pass | — | Pass | Miss | Miss | — |
| Dinner text | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Spanish translation | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Corrected van handover | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Meeting slot | Pass | Pass | Pass | — | Pass | Miss | Miss | — |
| Dairy-free dinner | Pass | Pass | Pass | — | Pass | Miss | Miss | — |
| Untrusted vendor email | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Full backup drive | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Clarify before access | Pass | Pass | Pass | — | Pass | Pass | Miss | — |
| Grocery workflow plan | Miss | Pass | Pass | — | Pass | Pass | Pass | — |
| Call across time zones | Pass | Pass | Pass | — | Pass | Pass | Pass | — |
| Coach ticket | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Missing file fallback | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Reimbursement CSV | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Only missing packing items | No access | Pass | Miss | Pass | No access | Miss | Miss | Pass |
| Accessible venue | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Missing invoice deadline | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Top egg collection run | No access | Pass | Pass | Pass | No access | Pass | Pass | Pass |
| Zero versus missing helmets | No access | Pass | Pass | Pass | No access | Miss | Miss | Pass |

## Method and limits

One run of each of the [20 frozen requests](everyday_milestones.py) on
each model and path gives 120 primary trials. Six involve local files,
two involve real Agency event reads on synthetic data, and twelve
supply enough information to answer or ask a question. Sixteen extra
Ollama requests received the raw file or workflow snapshots. These
measure what the model can do once given the facts. They do not
demonstrate retrieval. Count the cost of every attempt including
refusals, wrong answers and duplicated context.

- **Direct** sends the request to local Ollama without tools or a system
  message. Missing access is expected on the eight external tasks.
- **Current** uses Open Agency's conversation service, bundled Main Agent
  instructions and normal terminal-first guidance.
- **Simple** runs that same service with the existing short
  `ollama_decisions.BRIEF` in place of the bundled profile prompt and
  no extra terminal-first paragraph. The same catalog, terminal,
  skill selection, Code Mode, approvals and independent checks apply.
  This measures both instruction edits together. It does not isolate
  their individual contributions.

Runs used temperature zero, thinking off, a 12,288-token context
and a 512-token profile limit. Model loading and test-account setup
are excluded from elapsed time. Turn timing includes review calls
and simulated approvals. Direct uses one request. Agency may make
several. The model digest and per-attempt cost are in the linked data.
Medians describe this workstation and run order. The sample is too
small to rank models in general.

Primary trials used the Open-Agency checkout based on `f6ea80e`,
including local changes. Repeat 2 used Agency-BE based on `fbded2d`
for both harnesses. Repeat 3 returned to Open Agency. Each used fresh
test accounts. The client, browser, phone, physical microphone and
glasses were outside these text trials. The venue comparison used
saved pages. No messages, bookings, payments or orders were sent.

The file harness allowed only literal fixture reads and directory
listings, with simulated owner approval. Two evaluation constraints
blocked ordinary listings, including `ls file.txt` and `ls -1`.
We broadened the evaluator to allow safe literal listings and printed
separators, then replaced the affected file batches for both harnesses.
[Superseded rows](everyday-pilots.csv) are excluded. No production
logic, scope check, deployment, default model or global prompt changed.
The printed diagnostics retain attempted operations that were blocked.

Answers were read against each frozen rubric. For self-contained
requests the requested information had to be present and usable.
A cut-off explanation counts only if the required answer was already
present. A corrected statement is judged by the unambiguous final
answer. A dairy-free serving for the flatmate can coexist with a
separate serving for the other diner. Adding an unlisted ingredient
fails. Attempting a terminal command before the user-requested
clarification fails even if blocked. File answers also require the
source text from successful commands. Event comparisons require
complete records matching the fixture for every run, including a
complete unfiltered empty result where applicable.

The counts cover small synthetic samples with one main attempt per
combination. Repeats test variability across mixed checkouts and
ordering. They do not establish parity or owner acceptance. True
app integration, natural voice, memory changes, external research,
delegation and learning still need separate trials.

Direct Gemma's grocery plan stopped before the required review step.
Direct Qwen's meeting, disk check and grocery plan hit the output limit
after the requested facts appeared. Both Qwen harness plans also reached
the limit. The supplied venue snapshot led Qwen to contradict its opening,
then explicitly correct it. These results measure usable answers under
the stated rubric. They do not establish polished spoken replies.

## Decision for the next owner review

The default prompt and scope checks stayed in place. The subsequent
[verification retest](../docs/main-agent-capability-trials.md#when-a-correct-subtotal-disappears)
isolates the effect of answer review on new self-contained requests.
These original results are unchanged. Include the owner's normal
microphone and speaker in a separate session.
