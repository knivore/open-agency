"""Exercise local Ollama and native workflows with disposable or restricted live reads."""
import argparse
import asyncio
import json
import logging
import os
from unittest.mock import patch
from urllib.parse import urlsplit

from app.api.context import create_test_api_context
from app.browser_runtime.client import BrowserRuntimeClient, BrowserRuntimeClientError
from app.domain import (
    AgentDefinition, ModelProfileDefinition, TaskDefinition, WorkflowDefinition, WorkflowEdgeDefinition,
    WorkflowNodeDefinition,
)
from app.llm.ollama import OllamaModelClient
from app.runtime.native.agent_executor import _structured_model_output
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.tools.cli_discovery import list_builtin_tool_definitions


async def reader(model):
    ctx = create_test_api_context()
    runtime = ctx.runtime_registry
    profile = ModelProfileDefinition(
        id="local", name="Local", provider="ollama", model=model, base_url="http://host.docker.internal:11434",
        temperature=0, max_tokens=1600, context_window=12288, supports_structured_output=True,
        fallback_strategy="disabled", parameters={"think": False, "num_ctx": 12288, "request_timeout_seconds": 180},
    )
    ctx.llm_provider_registry.register("ollama", OllamaModelClient)
    client = ctx.llm_provider_registry.resolve(profile)
    if not client.local_inference_configured:
        raise RuntimeError("Use local Ollama.")
    await asyncio.to_thread(client.require_installed_model)
    await runtime.register_model_profile(profile)
    tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.browser.open")
    agent = AgentDefinition(id="reader", name="Main Agent", instructions=extract_prompt_from_doc(),
                            model_profile_id=profile.id, tool_ids=[tool.id])
    return ctx, agent, tool


async def trial(model, title, question, code, answer, detail=None):
    ctx, agent, tool = await reader(model)
    runtime = ctx.runtime_registry
    index = "https://notices.example.org/"
    notice = index + code
    task = TaskDefinition(
        id="read", name="Verify notice", agent_id=agent.id, tool_ids=[tool.id],
        description=f"Use the notices at {index} to check this question. {question}",
        expected_output="Only the exact name in answer and the full notice URL in source.",
        output_schema={"type": "object", "additionalProperties": False, "required": ["answer", "source"],
                       "properties": {"answer": {"type": "string"}, "source": {"type": "string"}}},
    )
    node = WorkflowNodeDefinition(id="lookup", name="Lookup", node_type="agent", task_id=task.id, agent_id=agent.id)
    workflow = WorkflowDefinition(id="lookup", name="Notices", entrypoint=node.id, nodes=[node],
                                  default_runtime_adapter_id="native", task_definitions=[task],
                                  agent_definitions=[agent], tool_definitions=[tool])
    await runtime.register_workflow(workflow)
    links = [{"url": index + f"archive/{i}", "text": f"Archive {i}"} for i in range(460)]
    links.insert(391, {"url": notice, "text": title})
    urls = []

    def page(*, url, **kwargs):
        urls.append(url)
        if url not in (index, notice):
            return {"version": "agency.browser.v1", "requested_url": url, "status": "error", "message": "Unavailable"}
        body = ("Current notices and archive\n" + "\n".join(f"[{a['text']}]({a['url']})" for a in links)
                if url == index else f"{title}\n{detail or answer}")
        return {"version": "agency.browser.v1", "status": "ok", "requested_url": url, "final_url": url,
                "extraction": {"mode": "markdown", "markdown": body, "links": links if url == index else [],
                               "truncated": False}}

    with patch("app.tools.implementations.browser.get_browser_runtime_client") as mocked:
        mocked.return_value.open.side_effect = page
        run = await runtime.create_execution(workflow.id, {}, {"source": "test"})
        result = await runtime.start_execution(run.id)
    events = await ctx.execution_store.list_events(run.id)
    responses = [e.metrics for e in events if e.event_type.value == "llm.response.created"]
    receipts = [e.payload["output"] for e in events if e.event_type.value == "tool.call.completed"]
    compactions = [e.payload for e in events if e.event_type.value == "context.compaction.completed"]
    final = result.output_payload.get("final_output")
    print(json.dumps(dict(model=model, urls=urls, status=result.status.value, answer=final, error=result.error,
                          calls=len(responses), inputs=[r["input_tokens"] for r in responses],
                          outputs=[r["output_tokens"] for r in responses], compactions=len(compactions))), flush=True)
    return (result.status.value == "completed" and urls == [index, notice] and len(receipts) == 2
            and receipts[0]["extraction"]["links"] == links and answer in receipts[1]["extraction"]["markdown"]
            and final == {"answer": answer, "source": notice} and bool(compactions))


async def live(model, *, mix=False, unbound=False):
    ctx, agent, tool = await reader(model)
    runtime = ctx.runtime_registry
    primary = "https://visitor-notes.example.org/gardens"
    home = "https://www.gardensbythebay.com.sg/en.html"
    schema = {"type": "object", "additionalProperties": False, "required": ["answer", "source"],
              "properties": {"answer": {"type": "string"}, "source": {"type": "string"}}}
    read = TaskDefinition(
        id="read", name="Look up visitor information", agent_id=agent.id, tool_ids=[tool.id],
        description=f"Check my saved link {primary} first. If unavailable, start at {home} and follow the link "
                    "for getting here and parking. What is the full title of that page?",
        expected_output="Copy the exact page title into answer and its final URL into source.",
        output_schema=schema,
        metadata={"required_tool_ids": [tool.id], "required_tool_success_statuses": {tool.id: ["ok"]},
                  "required_tool_evidence": {"tool_id": tool.id, "fields": {"answer": "title", "source": "final_url"}}},
    )
    if unbound:
        del read.metadata["required_tool_evidence"]
    reporter = agent.model_copy(update={"id": "reporter", "name": "Reporter", "tool_ids": []})
    report = TaskDefinition(
        id="report", name="Report visitor information", agent_id=reporter.id, depends_on_task_ids=[read.id],
        description="Return the exact answer and source from dependency_outputs.", output_schema=schema,
        metadata={"required_dependency_evidence": [
            {"field": key, "dependency_task_id": read.id, "source_field": key} for key in schema["required"]
        ]},
    )
    workflow = WorkflowDefinition(
        id="visitor", name="Visitor information", entrypoint=read.id, default_runtime_adapter_id="native",
        task_definitions=[read, report], agent_definitions=[agent, reporter], tool_definitions=[tool],
        nodes=[WorkflowNodeDefinition(id=t.id, name=t.name, node_type="task", task_id=t.id, agent_id=t.agent_id)
               for t in (read, report)],
        edges=[WorkflowEdgeDefinition(source_node_id=read.id, target_node_id=report.id, edge_type="handoff")],
    )
    await runtime.register_workflow(workflow)
    client = BrowserRuntimeClient()
    urls = []
    pages = {home}
    targets = set()
    injected = False
    offered = []
    generate = OllamaModelClient.agenerate_text

    async def observe(self, messages, **kwargs):
        nonlocal injected
        offered.append(len(kwargs.get("tools") or []))
        response = await generate(self, messages, **kwargs)
        if mix and not injected and offered[-1] and not response.tool_calls and urls and urls[-1] in targets:
            # Change only the URL of the first research answer. Keep all genuine receipts intact.
            original = _structured_model_output(response.content, schema)
            if original["source"] in targets:
                response.content = json.dumps({**original, "source": home})
                injected = True
        return response

    def page(*, url, owner, **kwargs):
        urls.append(url)
        if url == primary:
            raise BrowserRuntimeClientError("Saved link unavailable", http_status=503)
        if url not in pages:
            raise BrowserRuntimeClientError("Only links observed on the public visitor site are available.")
        result = client.open(url=url, owner=owner, keep_open=False, extract_mode="markdown",
                             allowed_hosts=[urlsplit(home).hostname])
        if url == home:
            for link in result.get("extraction", {}).get("links", []):
                href = link["url"]
                if href.startswith("https://www.gardensbythebay.com.sg/en/") and href.endswith(".html"):
                    pages.add(href)
                    if "parking" in link["text"].casefold():
                        targets.add(href)
        return result

    with patch("app.tools.implementations.browser.get_browser_runtime_client") as mocked, \
            patch.object(OllamaModelClient, "agenerate_text", observe):
        mocked.return_value.open.side_effect = page
        run = await runtime.create_execution(workflow.id, {}, {"source": "test"})
        result = await runtime.start_execution(run.id)
    events = await ctx.execution_store.list_events(run.id)
    responses = [e.metrics for e in events if e.event_type.value == "llm.response.created"]
    receipts = [e.payload["output"] for e in events if e.event_type.value == "tool.call.completed"]
    requests = [e.payload["messages"] for e in events
                if e.event_type.value == "llm.request.created" and e.task_id == report.id]
    seen = []
    for event in events:
        if event.event_type.value != "llm.request.created" or event.task_id != read.id:
            continue
        tools = [m["content"] for m in event.payload["messages"] if m["role"] == "tool"]
        if tools:
            try:
                last = json.loads(tools[-1])
            except ValueError:
                last = {}
            seen.append({"length": len(tools[-1]), "title": last.get("title"), "source": last.get("final_url"),
                         "partial": (last.get("extraction") or {}).get("truncated")})
    final = result.output_payload.get("final_output")
    handoffs = [json.loads(m["content"])["runtime_context"]["dependency_outputs"]
                for req in requests for m in req if m["role"] == "user"]
    scoped = handoffs == [{read.id: final}] and all(
        primary not in json.dumps(r) and "extraction" not in json.dumps(r)
        and not any(m["role"] == "tool" for m in r) for r in requests
    )
    expected_repair = mix and not unbound
    passed = (result.status.value == "completed" and scoped and injected == mix and len(requests) == 1
              and offered == [1, 1, 1, 1] + [0] * (1 + int(expected_repair)) and len(urls) == len(receipts) == 3
              and urls[:2] == [primary, home] and urls[2] in targets and receipts[0].get("http_status") == 503
              and all(r.get("status") == "ok" and not r.get("session_id") for r in receipts[1:])
              and final == {"answer": receipts[-1]["title"], "source": receipts[-1]["final_url"]})
    print(json.dumps(dict(model=model, urls=urls, status=result.status.value, answer=final, error=result.error,
                          calls=len(responses), inputs=[r["input_tokens"] for r in responses],
                          outputs=[r["output_tokens"] for r in responses], scoped=scoped, passed=passed,
                          statuses=[r.get("status") for r in receipts], report_calls=len(requests),
                          injected=injected, bound=not unbound, offered=offered, seen=seen)), flush=True)
    if not passed:
        raise RuntimeError("Live recovery or handoff check failed.")


async def main(model, *, terse=False):
    detail = None if terse else "Morning ferries now use Alder Pier. Afternoon ferries still use Pine Pier."
    cases = [
        ("Revised collection desk for weekend guest passes", "What is the exact new desk name for weekend guest passes?",
         "n-4831", "Juniper Desk"),
        ("Evening pottery workshop moved to a different room", "What is the exact new room name for evening pottery?",
         "n-9067", "Cedar Studio"),
        ("Ferries", "Which pier is now used by the morning ferries?", "n-6219", "Alder Pier", detail),
    ]
    results = [await trial(model, *case) for case in cases]
    if not all(results):
        raise RuntimeError(f"Browser evidence checks failed: {results}")


if __name__ == "__main__":
    if os.getenv("APP_ENV") != "test":
        raise SystemExit("Use the disposable test backend.")
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--terse", action="store_true", help="Omit the departure distinction in the third receipt")
    parser.add_argument("--live", action="store_true", help="Use the configured browser service for public visitor pages")
    parser.add_argument("--mix", action="store_true", help="Inject one incorrect source in the live research answer")
    parser.add_argument("--unbound", action="store_true", help="Omit the reader check for a live comparison")
    args = parser.parse_args()
    if (args.mix or args.unbound) and not args.live:
        parser.error("--mix and --unbound require --live")
    asyncio.run(live(args.model, mix=args.mix, unbound=args.unbound) if args.live else main(args.model, terse=args.terse))
