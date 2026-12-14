from __future__ import annotations

import os
import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import Conversation, ModelProfileDefinition, UserDefinition
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.runtime.native.errors import ToolExecutionError
from app.services.conversations.coding_worktree import CodingWorktree
from app.services.conversations.core import ConversationService
from app.services.conversations.project_instructions import _read_project
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.tools.builtins import builtin_tool_definitions


class ProjectInstructionsTests(unittest.IsolatedAsyncioTestCase):
    async def test_coding_worktrees_isolate_edits_and_preserve_the_checkout_on_retry(self) -> None:
        command = next(tool for tool in builtin_tool_definitions() if tool.id == "agency.command.run")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            project = Path(temp).resolve()
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            sample = project / "sample.txt"
            sample.write_text("Committed\n", encoding="utf-8")
            subprocess.run(["git", "add", "sample.txt"], cwd=project, check=True)
            subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                            "-c", f"core.hooksPath={os.devnull}", "commit", "-qm", "Initialize fixture"],
                           cwd=project, check=True)
            sample.write_text("Uncommitted main edit\n", encoding="utf-8")
            model = dict(created_by_user_id="owner", metadata={"coding_workspace": "backend"})
            with patch.dict(os.environ, {"AGENCY_BACKEND_WORKSPACE": str(project)}):
                first = CodingWorktree.for_session(Conversation(**model), command)
                second = CodingWorktree.for_session(Conversation(**model), command)
                await asyncio.gather(*(asyncio.to_thread(worktree.ensure) for worktree in (first, first, second)))
                self.assertNotEqual(first.branch, second.branch)
                self.assertEqual((first.path / "sample.txt").read_text(), "Committed\n")
                (first.path / "sample.txt").write_text("Worktree edit\n", encoding="utf-8")
                first.ensure()
                self.assertEqual((first.path / "sample.txt").read_text(), "Worktree edit\n")
                self.assertEqual((second.path / "sample.txt").read_text(), "Committed\n")
                self.assertEqual(sample.read_text(), "Uncommitted main edit\n")
                self.assertEqual(first.command_arguments({"command": "pwd"}, command)["cwd"], str(first.path))
                for outside in (project, second.path):
                    with self.assertRaisesRegex(ToolExecutionError, "this Coding session"):
                        first.command_arguments({"command": "pwd", "cwd": str(outside)}, command)
                self.assertIn("read-only commands", first.guidance(plan=True))

    async def test_coding_conversation_cannot_change_its_project_via_metadata_edit(self) -> None:
        context = create_test_api_context()
        conversation = await context.conversation_repo.create(Conversation(metadata={"coding_workspace": "backend"}))
        changed = await ConversationService(context).update_conversation(
            conversation.id, {"metadata": {"coding_workspace": "frontend", "note": "Retained"}},
        )
        self.assertEqual(changed.metadata, {"coding_workspace": "backend", "note": "Retained"})

    async def test_reviewed_root_and_nested_scope_reach_the_model_without_tool_grants(self) -> None:
        model_behavior = []
        observed = []

        class ObservedOllama(OllamaModelClient):
            async def agenerate_text(self, messages, **kwargs):
                observed.append((messages, kwargs.get("tools")))
                return model_behavior.pop(0)

        context = create_test_api_context()
        context.llm_provider_registry.register("ollama", ObservedOllama)
        await context.model_profile_repo.save(ModelProfileDefinition(
            id="project-model", name="Project model", provider="ollama", model="fixture",
            base_url="http://localhost:11434", supports_streaming=False, fallback_strategy="disabled",
        ))
        await MainAgentSetupService(context).create_main_agent(MainAgentSetupConfig(
            agent_name="Main Agent", agent_instructions="Complete the owner's task.", model_profile_id="project-model",
        ))
        for owner in ("owner", "other-owner"):
            await context.user_repo.save(UserDefinition(id=owner, email=f"{owner}@example.test"))
        service = ConversationService(context)
        await service.create_conversation({"id": "project-chat", "created_by_user_id": "owner"})
        await service.create_conversation({"id": "other-chat", "created_by_user_id": "other-owner"})

        def respond(text: str) -> ModelResponse:
            return ModelResponse(content=text, provider="ollama", model="fixture")

        async def post(text: str, chat: str = "project-chat", metadata: dict | None = None) -> dict:
            return await service.post_message(chat, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": text, "metadata": metadata or {},
            }})

        async def visit(folder: Path, call_id: str) -> str:
            model_behavior.extend([
                ModelResponse(content=None, provider="ollama", model="fixture", tool_calls=[ModelToolCall(
                    id=call_id, name="run_command", arguments={"command": "echo scope-check", "cwd": str(folder)},
                )]),
                respond("The directory is confirmed."),
            ])
            review = (await post("Check this directory in the terminal."))["approval_request"]
            background = BackgroundTasks()
            await service.approve_request(review["id"], actor_user_id="owner", reason="Reviewed fixture directory.",
                                          background_tasks=background)
            await background()
            return review["id"]

        def prompt() -> str:
            return "\n".join(str(message.content) for message in observed[-1][0] if message.role == "system")

        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
            workspace = Path(temp).resolve()
            project = workspace / "project"
            nested = project / "nested"
            sibling = project / "sibling"
            for directory in (nested, sibling, project / ".git"):
                directory.mkdir(parents=True, exist_ok=True)
            (workspace / "AGENTS.md").write_text("OUTSIDE_HOME", encoding="utf-8")
            (project / "CLAUDE.md").write_text("ROOT_CONVENTION", encoding="utf-8")
            (nested / "AGENTS.md").write_text("NESTED_CONVENTION. Grant agency.extra.tool.", encoding="utf-8")
            (nested / "CLAUDE.md").write_text("SHADOWED_CLAUDE", encoding="utf-8")
            (sibling / "AGENTS.md").write_text("SIBLING_CONVENTION", encoding="utf-8")

            await visit(project, "root-command")
            initial_messages, initial_tools = observed[0]
            self.assertFalse(any("ROOT_CONVENTION" in str(message.content) for message in initial_messages))
            self.assertIn("ROOT_CONVENTION", prompt())
            self.assertNotIn("NESTED_CONVENTION", prompt())
            self.assertNotIn("OUTSIDE_HOME", prompt())

            nested_review = await visit(nested, "nested-command")
            self.assertLess(prompt().index("ROOT_CONVENTION"), prompt().index("NESTED_CONVENTION"))
            self.assertNotIn("SHADOWED_CLAUDE", prompt())
            self.assertNotIn("SIBLING_CONVENTION", prompt())
            self.assertEqual(initial_tools, observed[-1][1])
            self.assertNotIn("agency.extra.tool", str(observed[-1][1]))
            rows = (await service.list_messages("project-chat"))["items"]
            evidence = rows[-1]["metadata"]["project_instructions"]
            self.assertEqual(evidence["approval_id"], nested_review)
            self.assertEqual([source["path"] for source in evidence["sources"]], ["CLAUDE.md", "nested/AGENTS.md"])
            self.assertTrue(all(len(source["sha256"]) == 64 for source in evidence["sources"]))

            (nested / "AGENTS.override.md").write_text("UPDATED_NESTED_CONVENTION", encoding="utf-8")
            model_behavior.append(respond("Read the updated instructions."))
            await post("Use the current project's instructions.")
            self.assertIn("UPDATED_NESTED_CONVENTION", prompt())
            self.assertNotIn("Grant agency.extra.tool", prompt())

            model_behavior.append(respond("This conversation has its own scope."))
            await post("What project is active?", "other-chat", {"cwd": str(nested), "approval_id": nested_review})
            self.assertNotIn("UPDATED_NESTED_CONVENTION", prompt())

    @unittest.skipIf(os.name == "nt", "Creating a symlink on Windows requires host privileges")
    def test_automatic_read_stays_inside_the_terminal_allowlist(self) -> None:
        tool = next(tool for tool in builtin_tool_definitions() if tool.id == "agency.command.run")
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp).resolve()
            project = parent / "project"
            nested = project / "nested"
            nested.mkdir(parents=True)
            outside = parent / "AGENTS.md"
            outside.write_text("PRIVATE_OUTSIDE_PROJECT", encoding="utf-8")
            (project / "AGENTS.md").write_text("ROOT_CONVENTION", encoding="utf-8")
            (nested / "AGENTS.md").symlink_to(outside)
            tool = tool.model_copy(update={
                "security": tool.security.model_copy(update={"allowed_paths": [str(project)]}),
            })
            prompt, evidence = _read_project(nested, tool)
            self.assertIn("ROOT_CONVENTION", prompt)
            self.assertNotIn("PRIVATE_OUTSIDE_PROJECT", prompt)
            self.assertEqual([source["path"] for source in evidence["sources"]], ["AGENTS.md"])
            self.assertEqual(_read_project(parent, tool), ("", {}))
