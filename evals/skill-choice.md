# When should the main agent read a skill?

Local experiment, December 24, 2026. The broader goal stayed paused.

## Design

The main agent gets at most one optional suggestion on its first model call. The existing
grant-filtered catalog supplies candidate names, descriptions and procedure text for local
ranking. The ranking compares distinct words and adjacent word pairs. Phrases and terms
in the name or description carry more weight, and terms common across the visible skills
carry less. An unclear match produces no suggestion.

Only a short description and a catalog search key reach the model. It can ignore the suggestion,
retrieve the procedure, or choose another approach. The usual capability gateway checks availability
again and records the content hash if the model retrieves the skill. A suggestion authorizes
nothing and creates no action receipt. This adds no model call for classification and no new tool.

Explicit `/skill` requests, owner-reviewed procedures already selected for the turn, and the
existing Coding workflow keep priority. An ordinary reply without a match gets no additional
instructions. The search catalog still works without a suggestion. This pass ranks registered,
bundled skills only. Owner-specific reviewed instructions retain their existing discovery path.

## Comparison

How often did the model actually retrieve the intended skill on ten ordinary-language
procedure questions? Count the returned skill hash, including when the model also read a reference.
A correct answer from existing knowledge can pass a task without a retrieval.

| Variant | Gemma 4 26B | Qwen 3.8 27B |
| --- | ---: | ---: |
| Installed lean harness | 0/10 | 1/10 |
| Suggested key in tool description | 0/10 | 3/10 |
| Suggested key on the first call | 6/10 | 5/10 |
| Key and description on the first call | 9/10 | 7/10 |
| Deployed description after the desktop follow-up | 8/10 | 7/10 |

The last line uses the same comparison with the affected desktop case replaced by the follow-up.
The revised desktop description mentions expiring element IDs. Both models then retrieved the
skill on a differently worded Windows question where both had missed it. Gemma skipped the skill
on the original desktop question in the follow-up and still correctly required human review.

| Request group | Model | Baseline calls / tokens | Deployed calls / tokens |
| --- | --- | ---: | ---: |
| 10 procedure questions | Gemma | 10 / 15,130 | 18 / 29,598 |
| 10 procedure questions | Qwen | 15 / 31,618 | 20 / 41,145 |
| 12 controls | Gemma | 18 / 27,284 | 18 / 27,148 |
| 12 controls | Qwen | 17 / 31,034 | 17 / 31,102 |

The first-call cue averaged about 52 extra input tokens on Gemma and 46 on Qwen on the
procedure questions. The larger total cost comes from the lookup, the returned procedure
and sometimes another lookup for a reference. The 12 controls included 11 identical
first-call inputs per model, verified by message and tool fingerprints. Only the headline rewrite
received a suggestion. Neither model read a skill for any control, including the separate
word-count holdout. The existing explicit invocation still loaded the selected skill in one call.

## What changed in actual answers

- Both models retrieved execution evidence and called for operator review when the captured
  revision was missing. Neither baseline answer requested that review. Gemma also switched
  from treating run history as proof of a workflow edit to checking the persistence receipt.
- On the separate crashed-job question, baseline Qwen searched eight times and stopped
  after nine calls and 32,141 tokens. With the suggestion it read one procedure, answered
  in two calls and used 4,087 tokens. Gemma also retrieved the procedure. Neither needed
  to inspect a private run. This outlier is excluded from the comparison table.
- In the deployed configuration both models skipped the run-permissions skill and still
  distinguished read access from mutation and live viewing. Qwen also answered layout and
  Chrome pairing questions without loading a guide. It added unverified detail about access
  requirements in the permissions answer. A retrieved skill does not guarantee a complete
  answer either. Some long answers reached the response budget.
- Gemma sometimes repeated an exact workflow ID without performing the requested catalog
  search. Its baseline and comparison first-call fingerprints matched. No suggestion was
  made on that request. This remains a reliability issue.
- The quoted word-count holdout deliberately resembled procedure text. Both models ignored
  the skill and miscounted the eleven words when answering directly. One Qwen attempt
  proposed a correct literal shell count, blocked by the offline guard. After extending the
  fixture to permit that limited command, Qwen answered from memory on replay and again
  miscounted. An independent shell check returned eleven. The blocked attempt is retained.
- Matching depends on vocabulary overlap with registered Markdown. It can miss paraphrases
  and surface irrelevant guides. The model may disregard useful advice. Use explicit
  `/skill` when testing a specific procedure.

## Reproduction and limits

Use the [voice replay setup](lean-voice-comparison.md) with the 713-character installed profile
in both arms and the [same runner](voice_decisions.py). Set the local model in `MODEL`.
The in-memory test backend used the same seeded grants, 12,288-token context, temperature zero,
thinking off and 280-token generation cap. Each request starts a new conversation. External
actions were blocked. Only reviewed fixture reads could execute. These are voice transcripts,
not microphone or TTS tests.

```bash
python -B /evals/voice_decisions.py current \
  revision readback learning bridge lost layout channel permissions chrome desktop \
  decoy decoy2 decoy3 original declined mixed pickup backup workflow browser draft correction \
  run_skill holdout_run holdout_desktop holdout_voice holdout_quote
```

The baseline uses the snapshot before this pass. The first alternative put the proposed key
in the tool description. The second gave the model the key with a short first-call reminder.
The final version adds a bounded description and requires stronger name or description overlap.
The first ten procedure cases and twelve controls were used during development.
The explicit skill case tests the existing path. The last four cases were added after tuning
and tested only with baseline and final code. Each configuration ran once per case.
The follow-up repeated both Windows questions, the quoted control and the catalog lookup
after the desktop metadata change. Keep those retries separate from the initial holdouts.
These are small-sample observations. Outputs can vary even at temperature zero.

[Per-request calls, tokens, suggestions and retrievals](skill-choice.csv)
