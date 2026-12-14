from __future__ import annotations

import asyncio
import json
import os
import platform
import tempfile
import time
import unittest
from contextlib import chdir
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.context import create_test_api_context
from app.api.routes.conversations.core import create_conversations_router
from app.core.config import get_settings
from app.domain import ModelProviderType
from app.llm.ollama import OllamaModelClient
from app.services.main_agent_setup.service import MainAgentSetupConfig, MainAgentSetupService
from app.services.models import ModelCatalogService


@unittest.skipUnless(os.getenv("AGENCY_RUN_LOCAL_OLLAMA_UAT") == "1", "Requires a live local Ollama server")
class LocalOllamaNativeShellTests(unittest.TestCase):
    def test_main_agent_reads_native_scratch_file_after_review(self):
        self.assertEqual(get_settings().app_env, "test", "Run this fixture with APP_ENV=test")
        model = os.getenv("AGENCY_UAT_OLLAMA_MODEL", "qwen3.5:9b")
        host = platform.system()
        command = "uname -s && pwd -P && cat agency-shell-uat.txt"
        mode, expected_host, shells = "bash", host, {"bash"}
        if host == "Windows":
            command = "[Environment]::OSVersion.Platform; (Get-Location).Path; Get-Content -LiteralPath agency-shell-uat.txt"
            mode, expected_host, shells = "powershell", "Win32NT", {"powershell", "pwsh"}

        expected = f"verified-{uuid4().hex[:12]}"
        with tempfile.TemporaryDirectory(prefix="agency-shell-uat-") as directory, chdir(directory):
            fixture = Path("agency-shell-uat.txt")
            initial = f"{expected}\n".encode("ascii")
            fixture.write_bytes(initial)
            context = create_test_api_context()
            context.llm_provider_registry.register("ollama", OllamaModelClient)

            async def configure():
                setup = MainAgentSetupService(context)
                profile = await setup.create_provider_and_model_profile(
                    provider_id="ollama", provider_name="Ollama", provider_type=ModelProviderType.OLLAMA,
                    profile_name="Native shell UAT", model_name=model, base_url="http://localhost:11434",
                    temperature=0, max_tokens=None,
                    parameters={"think": False, "num_ctx": 12288, "num_gpu": 0, "request_timeout_seconds": 120},
                )
                catalog = ModelCatalogService(context)
                discovered = await catalog.list_model_provider_models(profile.provider)
                self.assertEqual(discovered["source"], "live", discovered)
                self.assertIn(model, [item["id"] for item in discovered["models"]], discovered)
                health = await catalog.test_model_profile(profile.id)
                self.assertTrue(health["ok"], health)
                main = await setup.create_main_agent(MainAgentSetupConfig(
                    agent_name="Main Agent", agent_instructions="Use evidence from the reviewed terminal command.",
                    model_profile_id=profile.id,
                ))
                await context.agent_repo.update(main.agent_id, {"tool_ids": ["agency.command.run"]})
                return health["health"]["base_url"]

            provider_url = asyncio.run(configure())
            app = FastAPI()
            app.include_router(create_conversations_router(context))
            api = TestClient(app)
            self.addCleanup(api.close)
            chat = "/conversations/native-shell-uat"
            created = api.post("/conversations", json={"id": "native-shell-uat", "created_by_user_id": "user-1",
                                                       "channel_type": "web"})
            self.assertEqual(created.status_code, 200, created.text)

            started = time.monotonic()
            prompt = (f"Use run_command with mode {mode} and this exact command in the current working directory: "
                      f"`{command}`. After I approve, report the code read from agency-shell-uat.txt.")
            submitted = api.post(f"{chat}/messages", json={"message": {
                "id": "native-shell-request", "role": "user", "message_type": "user_text",
                "plain_text": prompt, "content": {"text": prompt},
            }})
            self.assertEqual(submitted.status_code, 200, submitted.text)
            approval = submitted.json().get("approval_request")
            self.assertIsNotNone(approval, submitted.text)
            self.assertEqual(approval["approval_type"], "tool_execute")
            proposal = approval["proposed_payload"]
            self.assertEqual(proposal["tool_id"], "agency.command.run")
            arguments = proposal["arguments"]
            # The fixture approves only this exact local read and host probe.
            self.assertEqual(arguments["command"], command)
            self.assertEqual(arguments.get("mode"), mode)
            self.assertEqual(Path(arguments.get("cwd") or directory).resolve(), Path(directory).resolve())
            self.assertEqual(fixture.read_bytes(), initial)
            approval_url = f"/conversations/approval-requests/{approval['id']}/approve"
            approved = api.post(approval_url, json={"user_id": "user-1", "reason": "Read the isolated UAT fixture"})
            self.assertEqual(approved.status_code, 200, approved.text)
            result = approved.json()["tool_result"]
            self.assertEqual(result.get("status"), "ok", result)
            self.assertEqual(result["exit_code"], 0)
            self.assertEqual(result["command"], command)
            self.assertEqual(result["mode"], mode)
            self.assertIn(result["shell"], shells)
            self.assertEqual(result["host_os"], host)
            self.assertEqual(Path(result["cwd"]).resolve(), Path(directory).resolve())
            observed_host, observed_directory, observed_code = result["stdout"].strip().splitlines()
            self.assertEqual(observed_host, expected_host)
            self.assertEqual(Path(observed_directory).resolve(), Path(directory).resolve())
            self.assertEqual(observed_code, expected)
            self.assertEqual(fixture.read_bytes(), initial)

            reviews = api.get(f"{chat}/approval-requests").json()["items"]
            self.assertEqual(len(reviews), 1, reviews)
            self.assertEqual(reviews[0]["metadata"].get("assistant_continuation_status"), "completed", reviews)
            messages = api.get(f"{chat}/messages").json()["items"]
            reply = messages[-1]
            self.assertEqual(reply["metadata"].get("turn_id"), "turn:native-shell-request", reply)
            self.assertEqual(reply["role"], "assistant", reply)
            self.assertIn(expected, reply["plain_text"] or "", reply)
            print(json.dumps({"host": result["host_os"], "model": model, "model_catalog": "live", "provider_url": provider_url,
                              "mode": mode, "shell": result["shell"],
                              "working_directory": result["cwd"], "exit_code": result["exit_code"],
                              "approval_id": approval["id"], "reply_id": reply["id"],
                              "verified_code": expected, "input_unchanged": True,
                              "elapsed_seconds": round(time.monotonic() - started, 3)}), flush=True)
