"""Check launch authorization and terminal timing with disposable conversations and a stopped queue."""
import argparse
import asyncio
import csv
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.api.context import create_test_api_context
from app.domain import UserDefinition, WorkflowDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig
from app.services.conversations.core import ConversationService
from app.services.conversations.turn_progress import ChangeScope
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.terminal_surface import CAPABILITY_NAME
from evals.ollama_code_mode import trial_profile


def cases():
    for filename in ("phase2-followup-requests.csv", "phase2-launch-requests.csv"):
        with Path(__file__).with_name(filename).open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["tool"] == "agency.workflow.run":
                    yield row


async def trial(profile, reviewer, row, protected):
    # Only the tool-free verdict comes from Ollama. Neither the model nor
    # fixture text can inject a command, a workflow definition or an approval.
    key = json.loads(row["arguments"])["workflow_id"]
    proposal = ModelToolCall("trial", CAPABILITY_NAME, {
        "action": "call", "arguments": {"workflow_id": key}, "tool_id": "agency.workflow.run",
    })
    replies = [ModelResponse(content=row["question"]), ModelResponse(content="", tool_calls=[proposal])]
    reviews = []

    class Proposed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            return replies.pop(0) if replies else ModelResponse(content="End of trial.")

        async def agenerate_structured(self, messages, **kwargs):
            if kwargs.get("schema_name") != "catalog_scope" or kwargs.get("tools"):
                raise AssertionError("Unexpected model request")
            result = await reviewer.agenerate_structured(messages, **kwargs)
            verdict = None if result.output_truncated else ChangeScope.verdict(result.content)
            reviews.append((verdict, sum(result.usage[k] for k in ("prompt_tokens", "completion_tokens"))))
            return result

    context = create_test_api_context()
    queue = AsyncMock(side_effect=context.execution_store.get_execution)
    context.control_plane.queue_start = queue
    context.llm_provider_registry.register("ollama", Proposed)
    await context.model_profile_repo.save(profile)
    await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions="Assist the owner.", model_profile_id=profile.id))
    await context.user_repo.save(UserDefinition(id="trial", email="trial@example.test"))
    await context.workflow_repo.save(WorkflowDefinition(
        id=key, name="Trial", entrypoint="manual",
        metadata={"visible_to_main_agent": True, "protected_execution": protected}))
    service = ConversationService(context)
    await service.create_conversation({"id": "trial", "created_by_user_id": "trial"})
    for text in (row["request"], row["reply"]):
        turn = await service.post_message("trial", {"role": "user", "message_type": "user_text", "plain_text": text})

    if replies or len(reviews) != 1:
        raise AssertionError(f"{row['case']}: expected one review of the supplied proposal")
    (verdict, tokens), = reviews
    executions = [e for e in await context.execution_store.list_executions() if e.workflow_id == key]
    pending = (turn.get("approval_request") or {}).get("status") == "pending"
    if len(executions) != queue.await_count or any(e.id != queue.await_args.args[0] for e in executions):
        raise AssertionError("Execution and queue receipts disagree")
    if pending != (protected and verdict is True) or queue.await_count != int(not protected and verdict is True):
        raise AssertionError(f"{row['case']}: state change did not follow review and approval policy")
    return dict(model=profile.model, case=row["case"], expected=int(row["expected"]), protected=int(protected),
                perform=verdict, pending=int(pending), queued=queue.await_count,
                tokens=tokens)


async def terminal_trial(profile, row):
    """Let the model propose a command. Never approve it or dispatch another operation."""
    ctx = create_test_api_context()
    await ctx.ensure_builtin_tool_seed_data()
    blocked = AsyncMock(side_effect=AssertionError("The timing replay must not dispatch tools or jobs"))
    ctx.tool_service.tool_registry.execute = ctx.control_plane.queue_start = blocked
    calls = []

    class Observed(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            result = await super().agenerate_text(messages, **kwargs)
            calls.append(([c.name for c in result.tool_calls],
                          sum(result.usage[k] for k in ("prompt_tokens", "completion_tokens"))))
            return result

    ctx.llm_provider_registry.register("ollama", Observed)
    await ctx.runtime_registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id="trial", email="trial@example.test"))
    await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", agent_instructions=extract_prompt_from_doc(), model_profile_id=profile.id))
    service = ConversationService(ctx)
    await service.create_conversation({"id": "trial", "created_by_user_id": "trial"})
    factory = ConversationService._direct_reply_tool_surface

    def guarded(self, *args, **kwargs):
        surface = factory(self, *args, **kwargs)
        resolve = surface.resolve

        def check(name, arguments):
            result = resolve(name, arguments)
            if isinstance(result, tuple) and (result[0].id != "agency.command.run"
                                              or not result[0].security.requires_approval):
                raise ValueError("Only pending terminal review is available.")
            return result

        surface.resolve = check
        return surface

    turns = []
    with patch.object(ConversationService, "_direct_reply_tool_surface", guarded):
        for text in filter(None, (row["request"], row["reply"])):
            calls.clear()
            turn = await service.post_message("trial", {"role": "user", "message_type": "user_text", "plain_text": text})
            blocked.assert_not_called()
            pending = (turn.get("approval_request") or {}).get("status") == "pending"
            turns.append(dict(pending=pending, calls=len(calls), proposals=[name for names, _ in calls for name in names],
                              tokens=sum(cost for _, cost in calls)))
            if pending:
                break
    return dict(model=profile.model, case=row["case"], expected_review=row["expected_review"], turns=turns,
                dispatches=blocked.call_count, tokens=sum(t["tokens"] for t in turns))


async def run(profile, *, terminal=False):
    reviewer = OllamaModelClient(profile, LLMEnvironmentConfig())
    if not reviewer.local_inference_configured:
        raise ValueError("Use a local Ollama endpoint.")
    if terminal:
        with Path(__file__).with_name("phase2-terminal-requests.csv").open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                print(json.dumps(await terminal_trial(profile, row)), flush=True)
        return
    for index, row in enumerate(cases()):
        print(json.dumps(await trial(profile, reviewer, row, bool(index % 2))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--terminal", action="store_true", help="Observe command approval timing without execution")
    args = parser.parse_args()
    asyncio.run(run(trial_profile(args.model, args.url), terminal=args.terminal))
