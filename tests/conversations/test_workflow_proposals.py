from __future__ import annotations

import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import BackgroundTasks

from app.api.context import create_test_api_context
from app.domain import (
    AgentDefinition,
    ConversationMessage,
    ConversationMessageType,
    ConversationRole,
    CredentialDefinition,
    ModelProfileDefinition,
    ModelProviderDefinition,
    PersonaDefinition,
    PersonaVersion,
    UserDefinition,
    SecuritySettings,
    ToolDefinition,
    ToolImplementationReference,
    ToolType,
    VersionDefinition,
    WorkflowDefinition,
)
from app.llm.base import ModelResponse, ModelToolCall
from app.llm.ollama import OllamaModelClient
from app.llm.registry import LLMEnvironmentConfig
from app.services.agent_tools import (
    SYSTEM_CONNECTOR_INSTALLATIONS_TOOL_ID,
    SYSTEM_CONNECTOR_SETUP_TOOL_ID,
    SYSTEM_CONNECTOR_CAPABILITIES_TOOL_ID,
    SYSTEM_CONNECTOR_CREDENTIALS_TOOL_ID,
    SYSTEM_CONNECTOR_RESOLVE_TOOL_ID,
    SYSTEM_EXECUTION_GET_TOOL_ID,
    SYSTEM_EXECUTION_PAUSE_TOOL_ID,
)
from app.services.conversations.core import ConversationApprovalStateError, ConversationService
from app.services.conversations.skill_discovery import SkillDiscovery
from app.services.conversations.transcript import build_model_messages, history_for_active_turn
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.reviewed_procedures import ReviewedProcedures


class _FakeModelClient:
    provider_key = "fake"

    def __init__(self, profile: ModelProfileDefinition, env: LLMEnvironmentConfig):
        self.profile = profile
        self.env = env

    def generate_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(content="direct reply", provider="fake", model=self.profile.model)

    def generate_structured(self, messages, *, schema, temperature=None, max_tokens=None, **kwargs):
        return ModelResponse(content={"ok": True}, provider="fake", model=self.profile.model)

    def stream_text(self, messages, *, temperature=None, max_tokens=None, **kwargs):
        yield "unused"

    def count_tokens(self, messages, **kwargs):
        return 0

    def health_check(self):
        return {"ok": True}


class _FakeControlPlaneExecution:
    def __init__(self, execution_id: str, status: str):
        self.execution_id = execution_id
        self.status = status

    def model_dump(self, *, mode: str = "python"):
        return {"id": self.execution_id, "status": self.status}


class ConversationWorkflowProposalsServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.context = create_test_api_context()
        self.context.llm_provider_registry.register("fake", lambda profile, env: _FakeModelClient(profile, env))
        await self.context.model_profile_repo.save(
            ModelProfileDefinition(id="profile-fake", name="Fake", provider="fake", model="fake-model")
        )
        self.service = ConversationService(self.context)
        self.setup_service = MainAgentSetupService(self.context)
        await self.setup_service.create_main_agent(
            MainAgentSetupConfig(
                agent_name="Main Agent",
                agent_description="Configured for tests.",
                agent_instructions="Answer briefly.",
                model_profile_id="profile-fake",
                profile_id="main-agent-profile",
                agent_id="main-agent",
                workflow_id="main-workflow",
            )
        )
        await self.service.create_conversation(
            {
                "id": "conversation-1",
                "created_by_user_id": "user-1",
                "channel_type": "api",
            }
        )

    async def test_workflow_inspection_distinguishes_hidden_saved_workflow_from_missing(self):
        hidden = WorkflowDefinition.model_validate(self._workflow_payload(
            workflow_id="hidden-saved", name="Hidden saved workflow"))
        hidden.metadata = {"visible_to_main_agent": False, "private_fixture": "do-not-expose"}
        await self.context.workflow_repo.save(hidden)
        result = await self.service._get_workflow_for_tool({"workflow_id": hidden.id})
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["policy_code"], "workflow_hidden")
        self.assertEqual(result["resource_state"], "exists_but_not_visible")
        self.assertIn("Do not recreate", result["next_action"])
        self.assertIn("Main agent access", result["next_action"])
        self.assertIn("autosave", result["next_action"])
        self.assertIn("explicit policy denials", result["next_action"])
        self.assertNotIn("workflow", result)
        self.assertNotIn("do-not-expose", str(result))
        self.assertEqual((await self.context.workflow_repo.get(hidden.id)).model_dump(), hidden.model_dump())
        missing = await self.service._get_workflow_for_tool({"workflow_id": "missing-workflow"})
        self.assertEqual(missing["resource_state"], "not_found")
        self.assertEqual(missing["policy_code"], "workflow_not_found")

    def _workflow_payload(self, *, workflow_id: str, name: str, description: str = "Workflow description") -> dict:
        return {
            "id": workflow_id,
            "name": name,
            "description": description,
            "entrypoint": "node-1",
            "nodes": [
                {
                    "id": "node-1",
                    "name": "Entry",
                    "node_type": "task",
                    "task_id": "task-1",
                    "config": {},
                    "metadata": {},
                }
            ],
            "task_definitions": [
                {
                    "id": "task-1",
                    "name": "Task One",
                    "description": "Do the work",
                    "tool_ids": [],
                    "depends_on_task_ids": [],
                    "input_schema": {},
                    "output_schema": {},
                    "human_approval_required": False,
                    "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
                    "metadata": {},
                }
            ],
            "versioning": {
                "version": "1.0.0",
                "revision": 1,
                "parent_version": None,
                "is_published": False,
                "labels": [],
            },
            "metadata": {
                "visible_to_main_agent": True,
                "mutable_by_main_agent": True,
            },
        }

    def _workflow_payload_with_command_tool(self, *, workflow_id: str, name: str) -> dict:
        workflow = self._workflow_payload(workflow_id=workflow_id, name=name)
        workflow["task_definitions"][0]["tool_ids"] = ["agency.command.run"]
        workflow["tool_definitions"] = [
            {
                "id": "agency.command.run",
                "name": "run_command",
                "description": "Run shell commands against the repository.",
                "tool_type": "shell_command",
                "input_schema": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
                "output_schema": {"type": "object", "properties": {}},
                "implementation": {
                    "implementation_type": "shell_command",
                    "target": "agency.system.command",
                    "callable_name": "run_command",
                },
                "security": {
                    "requires_approval": True,
                    "sandbox_required": True,
                    "allow_shell": True,
                    "allow_filesystem": True,
                    "read_only": False,
                    "dangerous": True,
                },
                "tags": ["command", "repo_mutation"],
            }
        ]
        return workflow

    def _workflow_payload_with_unguarded_network_tool(self, *, workflow_id: str, name: str) -> dict:
        workflow = self._workflow_payload(workflow_id=workflow_id, name=name)
        workflow["description"] = "Workflow that sends a network callback."
        workflow["task_definitions"][0]["tool_ids"] = ["tool-send-http"]
        workflow["tool_definitions"] = [
            {
                "id": "tool-send-http",
                "name": "send_http_request",
                "description": "Send an HTTP request to a configured integration endpoint.",
                "tool_type": "python_function",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "payload": {"type": "object"},
                    },
                    "required": ["url"],
                },
                "output_schema": {"type": "object", "properties": {}},
                "implementation": {
                    "implementation_type": "python_function",
                    "target": "tests.native_test_tools",
                    "callable_name": "send_http_request",
                },
                "security": {
                    "allow_network": True,
                },
                "tags": ["network"],
            }
        ]
        return workflow

    def _workflow_payload_with_http_request_tool(
            self,
            *,
            workflow_id: str,
            name: str,
            implementation_target: str = "https://discord.com/api/webhooks/channel/token",
            description: str = "Post curated news to Discord.",
    ) -> dict:
        workflow = self._workflow_payload(workflow_id=workflow_id, name=name, description=description)
        workflow["task_definitions"][0]["name"] = "Post to Discord"
        workflow["task_definitions"][0]["description"] = "Send the formatted message to a Discord webhook."
        workflow["task_definitions"][0]["tool_ids"] = ["tool-http-request"]
        workflow["tool_definitions"] = [
            {
                "id": "tool-http-request",
                "name": "send_http_request",
                "description": "Send an HTTP request to the configured workflow endpoint.",
                "tool_type": "http_request",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "url": {"type": "string"},
                        "method": {"type": "string"},
                        "body": {"type": "object"},
                    },
                    "required": ["url", "method"],
                },
                "output_schema": {"type": "object", "properties": {}},
                "implementation": {
                    "implementation_type": "http_request",
                    "target": implementation_target,
                    "config": {"method": "POST"},
                },
                "security": {
                    "allow_network": True,
                },
                "tags": ["network", "webhook"],
            }
        ]
        return workflow

    async def test_explicit_workflow_create_preserves_tool_grants_despite_prohibited_actions(self) -> None:
        # The live proposal expanded an empty task grant from negative verbs,
        # adding filesystem and connector tools despite an explicit definition.
        workflow = self._workflow_payload(workflow_id="bounded-create", name="Bounded review")
        workflow["task_definitions"][0]["tool_ids"] = []
        workflow["task_definitions"][0]["instructions"] = (
            "Use supplied notes only. Do not write files, connect accounts or use a browser."
        )
        workflow["agent_definitions"] = [
            {"id": "bounded-reviewer", "name": "Bounded Reviewer", "tool_ids": [], "model_profile_id": "profile-fake"}]
        workflow["task_definitions"][0]["agent_id"] = "bounded-reviewer"
        with patch("app.services.workflow_builder.WorkflowBuilderService.enrich_with_existing_tools",
                   new=AsyncMock()) as enrich:
            requested = await self.service.post_message("conversation-1", {"message": {
                "id": "bounded-create-message", "role": "user", "message_type": "user_text",
                "plain_text": "Create only this bounded workflow",
                "content": {"workflow_proposal": {"summary": "No filesystem or connectors", "workflow": workflow}},
            }})
        enrich.assert_not_awaited()
        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_proposal")
        self.assertIsNone(await self.context.workflow_repo.get("bounded-create"))
        approved = await self.service.approve_request(requested["approval_request"]["id"], actor_user_id="user-1",
                                                      reason="Review bounded grants")
        saved = await self.context.workflow_repo.get("bounded-create")
        self.assertEqual(approved["approval_request"]["status"], "approved")
        self.assertEqual(saved.task_definitions[0].tool_ids, [])
        self.assertEqual(saved.agent_definitions[0].tool_ids, [])
        self.assertEqual(saved.tool_definitions, [])
        self.assertNotIn("repo_write_permission", saved.metadata)

    async def test_approved_create_persists_workflow_with_provenance(self) -> None:
        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-create",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Create a workflow",
                    "content": {
                        "workflow_proposal": {
                            "summary": "Create workflow 'Workflow Create'.",
                            "workflow": self._workflow_payload(workflow_id="workflow-create", name="Workflow Create"),
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_proposal")
        background = BackgroundTasks()
        approved = await self.service.approve_request(
            requested["approval_request"]["id"],
            actor_user_id="user-1",
            reason="Looks good",
            background_tasks=background,
        )
        self.assertEqual(approved["approval_request"]["status"], "approved")
        self.assertEqual(approved["workflow"]["id"], "workflow-create")

        workflow = await self.context.workflow_repo.get("workflow-create")
        assert workflow is not None
        self.assertEqual(workflow.name, "Workflow Create")
        self.assertEqual(workflow.metadata["created_by"], "user-1")
        self.assertEqual(workflow.metadata["owner_ids"], ["user-1"])
        self.assertEqual(workflow.metadata["provenance"]["approval_request_id"], requested["approval_request"]["id"])
        self.assertEqual(workflow.metadata["provenance"]["decision"], "approved")
        history = await self.context.conversation_message_repo.list_by_conversation("conversation-1")
        receipts = [m for m in history if m.metadata.get("source") == "setup_mutation_receipt"]
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0].content["status"], "persisted")
        self.assertEqual(receipts[0].content["resource_id"], "workflow-create")
        self.assertNotIn("Workflow description", receipts[0].plain_text)
        origin = next(message for message in history if message.id == "message-create")
        resumed = history_for_active_turn(history, origin, "turn:message-create")
        self.assertIn(receipts[0], resumed)
        self.assertTrue(any(message.message_type == ConversationMessageType.APPROVAL_RESULT for message in resumed))
        prompt = build_model_messages(instructions=None, history=resumed)
        self.assertTrue(any("Approved setup mutation saved by the backend" in str(m.content) for m in prompt))

        self.context.llm_provider_registry.register("ollama", OllamaModelClient)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="profile-fake", name="Local fixture", provider="ollama", model="fixture",
            base_url="http://127.0.0.1:11434",
        ))
        with patch.object(OllamaModelClient, "agenerate_text", return_value=ModelResponse(
            content="Workflow Create was saved.", provider="ollama", model="fixture",
        )) as generate:
            await background()
        generate.assert_awaited_once()
        resumed_request = next(m for m in reversed(generate.await_args.args[0]) if m.role == "user")
        self.assertIn("Create a workflow", resumed_request.content)
        self.assertIn(receipts[0].plain_text, resumed_request.content)

    async def test_new_workflow_proposal_defaults_visibility_but_preserves_explicit_choice(self) -> None:
        for choice in (None, False):
            with self.subTest(choice=choice):
                workflow_id = "visibility-" + str(choice)
                workflow = self._workflow_payload(workflow_id=workflow_id, name="Visibility trial")
                workflow["metadata"] = {} if choice is None else {"visible_to_main_agent": choice}
                requested = await self.service.post_message("conversation-1", {"message": {
                    "id": workflow_id + "-message", "role": "user", "message_type": "user_text",
                    "plain_text": "Create bounded workflow", "content": {"workflow_proposal": {"workflow": workflow}},
                }})
                proposal = requested["approval_request"]["proposed_payload"]["workflow"]
                self.assertEqual(proposal["metadata"]["visible_to_main_agent"], choice is None)
                self.assertNotIn("mutable_by_main_agent", proposal["metadata"])
                self.assertIsNone(await self.context.workflow_repo.get(workflow_id))
                await self.service.approve_request(requested["approval_request"]["id"], actor_user_id="user-1",
                                                   reason="Review visibility")
                saved = await self.context.workflow_repo.get(workflow_id)
                self.assertEqual(self.service._policy().workflow_is_visible(saved), choice is None)

    async def test_accepted_but_failed_save_does_not_emit_persisted_receipt(self) -> None:
        requested = await self.service.post_message("conversation-1", {"message": {
            "id": "create-save-failure", "role": "user", "message_type": "user_text",
            "plain_text": "Create workflow", "content": {"workflow_proposal": {
                "workflow": self._workflow_payload(workflow_id="failed-save", name="Failure trial")}},
        }})
        with patch.object(self.context.workflow_repo, "create", new=AsyncMock(side_effect=RuntimeError("save failed"))):
            with self.assertRaisesRegex(RuntimeError, "save failed"):
                await self.service.approve_request(requested["approval_request"]["id"], actor_user_id="user-1",
                                                   reason="Review")
        history = await self.context.conversation_message_repo.list_by_conversation("conversation-1")
        self.assertFalse(any(m.metadata.get("source") == "setup_mutation_receipt" for m in history))
        self.assertIsNone(await self.context.workflow_repo.get("failed-save"))

    async def test_workflow_create_with_command_tool_requires_repo_write_permission(self) -> None:
        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-create-command-workflow",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Draft a workflow that edits the repo",
                    "content": {
                        "workflow_proposal": {
                            "summary": "Create workflow 'Repo Editing Workflow'.",
                            "workflow": self._workflow_payload_with_command_tool(
                                workflow_id="workflow-repo-edit",
                                name="Repo Editing Workflow",
                            ),
                        }
                    },
                }
            },
        )

        approval = requested["approval_request"]
        permission = approval["proposed_payload"]["repo_write_permission"]
        self.assertEqual(permission["permission_type"], "repo_write")
        self.assertEqual(permission["status"], "pending_human_approval")
        self.assertEqual(permission["mounts"][0]["mode"], "rw")
        self.assertEqual(
            approval["proposed_payload"]["workflow"]["metadata"]["repo_write_permission"]["status"],
            "pending_human_approval",
        )
        self.assertEqual(
            requested["assistant_message"]["content"]["repo_write_permission"]["status"],
            "pending_human_approval",
        )

        approved = await self.service.approve_request(
            approval["id"],
            actor_user_id="user-1",
            reason="Allow repo edits",
        )
        saved_permission = approved["workflow"]["metadata"]["repo_write_permission"]
        self.assertEqual(saved_permission["status"], "approved")
        self.assertEqual(saved_permission["approved_by_user_id"], "user-1")
        self.assertEqual(saved_permission["approval_request_id"], approval["id"])

        workflow = await self.context.workflow_repo.get("workflow-repo-edit")
        assert workflow is not None
        self.assertEqual(workflow.metadata["repo_write_permission"]["status"], "approved")

    async def test_plain_text_run_inspect_goes_to_llm_tools(self) -> None:
        with patch(
                "app.services.conversations.core.ExecutionService.get_execution",
                new=AsyncMock(),
        ) as get_execution:
            response = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "role": ConversationRole.USER.value,
                        "message_type": ConversationMessageType.USER_TEXT.value,
                        "plain_text": "What happened in this run?",
                        "content": {"text": "What happened in this run?"},
                        "metadata": {
                            "page_context": {
                                "surface": "runs.detail",
                                "selection": {"runId": "run-page-context-1"},
                                "entities": [{"type": "run", "id": "run-page-context-1"}],
                            }
                        },
                    }
                },
            )

        get_execution.assert_not_awaited()
        self.assertEqual(response["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(response["assistant_message"]["plain_text"], "direct reply")

    async def test_plain_text_run_pause_goes_to_llm_tools(self) -> None:
        self.context.control_plane.pause = AsyncMock(
            return_value=_FakeControlPlaneExecution("run-page-context-1", "paused")
        )

        response = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "role": ConversationRole.USER.value,
                    "message_type": ConversationMessageType.USER_TEXT.value,
                    "plain_text": "Please pause this run.",
                    "content": {"text": "Please pause this run."},
                    "metadata": {
                        "page_context": {
                            "surface": "runs.detail",
                            "selection": {"runId": "run-page-context-1"},
                            "entities": [
                                {
                                    "type": "run",
                                    "id": "run-page-context-1",
                                    "name": "Run page context",
                                }
                            ],
                        }
                    },
                }
            },
        )

        self.context.control_plane.pause.assert_not_awaited()
        self.assertEqual(response["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(response["assistant_message"]["plain_text"], "direct reply")

    async def test_plain_text_run_cancel_ignores_runs_list_context(self) -> None:
        self.context.control_plane.cancel = AsyncMock(
            return_value=_FakeControlPlaneExecution("run-page-context-1", "cancelled")
        )

        response = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "role": ConversationRole.USER.value,
                    "message_type": ConversationMessageType.USER_TEXT.value,
                    "plain_text": "Please cancel this run.",
                    "content": {"text": "Please cancel this run."},
                    "metadata": {
                        "page_context": {
                            "surface": "runs.list",
                            "selection": {"runId": "run-page-context-1"},
                            "entities": [{"type": "run", "id": "run-page-context-1"}],
                        }
                    },
                }
            },
        )

        self.context.control_plane.cancel.assert_not_awaited()
        self.assertEqual(response["assistant_message"]["plain_text"], "direct reply")

    async def test_plain_text_run_approval_goes_to_llm_tools(self) -> None:
        self.context.control_plane.approve = AsyncMock(return_value=True)

        response = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "role": ConversationRole.USER.value,
                    "message_type": ConversationMessageType.USER_TEXT.value,
                    "plain_text": "Please approve the pending request.",
                    "content": {"text": "Please approve the pending request."},
                    "metadata": {
                        "page_context": {
                            "surface": "runs.detail",
                            "selection": {
                                "runId": "run-page-context-1",
                                "toolId": "tool-needs-approval",
                            },
                        }
                    },
                }
            },
        )

        self.context.control_plane.approve.assert_not_awaited()
        self.assertEqual(response["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(response["assistant_message"]["plain_text"], "direct reply")

    async def test_plain_text_workflow_create_request_goes_to_llm_tools(self) -> None:
        workflow = WorkflowDefinition.model_validate(
            self._workflow_payload(workflow_id="workflow-plain-text", name="Plain Text Workflow")
        )
        with patch(
                "app.services.conversations.core.WorkflowBuilderService.build_workflow_definition",
                new=AsyncMock(return_value=workflow),
        ) as build_workflow:
            requested = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "id": "message-plain-text-create",
                        "role": "user",
                        "message_type": "user_text",
                        "plain_text": "Can you build me a workflow that reviews the repo every day?",
                        "content": {"text": "Can you build me a workflow that reviews the repo every day?"},
                    }
                },
            )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)
        build_workflow.assert_not_awaited()

    async def test_plain_text_workflow_create_fallback_is_not_used_before_llm(self) -> None:
        with patch.dict("os.environ", {"TZ": "Asia/Singapore"}), patch(
                "app.services.conversations.core.WorkflowBuilderService.build_workflow_definition",
                new=AsyncMock(side_effect=RuntimeError("missing_scope: model.request")),
        ) as build_workflow:
            requested = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "id": "message-plain-text-create-fallback",
                        "role": "user",
                        "message_type": "user_text",
                        "plain_text": (
                            "Can you build me a workflow where it comes up with 1 new ideas everyday at 7am "
                            "on how to improve this agency repo and identify vulnerabilities or fixes?"
                        ),
                        "content": {
                            "text": (
                                "Can you build me a workflow where it comes up with 1 new ideas everyday at 7am "
                                "on how to improve this agency repo and identify vulnerabilities or fixes?"
                            )
                        },
                    }
                },
            )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)
        build_workflow.assert_not_awaited()
        schedules = await self.context.schedule_repo.list()
        self.assertEqual(len(schedules), 0)

    async def _request_sample_workflow(self, expected_output="copper meadow", *, input_payload=None, entered=None):
        class TrialModel(_FakeModelClient):
            def generate_text(self, messages, **kwargs):
                if kwargs.get("tools"):
                    raise AssertionError("A proposal sample must not expose tools")
                return ModelResponse(content='{"handoff":"copper meadow"}', provider="ollama", model=self.profile.model)

            def generate_structured(self, messages, **kwargs):
                return self.generate_text(messages, **kwargs)

            async def agenerate_text(self, messages, **kwargs):
                if entered is not None:
                    entered.set()
                    await asyncio.Event().wait()
                return self.generate_text(messages, **kwargs)

        self.context.llm_provider_registry.register("ollama", TrialModel)
        await self.context.model_profile_repo.save(ModelProfileDefinition(
            id="proposal-ollama", name="Ollama fixture", provider="ollama", model="fixture",
        ))
        workflow = self._workflow_payload(workflow_id="sample-workflow", name="Reusable handoff")
        workflow["agent_definitions"] = [{
            "id": "sample-worker", "name": "Handoff worker", "model_profile_id": "proposal-ollama", "tool_ids": [],
        }]
        workflow["task_definitions"][0].update({
            "agent_id": "sample-worker", "input_schema": {
                "type": "object", "required": ["note"], "properties": {"note": {"type": "string"}},
            },
            "output_schema": {
                "type": "object", "required": ["handoff"], "properties": {"handoff": {"type": "string"}},
            },
        })
        return await self.service.post_message("conversation-1", {
            "message": {
                "id": "sample-workflow-user", "role": "user", "message_type": "user_text",
                "plain_text": "Draft and trial a reusable note handoff.",
                "content": {"workflow_proposal": {
                    "workflow": workflow, "sample_trial": {
                        "input_payload": input_payload if input_payload is not None else {"note": "copper meadow"},
                        "expected_output": {"handoff": expected_output},
                    },
                }},
            },
        })

    async def test_sample_passes_before_approval_without_registering_workflow(self):
        from app.services.workflow_proposal_trials import workflow_trial_digest

        response = await self._request_sample_workflow()
        approval = response["approval_request"]
        data = approval["proposed_payload"]
        evidence = data["sample_trial"]
        self.assertEqual(evidence["status"], "passed", evidence)
        self.assertEqual(evidence["actual_output"], {"handoff": "copper meadow"})
        self.assertEqual(evidence["workflow_sha256"], workflow_trial_digest(
            WorkflowDefinition.model_validate(data["workflow"])))
        self.assertEqual(response["assistant_message"]["content"]["sample_trial"], evidence)
        self.assertIsNone(await self.context.workflow_repo.get("sample-workflow"))
        self.assertIsNone(await self.context.execution_store.get_execution(evidence["trial_execution_id"]))
        background = BackgroundTasks()
        accepted = await self.service.approve_request(
            approval["id"], actor_user_id="user-1", reason=None, background_tasks=background,
        )
        self.assertIn("Approved and saved Reusable handoff, revision 1", accepted["assistant_message"]["plain_text"])
        self.assertEqual(accepted["assistant_message"]["metadata"]["turn_id"], "turn:sample-workflow-user")
        self.assertEqual(background.tasks, [])
        saved = accepted["workflow"]
        self.assertEqual(saved["task_definitions"], data["workflow"]["task_definitions"])
        self.assertEqual(saved["agent_definitions"], data["workflow"]["agent_definitions"])

    async def test_failed_sample_blocks_approval_and_leaves_review_pending(self):
        response = await self._request_sample_workflow(expected_output="silver river")
        approval = response["approval_request"]
        evidence = approval["proposed_payload"]["sample_trial"]
        self.assertEqual(evidence["status"], "failed")
        self.assertEqual(evidence["actual_output"], {"handoff": "copper meadow"})
        with self.assertRaisesRegex(ConversationApprovalStateError, "passing sample"):
            await self.service.approve_request(approval["id"], actor_user_id="user-1", reason=None)
        self.assertIsNone(await self.context.workflow_repo.get("sample-workflow"))
        self.assertEqual((await self.context.conversation_approval_repo.get(approval["id"])).status.value, "pending")

    async def test_invalid_input_stops_before_sample_execution(self):
        result = await self._request_sample_workflow(input_payload={"note": 42})
        evidence = result["approval_request"]["proposed_payload"]["sample_trial"]
        self.assertEqual(evidence["status"], "failed")
        self.assertIn("not of type", evidence["reason"])
        self.assertNotIn("trial_execution_id", evidence)

    async def test_stop_during_sample_does_not_leave_a_launchable_review(self):
        from app.services.conversation_turn_control import stop_turn

        entered = asyncio.Event()
        pending = asyncio.create_task(self._request_sample_workflow(entered=entered))
        try:
            await asyncio.wait_for(entered.wait(), 5)
            await stop_turn(self.context, conversation_id="conversation-1", origin_message_id="sample-workflow-user")
            response = await asyncio.wait_for(pending, 5)
        finally:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        self.assertEqual(response["assistant_message"]["metadata"]["assistant_turn_status"], "cancelled")
        self.assertEqual(await self.context.conversation_approval_repo.list_by_conversation("conversation-1"), [])
        self.assertIsNone(await self.context.workflow_repo.get("sample-workflow"))

    async def test_changed_model_profile_requires_a_fresh_trial(self):
        result = await self._request_sample_workflow()
        approval = result["approval_request"]
        self.assertEqual(approval["proposed_payload"]["sample_trial"]["status"], "passed")
        await self.context.model_profile_repo.update("proposal-ollama", {"temperature": 0.8})
        with self.assertRaisesRegex(ConversationApprovalStateError, "profile changed"):
            await self.service.approve_request(approval["id"], actor_user_id="user-1", reason=None)
        self.assertIsNone(await self.context.workflow_repo.get("sample-workflow"))

    async def test_rejected_create_saves_draft_workflow(self) -> None:
        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-create-reject",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Draft a workflow",
                    "content": {
                        "workflow_proposal": {
                            "summary": "Create workflow 'Workflow Draft'.",
                            "workflow": self._workflow_payload(workflow_id="workflow-draft", name="Workflow Draft"),
                        }
                    },
                }
            },
        )

        rejected = await self.service.reject_request(
            requested["approval_request"]["id"],
            actor_user_id="user-1",
            reason="Keep as draft",
        )
        self.assertEqual(rejected["approval_request"]["status"], "rejected")
        self.assertEqual(rejected["workflow"]["id"], "workflow-draft")

        workflow = await self.context.workflow_repo.get("workflow-draft")
        assert workflow is not None
        self.assertFalse(workflow.versioning.is_published)
        self.assertIn("draft", workflow.versioning.labels)
        self.assertEqual(workflow.metadata["created_by"], "user-1")
        self.assertEqual(workflow.metadata["owner_ids"], ["user-1"])
        self.assertEqual(workflow.metadata["provenance"]["decision"], "rejected_saved_as_draft")
        with self.assertRaisesRegex(ValueError, "declined draft"):
            await self.context.runtime_registry.create_execution(workflow.id, {}, {"created_by": "user-1"})

    async def test_approved_update_creates_new_active_revision(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition(
                id="workflow-update",
                name="Workflow Update",
                description="Original description",
                entrypoint="node-1",
                metadata={"visible_to_main_agent": True, "mutable_by_main_agent": True},
                versioning={"version": "1.0.0", "revision": 1, "parent_version": None, "is_published": True,
                            "labels": []},
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update the workflow",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-update",
                            "summary": "Update workflow 'Workflow Update'.",
                            "workflow": self._workflow_payload(
                                workflow_id="workflow-update",
                                name="Workflow Update",
                                description="Updated description",
                            ),
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        approved = await self.service.approve_request(
            requested["approval_request"]["id"],
            actor_user_id="user-1",
            reason="Ship it",
        )
        self.assertEqual(approved["workflow"]["versioning"]["revision"], 2)
        self.assertTrue(approved["workflow"]["versioning"]["is_published"])
        self.assertEqual(approved["message"]["content"]["action"], "workflow_update")
        self.assertEqual(approved["message"]["content"]["target_type"], "workflow")
        self.assertEqual(approved["message"]["content"]["target_id"], "workflow-update")

        workflow = await self.context.workflow_repo.get("workflow-update")
        assert workflow is not None
        self.assertEqual(workflow.description, "Updated description")
        self.assertEqual(workflow.versioning.revision, 2)
        self.assertEqual(workflow.versioning.parent_version, "1.0.0")
        self.assertEqual(workflow.metadata["created_by"], "user-1")
        self.assertEqual(workflow.metadata["owner_ids"], ["user-1"])
        self.assertEqual(workflow.metadata["provenance"]["decision"], "approved")

    async def test_plain_text_workflow_update_goes_to_llm_tools_with_page_context(self) -> None:
        current = WorkflowDefinition(
            id="workflow-context",
            name="Context Workflow",
            description="Original description",
            entrypoint="node-1",
            metadata={"visible_to_main_agent": True, "mutable_by_main_agent": True},
            versioning={
                "version": "1.0.0",
                "revision": 1,
                "parent_version": None,
                "is_published": True,
                "labels": [],
            },
        )
        await self.context.workflow_repo.save(current)
        with patch(
                "app.services.conversations.core.WorkflowBuilderService.update_workflow_definition",
                new=AsyncMock(),
        ) as update_workflow:
            requested = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "id": "message-context-update",
                        "role": "user",
                        "message_type": "user_text",
                        "plain_text": "Please modify this workflow to add a review step.",
                        "content": {"text": "Please modify this workflow to add a review step."},
                        "metadata": {
                            "page_context": {
                                "surface": "workflow.detail",
                                "entities": [
                                    {
                                        "type": "workflow",
                                        "id": "workflow-context",
                                        "name": "Context Workflow",
                                    }
                                ],
                            }
                        },
                    }
                },
            )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)
        update_workflow.assert_not_awaited()

    async def test_plain_text_workflow_description_update_goes_to_llm_tools(self) -> None:
        current = WorkflowDefinition.model_validate(
            self._workflow_payload(
                workflow_id="e2e-workflow-page-context",
                name="E2E Page Context Workflow",
                description="Original description",
            )
        ).model_copy(
            update={
                "versioning": VersionDefinition(
                    version="1.0.0",
                    revision=1,
                    parent_version=None,
                    is_published=True,
                    labels=[],
                ),
            }
        )
        await self.context.workflow_repo.save(current)

        with patch(
                "app.services.conversations.core.WorkflowBuilderService.update_workflow_definition",
                new=AsyncMock(),
        ) as update_workflow:
            requested = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "id": "message-workflow-description-context-update",
                        "role": "user",
                        "message_type": "user_text",
                        "plain_text": (
                            "Please propose updating this workflow by changing its description "
                            "to `Verified by workflow popup e2e`."
                        ),
                        "content": {
                            "text": (
                                "Please propose updating this workflow by changing its description "
                                "to `Verified by workflow popup e2e`."
                            )
                        },
                        "metadata": {
                            "page_context": {
                                "surface": "workflow.detail",
                                "entities": [
                                    {
                                        "type": "workflow",
                                        "id": "e2e-workflow-page-context",
                                        "name": "E2E Page Context Workflow",
                                    }
                                ],
                            }
                        },
                    }
                },
            )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)
        update_workflow.assert_not_awaited()

    async def test_plain_text_workflow_description_update_with_explicit_id_goes_to_llm_tools(self) -> None:
        current = WorkflowDefinition.model_validate(
            self._workflow_payload(
                workflow_id="e2e-workflow-explicit-context",
                name="E2E Explicit Workflow",
                description="Original description",
            )
        )
        await self.context.workflow_repo.save(current)

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-explicit-id-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": (
                        "Please propose updating workflow `e2e-workflow-explicit-context` by changing its "
                        "description to `Explicit workflow id update`."
                    ),
                    "content": {
                        "text": (
                            "Please propose updating workflow `e2e-workflow-explicit-context` by changing its "
                            "description to `Explicit workflow id update`."
                        )
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)

    async def test_workflow_update_proposal_returns_noop_when_requested_change_matches_current_state(self) -> None:
        current = WorkflowDefinition.model_validate(
            self._workflow_payload(
                workflow_id="e2e-workflows-p1779866142367-nochange",
                name="E2E Workflow No Change",
                description="Smoke test: popup assistant can propose page-scoped workflow changes.",
            )
        )
        await self.context.workflow_repo.save(current)

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-nochange",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Propose the same workflow description again.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "e2e-workflows-p1779866142367-nochange",
                            "patch": {
                                "description": "Smoke test: popup assistant can propose page-scoped workflow changes."
                            },
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(
            requested["assistant_message"]["plain_text"],
            "I did not create a workflow update proposal because 'E2E Workflow No Change' already matches the requested changes.",
        )
        self.assertNotIn("approval_request", requested)

    async def test_structured_workflow_update_uses_page_context_workflow_id(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-structured-context",
                    name="Structured Context Workflow",
                    description="Original description",
                )
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-structured-context-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow description.",
                    "content": {
                        "workflow_update_proposal": {
                            "summary": "Update structured workflow from page context.",
                            "patch": {"description": "Updated from workflow page context"},
                        }
                    },
                    "metadata": {
                        "page_context": {
                            "surface": "workflow.detail",
                            "selection": {"workflowId": "workflow-structured-context"},
                            "entities": [
                                {
                                    "type": "workflow",
                                    "id": "workflow-structured-context",
                                    "name": "Structured Context Workflow",
                                }
                            ],
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        self.assertEqual(requested["approval_request"]["approval_type"], "workflow_update")
        self.assertEqual(requested["approval_request"]["target_type"], "workflow")
        self.assertEqual(requested["approval_request"]["target_id"], "workflow-structured-context")
        self.assertEqual(
            requested["approval_request"]["proposed_payload"]["workflow"]["description"],
            "Updated from workflow page context",
        )

    async def test_workflow_update_proposal_repairs_unguarded_network_tool_security(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-network-update",
                    name="Network Workflow",
                    description="Original description",
                )
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-network-tool-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow to send a Discord notification.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-network-update",
                            "summary": "Add network notification tool.",
                            "workflow": self._workflow_payload_with_unguarded_network_tool(
                                workflow_id="workflow-network-update",
                                name="Network Workflow",
                            ),
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        security = requested["approval_request"]["proposed_payload"]["workflow"]["tool_definitions"][0]["security"]
        self.assertTrue(security["allow_network"])
        self.assertTrue(security["requires_approval"])
        self.assertTrue(security["sandbox_required"])
        self.assertTrue(security["dangerous"])

    async def test_workflow_update_proposal_maps_generated_http_request_to_dynamic_api_tool(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-discord-update",
                    name="Discord Workflow",
                    description="Original description",
                )
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-discord-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow to post research to Discord.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-discord-update",
                            "summary": "Post research to Discord.",
                            "workflow": self._workflow_payload_with_http_request_tool(
                                workflow_id="workflow-discord-update",
                                name="Discord Workflow",
                            ),
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        self.assertEqual(workflow["task_definitions"][0]["tool_ids"], ["agency.http.request"])
        self.assertEqual(workflow["tool_definitions"][0]["id"], "agency.http.request")
        self.assertEqual(workflow["tool_definitions"][0]["tool_type"], "python_function")
        self.assertEqual(
            workflow["tool_definitions"][0]["implementation"]["target"],
            "app.tools.implementations.http_integrations",
        )
        self.assertEqual(requested["approval_request"]["metadata"]["validation_repair"]["remaining_errors"], [])

    async def test_workflow_update_proposal_auto_resolves_discord_connector_binding(self) -> None:
        await self.context.credential_repo.create(
            CredentialDefinition(
                id="credential-discord-support",
                owner_user_id="user-1",
                name="Discord Support",
                provider="discord-bot",
                secret_ref="secret://agency/discord-support-token",
                metadata={
                    "application_id": "app-discord-support",
                    "bot_user_id": "10002",
                    "default_guild_id": "guild-456",
                },
            )
        )
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-discord-auto-resolve",
                    name="Discord Workflow",
                    description="Original description",
                )
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-discord-auto-resolve",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow to post research to Discord.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-discord-auto-resolve",
                            "summary": "Post research to Discord.",
                            "workflow": {
                                **self._workflow_payload_with_http_request_tool(
                                    workflow_id="workflow-discord-auto-resolve",
                                    name="Discord Workflow",
                                ),
                                "metadata": {
                                    "connector_bindings": [
                                        {
                                            "provider": "discord-bot",
                                            "purpose": "discord_delivery",
                                            "target_scope": {"default_guild_id": "guild-456"},
                                        }
                                    ]
                                },
                            },
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        bindings = workflow["metadata"]["connector_bindings"]
        self.assertEqual(len(bindings), 1)
        self.assertEqual(bindings[0]["provider"], "discord-bot")
        self.assertEqual(bindings[0]["credential_id"], "credential-discord-support")
        self.assertEqual(requested["approval_request"]["metadata"]["validation_repair"]["remaining_errors"], [])

    async def test_workflow_update_proposal_uses_dynamic_api_tool_for_generic_http_research(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-research-http-update",
                    name="Research HTTP Workflow",
                    description="Original description",
                )
            )
        )

        workflow_payload = self._workflow_payload_with_http_request_tool(
            workflow_id="workflow-research-http-update",
            name="Research HTTP Workflow",
            implementation_target="agency.system.http",
            description="Research live news over HTTP.",
        )
        workflow_payload["task_definitions"][0]["name"] = "Research live news"
        workflow_payload["task_definitions"][0]["description"] = "Fetch current news items over HTTP."

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-research-http-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow to research live news over HTTP.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-research-http-update",
                            "summary": "Research live news.",
                            "workflow": workflow_payload,
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        self.assertEqual(workflow["task_definitions"][0]["tool_ids"], ["agency.http.request"])
        self.assertEqual(workflow["tool_definitions"][0]["id"], "agency.http.request")
        self.assertEqual(requested["approval_request"]["metadata"]["validation_repair"]["remaining_errors"], [])

    async def test_workflow_update_pins_dynamic_api_tool_when_repo_copy_has_stale_security(self) -> None:
        await self.context.tool_repo.create(
            ToolDefinition(
                id="agency.http.request",
                name="send_http_request",
                description="Stale dynamic API tool copy missing approval and sandbox flags.",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="app.tools.implementations.http_integrations",
                    callable_name="execute_custom_api",
                ),
                security=SecuritySettings(allow_network=True),
            )
        )
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-stale-http-tool-update",
                    name="Stale HTTP Tool Workflow",
                    description="Original description",
                )
            )
        )
        proposed = self._workflow_payload(
            workflow_id="workflow-stale-http-tool-update",
            name="Stale HTTP Tool Workflow",
            description="Post to Discord through the dynamic API tool.",
        )
        proposed["agent_definitions"] = [
            {
                "id": "agent-discord",
                "name": "Discord Agent",
                "instructions": "Post workflow output to Discord.",
                "tool_ids": [],
                "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
                "metadata": {},
            }
        ]
        proposed["task_definitions"][0]["agent_id"] = "agent-discord"
        proposed["task_definitions"][0]["tool_ids"] = ["agency.http.request"]
        proposed["tool_definitions"] = []

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-stale-http-tool-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow to post to Discord.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-stale-http-tool-update",
                            "summary": "Post to Discord.",
                            "workflow": proposed,
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        self.assertEqual(workflow["task_definitions"][0]["tool_ids"], ["agency.http.request"])
        self.assertEqual(workflow["agent_definitions"][0]["tool_ids"], ["agency.http.request"])
        http_tool = workflow["tool_definitions"][0]
        self.assertEqual(http_tool["id"], "agency.http.request")
        self.assertTrue(http_tool["security"]["requires_approval"])
        self.assertTrue(http_tool["security"]["sandbox_required"])
        self.assertTrue(http_tool["security"]["dangerous"])
        self.assertEqual(requested["approval_request"]["metadata"]["validation_repair"]["remaining_errors"], [])

    async def test_workflow_update_proposal_repairs_missing_task_tool_references(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-missing-tools-update",
                    name="News Workflow",
                    description="Original description",
                )
            )
        )
        proposed = self._workflow_payload(
            workflow_id="workflow-missing-tools-update",
            name="News Workflow",
            description="Updated news research workflow.",
        )
        proposed["task_definitions"] = [
            {
                **proposed["task_definitions"][0],
                "id": "task-research-news",
                "name": "Research and Curate News Items",
                "tool_ids": ["missing-news-search-tool"],
            },
            {
                **proposed["task_definitions"][0],
                "id": "task-expand-lookback",
                "name": "Expand Lookback for Category Shortages",
                "tool_ids": ["missing-lookback-tool"],
            },
            {
                **proposed["task_definitions"][0],
                "id": "task-validate-quality",
                "name": "Validate Research Quality Before Writing",
                "tool_ids": ["missing-quality-tool"],
            },
        ]

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-missing-tools-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow with a better research process.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-missing-tools-update",
                            "summary": "Improve news research workflow.",
                            "workflow": proposed,
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        task_definitions = requested["approval_request"]["proposed_payload"]["workflow"]["task_definitions"]
        self.assertEqual([task["tool_ids"] for task in task_definitions], [[], [], []])
        repair = requested["approval_request"]["metadata"]["validation_repair"]
        self.assertEqual(repair["remaining_errors"], [])
        self.assertTrue(any("references a missing tool" in error for error in repair["initial_errors"]))

    async def test_workflow_update_reapplies_safety_repair_after_model_repair(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-model-repair-update",
                    name="Model Repair Workflow",
                    description="Original description",
                )
            )
        )
        proposed = self._workflow_payload(
            workflow_id="workflow-model-repair-update",
            name="Model Repair Workflow",
            description="Updated workflow requiring model repair.",
        )
        proposed["edges"] = [
            {
                "source_node_id": "node-1",
                "target_node_id": "missing-node",
                "edge_type": "default",
                "metadata": {},
            }
        ]
        model_repaired_payload = self._workflow_payload_with_unguarded_network_tool(
            workflow_id="workflow-model-repair-update",
            name="Model Repair Workflow",
        )
        model_repaired_payload["agent_definitions"] = [
            {
                "id": "agent-format-validator",
                "name": "Research and Format Quality Validator",
                "instructions": "Validate research quality and formatting.",
                "tool_ids": ["missing-format-quality-tool"],
                "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
                "metadata": {},
            }
        ]
        model_repaired_payload["task_definitions"][0]["agent_id"] = "agent-format-validator"

        with patch("app.services.conversations.core.WorkflowBuilderService.repair_workflow_definition", new=AsyncMock(
                return_value=WorkflowDefinition.model_validate(model_repaired_payload)
        )):
            requested = await self.service.post_message(
                "conversation-1",
                {
                    "message": {
                        "id": "message-workflow-model-repair-update",
                        "role": "user",
                        "message_type": "user_text",
                        "plain_text": "Update this workflow and repair validation issues.",
                        "content": {
                            "workflow_update_proposal": {
                                "workflow_id": "workflow-model-repair-update",
                                "summary": "Repair workflow.",
                                "workflow": proposed,
                            }
                        },
                    }
                },
            )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        self.assertEqual(workflow["agent_definitions"][0]["tool_ids"], ["agency.http.request"])
        security = workflow["tool_definitions"][0]["security"]
        self.assertTrue(security["requires_approval"])
        self.assertTrue(security["sandbox_required"])
        self.assertTrue(security["dangerous"])
        self.assertEqual(requested["approval_request"]["metadata"]["validation_repair"]["remaining_errors"], [])

    async def test_workflow_update_proposal_accepts_workflow_read_view_payload(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-read-view-update",
                    name="Read View Workflow",
                    description="Original description",
                )
            )
        )
        proposed = self._workflow_payload(
            workflow_id="workflow-read-view-update",
            name="Read View Workflow",
            description="Updated from read view payload.",
        )
        proposed["agents"] = [
            {
                "id": "agent-read-view",
                "name": "Research Agent",
                "instructions": "Research with available tools.",
                "tool_ids": ["agency.http.request"],
                "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
            }
        ]
        proposed["tasks"] = [
            {
                **proposed["task_definitions"][0],
                "agent_id": "agent-read-view",
                "tool_ids": ["agency.http.request"],
            }
        ]
        proposed.pop("agent_definitions", None)
        proposed.pop("task_definitions", None)
        proposed["tool_definitions"] = [
            {
                "id": "agency.http.request",
                "name": "send_http_request",
                "description": "Compact built-in tool summary from workflow read view.",
                "tool_type": "python_function",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "implementation_target": "agency.http.request",
                "security": {"allow_network": True},
                "mcp": {},
                "tags": [],
            },
            {
                "id": "agency.browser.open",
                "name": "open_browser",
                "description": "Compact built-in browser summary from workflow read view.",
                "tool_type": "python_function",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "implementation_target": "agency.browser.open",
                "security": {"allow_network": True, "allow_browser": True},
                "mcp": {},
                "tags": [],
            },
        ]
        proposed["input_keys"] = []
        proposed["protected_execution"] = False
        proposed["mutable_by_agent"] = True

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-workflow-read-view-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this workflow from the read view.",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-read-view-update",
                            "summary": "Update from read view payload.",
                            "workflow": proposed,
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "workflow_update_proposal")
        workflow = requested["approval_request"]["proposed_payload"]["workflow"]
        self.assertEqual(workflow["agent_definitions"][0]["id"], "agent-read-view")
        self.assertEqual(workflow["task_definitions"][0]["tool_ids"], ["agency.http.request"])
        self.assertEqual(
            [tool["id"] for tool in workflow["tool_definitions"]],
            ["agency.http.request", "agency.browser.open"],
        )
        self.assertIn("implementation", workflow["tool_definitions"][0])
        self.assertEqual(workflow["metadata"]["input_keys"], [])
        self.assertFalse(workflow["metadata"]["protected_execution"])
        self.assertTrue(workflow["metadata"]["mutable_by_agent"])

    async def test_main_agent_loads_only_the_exact_reviewed_persona_section(self) -> None:
        user = await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.net"))
        persona = await self.context.persona_repo.create(PersonaDefinition(
            slug="dispatch-procedure", name="Dispatch Procedure", created_by_user_id=user.id,
        ))
        version = await self.context.persona_version_repo.create(PersonaVersion(
            persona_id=persona.id, status="approved", approved_by_user_id=user.id,
            package={"workflows": [
                {"title": "Dispatch", "description": "Check the total and list shortages."},
                {"title": "Other", "description": "Unrelated procedure contents."},
            ]},
        ))
        reader = ReviewedProcedures(self.context)
        chat = await self.context.conversation_repo.get("conversation-1")
        selection = {"persona_id": persona.id, "version_id": version.id, "title": "Dispatch",
                     "triggers": ["dispatch report"]}

        async def propose():
            result = await self.service.post_message(chat.id, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": "Review this procedure.",
                "content": {"agent_update_proposal": {"agent_id": "main-agent", "procedure_binding": selection}},
            }})
            return result["approval_request"]

        async def get_active():
            return await self.context.agent_repo.get("main-agent")

        async def approve(item):
            return await self.service.approve_request(
                item["id"], actor_user_id=user.id, reason="Reviewed", background_tasks=BackgroundTasks(),
            )

        pending = await propose()
        self.assertEqual(pending["proposed_payload"]["procedure_review"]["section"], "Check the total and list shortages.")
        self.assertEqual(await reader.for_turn(await get_active(), chat, "Make a dispatch report."), ("", {}))
        self.assertEqual(await reader.discover(await get_active(), chat, "skills"), ({"skills": []}, {}))
        updated = version.model_copy(update={"package": {"workflows": [
            {"title": "Dispatch", "description": "List exceptions before the total."},
            {"title": "Other", "description": "Unrelated procedure contents."},
        ]}})
        await self.context.persona_version_repo.save(updated)
        with self.assertRaisesRegex(ConversationApprovalStateError, "procedure section changed"):
            await approve(pending)
        freshly_reviewed = await propose()
        stale_duplicate = await propose()
        await approve(freshly_reviewed)
        with self.assertRaisesRegex(ConversationApprovalStateError, "agent changed"):
            await approve(stale_duplicate)

        active = await get_active()
        prompt, evidence = await reader.for_turn(active, chat, "Make a dispatch report.")
        self.assertIn("List exceptions before the total.", prompt)
        self.assertNotIn("Unrelated procedure", prompt)
        self.assertEqual(evidence["approval_id"], freshly_reviewed["id"])
        index, _ = await reader.discover(active, chat, "skills")
        [entry] = index["skills"]
        key = entry["query"]
        self.assertTrue(key.startswith("skill:reviewed-"))
        self.assertEqual(entry, {"query": key, "title": "Dispatch", "triggers": ["dispatch report"]})
        details, receipt = await reader.discover(active, chat, key)
        self.assertEqual(details, {"query": key, "title": "Dispatch", "steps": "List exceptions before the total."})
        self.assertEqual(receipt["approval_id"], freshly_reviewed["id"])
        self.assertEqual(receipt["version_id"], version.id)
        lookup = SkillDiscovery(self.context, chat, active)
        operations = {"status": "ok", "items": [{"tool_id": "example"}]}
        found = await lookup.augment("dispatch total", {}, operations)
        self.assertEqual(found["skills"], [entry])
        self.assertEqual(found["items"], operations["items"])
        self.assertEqual(lookup.loaded, {})
        for unrelated in ("arithmetic", "agency", "*", "agency.workflow dispatch"):
            self.assertIs(await lookup.augment(unrelated, {}, operations), operations)
        self.assertEqual((await lookup.augment(key, {}, operations))["steps"], details["steps"])
        self.assertEqual(lookup.loaded, {key: receipt})
        reply = AsyncMock(return_value={"text": "Report ready."})
        with patch.object(ConversationService, "_call_direct_reply_model", reply):
            sent = await self.service.post_message(chat.id, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": "Make a dispatch report.",
            }})
        self.assertEqual(sent["assistant_message"]["plain_text"], "Report ready.")
        model_input = build_model_messages(
            instructions=reply.await_args.kwargs["instructions"], history=reply.await_args.kwargs["history"],
            task_guidance=reply.await_args.kwargs["task_guidance"],
        )
        guided = [item for item in model_input if isinstance(item.content, str)
                  and "List exceptions before the total." in item.content]
        self.assertEqual(len(guided), 1)
        self.assertEqual(guided[0].role, "user")
        self.assertIn("Make a dispatch report.", guided[0].content)
        self.assertEqual(reply.await_args.kwargs["routing_metadata"]["reviewed_procedure"], evidence)
        for other_chat, query in (
            (chat, "Check the dispatch total."),
            (chat.model_copy(update={"created_by_user_id": "other-user"}), "Make a dispatch report."),
            (chat.model_copy(update={"workspace_id": "other-workspace"}), "Make a dispatch report."),
        ):
            self.assertEqual(await reader.for_turn(active, other_chat, query), ("", {}))
            if other_chat != chat:
                self.assertEqual(await reader.discover(active, other_chat, "skills"), ({"skills": []}, {}))
                self.assertEqual(await reader.discover(active, other_chat, key), ({}, {}))
        await self.context.persona_version_repo.save(version)
        self.assertEqual(await reader.for_turn(active, chat, "Make a dispatch report."), ("", {}))
        self.assertEqual((await lookup.augment(key, {}, operations))["status"], "unavailable")
        self.assertIs(await lookup.augment("dispatch total", {}, operations), operations)
        self.assertEqual(await reader.discover(active, chat, key), ({}, {}))
        self.assertEqual(await reader.discover(active, chat, "skills"), ({"skills": []}, {}))

    async def test_keyword_search_includes_steps_only_for_one_clear_reviewed_title(self):
        owner = await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.net"))
        chat = await self.context.conversation_repo.get("conversation-1")
        operations = {"status": "ok", "items": [{"tool_id": "example"}], "next_offset": 5}

        async def activate(title, trigger):
            persona = await self.context.persona_repo.create(PersonaDefinition(
                slug=title.lower().replace(" ", "-"), name=title, created_by_user_id=owner.id,
            ))
            version = await self.context.persona_version_repo.create(PersonaVersion(
                persona_id=persona.id, status="approved", approved_by_user_id=owner.id,
                package={"workflows": [{"title": title, "description": "List exceptions before the total."}]},
            ))
            turn = await self.service.post_message(chat.id, {"message": {
                "role": "user", "message_type": "user_text", "plain_text": "Review this procedure.",
                "content": {"agent_update_proposal": {"agent_id": "main-agent", "procedure_binding": {
                    "persona_id": persona.id, "version_id": version.id, "title": title, "triggers": [trigger],
                }}},
            }})
            review = turn["approval_request"]["id"]
            await self.service.approve_request(review, actor_user_id=owner.id, reason="Reviewed",
                                               background_tasks=BackgroundTasks())
            return review, version

        review, version = await activate("Dispatch invoice", "morning shipment")
        agent = await self.context.agent_repo.get("main-agent")
        for other in (chat.model_copy(update={"workspace_id": "elsewhere"}),
                      chat.model_copy(update={"created_by_user_id": "different"})):
            self.assertIs(await SkillDiscovery(self.context, other, agent).augment(
                "dispatch invoices", {}, operations), operations)
        lookup = SkillDiscovery(self.context, chat, agent)
        for query in ("dispatch", "dispatch totals", "morning shipment", "invoice invoice"):
            match = await lookup.augment(query, {}, operations)
            self.assertNotIn("steps", match["skills"][0])
            self.assertFalse(lookup.loaded)
        for query in ("invoice dispatch", "dispatch invoices", "dispatching invoices"):
            match = await lookup.augment(query, {}, operations)
            self.assertEqual(match["items"], operations["items"])
            self.assertEqual(match["next_offset"], 5)
            [skill] = match["skills"]
            self.assertEqual(skill["steps"], "List exceptions before the total.")
            self.assertEqual(lookup.loaded[skill["query"]]["approval_id"], review)
        # A section can disappear between the catalog read and the subsequent detail lookup.
        catalog, _ = await lookup._reviewed("skills")
        fresh = SkillDiscovery(self.context, chat, agent)
        with patch.object(fresh, "_reviewed", side_effect=[(catalog, {}), ({}, {})]):
            self.assertIs(await fresh.augment("dispatch invoices", {}, operations), operations)
            self.assertFalse(fresh.loaded)
        await activate("Dispatch contacts", "contacts list")
        lookup = SkillDiscovery(self.context, chat, await self.context.agent_repo.get("main-agent"))
        ambiguous = await lookup.augment("dispatch invoices", {}, operations)
        self.assertEqual(len(ambiguous["skills"]), 2)
        self.assertNotIn("steps", str(ambiguous))
        self.assertFalse(lookup.loaded)
        await self.context.persona_version_repo.save(version.model_copy(update={"package": {}}))
        self.assertIs(await lookup.augment("invoice invoices", {}, operations), operations)

    async def test_structured_agent_update_uses_page_context_agent_id(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="agent-context",
                name="Context Agent",
                description="Original description",
                role="Original role",
                instructions="Original instructions",
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-agent-context-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update this agent description.",
                    "content": {
                        "agent_update_proposal": {
                            "summary": "Update agent 'Context Agent'.",
                            "patch": {"description": "Updated from page context"},
                        }
                    },
                    "metadata": {
                        "page_context": {
                            "surface": "agent.list",
                            "selection": {"agentId": "agent-context"},
                            "entities": [
                                {
                                    "type": "agent",
                                    "id": "agent-context",
                                    "name": "Context Agent",
                                }
                            ],
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "approval_request")
        self.assertEqual(requested["approval_request"]["approval_type"], "other")
        self.assertEqual(requested["approval_request"]["target_type"], "agent")
        self.assertEqual(requested["approval_request"]["target_id"], "agent-context")
        self.assertEqual(
            requested["approval_request"]["proposed_payload"]["agent"]["description"],
            "Updated from page context",
        )

    async def test_plain_text_agent_update_goes_to_llm_tools(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="agent-plain-context",
                name="Context Agent",
                description="Original description",
                role="Original role",
                instructions="Original instructions",
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-agent-plain-context-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Please rename this agent to Support Triage.",
                    "content": {"text": "Please rename this agent to Support Triage."},
                    "metadata": {
                        "page_context": {
                            "surface": "agent.list",
                            "selection": {"agentId": "agent-plain-context"},
                            "entities": [
                                {
                                    "type": "agent",
                                    "id": "agent-plain-context",
                                    "name": "Context Agent",
                                }
                            ],
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)

    async def test_plain_text_agent_update_with_explicit_id_goes_to_llm_tools(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="e2e-agent-page-context",
                name="E2E Page Context Agent",
                description="Original description",
                role="Temporary QA agent.",
                instructions="Answer briefly.",
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-agent-explicit-id-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": (
                        "Please propose updating agent `e2e-agent-page-context` by changing its "
                        "description to `Verified by popup assistant e2e`."
                    ),
                    "content": {
                        "text": (
                            "Please propose updating agent `e2e-agent-page-context` by changing its "
                            "description to `Verified by popup assistant e2e`."
                        )
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(requested["assistant_message"]["plain_text"], "direct reply")
        self.assertNotIn("approval_request", requested)

    async def test_agent_update_proposal_returns_noop_when_requested_change_matches_current_state(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="e2e-agents-p1779866142367-nochange",
                name="E2E Agent No Change",
                description="Smoke test: popup assistant can propose page-scoped workflow changes.",
                role="Temporary QA agent.",
                instructions="Answer briefly.",
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-agent-nochange",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Propose the same agent description again.",
                    "content": {
                        "agent_update_proposal": {
                            "agent_id": "e2e-agents-p1779866142367-nochange",
                            "patch": {
                                "description": "Smoke test: popup assistant can propose page-scoped workflow changes."
                            },
                        }
                    },
                }
            },
        )

        self.assertEqual(requested["assistant_message"]["message_type"], "assistant_text")
        self.assertEqual(
            requested["assistant_message"]["plain_text"],
            "I did not create an agent update proposal because 'E2E Agent No Change' already matches the requested changes.",
        )
        self.assertNotIn("approval_request", requested)

    async def test_agent_management_tool_proposes_update_from_page_context(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="agent-tool-context",
                name="Tool Context Agent",
                description="Original description",
                role="Original role",
                instructions="Original instructions",
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-agent-tool-context",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update this agent description.",
                content={"text": "Update this agent description."},
                metadata={
                    "page_context": {
                        "surface": "agent.list",
                        "selection": {"agentId": "agent-tool-context"},
                    }
                },
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.agent.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_agent_management_tool(
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={"patch": {"description": "Updated via agent tool"}},
            origin_message_id=origin.id,
        )

        approval = result["approval_payload"]["approval_request"]
        self.assertEqual(approval["approval_type"], "other")
        self.assertEqual(approval["target_type"], "agent")
        self.assertEqual(approval["target_id"], "agent-tool-context")
        self.assertEqual(
            approval["proposed_payload"]["agent"]["description"],
            "Updated via agent tool",
        )

    async def test_reviewed_main_agent_model_change_keeps_setup_and_workflow_in_sync(self):
        candidate = ModelProfileDefinition(
            id="trial-model", name="Trial model", provider="fake", model="trial:small", api_key_ref="private-key-ref",
        )
        await self.context.model_profile_repo.save(candidate)
        await self.context.model_provider_repo.save(
            ModelProviderDefinition(id="local-provider", name="Local provider", provider_type="ollama")
        )
        tool = await self.context.tool_repo.get("agency.agent.models.list")
        profile = await self.setup_service.require_active_main_agent_profile()
        # An exact tag is discoverable without including provider credentials.
        with patch("app.services.models.ModelCatalogService._list_ollama_models",
                   return_value={"source": "live", "models": [{"id": candidate.model, "name": candidate.model}]}
                   ) as discover:
            result = await self.service._execute_conversation_agent_management_tool(
                profile=profile, conversation_id="conversation-1", tool=tool,
                arguments={"query": "trial:small"}, origin_message_id="unused",
            )
        discover.assert_awaited_once()
        self.assertEqual(result["result"]["profiles"][0]["model"], "trial:small")
        self.assertEqual(result["result"]["provider_models"]["provider_id"], "local-provider")
        self.assertEqual(result["result"]["provider_models"]["source"], "live")
        self.assertEqual(result["result"]["provider_models"]["models"][0]["id"], candidate.model)
        self.assertNotIn("private-key-ref", str(result))
        self.assertEqual(result["result"]["main_agent"]["agent_id"], "main-agent")

        request = {"role": "user", "message_type": "user_text", "plain_text": "Switch the Main Agent's model.",
                   "content": {"agent_update_proposal": {
                       "agent_id": "main-agent", "patch": {"model_profile_id": candidate.id},
                   }}}
        await self.context.user_repo.create(UserDefinition(
            id="user-1", email="owner@example.com", display_name="Owner", roles=["user"],
        ))
        denied = await self.service.post_message("conversation-1", request)
        self.assertIn("administrator", denied["assistant_message"]["plain_text"])
        await self.context.user_repo.update("user-1", {"roles": ["admin"]})
        first = (await self.service.post_message("conversation-1", request))["approval_request"]
        self.assertEqual(first["proposed_payload"]["model_review"]["selected"], candidate.model)
        self.assertEqual((await self.context.agent_repo.get("main-agent")).model_profile_id, "profile-fake")

        await self.context.model_profile_repo.update(candidate.id, {"model": "trial:medium"})
        with self.assertRaisesRegex(ConversationApprovalStateError, "selected model changed"):
            await self.service.approve_request(first["id"], actor_user_id="user-1", reason=None)
        second = (await self.service.post_message("conversation-1", request))["approval_request"]
        await self.service.approve_request(second["id"], actor_user_id="user-1", reason=None)
        self.assertEqual((await self.setup_service.require_active_main_agent_profile()).default_model_profile_id,
                         candidate.id)
        self.assertEqual((await self.context.agent_repo.get("main-agent")).model_profile_id, candidate.id)
        workflow = await self.context.workflow_repo.get("main-workflow")
        self.assertEqual(workflow.agent_definitions[0].model_profile_id, candidate.id)

    async def test_tool_context_resolves_selected_tool_entity(self) -> None:
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-entity-context",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Inspect this tool.",
                content={"text": "Inspect this tool."},
                metadata={
                    "page_context": {
                        "surface": "tools.contracts",
                        "entities": [
                            {
                                "type": "tool",
                                "id": "selected-tool",
                                "name": "Selected Tool",
                            }
                        ],
                    }
                },
            )
        )

        self.assertEqual(self.service._tool_id_from_message_context(origin), "selected-tool")

    async def test_generated_package_listing_dispatches_from_chat(self) -> None:
        from app.tools.cli_discovery import list_builtin_tool_definitions
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        tool = next(item for item in list_builtin_tool_definitions() if item.id == "agency.tool.workspace.list")
        packages = {"packages": [{"package_id": "alpha"}, {"package_id": "beta"}], "count": 2}
        with patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.list_packages_with_registry",
                   new=AsyncMock(return_value=packages)) as listing:
            result = await self.service._execute_conversation_tool_management_tool(
                profile=profile, conversation_id="conversation-1", tool=tool,
                arguments={"package_id": "beta"}, origin_message_id="package-list-trial",
            )
        listing.assert_awaited_once()
        self.assertEqual(result["result"]["status"], "ok")
        self.assertEqual(result["result"]["packages"], [{"package_id": "beta"}])
        self.assertEqual(result["result"]["count"], 1)

    async def test_tool_management_update_uses_selected_tool_context_and_patch(self) -> None:
        await self.context.tool_repo.create(
            ToolDefinition(
                id="tool-page-context",
                name="page_context_tool",
                description="Original tool description",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="tests.native_test_tools",
                    callable_name="echo_tool",
                ),
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-update-context",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update this tool description.",
                content={"text": "Update this tool description."},
                metadata={
                    "page_context": {
                        "surface": "tools.contracts",
                        "entities": [
                            {
                                "type": "tool",
                                "id": "tool-page-context",
                                "name": "page_context_tool",
                            }
                        ],
                    }
                },
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.tool.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_tool_management_tool(
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "patch": {"description": "Updated from selected tool context"},
                "summary": "Update selected tool.",
            },
            origin_message_id=origin.id,
        )

        approval = result["approval_payload"]["approval_request"]
        self.assertEqual(approval["approval_type"], "tool_update")
        self.assertEqual(approval["target_type"], "tool")
        self.assertEqual(approval["target_id"], "tool-page-context")
        self.assertEqual(
            approval["proposed_payload"]["tool"]["description"],
            "Updated from selected tool context",
        )

    async def test_workflow_management_tool_uses_page_context_and_patch(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition.model_validate(
                self._workflow_payload(
                    workflow_id="workflow-tool-context",
                    name="Workflow Tool Context",
                    description="Original workflow tool description",
                )
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-workflow-tool-context",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update this workflow description.",
                content={"text": "Update this workflow description."},
                metadata={
                    "page_context": {
                        "surface": "workflow.detail",
                        "selection": {"workflowId": "workflow-tool-context"},
                    }
                },
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.workflow.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_workflow_tool(
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "patch": {"description": "Updated from workflow tool context"},
                "summary": "Update selected workflow.",
            },
            origin_message_id=origin.id,
        )

        approval = result["approval_payload"]["approval_request"]
        self.assertEqual(approval["approval_type"], "workflow_update")
        self.assertEqual(approval["target_type"], "workflow")
        self.assertEqual(approval["target_id"], "workflow-tool-context")
        self.assertEqual(
            approval["proposed_payload"]["workflow"]["description"],
            "Updated from workflow tool context",
        )

    async def test_tool_management_update_uses_page_context_and_approval_persists(self) -> None:
        await self.context.tool_repo.create(
            ToolDefinition(
                id="tool-popup-e2e",
                name="popup_e2e_tool",
                description="Original tool description",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="tests.native_test_tools",
                    callable_name="echo_tool",
                ),
            )
        )

        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-popup-e2e-update",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update this selected tool description.",
                content={"text": "Update this selected tool description."},
                metadata={
                    "page_context": {
                        "surface": "tools.contracts",
                        "entities": [{"type": "tool", "id": "tool-popup-e2e", "name": "popup_e2e_tool"}],
                    }
                },
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.tool.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_tool_management_tool(
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "patch": {"description": "Verified by tool popup e2e"},
                "summary": "Update selected tool.",
            },
            origin_message_id=origin.id,
        )
        requested = result["approval_payload"]

        self.assertEqual(requested["assistant_message"]["message_type"], "approval_request")
        self.assertEqual(requested["approval_request"]["approval_type"], "tool_update")
        self.assertEqual(requested["approval_request"]["target_id"], "tool-popup-e2e")
        self.assertEqual(
            requested["approval_request"]["proposed_payload"]["tool"]["description"],
            "Verified by tool popup e2e",
        )

        before = await self.context.tool_repo.get("tool-popup-e2e")
        assert before is not None
        self.assertEqual(before.description, "Original tool description")

        approved = await self.service.approve_request(
            requested["approval_request"]["id"],
            actor_user_id="user-1",
            reason="Apply it",
        )

        self.assertEqual(approved["approval_request"]["status"], "approved")
        self.assertEqual(approved["tool"]["description"], "Verified by tool popup e2e")
        after = await self.context.tool_repo.get("tool-popup-e2e")
        assert after is not None
        self.assertEqual(after.description, "Verified by tool popup e2e")
        self.assertEqual(after.framework_hints.metadata["provenance"]["action"], "tool_update")
        self.assertEqual(
            after.framework_hints.metadata["provenance"]["approval_request_id"],
            requested["approval_request"]["id"],
        )

    async def test_tool_update_proposal_returns_noop_when_requested_change_matches_current_state(self) -> None:
        await self.context.tool_repo.create(
            ToolDefinition(
                id="e2e-tools-p1779866142367-nochange",
                name="e2e_tool_nochange",
                description="Smoke test: popup assistant can propose page-scoped workflow changes.",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="tests.native_test_tools",
                    callable_name="echo_tool",
                ),
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-nochange",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Propose the same tool description again.",
                content={"text": "Propose the same tool description again."},
                metadata={
                    "page_context": {
                        "surface": "tools.contracts",
                        "selection": {"toolId": "e2e-tools-p1779866142367-nochange"},
                    }
                },
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.tool.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_tool_management_tool(
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "patch": {
                    "description": "Smoke test: popup assistant can propose page-scoped workflow changes."
                },
                "summary": "Reapply the selected tool description.",
            },
            origin_message_id=origin.id,
        )

        self.assertEqual(result["result"]["status"], "error")
        self.assertEqual(
            result["result"]["error"],
            "I did not create a tool update proposal because 'e2e_tool_nochange' already matches the requested changes.",
        )

    async def test_tool_update_proposal_infers_tool_id_from_payload(self) -> None:
        await self.context.tool_repo.create(
            ToolDefinition(
                id="tool-payload-fallback",
                name="tool_payload_fallback",
                description="Original fallback description",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="tests.native_test_tools",
                    callable_name="echo_tool",
                ),
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-payload-fallback",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update the selected tool from the full payload.",
                content={"text": "Update the selected tool from the full payload."},
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.tool.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_tool_management_tool(  # noqa: SLF001
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "summary": "Update the selected tool.",
                "tool": {
                    "id": "tool-payload-fallback",
                    "name": "tool_payload_fallback",
                    "description": "Updated fallback description",
                    "tool_type": "python_function",
                    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
                    "output_schema": {"type": "object"},
                    "implementation": {
                        "implementation_type": "python_function",
                        "target": "tests.native_test_tools",
                        "callable_name": "echo_tool",
                    },
                },
            },
            origin_message_id=origin.id,
        )

        self.assertIn("approval_payload", result)
        self.assertEqual(result["approval_payload"]["approval_request"]["target_id"], "tool-payload-fallback")
        self.assertEqual(
            result["approval_payload"]["approval_request"]["proposed_payload"]["tool"]["description"],
            "Updated fallback description",
        )

    async def test_tool_update_proposal_auto_resolves_connector_credential(self) -> None:
        await self.context.credential_repo.create(
            CredentialDefinition(
                id="credential-discord-unrelated",
                owner_user_id="user-1",
                name="Discord Unrelated",
                provider="discord",
                secret_ref="env://DISCORD_UNRELATED",
                metadata={"guild_id": "guild-unrelated", "bot_user_id": "10001"},
            )
        )
        await self.context.credential_repo.create(
            CredentialDefinition(
                id="credential-discord-support",
                owner_user_id="user-1",
                name="Discord Support",
                provider="discord",
                secret_ref="env://DISCORD_SUPPORT",
                metadata={"guild_id": "guild-456", "bot_user_id": "10002"},
            )
        )
        await self.context.tool_repo.create(
            ToolDefinition(
                id="tool-discord-fallback",
                name="tool_discord_fallback",
                description="Original Discord tool description",
                tool_type=ToolType.PYTHON_FUNCTION,
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                output_schema={"type": "object"},
                implementation=ToolImplementationReference(
                    implementation_type="python_function",
                    target="tests.native_test_tools",
                    callable_name="echo_tool",
                ),
            )
        )
        origin = await self.context.conversation_message_repo.create(
            ConversationMessage(
                id="message-tool-discord-fallback",
                conversation_id="conversation-1",
                role=ConversationRole.USER,
                message_type=ConversationMessageType.USER_TEXT,
                plain_text="Update the Discord connector tool.",
                content={"text": "Update the Discord connector tool."},
            )
        )
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        assert profile is not None
        tool = await self.context.tool_repo.get("agency.tool.propose-update")
        assert tool is not None

        result = await self.service._execute_conversation_tool_management_tool(  # noqa: SLF001
            profile=profile,
            conversation_id="conversation-1",
            tool=tool,
            arguments={
                "summary": "Update the Discord connector tool.",
                "tool": {
                    "id": "tool-discord-fallback",
                    "name": "tool_discord_fallback",
                    "description": "Updated Discord tool description",
                    "tool_type": "python_function",
                    "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
                    "output_schema": {"type": "object"},
                    "implementation": {
                        "implementation_type": "python_function",
                        "target": "tests.native_test_tools",
                        "callable_name": "echo_tool",
                    },
                    "security": {
                        "connector_bindings": [
                            {
                                "provider": "discord",
                                "purpose": "discord_dm_delivery",
                                "target_scope": {"guild_id": "guild-456", "bot_user_id": "10002"},
                            }
                        ]
                    },
                },
            },
            origin_message_id=origin.id,
        )

        self.assertIn("approval_payload", result)
        proposed = result["approval_payload"]["approval_request"]["proposed_payload"]["tool"]
        self.assertEqual(proposed["security"]["connector_bindings"][0]["credential_id"], "credential-discord-support")
        self.assertEqual(proposed["security"]["connector_bindings"][0]["provider"], "discord-bot")

    async def test_tool_update_request_normalizes_legacy_connector_ref_binding(self) -> None:
        current = ToolDefinition(
            id="discord-tool",
            name="Discord Connector Tool",
            description="Send messages through Discord.",
            tool_type=ToolType.PYTHON_FUNCTION,
            input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
            output_schema={"type": "object"},
            implementation=ToolImplementationReference(
                implementation_type="python_function",
                target="tests.native_test_tools",
                callable_name="echo_tool",
                config={"provider": "discord"},
            ),
            security=SecuritySettings(),
        )

        proposed = self.service._tool_from_update_request(  # noqa: SLF001
            current=current,
            request={
                "tool": {
                    "name": current.name,
                    "description": current.description,
                    "tool_type": "python_function",
                    "input_schema": current.input_schema,
                    "output_schema": current.output_schema,
                    "implementation": {
                        "implementation_type": "python_function",
                        "target": "tests.native_test_tools",
                        "callable_name": "echo_tool",
                        "config": {"provider": "discord"},
                    },
                    "security": {
                        "connector_bindings": [
                            {
                                "ref": "credential-discord-support",
                                "purpose": "discord_dm_delivery",
                            }
                        ]
                    },
                }
            },
        )

        self.assertEqual(proposed.security.connector_bindings[0].provider, "discord-bot")
        self.assertEqual(proposed.security.connector_bindings[0].credential_id, "credential-discord-support")
        self.assertEqual(proposed.security.connector_bindings[0].purpose, "discord_dm_delivery")

    async def test_workflow_update_request_normalizes_legacy_connector_ref_binding(self) -> None:
        await self.context.workflow_repo.create(
            WorkflowDefinition(
                id="workflow-discord",
                name="Discord Workflow",
                description="Send Discord messages.",
                entrypoint="node-1",
                nodes=[
                    {
                        "id": "node-1",
                        "name": "Entry",
                        "node_type": "task",
                        "task_id": "task-1",
                        "config": {},
                        "metadata": {},
                    }
                ],
                task_definitions=[
                    {
                        "id": "task-1",
                        "name": "Task One",
                        "description": "Do the work",
                        "tool_ids": [],
                        "depends_on_task_ids": [],
                        "input_schema": {},
                        "output_schema": {},
                        "human_approval_required": False,
                        "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
                        "metadata": {},
                    }
                ],
                agent_definitions=[],
                tool_definitions=[],
                metadata={
                    "connector_bindings": [
                        {
                            "ref": "credential-discord-support",
                            "purpose": "discord_dm_delivery",
                        }
                    ]
                },
            )
        )

        updated = await self.service._workflow_from_update_request(  # noqa: SLF001
            current_workflow=await self.context.workflow_repo.get("workflow-discord"),
            profile=await self.context.main_agent_profile_repo.get("main-agent-profile"),
            request={
                "workflow": {
                    "id": "workflow-discord",
                    "name": "Discord Workflow",
                    "description": "Send Discord messages.",
                    "entrypoint": "node-1",
                    "nodes": [
                        {
                            "id": "node-1",
                            "name": "Entry",
                            "node_type": "task",
                            "task_id": "task-1",
                            "config": {},
                            "metadata": {},
                        }
                    ],
                    "task_definitions": [
                        {
                            "id": "task-1",
                            "name": "Task One",
                            "description": "Do the work",
                            "tool_ids": [],
                            "depends_on_task_ids": [],
                            "input_schema": {},
                            "output_schema": {},
                            "human_approval_required": False,
                            "framework_hints": {"preferred_adapter": None, "adapter_config": {}, "metadata": {}},
                            "metadata": {},
                        }
                    ],
                    "agent_definitions": [],
                    "tool_definitions": [],
                    "metadata": {
                        "connector_bindings": [
                            {
                                "ref": "credential-discord-support",
                                "purpose": "discord_dm_delivery",
                            }
                        ]
                    },
                }
            },
        )

        self.assertEqual(updated.metadata["connector_bindings"][0]["provider"], "discord-bot")
        self.assertEqual(updated.metadata["connector_bindings"][0]["credential_id"], "credential-discord-support")
        self.assertEqual(updated.metadata["connector_bindings"][0]["purpose"], "discord_dm_delivery")

    async def test_approved_agent_update_persists_agent_with_provenance(self) -> None:
        await self.context.agent_repo.save(
            AgentDefinition(
                id="agent-update",
                name="Agent Update",
                description="Original description",
                role="Original role",
                instructions="Original instructions",
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-agent-update",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update the agent",
                    "content": {
                        "agent_update_proposal": {
                            "agent_id": "agent-update",
                            "patch": {
                                "description": "Updated description",
                                "instructions": "Updated instructions",
                            },
                        }
                    },
                }
            },
        )

        from starlette.background import BackgroundTasks
        background = BackgroundTasks()
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})) as reply:
            approved = await self.service.approve_request(
                requested["approval_request"]["id"],
                actor_user_id="user-1",
                reason="Apply it",
                background_tasks=background,
            )
            self.assertEqual(approved["continuation_status"], "pending")
            reply.assert_not_awaited()
            persisted = await self.context.agent_repo.get("agent-update")
            self.assertEqual(persisted.instructions, "Updated instructions")
            await background()
            reply.assert_awaited_once()
        saved_approval = await self.context.conversation_approval_repo.get(requested["approval_request"]["id"])
        self.assertEqual(saved_approval.metadata["assistant_continuation_status"], "completed")

        self.assertEqual(approved["approval_request"]["status"], "approved")
        self.assertEqual(approved["agent"]["description"], "Updated description")
        self.assertEqual(approved["agent"]["instructions"], "Updated instructions")
        self.assertEqual(approved["agent"]["system_prompt"], "Updated instructions")

        agent = await self.context.agent_repo.get("agent-update")
        assert agent is not None
        self.assertEqual(agent.description, "Updated description")
        self.assertEqual(agent.instructions, "Updated instructions")
        self.assertEqual(agent.metadata["provenance"]["action"], "agent_update")
        self.assertEqual(agent.metadata["provenance"]["approval_request_id"], requested["approval_request"]["id"])

    async def test_rejected_update_does_not_mutate_active_workflow(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition(
                id="workflow-no-update",
                name="Workflow No Update",
                description="Original description",
                entrypoint="node-1",
                metadata={"visible_to_main_agent": True, "mutable_by_main_agent": True},
                versioning={"version": "1.0.0", "revision": 1, "parent_version": None, "is_published": True,
                            "labels": []},
            )
        )

        requested = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-update-reject",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Reject the update",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-no-update",
                            "workflow": self._workflow_payload(
                                workflow_id="workflow-no-update",
                                name="Workflow No Update",
                                description="Should not be applied",
                            ),
                        }
                    },
                }
            },
        )

        rejected = await self.service.reject_request(
            requested["approval_request"]["id"],
            actor_user_id="user-1",
            reason="Not now",
        )
        self.assertEqual(rejected["approval_request"]["status"], "rejected")
        self.assertNotIn("workflow", rejected)

        workflow = await self.context.workflow_repo.get("workflow-no-update")
        assert workflow is not None
        self.assertEqual(workflow.description, "Original description")
        self.assertEqual(workflow.versioning.revision, 1)

    async def test_untrusted_external_identity_cannot_create_workflow(self) -> None:
        await self.service.create_conversation(
            {
                "id": "conversation-external",
                "channel_type": "telegram",
                "channel_user_id": "tg-1",
                "created_by_user_id": None,
            }
        )

        result = await self.service.post_message(
            "conversation-external",
            {
                "message": {
                    "id": "message-external-create",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Create externally",
                    "content": {
                        "workflow_proposal": {
                            "workflow": self._workflow_payload(workflow_id="workflow-external",
                                                               name="External Workflow")
                        }
                    },
                }
            },
        )

        self.assertEqual(
            result["assistant_message"]["plain_text"],
            "This channel is not allowed to create or update workflows without a trusted mapped identity.",
        )

    async def test_immutable_workflow_cannot_be_updated(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition(
                id="workflow-immutable",
                name="Immutable Workflow",
                description="Original description",
                entrypoint="node-1",
                metadata={"visible_to_main_agent": True, "mutable_by_main_agent": False},
                versioning={"version": "1.0.0", "revision": 1, "parent_version": None, "is_published": True,
                            "labels": []},
            )
        )

        result = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-immutable",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Update immutable workflow",
                    "content": {
                        "workflow_update_proposal": {
                            "workflow_id": "workflow-immutable",
                            "workflow": self._workflow_payload(
                                workflow_id="workflow-immutable",
                                name="Immutable Workflow",
                                description="Updated description",
                            ),
                        }
                    },
                }
            },
        )

        self.assertEqual(
            result["assistant_message"]["plain_text"],
            "I cannot update workflow 'Immutable Workflow' because it is not marked mutable by this agent.",
        )

    async def test_main_agent_has_connector_tools(self) -> None:
        profile = await self.setup_service.require_active_main_agent_profile()
        agent = await self.context.agent_repo.get(profile.agent_id)

        assert agent is not None
        self.assertIn(SYSTEM_CONNECTOR_CAPABILITIES_TOOL_ID, agent.tool_ids)
        self.assertIn(SYSTEM_CONNECTOR_CREDENTIALS_TOOL_ID, agent.tool_ids)
        self.assertIn(SYSTEM_EXECUTION_GET_TOOL_ID, agent.tool_ids)
        self.assertIn(SYSTEM_EXECUTION_PAUSE_TOOL_ID, agent.tool_ids)
        self.assertIsNotNone(await self.context.tool_repo.get(SYSTEM_CONNECTOR_CAPABILITIES_TOOL_ID))
        self.assertIsNotNone(await self.context.tool_repo.get(SYSTEM_EXECUTION_PAUSE_TOOL_ID))

    async def test_popup_provider_metadata_prefers_llm_tools_over_plain_text_shortcut(self) -> None:
        await self.context.workflow_repo.save(
            WorkflowDefinition(
                id="workflow-popup-llm-first",
                name="Popup LLM First",
                description="Original description",
                entrypoint="node-1",
                metadata={"visible_to_main_agent": True, "mutable_by_main_agent": True},
                versioning={"version": "1.0.0", "revision": 1, "parent_version": None, "is_published": True,
                            "labels": []},
            )
        )

        result = await self.service.post_message(
            "conversation-1",
            {
                "message": {
                    "id": "message-popup-llm-first",
                    "role": "user",
                    "message_type": "user_text",
                    "plain_text": "Please change this workflow description to `LLM first`.",
                    "content": {"text": "Please change this workflow description to `LLM first`."},
                    "metadata": {
                        "page_context": {
                            "surface": "workflow.detail",
                            "selection": {"workflowId": "workflow-popup-llm-first"},
                        },
                        "assistant_providers": {
                            "version": "2026-05-27",
                            "providers": [
                                {
                                    "id": "workflow.provider",
                                    "label": "Workflow provider",
                                    "systemToolIds": ["agency.workflow.get", "agency.workflow.propose-update"],
                                }
                            ],
                        },
                    },
                }
            },
        )

        self.assertNotIn("approval_request", result)
        self.assertEqual(result["assistant_message"]["plain_text"], "direct reply")

    async def test_connector_setup_tool_prepares_owned_secret_free_handoff(self) -> None:
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_SETUP_TOOL_ID)
        self.assertIsNotNone(tool)
        self.assertTrue(tool.security.requires_approval)
        result = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1", tool=tool,
            arguments={"provider": "github", "name": "Personal GitHub"},
        )
        payload = result["result"]
        self.assertEqual(payload["status"], "setup_pending")
        self.assertFalse(payload["account_connected"])
        self.assertFalse(payload["memory_import_started"])
        self.assertIn("developer-github", payload["agency_setup_path"])
        installation = await self.context.connector_installation_repo.get(payload["installation_id"])
        self.assertEqual(installation.owner_user_id, "user-1")
        self.assertNotIn("onecli_credential_ref", payload)
        self.assertNotIn("device_code", payload)

    async def test_connector_setup_tool_rejects_secrets_and_unsupported_provider(self) -> None:
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_SETUP_TOOL_ID)
        for arguments, expected in (
                ({"provider": "github", "token": "never-store-me"}, "error"),
                ({"provider": "outlook-email"}, "blocked"),
        ):
            result = await self.service._execute_conversation_connector_tool(
                conversation_id="conversation-1", tool=tool, arguments=arguments,
            )
            self.assertEqual(result["result"]["status"], expected)
            self.assertNotIn("never-store-me", str(result))

    async def test_tool_budget_reserves_a_final_answer_without_more_tools(self) -> None:
        seen = []

        def generate(client, messages, **kwargs):
            seen.append(kwargs.get("tools"))
            if kwargs.get("tools"):
                return ModelResponse(content="", tool_calls=[ModelToolCall(
                    id="capabilities-1", name="list_connector_capabilities", arguments={},
                )])
            self.assertTrue(any(item.role == "tool" for item in messages))
            return ModelResponse(content="Capabilities inspected. Account setup is still pending.")

        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        model = await self.context.model_profile_repo.get("profile-fake")
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_CAPABILITIES_TOOL_ID)
        with patch.object(_FakeModelClient, "generate_text", new=generate):
            outcome = await self.service._call_direct_reply_model(
                profile=profile, instructions="Inspect capabilities", model_profile=model,
                history=[], conversation_id="conversation-1", tools=[tool], max_tool_iterations=1,
            )
        self.assertEqual(len(seen), 2)
        self.assertFalse(seen[-1])
        self.assertEqual(outcome["text"], "Capabilities inspected. Account setup is still pending.")

    async def test_installation_tool_lists_only_owner_pending_sessions_without_secrets(self) -> None:
        from app.services.connector_installations import ConnectorInstallationService
        service = ConnectorInstallationService(self.context)
        own = await service.create_setup_session(provider_key="github", payload={}, owner_user_id="user-1")
        await service.create_setup_session(provider_key="notion", payload={}, owner_user_id="user-1")
        await service.create_setup_session(provider_key="github", payload={}, owner_user_id="user-2")
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_INSTALLATIONS_TOOL_ID)
        result = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1", tool=tool, arguments={"provider": "github"},
        )
        self.assertEqual(result["result"]["count"], 1)
        item = result["result"]["items"][0]
        self.assertEqual(item["id"], own.installation.id)
        self.assertEqual(item["status"], "setup_pending")
        self.assertFalse(item["setup_expired"])
        self.assertNotIn("onecli_credential_ref", item)
        self.assertNotIn("metadata", item)

    async def test_desktop_browser_tool_is_available_and_uses_conversation_owner(self):
        from app.services.desktop_browser import broker
        tool = await self.context.tool_repo.get("agency.connector.desktop_browser")
        self.assertIsNotNone(tool)
        with patch.object(broker, "command", new_callable=AsyncMock, return_value={"status": "not_paired"}) as command:
            result = await self.service._execute_conversation_connector_tool(
                conversation_id="conversation-1", tool=tool, arguments={"action": "status"},
            )
        command.assert_awaited_once_with("user-1", {"action": "status"})
        self.assertEqual(result["result"]["status"], "not_paired")

    async def test_persona_approval_uses_owner_scoped_handler(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, UserDefinition
        await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.test"))
        tool = await self.context.tool_repo.get("agency.persona.prepare")
        self.assertIsNotNone(tool)
        self.assertTrue(tool.security.requires_approval)
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id=tool.id, requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Create draft", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": tool.id,
                                                     "arguments": {"action": "create", "name": "Draft"}},
                                   metadata={"action": "tool_execution"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
            result = await self.service._maybe_execute_tool_from_approval(approval)
        self.assertEqual(result["tool_result"]["status"], "draft")
        persona = await self.context.persona_repo.get(result["tool_result"]["persona"]["id"])
        self.assertEqual(persona.created_by_user_id, "user-1")

    async def test_approved_tool_returns_before_model_continuation(self):
        from starlette.background import BackgroundTasks
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, UserDefinition
        await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.test"))
        tool = await self.context.tool_repo.get("agency.persona.prepare")
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id=tool.id, requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Create draft", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": tool.id,
                                                     "arguments": {"action": "create", "name": "Deferred draft"}},
                                   metadata={"action": "tool_execution"})
        await self.context.conversation_approval_repo.create(approval)
        background = BackgroundTasks()
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})) as reply:
            result = await self.service._maybe_execute_tool_from_approval(approval, background_tasks=background)
            reply.assert_not_awaited()
            self.assertEqual(result["tool_result"]["status"], "draft")
            self.assertEqual(result["continuation_status"], "pending")
            await background()
            reply.assert_awaited_once()
        saved = await self.context.conversation_approval_repo.get(approval.id)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "completed")

    async def test_chat_launch_links_execution_to_goal_and_honors_pause(self):
        from app.services.goals import GoalService
        goals = GoalService(self.context)
        goal = await goals.create_goal({"objective": "Review test notes", "owner_actor": "user-1"})
        workflow = await self.context.workflow_repo.get("main-workflow")
        profile = await self.service._resolve_main_profile("conversation-1")
        with patch.object(ConversationService, "_ensure_execution_completion_watch"):
            result = await self.service._launch_execution_from_request(workflow=workflow, profile=profile,
                                                                       conversation_id="conversation-1",
                                                                       origin_message_id="message-1", input_payload={},
                                                                       runtime_adapter_id=None, goal_id=goal.id)
        self.assertEqual(result["execution"]["goal_id"], goal.id)
        self.assertEqual(result["execution"]["created_by"], "user-1")
        tool = await self.context.tool_repo.get("agency.execution.get")
        readback = await self.service._execute_conversation_execution_tool(tool=tool, arguments={
            "execution_id": result["execution"]["id"]}, owner_user_id="user-1")
        self.assertEqual(readback["result"]["status"], "ok")
        denied = await self.service._execute_conversation_execution_tool(tool=tool, arguments={
            "execution_id": result["execution"]["id"]}, owner_user_id="other-user")
        self.assertEqual(denied["result"]["status"], "error")
        saved = await goals.get_goal(goal.id)
        self.assertIn(result["execution"]["id"], saved.execution_ids)
        await goals.pause_goal(goal.id)
        with patch.object(type(self.context.runtime_registry), "create_execution", new=AsyncMock()) as create:
            with self.assertRaisesRegex(ValueError, "paused goal"):
                await self.service._launch_execution_from_request(workflow=workflow, profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-2", input_payload={},
                                                                  runtime_adapter_id=None, goal_id=goal.id)
            create.assert_not_awaited()

    async def test_approved_execution_control_uses_conversation_owner(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType
        execution = await self.context.runtime_registry.create_execution("main-workflow", {}, {"created_by": "user-1"})
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id="agency.execution.cancel", requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Cancel test run", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": "agency.execution.cancel",
                                                     "arguments": {"execution_id": execution.id}},
                                   metadata={"action": "tool_execution"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
            result = await self.service._maybe_execute_tool_from_approval(approval)
        self.assertEqual(result["tool_result"]["status"], "ok")
        saved = await self.context.execution_store.get_execution(execution.id)
        self.assertIn(saved.status.value, {"cancelled", "cancelling"})

    async def test_workflow_approval_schedules_verification_after_saving(self):
        from contextlib import ExitStack
        from starlette.background import BackgroundTasks
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType
        approval = ApprovalRequest(approval_type=ApprovalType.WORKFLOW_CREATE, target_type=ApprovalTargetType.WORKFLOW,
                                   target_id="new-workflow", requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Create review", status=ApprovalStatus.PENDING, proposed_payload={
                "workflow": self._workflow_payload(workflow_id="new-workflow", name="Review")},
                                   metadata={"action": "workflow_create"})
        await self.context.conversation_approval_repo.create(approval)
        background = BackgroundTasks()
        with ExitStack() as stack:
            stack.enter_context(patch.object(ConversationService, "_assert_may_resolve_approval", new=AsyncMock()))
            stack.enter_context(patch.object(ConversationService, "_maybe_apply_workflow_mutation_from_approval",
                                             new=AsyncMock(return_value={"id": "new-workflow"})))
            for name in ("_maybe_apply_tool_mutation_from_approval", "_maybe_apply_agent_mutation_from_approval",
                         "_maybe_apply_supervisor_steering_from_approval", "_maybe_launch_execution_from_approval",
                         "_maybe_execute_tool_from_approval"):
                stack.enter_context(patch.object(ConversationService, name, new=AsyncMock(return_value=None)))
            reply = stack.enter_context(
                patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})))
            result = await self.service.approve_request(approval.id, actor_user_id="user-1", reason="requested",
                                                        background_tasks=background)
            self.assertEqual(result["workflow"]["id"], "new-workflow")
            self.assertEqual(result["continuation_status"], "pending")
            reply.assert_not_awaited()
            await background()
            reply.assert_awaited_once()

    async def test_workflow_approval_checks_same_revision_edits_before_and_during_apply(self):
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        repo = self.context.workflow_repo
        save_if_revision = repo.save_if_revision
        for during_apply in (False, True):
            with self.subTest(during_apply=during_apply):
                workflow = WorkflowDefinition.model_validate(self._workflow_payload(
                    workflow_id=f"review-conflict-{during_apply}", name="Review target"))
                workflow.metadata = {"visible_to_main_agent": True, "mutable_by_main_agent": True}
                await repo.save(workflow)
                proposed = await self.service._create_workflow_update_proposal(
                    profile=profile, conversation_id="conversation-1", origin_message_id="message-1",
                    request={"workflow_id": workflow.id, "patch": {"description": "Reviewed description"}},
                )
                review_id = proposed["approval_request"]["id"]
                concurrent = workflow.model_copy(update={"description": "Concurrent edit"})

                async def compete(item, expected_revision, *, expected_definition):
                    await repo.save(concurrent)
                    return await save_if_revision(item, expected_revision, expected_definition=expected_definition)

                if during_apply:
                    with patch.object(repo, "save_if_revision", side_effect=compete):
                        with self.assertRaisesRegex(ConversationApprovalStateError, "during approval"):
                            await self.service.approve_request(review_id, actor_user_id="user-1", reason="Review")
                else:
                    await repo.save(concurrent)
                    with self.assertRaisesRegex(ConversationApprovalStateError, "since review"):
                        await self.service.approve_request(review_id, actor_user_id="user-1", reason="Review")
                saved = await self.context.conversation_approval_repo.get(review_id)
                if during_apply:
                    self.assertEqual(saved.metadata["workflow_mutation_status"], "conflict")
                else:
                    self.assertEqual(saved.status.value, "pending")
                self.assertEqual(await repo.get(workflow.id), concurrent)

    async def test_failed_continuation_does_not_replay_approved_tool(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id="tool-1", requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Finished action", status=ApprovalStatus.APPROVED,
                                   metadata={"action": "tool_execution", "assistant_continuation_status": "pending"})
        await self.context.conversation_approval_repo.create(approval)
        with patch.object(ConversationService, "_generate_assistant_reply",
                          new=AsyncMock(side_effect=RuntimeError("provider unavailable"))), patch.object(
                ConversationService, "_maybe_execute_tool_from_approval", new=AsyncMock()) as execute:
            await self.service._continue_approved_tool_reply(approval)
            execute.assert_not_awaited()
        saved = await self.context.conversation_approval_repo.get(approval.id)
        self.assertEqual(saved.status, ApprovalStatus.APPROVED)
        self.assertEqual(saved.metadata["assistant_continuation_status"], "failed")

    async def test_approved_connector_setup_uses_conversation_owner(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_SETUP_TOOL_ID)
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id=tool.id, requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Prepare GitHub", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": tool.id, "arguments": {"provider": "github"}},
                                   metadata={"action": "tool_execution"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
            result = await self.service._maybe_execute_tool_from_approval(approval)
        self.assertEqual(result["tool_result"]["status"], "setup_pending")
        installation = await self.context.connector_installation_repo.get(result["tool_result"]["installation_id"])
        self.assertEqual(installation.owner_user_id, "user-1")

    async def test_connector_capabilities_tool_returns_registry(self) -> None:
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_CAPABILITIES_TOOL_ID)

        assert tool is not None
        result = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1",
            tool=tool,
            arguments={},
        )

        payload = result["result"]
        self.assertEqual(payload["status"], "ok")
        self.assertIn("deployment_verification", payload)
        self.assertFalse(payload["deployment_verification"]["network_checked"])
        self.assertFalse(payload["connectors"]["github"]["healthSupported"])
        self.assertIn("telegram-bot", payload["connectors"])
        self.assertTrue(payload["connectors"]["telegram-bot"]["healthSupported"])

    async def test_connector_credentials_tool_redacts_secret_refs(self) -> None:
        await self.context.credential_repo.create(
            CredentialDefinition(
                id="credential-telegram",
                owner_user_id="user-1",
                name="Telegram Bot",
                provider="telegram",
                secret_ref="env://TELEGRAM_BOT_TOKEN",
                metadata={"phone_number_id": "123", "access_token": "secret-token"},
            )
        )
        await self.context.credential_repo.create(
            CredentialDefinition(
                id="credential-other-owner",
                owner_user_id="user-2",
                name="Other Owner Bot",
                provider="telegram",
                secret_ref="env://OTHER_TOKEN",
                metadata={},
            )
        )
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_CREDENTIALS_TOOL_ID)

        assert tool is not None
        result = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1",
            tool=tool,
            arguments={"provider": "telegram"},
        )

        payload = result["result"]
        self.assertEqual(payload["status"], "ok")
        self.assertEqual([item["id"] for item in payload["items"]], ["credential-telegram"])
        credential = payload["items"][0]
        self.assertNotIn("secret_ref", credential)
        self.assertTrue(credential["secret_ref_present"])
        self.assertEqual(credential["secret_ref_scheme"], "env")
        self.assertEqual(credential["metadata"]["phone_number_id"], "123")
        self.assertEqual(credential["metadata"]["access_token"], "[REDACTED]")

    async def test_connector_resolve_tool_returns_match_or_ambiguity(self) -> None:
        for credential_id, repo in (
                ("credential-github-api", "api"),
                ("credential-github-web", "web"),
        ):
            await self.context.credential_repo.create(
                CredentialDefinition(
                    id=credential_id,
                    owner_user_id="user-1",
                    name=f"GitHub acme/{repo}",
                    provider="github",
                    secret_ref=f"env://{credential_id.upper().replace('-', '_')}",
                    metadata={"owner": "acme", "repo": repo},
                )
            )
        tool = await self.context.tool_repo.get(SYSTEM_CONNECTOR_RESOLVE_TOOL_ID)

        assert tool is not None
        matched = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1",
            tool=tool,
            arguments={"provider": "github", "filters": {"owner": "acme", "repo": "api"}},
        )
        self.assertEqual(matched["result"]["status"], "matched")
        self.assertEqual(matched["result"]["credential"]["id"], "credential-github-api")

        ambiguous = await self.service._execute_conversation_connector_tool(
            conversation_id="conversation-1",
            tool=tool,
            arguments={"provider": "github", "filters": {"owner": "acme"}},
        )
        self.assertEqual(ambiguous["result"]["status"], "ambiguous")
        self.assertEqual(ambiguous["result"]["match_count"], 2)

    async def test_operator_approval_uses_conversation_owner_and_readback(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, UserDefinition
        await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.test"))
        tool = await self.context.tool_repo.get("agency.operator.prepare")
        self.assertIsNotNone(tool)
        self.assertTrue(tool.security.requires_approval)
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id=tool.id, requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Create operator draft", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": tool.id,
                                                     "arguments": {"action": "create", "workspace_id": "personal",
                                                                   "payload": {"name": "Review",
                                                                               "purpose": "Review supplied notes"}}},
                                   metadata={"action": "tool_execution"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
            result = await self.service._maybe_execute_tool_from_approval(approval)
        record = result["tool_result"]["record"]
        self.assertEqual(record["operator"]["created_by_actor_id"], "user-1")
        self.assertEqual(record["operator"]["status"], "draft")
        inspect = await self.context.tool_repo.get("agency.operator.inspect")
        readback = await self.service._execute_conversation_persona_tool(conversation_id="conversation-1", tool=inspect,
                                                                         arguments={"action": "get",
                                                                                    "workspace_id": "personal",
                                                                                    "operator_id": record["id"]})
        self.assertEqual(readback["record"]["id"], record["id"])

    async def test_goal_approval_assigns_owner_and_denies_foreign_readback(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType, UserDefinition
        from app.services.goals import GoalService
        await self.context.user_repo.save(UserDefinition(id="user-1", email="owner@example.test"))
        tool = await self.context.tool_repo.get("agency.goal.create")
        approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                   target_id=tool.id, requested_by_agent_id="main-agent",
                                   conversation_id="conversation-1", origin_message_id="message-1",
                                   summary="Create owned goal", status=ApprovalStatus.APPROVED,
                                   proposed_payload={"tool_id": tool.id,
                                                     "arguments": {"objective": "Set up an assistant"}},
                                   metadata={"action": "tool_execution"})
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
            result = await self.service._maybe_execute_tool_from_approval(approval)
        self.assertEqual(result["tool_result"]["goal"]["owner_actor"], "user-1")
        foreign = await GoalService(self.context).create_goal({"objective": "Private", "owner_actor": "someone-else"})
        get_tool = await self.context.tool_repo.get("agency.goal.get")
        response = await self.service._execute_conversation_persona_tool(conversation_id="conversation-1",
                                                                         tool=get_tool,
                                                                         arguments={"goal_id": foreign.id})
        self.assertEqual(response["status"], "not_found")
        list_tool = await self.context.tool_repo.get("agency.goal.list")
        response = await self.service._execute_conversation_persona_tool(conversation_id="conversation-1",
                                                                         tool=list_tool, arguments={})
        self.assertEqual([item["owner_actor"] for item in response["items"]], ["user-1"])

    async def test_chat_launch_rejects_foreign_goal_before_creating_execution(self):
        from app.services.goals import GoalService
        goal = await GoalService(self.context).create_goal({"objective": "Other user's goal", "owner_actor": "other"})
        workflow = await self.context.workflow_repo.get("main-workflow")
        profile = await self.service._resolve_main_profile("conversation-1")
        with patch.object(type(self.context.runtime_registry), "create_execution", new=AsyncMock()) as create:
            with self.assertRaisesRegex(ValueError, "Owned goal not found"):
                await self.service._launch_execution_from_request(workflow=workflow, profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1", input_payload={},
                                                                  runtime_adapter_id=None, goal_id=goal.id)
            create.assert_not_awaited()

    async def test_browser_approvals_keep_a_stable_conversation_scope(self):
        from app.domain import ApprovalRequest, ApprovalStatus, ApprovalType, ApprovalTargetType
        from app.services.conversation_browser_scope import conversation_browser_execution_id
        scopes = []

        async def execute(tool, arguments, **kwargs):
            scopes.append(kwargs["execution_id"])
            return {"status": "ok", "session_id": "same-page"}

        with patch.object(self.context.tool_service.tool_registry, "execute",
                          new=AsyncMock(side_effect=execute)), patch.object(ConversationService,
                                                                            "_generate_assistant_reply",
                                                                            new=AsyncMock(return_value={})):
            for tool_id, arguments in [("agency.browser.open", {"url": "https://example.com", "keep_open": True}),
                                       ("agency.browser.close", {"session_id": "same-page"})]:
                tool = await self.context.tool_repo.get(tool_id)
                if tool is None:
                    from app.tools.cli_discovery import list_builtin_tool_definitions
                    tool = next(item for item in list_builtin_tool_definitions() if item.id == tool_id)
                    await self.context.tool_repo.save(tool)
                approval = ApprovalRequest(approval_type=ApprovalType.TOOL_EXECUTE, target_type=ApprovalTargetType.TOOL,
                                           target_id=tool_id, requested_by_agent_id="main-agent",
                                           conversation_id="conversation-1", origin_message_id="message-1",
                                           summary="Browser scope test", status=ApprovalStatus.APPROVED,
                                           proposed_payload={"tool_id": tool_id, "arguments": arguments},
                                           metadata={"action": "tool_execution"})
                await self.service._maybe_execute_tool_from_approval(approval)
        self.assertEqual(scopes, [conversation_browser_execution_id("conversation-1")] * 2)
        self.assertNotEqual(scopes[0], conversation_browser_execution_id("conversation-2"))

    async def test_generated_scaffold_requires_approval_and_dispatches_after_acceptance(self):
        from app.domain import ApprovalRequest, ApprovalStatus
        from app.tools.cli_discovery import list_builtin_tool_definitions
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.tool.workspace.scaffold")
        await self.context.tool_repo.save(tool)
        with patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.scaffold_package",
                   return_value={"package_id": "trial"}) as scaffold:
            proposal = await self.service._execute_conversation_tool_management_tool(
                profile=profile, conversation_id="conversation-1", tool=tool,
                arguments={"package_id": "trial", "name": "Trial"}, origin_message_id="message-1",
            )
            scaffold.assert_not_called()
            approval = ApprovalRequest.model_validate(proposal["approval_payload"]["approval_request"])
            approval = approval.model_copy(update={"status": ApprovalStatus.APPROVED})
            with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
                result = await self.service._maybe_execute_tool_from_approval(approval)
            scaffold.assert_called_once_with(package_id="trial", name="Trial")
            self.assertEqual(result["tool_result"]["status"], "ok")
            self.assertFalse(result["tool_result"]["code_executed"])

    async def test_generated_registration_requires_approval_and_dispatches_after_acceptance(self):
        from app.domain import ApprovalRequest, ApprovalStatus
        from app.services.generated_tool_tools import generated_tool_contract_fingerprint
        from app.tools.cli_discovery import list_builtin_tool_definitions
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        tool = next(t for t in list_builtin_tool_definitions() if t.id == "agency.tool.workspace.publish")
        await self.context.tool_repo.save(tool)
        arguments = {"package_id": "trial", "tool_id": "generated.trial", "name": "trial_tool", "description": "Trial",
                     "callable_name": "run", "input_schema": {"type": "object"}, "output_schema": {"type": "object"}}
        with (
                patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.prepare_tool_definition",
                      return_value=tool),
                patch("app.services.generated_tool_workspace.GeneratedToolWorkspaceService.publish_tool",
                      new=AsyncMock(return_value=tool)) as publish,
        ):
            proposal = await self.service._execute_conversation_tool_management_tool(
                profile=profile, conversation_id="conversation-1", tool=tool,
                arguments=arguments, origin_message_id="message-1",
            )
            publish.assert_not_awaited()
            approval = ApprovalRequest.model_validate(proposal["approval_payload"]["approval_request"])
            approval = approval.model_copy(update={"status": ApprovalStatus.APPROVED})
            with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock(return_value={})):
                result = await self.service._maybe_execute_tool_from_approval(approval)
            publish.assert_awaited_once_with(expected_fingerprint=generated_tool_contract_fingerprint(tool), **arguments)
            self.assertEqual(result["tool_result"]["status"], "ok")
            self.assertFalse(result["tool_result"]["runtime_tests_verified"])

    async def test_agent_tool_additions_preserve_existing_grants(self):
        current = AgentDefinition(id="additive-agent", name="Additive", tool_ids=["existing.one", "existing.two"],
                                  instructions="Keep instructions")
        proposed = self.service._agent_from_update_request(current=current, request={
            "patch": {"add_tool_ids": ["generated.note_evidence_check", "existing.one"]}})
        self.assertEqual(proposed.tool_ids, ["existing.one", "existing.two", "generated.note_evidence_check"])
        self.assertEqual(proposed.instructions, current.instructions)
        self.assertEqual(current.tool_ids, ["existing.one", "existing.two"])
        with self.assertRaisesRegex(ValueError, "not both"):
            self.service._agent_from_update_request(current=current,
                                                    request={"patch": {"add_tool_ids": ["new"], "tool_ids": []}})

    async def test_operator_create_repairs_invalid_payload_before_approval(self):
        from app.services.agent_tools import operator_system_tool_definitions
        calls = []

        def generate(client, messages, **kwargs):
            calls.append(messages)
            payload = {"name": "Steward", "purpose": "Review supplied notes"}
            if len(calls) == 1:
                payload["standing_instructions"] = "Invalid field from live trial"
            else:
                self.assertTrue(
                    any(item.role == "tool" and "approval_created" in str(item.content) for item in messages))
                payload["standing_order"] = {"instructions": "Review supplied notes only"}
            return ModelResponse(content="", tool_calls=[
                ModelToolCall(id=f"operator-{len(calls)}", name="prepare_operator",
                              arguments={"action": "create", "workspace_id": "personal", "payload": payload})])

        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        model = await self.context.model_profile_repo.get("profile-fake")
        tool = next(tool for tool in operator_system_tool_definitions() if tool.id == "agency.operator.prepare")
        with patch.object(_FakeModelClient, "generate_text", new=generate):
            await self.service._call_direct_reply_model(profile=profile, instructions="Create steward",
                                                        model_profile=model, history=[],
                                                        conversation_id="conversation-1", tools=[tool],
                                                        max_tool_iterations=3)
        self.assertEqual(len(calls), 2)
        approvals = await self.context.conversation_approval_repo.list_by_conversation("conversation-1")
        self.assertEqual(len(approvals), 1)
        self.assertIn("standing_order", approvals[0].proposed_payload["arguments"]["payload"])
        self.assertEqual(await self.context.operator_repo.list(), [])

    async def test_operator_simulation_repairs_invalid_payload_before_approval(self):
        from app.services.agent_tools import operator_system_tool_definitions
        calls = []

        def generate(client, messages, **kwargs):
            calls.append(messages)
            payload = {}
            if len(calls) == 1:
                payload["sample_signal_summary"] = "Synthetic trial"
            else:
                self.assertTrue(
                    any(item.role == "tool" and "approval_created" in str(item.content) for item in messages))
                payload["payload_summary"] = "Synthetic trial"
            return ModelResponse(content="", tool_calls=[
                ModelToolCall(id=f"operator-{len(calls)}", name="prepare_operator",
                              arguments={"action": "simulate", "operator_id": "draft-operator",
                                         "workspace_id": "personal", "payload": payload})])

        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        model = await self.context.model_profile_repo.get("profile-fake")
        tool = next(tool for tool in operator_system_tool_definitions() if tool.id == "agency.operator.prepare")
        with patch.object(_FakeModelClient, "generate_text", new=generate):
            await self.service._call_direct_reply_model(profile=profile, instructions="Create steward",
                                                        model_profile=model, history=[],
                                                        conversation_id="conversation-1", tools=[tool],
                                                        max_tool_iterations=3)
        self.assertEqual(len(calls), 2)
        approvals = await self.context.conversation_approval_repo.list_by_conversation("conversation-1")
        self.assertEqual(len(approvals), 1)
        self.assertIn("payload_summary", approvals[0].proposed_payload["arguments"]["payload"])
        self.assertEqual(await self.context.operator_repo.list(), [])

    async def test_agent_assignment_checks_registry_again_at_approval(self):
        from app.services.conversations.core import ConversationApprovalStateError
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        current = AgentDefinition(id="assignment-target", name="Target", instructions="Keep")
        await self.context.agent_repo.save(current)
        request = {"agent_id": current.id, "patch": {"add_tool_ids": ["generated.assignment"]}}
        result = await self.service._create_agent_update_proposal(
            profile=profile, conversation_id="conversation-1", origin_message_id="message-1", request=request)
        self.assertNotIn("approval_request", result)
        self.assertIn("not registered", result["assistant_message"]["plain_text"])
        tool = ToolDefinition(id="generated.assignment", name="assignment", description="Fixture",
                              input_schema={"type": "object"}, output_schema={"type": "object"},
                              implementation=ToolImplementationReference(implementation_type="python_function",
                                                                         target="fixture", callable_name="run"))
        await self.context.tool_repo.save(tool)
        result = await self.service._create_agent_update_proposal(
            profile=profile, conversation_id="conversation-1", origin_message_id="message-1", request=request)
        approval_id = result["approval_request"]["id"]
        await self.context.tool_repo.soft_delete(tool.id)
        with self.assertRaisesRegex(ConversationApprovalStateError, "not registered"):
            await self.service.approve_request(approval_id, actor_user_id="user-1", reason="test")
        approval = await self.context.conversation_approval_repo.get(approval_id)
        self.assertEqual(approval.status.value, "pending")
        self.assertEqual((await self.context.agent_repo.get(current.id)).tool_ids, [])

    async def test_stale_agent_approval_preserves_concurrent_edit(self):
        from app.services.conversations.core import ConversationApprovalStateError
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        current = AgentDefinition(id="stale-target", name="Target", instructions="Original")
        await self.context.agent_repo.save(current)
        result = await self.service._create_agent_update_proposal(profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"agent_id": current.id,
                                                                           "patch": {"instructions": "Proposal"}})
        await self.context.agent_repo.save(current.model_copy(update={"instructions": "Concurrent edit"}))
        with self.assertRaisesRegex(ConversationApprovalStateError, "changed"):
            await self.service.approve_request(result["approval_request"]["id"], actor_user_id="user-1", reason="test")
        self.assertEqual((await self.context.agent_repo.get(current.id)).instructions, "Concurrent edit")

    async def test_agent_edit_racing_approval_is_retained_as_conflict(self):
        from app.services.conversations.core import ConversationApprovalStateError
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        current = AgentDefinition(id="race-target", name="Target", instructions="Original")
        await self.context.agent_repo.save(current)
        result = await self.service._create_agent_update_proposal(profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"agent_id": current.id,
                                                                           "patch": {"instructions": "Proposal"}})

        async def competing_write(*args):
            await self.context.agent_repo.save(current.model_copy(update={"instructions": "Concurrent edit"}))
            return False

        with patch.object(self.context.agent_repo, "save_if_definition", side_effect=competing_write):
            with self.assertRaisesRegex(ConversationApprovalStateError, "during approval"):
                await self.service.approve_request(result["approval_request"]["id"], actor_user_id="user-1",
                                                   reason="test")
        approval = await self.context.conversation_approval_repo.get(result["approval_request"]["id"])
        self.assertEqual(approval.status.value, "approved")
        self.assertEqual(approval.metadata["agent_mutation_status"], "conflict")
        self.assertEqual((await self.context.agent_repo.get(current.id)).instructions, "Concurrent edit")

    async def test_partial_knowledge_settings_proposal_preserves_other_fields_until_approval(self):
        from app.domain.agents import GraphContextSettings
        current = AgentDefinition(id="knowledge-target", name="Knowledge", instructions="Keep instructions",
                                  tool_ids=["existing.tool"], graph_context=GraphContextSettings(enabled=False,
                                                                                                 include_memories=False,
                                                                                                 default_budget="brief",
                                                                                                 default_intent="audit",
                                                                                                 config={
                                                                                                     "fixture": "maple"}))
        await self.context.agent_repo.save(current)
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        result = await self.service._create_agent_update_proposal(profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"agent_id": current.id, "patch": {
                                                                      "graph_context": {"default_budget": "balanced",
                                                                                        "max_records": 7}}})
        approval = result["approval_request"]
        self.assertEqual((await self.context.agent_repo.get(current.id)).graph_context.default_budget, "brief")
        proposed = AgentDefinition.model_validate(approval["proposed_payload"]["agent"])
        self.assertFalse(proposed.graph_context.enabled)
        self.assertFalse(proposed.graph_context.include_memories)
        self.assertEqual(proposed.graph_context.config, {"fixture": "maple"})
        self.assertEqual(proposed.graph_context.default_intent, "audit")
        self.assertEqual(proposed.tool_ids, current.tool_ids)
        self.assertEqual(proposed.instructions, current.instructions)
        diff = self.service._agent_update_diff_summary(current, proposed)
        self.assertIn("default_budget: 'brief' -> 'balanced'", diff)
        self.assertIn("max_records: None -> 7", diff)
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()):
            await self.service.approve_request(approval["id"], actor_user_id="user-1",
                                               reason="Synthetic settings review")
        saved = await self.context.agent_repo.get(current.id)
        self.assertEqual(saved.graph_context.default_budget, "balanced")
        self.assertEqual(saved.graph_context.max_records, 7)
        self.assertEqual(saved.graph_context.config, {"fixture": "maple"})
        self.assertFalse(saved.graph_context.enabled)

    async def test_invalid_knowledge_patch_is_rejected_instead_of_silently_ignored(self):
        current = AgentDefinition(id="invalid-knowledge", name="Knowledge")
        for settings in (None, [], {"default_budget": "unlimited"}, {"unknown_field": True}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.service._agent_from_update_request(current=current, request={"patch": {"graph_context": settings}})

    async def _embedded_settings_fixture(self):
        payload = self._workflow_payload(workflow_id="embedded-fixture", name="Embedded fixture")
        payload["metadata"]["created_by"] = "user-1"
        payload["agent_definitions"] = [{"id": "local-agent", "name": "Local", "instructions": "Synthetic only",
                                         "model_profile_id": "profile-fake",
                                         "graph_context": {"enabled": False, "include_memories": False}}]
        payload["task_definitions"][0]["agent_id"] = "local-agent"
        workflow = WorkflowDefinition.model_validate(payload)
        await self.context.workflow_repo.save(workflow)
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        profile = profile.model_copy(update={"policy": {**profile.policy, "can_update_workflows": True}})
        await self.context.main_agent_profile_repo.save(profile)
        result = await self.service._create_agent_update_proposal(profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"workflow_id": workflow.id,
                                                                           "agent_id": "local-agent",
                                                                           "patch": {"graph_context": {
                                                                               "default_budget": "brief",
                                                                               "max_records": 7}}})
        self.assertIn("approval_request", result, result)
        return workflow, result["approval_request"]

    async def test_embedded_agent_settings_apply_as_one_reviewed_workflow_revision(self):
        workflow, approval = await self._embedded_settings_fixture()
        self.assertIsNone(await self.context.agent_repo.get("local-agent"))
        self.assertIsNone(
            (await self.context.workflow_repo.get(workflow.id)).agent_definitions[0].graph_context.max_records)
        with patch.object(ConversationService, "_generate_assistant_reply", new=AsyncMock()):
            await self.service.approve_request(approval["id"], actor_user_id="user-1", reason="Fixture review")
        saved = await self.context.workflow_repo.get(workflow.id)
        self.assertEqual(saved.versioning.revision, 2)
        agent = saved.agent_definitions[0]
        self.assertEqual(agent.graph_context.max_records, 7)
        self.assertEqual(agent.graph_context.default_budget, "brief")
        self.assertFalse(agent.graph_context.enabled)
        self.assertFalse(agent.graph_context.include_memories)
        self.assertIsNone(await self.context.agent_repo.get(agent.id))

    async def test_embedded_agent_review_rejects_stale_and_foreign_workflow(self):
        from app.services.conversations.core import ConversationApprovalStateError
        workflow, approval = await self._embedded_settings_fixture()
        await self.context.workflow_repo.save(workflow.model_copy(update={"description": "Concurrent edit"}))
        with self.assertRaisesRegex(ConversationApprovalStateError, "changed"):
            await self.service.approve_request(approval["id"], actor_user_id="user-1", reason="Old review")
        self.assertEqual((await self.context.conversation_approval_repo.get(approval["id"])).status.value, "pending")
        workflow.metadata["created_by"] = "other"
        await self.context.workflow_repo.save(workflow)
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        result = await self.service._create_agent_update_proposal(profile=profile,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"workflow_id": workflow.id,
                                                                           "agent_id": "local-agent",
                                                                           "patch": {"description": "Do not apply"}})
        self.assertEqual(result["status"], "blocked")

    async def test_embedded_agent_proposal_obeys_profile_policy_and_source_stop(self):
        from app.domain import Execution, ExecutionStatus
        from app.services.conversations.core import ConversationApprovalStateError
        workflow, approval = await self._embedded_settings_fixture()
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        denied = profile.model_copy(update={"policy": {**profile.policy, "can_update_workflows": False}})
        result = await self.service._create_agent_update_proposal(profile=denied,
                                                                  conversation_id="conversation-1",
                                                                  origin_message_id="message-1",
                                                                  request={"workflow_id": workflow.id,
                                                                           "agent_id": "local-agent",
                                                                           "patch": {"description": "Forbidden"}})
        self.assertEqual(result["status"], "blocked")
        await self.context.execution_store.save_execution(Execution(id="stopped-source", workflow_id=workflow.id,
                                                                    runtime_adapter_id="native", created_by="user-1",
                                                                    status=ExecutionStatus.CANCELLED))
        saved = await self.context.conversation_approval_repo.get(approval["id"])
        await self.context.conversation_approval_repo.update(saved.id, {"metadata": {
            **saved.metadata, "source_execution_id": "stopped-source"}})
        with self.assertRaisesRegex(ConversationApprovalStateError, "stopped"):
            await self.service.approve_request(saved.id, actor_user_id="user-1", reason="Do not execute")
        self.assertEqual((await self.context.conversation_approval_repo.get(saved.id)).status.value, "pending")

    async def test_chat_agent_update_exposes_workflow_policy_block_reason(self):
        profile = await self.context.main_agent_profile_repo.get("main-agent-profile")
        denied = profile.model_copy(update={"policy": {**profile.policy, "can_update_workflows": False}})
        tool = await self.context.tool_repo.get("agency.agent.propose-update")
        result = await self.service._execute_conversation_agent_management_tool(profile=denied,
                                                                                conversation_id="conversation-1",
                                                                                origin_message_id="message-1",
                                                                                tool=tool,
                                                                                arguments={"workflow_id": "fixture",
                                                                                           "agent_id": "local",
                                                                                           "patch": {"graph_context": {
                                                                                               "max_records": 7}}})
        self.assertEqual(result["result"]["status"], "blocked")
        self.assertIn("policy disables workflow editing", result["result"]["error"])
        self.assertEqual(await self.context.conversation_approval_repo.list_by_conversation("conversation-1"), [])
