"""Exercise the workflow supervisor against synthetic run history with a real local model."""
import argparse
import asyncio
import json
import os

from app.api.context import create_test_api_context
from app.domain import AgentDefinition, ModelProfileDefinition, TaskDefinition, WorkflowDefinition, WorkflowNodeDefinition
from app.llm.ollama import OllamaModelClient
from app.services.workflow_reviews import WorkflowReviewService


async def trial(args):
    context = create_test_api_context()
    profile = ModelProfileDefinition(
        id="review", name="Synthetic review", model=args.model, provider="ollama", base_url=args.url,
        context_window=args.context, fallback_strategy="disabled", temperature=0,
        parameters={"think": False, "num_ctx": args.context, "request_timeout_seconds": 180,
                    "cuda_recovery": "retry"},
    )
    agent = AgentDefinition(id="supervisor", name="Supervisor", model_profile_id=profile.id)
    workflow = WorkflowDefinition(
        id="synthetic", name="Inventory", entrypoint="first",
        nodes=[WorkflowNodeDefinition(id="first", name="Check", node_type="task", task_id="check", agent_id=agent.id)],
        agent_definitions=[agent],
        task_definitions=[TaskDefinition(id="check", name="Check", description="Verify inventory",
                                         agent_id=agent.id, instructions="Reject rows without an item code.",
                                         expected_output="All accepted rows must include an item code.")],
    )
    stats = {}

    class Observed(OllamaModelClient):
        async def agenerate_structured(self, messages, **kwargs):
            view = json.loads(messages[1].content)
            ids = {e["id"] for e in view["events"]}
            if not expected_ids <= ids or "private-fixture" in messages[1].content:
                raise RuntimeError("Missing run evidence or unredacted fixture")
            reply = await super().agenerate_structured(messages, **kwargs)
            stats.update(sent_chars=len(messages[1].content), events=len(ids), usage=reply.usage,
                         load_ms=reply.provider_timing_ms.get("provider_load_ms"))
            return reply

    await context.model_profile_repo.save(profile)
    context.llm_provider_registry.register("ollama", Observed)
    client = context.llm_provider_registry.resolve(profile)
    if not client.local_inference_configured:
        raise RuntimeError("Use local Ollama inference.")
    await asyncio.to_thread(client.require_installed_model)
    service = WorkflowReviewService(context)
    failures = []
    expected_ids = {"failure", "end"}
    for rows in (0, 100):
        invalid = {"row": 7, "item_code": "", "quantity": 11}
        events = [{"id": "failure", "event_type": "tool.call.failed", "task_id": "check",
                   "payload": {"error": "Validation skipped. Row 7 was accepted without an item code.",
                               "api_key": "private-fixture"}}]
        events.extend({"id": f"entry-{i}", "event_type": "tool.call.completed", "task_id": "check",
                       "payload": {"items": [{"item": j, "description": "ordinary inventory"} for j in range(200)]}}
                      for i in range(rows))
        events.append({"id": "end", "event_type": "execution.failed",
                       "payload": {"error": "Audit failed. An invalid row was accepted."}})
        evidence = {"workflow": workflow.model_dump(mode="json", exclude_none=True),
                    "execution": {"id": "trial", "workflow_version_id": "synthetic:v1", "status": "failed",
                                  "input_payload": {"items": [invalid]},
                                  "output_payload": {"accepted": [invalid], "report": ["inventory " * 800] * rows}},
                    "events": events, "trigger_event_id": "end"}
        decision = await service._generate(agent, profile.id, workflow, evidence)
        print(json.dumps(dict(model=args.model, raw_chars=len(json.dumps(evidence)), **stats,
                              outcome=decision.outcome, citations=decision.evidence_event_ids,
                              diagnosis=decision.diagnosis[:250])), flush=True)
        if not {"failure", "end"}.intersection(decision.evidence_event_ids):
            failures.append("No relevant event cited")
        if rows and (decision.outcome != "needs_review" or decision.confidence != "low"
                     or decision.task_changes or decision.lesson):
            failures.append("Partial evidence led to an unsupported conclusion")
        if not rows and decision.outcome != "failed":
            failures.append("Expected a failed verdict for a complete run")

    # Only the older observation changes. The latest row and the completion both look successful.
    expected_ids = {"earlier", "latest", "end"}
    for code, expected in (("P18", "passed"), ("", "failed")):
        events = [{"id": identity, "event_type": "monitor.finding.created", "task_id": "check",
                   "payload": {"category": "receipt", "severity": "medium", "api_key": "private-fixture",
                               "evidence": {"accepted_row": {"row": row, "item_code": value}}}}
                  for identity, row, value in (("earlier", 1, code), ("latest", 2, "W22"))]
        events.append({"id": "end", "event_type": "execution.completed",
                       "payload": {"accepted_count": 2}})
        evidence = {"workflow": workflow.model_dump(mode="json", exclude_none=True),
                    "execution": {"id": "paired", "workflow_version_id": "synthetic:v1",
                                  "status": "completed", "output_payload": {"accepted_count": 2}},
                    "events": events, "trigger_event_id": "latest"}
        included = []
        decision = await service._generate(agent, profile.id, workflow, evidence,
                                           related_findings={"earlier"}, included_findings=included)
        print(json.dumps(dict(model=args.model, expected=expected, **stats, outcome=decision.outcome,
                              citations=decision.evidence_event_ids, included=included,
                              diagnosis=decision.diagnosis[:250])), flush=True)
        if included != ["earlier"] or decision.outcome != expected:
            failures.append(f"Incorrect joint review for {expected} fixture")
        if expected == "failed" and "earlier" not in decision.evidence_event_ids:
            failures.append("Missed evidence in earlier finding")
    if failures:
        raise RuntimeError(", ".join(failures))


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Use the disposable test backend.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen3.8:27b")
    parser.add_argument("--context", type=int, default=12288)
    parser.add_argument("--url", default="http://host.docker.internal:11434")
    asyncio.run(trial(parser.parse_args()))
