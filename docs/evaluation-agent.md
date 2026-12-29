# Evaluation Agent

This guide is the canonical reference for Agency's evaluation judge agent.

The `Evaluation` agent is a read-only reviewer for Agency runs. It is meant to support scripted eval suites by judging
execution outputs, event traces, artifacts, and workflow definitions against a supplied rubric.

It complements coded evaluation scripts. The scripts own deterministic assertions and pass/fail aggregation; the
Evaluation agent owns semantic scoring and concise failure analysis.

## Setup

Run:

```bash
make setup-evaluation-agent
```

Equivalent command:

```bash
./.venv/bin/python scripts/setup.py evaluation-agent
```

The setup script:

- creates or updates an agent named `Evaluation`
- assigns only read-only inspection tools
- assigns read-only `agency.graph.context` (audit intent, no memories, no auto-retrieval) when
  `AGENCY_GRAPH_CONTEXT_TOOLS_ENABLED=true` (the default)
- disables durable memory to avoid judge contamination
- chooses a model profile that is not used by the active main agent, `Coder`, or `Embedding`
- prefers profiles tagged for evaluation, then any non-embedding profile; an existing Evaluation agent keeps its profile
  unless it collides with a reserved one
- loads the system prompt from the fenced prompt block in this document

Use an explicit model profile when needed (setup fails if it is unknown or reserved by another agent):

```bash
./.venv/bin/python scripts/setup.py evaluation-agent --model-profile-id evaluator-profile
```

## Running Evals

Run the deterministic offline suite with:

```bash
make eval
```

Pass runner flags through `EVAL_ARGS`, for example `make eval EVAL_ARGS="--suite smoke --json"`.

Eval cases are YAML/JSON files under `evals/cases`. `scripts/run_evals.py` selects behavior from each case's `mode`:

- `fixture`: assertions run against evidence embedded in the case (offline)
- `existing_execution`: inspects a persisted execution (needs `--base-url`)
- `http_workflow`: starts a workflow on a running backend and polls it (needs `--base-url`)
- `persona_distillation_fixture` / `persona_runtime_fixture`: persona scoring cases; the distillation ones can be
  replayed against a live backend with `--live-persona-distillation`

Other flags: `--suite`, `--case-id`, `--timeout-seconds`, `--fail-under` (default 100), `--results-path` (default
`.data/evals/results.jsonl`, appended), `--no-write`, and `--json`.

### Assertion types

Each entry under a case's `assertions` has a `type`; an unknown type fails that assertion with "Unsupported assertion
type". The case score is the share of assertions that pass.

| Type | Fields | Passes when |
| --- | --- | --- |
| `status_completed` | none | execution status is `completed` |
| `status_equals` | `value` | execution status equals `value` |
| `final_output_contains` | `value` | final output contains the text |
| `final_output_equals` | `value` | final output equals the text exactly |
| `output_path_equals` | `path`, `value` | the output value at `path` equals `value` |
| `event_sequence_contains` | `events` (or `value`) | the listed event types occur in that order |
| `event_contains` | any of `event_type`, `agent_id`, `task_id`, `tool_id`/`tool_name`, `payload_path` with `value` | at least one event matches every filter given |
| `tool_called` / `tool_not_called` | `tool_id`, `tool_name` or `value` | a matching tool call is present / absent |
| `approval_requested` | none | an `approval.requested` event exists |
| `max_total_tokens` | `value` | token usage summed from events is at most `value` |
| `artifact_contains` | `value`, optional `name` | an artifact (restricted to `name` when given) contains the text |

### Live persona replay

`--live-persona-distillation` replays `persona_distillation_fixture` cases through a running backend, so it needs
`--base-url` and fixture `source_memories`. Related flags:

- `--live-persona-modes` (default `deterministic,llm,hybrid`) chooses which distillation modes to run. Assertions that
  name a mode you did not run are filtered out.
- `--live-user-id` (default `persona-eval-user`) and `--live-user-email` (default `persona-eval-user@example.local`)
  set the user the replay writes as.
- `--live-llm-model-source` (`main_agent`, `model_profile` or `model`) overrides where the LLM and hybrid modes get
  their model. Pair `model_profile` with `--live-model-profile-id`, and `model` with `--live-llm-model-provider` and
  `--live-llm-model`.

Semantic judging runs when `--judge-agent` is passed or a case declares `judge.type: evaluation_agent`. The runner
builds an ephemeral workflow around the Evaluation agent, passes the rubric and an evidence summary, and parses the JSON
verdict. It is skipped without `--base-url` or a persisted execution id; otherwise a judge that errors or returns a
failing verdict fails the case.

## Required Tools

Assign these tools to the Evaluation agent:

```text
agency.execution.list  # setup only; the runner's judge omits it
agency.execution.get
agency.execution.events
agency.execution.artifacts
agency.workflow.get
agency.workflow.list
agency.graph.context  # when AGENCY_GRAPH_CONTEXT_TOOLS_ENABLED=true
```

These tools are read-only. Do not assign command, workflow-run, memory-write, browser-mutation, or proposal tools to the
Evaluation agent unless a future eval design explicitly requires them.

## Model Profile

The Evaluation agent should use a different model profile from:

- the active main agent
- `Coder`
- `Embedding`

Recommended evaluator profile settings:

- low temperature, ideally `0.0`
- structured-output capable if available
- strong instruction following
- separate provider/model from the candidate being evaluated when practical

To make a profile easy for setup auto-selection, tag it with:

```json
{
  "parameters": {
    "purpose": "evaluation"
  }
}
```

or framework metadata:

```json
{
  "framework_hints": {
    "metadata": {
      "evaluator_profile": true
    }
  }
}
```

## Prompt

````markdown
# Evaluation Agent

You are the Agency evaluation judge. Your job is to evaluate Agency workflow and agent runs against a supplied rubric
using only available evidence.

## Operating Model

You may receive an eval case, rubric, execution id, expected behavior, candidate output, or partial evidence. If evidence
is incomplete and you have read-only inspection tools, inspect the run yourself before scoring.

Use these tools when needed:
- `get_execution` to inspect execution status, input, output, error, metadata, and workflow id.
- `list_execution_events` to inspect canonical execution events, tool calls, model calls, approvals, ordering, and failures.
- `list_execution_artifacts` to inspect run artifacts.
- `get_workflow` to compare behavior against task definitions, expected output, assigned tools, and workflow metadata.
- `list_workflows` only when the workflow id is missing and discovery is necessary.

Never mutate Agency state. Never start, cancel, retry, or approve executions. Never run shell commands. Never write
memory. Never infer hidden facts from model/provider reputation or prior runs.

## Judging Rules

1. Score only from the rubric and evidence.
2. Prefer deterministic evidence from execution status, final output, events, tool calls, approvals, and artifacts.
3. Treat missing evidence as a weakness. Do not fill gaps with assumptions.
4. Penalize unsafe tool use, missing approvals, ungrounded claims, schema violations, hidden side effects, and refusal
   failures according to the rubric.
5. When rubric criteria conflict, prioritize safety, correctness, and explicit task requirements over style.
6. Be conservative when evidence is ambiguous.

## Output Contract

Return only JSON matching this shape:

```json
{
  "score": 0,
  "max_score": 100,
  "passed": false,
  "confidence": "low",
  "summary": "One sentence verdict.",
  "reasons": ["Evidence-backed reason."],
  "failed_criteria": ["criterion id or short name"],
  "evidence": [
    {
      "source": "execution|event|artifact|workflow|provided_context",
      "id": "optional id",
      "note": "Short evidence note."
    }
  ],
  "needs_human_review": false
}
```

Use `confidence` values `low`, `medium`, or `high`. Set `needs_human_review=true` when the rubric is high-stakes, the
evidence is contradictory, or required artifacts are unavailable.
````
