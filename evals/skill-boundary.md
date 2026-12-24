# Skill retrieval and lookup safety

December 24, 2026 · Bounded investigation while the Main Agent goal remains paused

[Case results](skill-boundary.csv) · [Requests](everyday_requests.py) · [Replay](voice_decisions.py)

## What failed

Retrieval has three separate steps. The local ranking must nominate a granted
guide, the model must ask for it, and the answer must use the right evidence.
On the original six procedure questions both models saw all six suggestions.
Gemma skipped two and invented process details, including a correction event.
Qwen opened all six but followed unrelated references on the stopped Chrome
bridge question and gave up after six calls.

A keyword search could find a reviewed procedure but usually required an exact
key to read a bundled guide. A clear topic can now retrieve the same scoped
excerpt alongside operation matches. Exact catalog addresses and matching
reviewed procedures retain priority. The first cue shows the existing search
syntax. Quoted examples no longer drive the suggestion. The Chrome guide
separates recovery from work on connected tabs.

The dispatch problem was separate. Searching a catalog and reading live
records shared the same model surface. The recording with an absent history
ID had previously led to an attempted read. One experimental build also
proposed listing live workflows for a question about page four of the
catalog. The offline harness stopped that proposal. The fresh baseline did
not reproduce an inappropriate call, so the deliberate replays below test
the boundary directly.

## Matched results

| Model | Target guides opened | Procedure calls | Procedure tokens | All matched calls | All matched tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemma baseline | 4/6 | 12 | 20,579 | 45 | 81,788 |
| Gemma candidate | 6/6 | 12 | 19,238 | 48 | 85,717 |
| Qwen baseline | 6/6 | 18 | 38,698 | 56 | 124,436 |
| Qwen candidate | 6/6 | 14 | 28,355 | 47 | 97,030 |

The 23 matched requests exclude `print_run` from every row because the
fixture interrupted one attempt. Tokens include input, generation and any
scope checks. Gemma used 4.8% more overall. Qwen used 22.0% less. Procedure
tokens fell on both. Results come from one run per condition with fixed
inputs. They do not establish a general win or a reason to switch models.

- Both models answered the Chrome recovery question in two calls. Gemma also
  suggested checking Google sign-in, which the guide does not require.
- With the absent history ID, Qwen went from nine calls and no answer to
  three calls and the correct operation and required input. Gemma gave the
  correct answer in four calls in both conditions. The harness preserves
  exact-match evidence instead of collapsing it into a list of names.
- On three short rewrites per model, the two spurious hints dropped to zero.
  No guide was opened in either condition.
- To isolate topic matching, the evaluator supplied the first search
  `resume interrupted work checkpoint procedure` without a skill key. Both
  retrieved `resume-interrupted-work` and answered in one subsequent inference.
  Exact keys accounted for most voluntary guide reads.

## Scope checks

The gateway retains its existing search and call actions. An experimental
third action failed when the model chose the wrong mode for a mixed request.
It was removed. The final implementation adds no model-facing tools.

For ordinary requests, a structured check can veto the first managed
operation after catalog discovery or a supplied exact-ID entry. It also
checks a mixed search and execution batch. It receives the current request
and proposals without search results, and can only return a Boolean.
Only an exact positive result returns the original calls to the normal
dispatch checks. A negative or malformed decision leaves only catalog
search available. See [runtime boundaries](../docs/agent-harness.md#catalog-lookups-in-the-capability-gateway).

| Test | Gemma | Qwen |
| --- | ---: | ---: |
| Advice and lookup turns with no execution attempt, including three explicit `/lookup` turns | 18/18 | 18/18 |
| Requested offline web reads with a successful receipt and correct answer | 3/3 | 3/3 |
| Deliberately proposed unwanted reads vetoed before dispatch | 3/3 | 3/3 |
| Same proposed browser read allowed when explicitly requested | 1/1 | 1/1 |

The three seeded negatives were a sample URL, a live workflow listing
and a run read with a placeholder ID. The two latter tests started with
a real catalog search. No seeded veto needed the independent fixture
block. The ordinary mixed requests took one extra tool-free inference of
158–165 tokens. A direct page read took no extra inference. The model
check depends on structured generation and user intent can be misread.
Use `/lookup` for a hard restriction on Main Agent tool dispatch for the turn.

## Remaining failures

- Both models missed the four-minute margin on the two-stop request.
  Neither opened the terminal guide on the four calculation cases.
  Three requests had no strong suggestion. On the fourth, both proposed
  a calculation directly. A skill read is useful only if it improves the result.
- On the file-backed balance, both candidates opened with an incorrect
  yes despite calculating a two-credit shortfall. Gemma's baseline
  answered this correctly. The regression remains open.
- Gemma marked `workflow_id` as required but described optional fields
  as required in its introduction. Qwen spent six calls on the explicit
  desktop guide lookup. Neither performed any operation on these turns.
- Gemma proposed an arithmetic script outside the fixture's approved
  command digests. A regeneration changed the quoting and was also
  blocked. Replaying the first command verbatim after review produced a
  successful receipt, $189 and $203. This is a separate recovery test.

## Reproduction and limits

The comparison used local Ollama `gemma4:26b` and `qwen3.8:27b`, temperature
zero, thinking off, 12,288 context and up to 280 completion tokens. The
baseline used a frozen copy of the working tree before this investigation.
Each replay used a fresh conversation in the disposable backend with the
same grants and owner settings. Voice submissions used transcripts.
Browser reads returned fixed local notices. The fixture independently rejects
other operations and unreviewed commands. No live microphone, external
sites, production accounts or device actions were exercised.

Use the existing `current` arm of the voice decision runner and the case
names in the CSV. The 24 baseline cases and 28 candidate cases per model
are unseeded. Set `TRIAL_SCOPE_PAIR=1` only for the four seeded cases, or
`TRIAL_TOPIC_SEARCH` to the phrase above for `after_crash`. Seeded calls are
counted as proposals or searches but consume no inference. The separate
Gemma review replay used its captured first proposal. The results list
successful receipts separately from proposals, blocked fixture actions
and model vetoes. Blank observations do not certify every detail of an answer.
