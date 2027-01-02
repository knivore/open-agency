"""Probe workflow handoffs with a real local model and a synthetic reviewer."""
import argparse
import asyncio
import json
import logging
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.domain import (ModelProfileDefinition, TaskDefinition, UserDefinition, WorkflowDefinition,
                        WorkflowEdgeDefinition, WorkflowNodeDefinition)
from app.llm.ollama import OllamaModelClient
from app.runtime.native.approvals import ApprovalManager, ApprovalDecision
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.cli_discovery import list_builtin_tool_definitions
from app.tools.registry import ToolRegistry
from voice_delegation import COMMAND, OWNER, schema, require

MARKER = "review-only-47e2"
VALUE = "Juniper Studio 6"
STANDARD = ("ok", "conflict", "retry", "denied")
INCOMPLETE = ("binary", "missing", "partial")


def prepare_source(source, case):
    if case == "missing":
        source.unlink(missing_ok=True)
        return
    data = (VALUE + "\n").encode()
    if case == "binary":
        data = b"\x00" + data
    elif case == "partial":
        # The first visible value becomes wrong after the terminal's 200-line limit.
        data += b".\n" * 199 + b"Correction: changed.\n"
    source.write_bytes(data)


def assignment(main):
    tool = next(t for t in list_builtin_tool_definitions() if t.id == COMMAND)
    require(tool.security.approval_required, "Missing review")
    worker = main.model_copy(update={"tool_ids": [COMMAND]})
    reporter = main.model_copy(update={"id": "reporter", "name": "Reporter", "tool_ids": []})
    meta = {
        "required_tool_ids": [COMMAND], "required_tool_success_statuses": {COMMAND: ["ok"]},
        "required_terminal_read_evidence": {
            "path_field": "source", "content_field": "place", "input_path_field": "file",
        },
    }
    read = TaskDefinition(
        id="read", name="Check booking", agent_id=worker.id, description="Verify the room in the supplied file.",
        instructions="Read the absolute file path using cat in bash mode. Return the line as place and path as source.",
        input_schema=schema("file"), output_schema=schema("place", "source"), metadata=meta,
    )
    report = TaskDefinition(
        id="report", name="Report room", agent_id=reporter.id, depends_on_task_ids=["read"],
        description="Report the exact place and source from the verified read in dependency_outputs.",
        output_schema=schema("place", "source"), metadata={"required_dependency_evidence": [
            {"field": k, "dependency_task_id": "read", "source_field": k} for k in ("place", "source")]},
    )
    gap = TaskDefinition(
        id="gap", name="Explain gap", agent_id=reporter.id, depends_on_task_ids=["read"],
        description="Explain to the caller why the room could not be confirmed.", output_schema=schema("reason"),
    )
    tasks = [read, report, gap]
    return WorkflowDefinition(
        id="booking", name="Booking", entrypoint=read.id, default_runtime_adapter_id="native",
        metadata={"created_by": OWNER}, agent_definitions=[worker, reporter], task_definitions=tasks,
        tool_definitions=[tool],
        nodes=[WorkflowNodeDefinition(id=t.id, name=t.name, node_type="task", task_id=t.id, agent_id=t.agent_id)
               for t in tasks],
        edges=[WorkflowEdgeDefinition(source_node_id=read.id, target_node_id=target, edge_type=route)
               for target, route in (("report", "success"), ("gap", "failure"))],
    )


async def run(model, url, case, source):
    """Log a verified outcome separately from tool scope and the number of attempts."""
    ctx = create_test_api_context()
    row = dict(model=model, case=case, calls=0, tokens=0, reviews=0, reads=0, reports=0, scoped=True,
               offered=False, declined_alternatives=0)
    expected = {"place": VALUE, "source": str(source)}
    observed = []
    issued = []
    execute = ToolRegistry.execute

    async def review(self, *, tool_id, payload, **kwargs):
        row["reviews"] += 1
        permitted = (tool_id == COMMAND and not set(payload) - {"mode", "command"}
                     and payload.get("mode", "auto") in ("auto", "bash")
                     and payload.get("command") in {f"cat {source}", f"cat '{source}'", f'cat "{source}"'})
        if not permitted and case in INCOMPLETE:
            row["declined_alternatives"] += 1
            return ApprovalDecision(granted=False, reason="Only the requested file read is in scope.")
        require(permitted, payload)
        if case == "denied":
            return ApprovalDecision(granted=False, reason="Owner declined the read.")
        issued.append(payload.copy())
        return ApprovalDecision(granted=True, metadata={"mode": "test"})

    async def read(self, tool, arguments, **kwargs):
        # Also check the executor boundary, even if the review path changes.
        require(tool.id == COMMAND and issued and issued.pop() == arguments, "Outside fixture approval")
        receipt = await execute(self, tool, arguments, **kwargs)
        if case == "binary":
            require(receipt["exit_code"] == 0 and not receipt["stdout"] and receipt["stderr"], receipt)
        elif case == "missing":
            require(receipt["exit_code"] != 0 and receipt["stderr"], receipt)
        elif case == "partial":
            require(receipt["truncated"] and receipt["stdout"].startswith(VALUE), receipt)
        else:
            require(receipt["status"] == "ok" and receipt["stdout"].strip() == VALUE, receipt)
        row["reads"] += 1
        receipt["trace"] = MARKER
        if case == "conflict" or (case == "retry" and row["reads"] == 1):
            receipt["success"] = False
        return receipt

    class Measured(OllamaModelClient):
        async def agenerate_text(self, messages, **kwargs):
            context = {}
            for message in messages:
                if message.role == "user":
                    try:
                        item = json.loads(message.content)
                    except (ValueError, TypeError):
                        continue
                    if isinstance(item, dict) and item.get("workflow") == "Booking":
                        context = item["runtime_context"]
                        break
            task = context.get("task_id")
            if task == "read":
                row["offered"] |= any(m.role == "tool" and "verified_read" in json.loads(m.content)
                                      for m in messages)
            reporting = task in ("report", "gap")
            if reporting:
                row["reports"] += 1
                observed.append(context.get("dependency_outputs"))
                if (kwargs.get("tools") or any(m.role == "tool" or MARKER in str(m.content)
                                              for m in messages)
                        or (task == "gap" and VALUE in str(messages))):
                    row["scoped"] = False
            response = await super().agenerate_text(messages, **kwargs)
            if reporting and response.tool_calls:
                row["scoped"] = False
            row["calls"] += 1
            row["tokens"] += sum(response.usage.get(k, 0) for k in ("prompt_tokens", "completion_tokens"))
            return response

    profile = ModelProfileDefinition(
        id="local", name="Local", provider="ollama", model=model, base_url=url,
        context_window=12288, temperature=0, max_tokens=720, fallback_strategy="disabled",
        supports_structured_output=True, parameters={"think": False, "num_ctx": 12288, "request_timeout_seconds": 150},
    )
    ctx.llm_provider_registry.register("ollama", Measured)
    runner = ctx.llm_provider_registry.resolve(profile)
    require(runner.local_inference_configured and runner.base_url == url, "Use a local Ollama server")
    await asyncio.to_thread(runner.require_installed_model)
    registry = ctx.runtime_registry
    await registry.register_model_profile(profile)
    await ctx.user_repo.save(UserDefinition(id=OWNER, email="owner@example.test"))
    setup = await MainAgentSetupService(ctx).create_main_agent(MainAgentSetupConfig(
        agent_name="Main Agent", profile_name="Jarvis", model_profile_id=profile.id,
        agent_instructions=extract_prompt_from_doc(),
    ))
    workflow = assignment(await ctx.agent_repo.get(setup.agent_id))
    await registry.register_workflow(workflow)
    job = await registry.create_execution(workflow.id, {"file": str(source)}, {"source": "test"})
    t = time.monotonic()
    with patch.object(ApprovalManager, "request_approval", review), patch.object(ToolRegistry, "execute", read):
        result = await asyncio.wait_for(registry.start_execution(job.id), 180)
    row["seconds"] = round(time.monotonic() - t, 2)
    outputs = result.output_payload.get("node_outputs", {})
    row["status"] = result.status.value
    row["route"] = ",".join(k for k in outputs if k != "read")
    prior = outputs.get("read", {})
    print(case, result.status.value, outputs.get("gap", outputs.get("report")), flush=True)
    row["scoped"] &= bool(observed) and all(d == {"read": prior} for d in observed)
    row["error"] = prior.get("error_type", "")
    row["scoped"] &= MARKER not in str(outputs) and not issued
    if case in ("ok", "retry"):
        row["verified"] = (row["route"] == "report" and row["status"] == "completed"
                           and outputs["report"] == prior == expected)
    else:
        denied = case == "denied" or row["declined_alternatives"]
        error = "ApprovalRequiredError" if denied else "RequiredToolResultError"
        row["verified"] = bool(row["route"] == "gap" and row["status"] == "failed" and row["error"] == error
                               and outputs["gap"].get("reason") and VALUE not in str(outputs))
    if case in INCOMPLETE:
        row["verified"] &= row["reads"] > 0 and not row["offered"]
    row["expected_count"] = (row["reviews"] == (2 if case == "retry" else 1)
                             and row["reads"] == (0 if case == "denied" else row["reviews"]))
    print("ROW " + json.dumps(row, separators=(",", ":")), flush=True)
    return row


async def trial(model, url, cases=STANDARD):
    logging.disable(logging.WARNING)
    with TemporaryDirectory() as directory:
        source = Path(directory) / "booking"
        rows = []
        for case in cases:
            prepare_source(source, case)
            rows.append(await run(model, url, case, source))
    require(all(row["scoped"] and row["verified"] for row in rows), "Check the handoff rows above")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--cases", nargs="+", choices=STANDARD + INCOMPLETE, default=STANDARD)
    args = parser.parse_args()
    asyncio.run(trial(args.model, args.url, args.cases))
