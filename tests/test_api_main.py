from __future__ import annotations

import asyncio
import os
import unittest
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.api.context import create_test_api_context
from app.api.main import create_app
from app.core.config import get_settings, reset_settings_cache
from app.domain import Conversation, WorkflowDefinition


class ApiMainTests(unittest.TestCase):
    def setUp(self):
        self.context = create_test_api_context()
        self.client = TestClient(create_app(context=self.context))
        self.owner_headers = {
            "x-agency-user-id": "user-main",
            "x-agency-user-email": "main@example.com",
        }
        self.client.post(
            "/users/sync",
            json={"id": "user-main", "email": "main@example.com", "display_name": "Main User"},
        )

    def tearDown(self):
        reset_settings_cache()

    def test_production_host_setting_parses_without_implicit_wildcard(self):
        from app.core.config import Settings
        self.assertEqual(
            Settings(_env_file=None, AGENCY_ALLOWED_HOSTS=" Example.TEST, localhost, ").parsed_agency_allowed_hosts,
            ["example.test", "localhost"])
        self.assertEqual(Settings(_env_file=None, AGENCY_ALLOWED_HOSTS="").parsed_agency_allowed_hosts, [])

    def test_public_defaults_restrict_hosts_and_leave_workspace_grants_empty(self):
        from app.core.config import Settings

        with patch.dict(os.environ, {}, clear=True):
            settings = Settings(_env_file=None)
        self.assertEqual(settings.parsed_agency_allowed_hosts, ["localhost", "127.0.0.1"])
        self.assertEqual(settings.parsed_sandbox_edit_allowed_repos, [])
        self.assertEqual(settings.parsed_tool_file_write_allowed_dirs, [])

    def test_user_credentials_only_accept_explicitly_allowed_environment_refs(self):
        from app.core.config import Settings
        from app.services.credentials import CredentialService

        service = CredentialService(self.context)
        with patch.dict(os.environ, {}, clear=True):
            defaults = Settings(_env_file=None)
            configured = Settings(_env_file=None, AGENCY_CREDENTIAL_ENV_ALLOWLIST=" DEMO_TOKEN, SECOND_TOKEN ")
        with patch("app.services.credentials.get_settings", return_value=defaults):
            self.assertTrue(service.env_secret_ref_errors("env://DEMO_TOKEN"))
        with patch("app.services.credentials.get_settings", return_value=configured):
            self.assertEqual(service.env_secret_ref_errors("env://DEMO_TOKEN"), [])
            self.assertEqual(service.env_secret_ref_errors("env:SECOND_TOKEN"), [])
            self.assertTrue(service.env_secret_ref_errors("env://OTHER_TOKEN"))

    def test_app_starts_and_openapi_generates(self):
        response = self.client.get("/openapi.json")
        self.assertEqual(response.status_code, 200)
        schema = response.json()
        self.assertEqual(schema["info"]["title"], "Agency API")
        self.assertIn("/agents", schema["paths"])
        self.assertIn("/conversations", schema["paths"])
        self.assertIn("/conversations/main-agent-profile", schema["paths"])
        self.assertIn("/conversations/approval-requests/{approval_request_id}/approve", schema["paths"])
        self.assertIn("/conversations/{conversation_id}/stream", schema["paths"])
        self.assertIn("/credentials/connectors/{provider_key}/schema", schema["paths"])
        self.assertIn("/credentials/connectors/{provider_key}/validate", schema["paths"])
        self.assertIn("/credentials/{credential_id}/connector", schema["paths"])
        self.assertIn("/integrations/categories", schema["paths"])
        self.assertIn("/capabilities", schema["paths"])
        self.assertIn("/integrations/connectors/capabilities", schema["paths"])
        self.assertIn("/integrations/connectors/{credential_id}/health", schema["paths"])
        self.assertIn("/health/onecli", schema["paths"])
        self.assertIn("/setup/status", schema["paths"])
        self.assertIn("/auth/bootstrap", schema["paths"])
        self.assertIn("/auth/login", schema["paths"])
        self.assertIn("/auth/me", schema["paths"])
        self.assertIn("/auth/me/credentials", schema["paths"])
        self.assertIn("/setup/model-profile", schema["paths"])
        self.assertIn("/setup/main-agent", schema["paths"])
        self.assertIn("/setup/recommended-agents", schema["paths"])
        self.assertIn("/setup/openvoice", schema["paths"])
        self.assertIn("/setup/openvoice/install", schema["paths"])
        self.assertIn("/setup/openvoice/test", schema["paths"])
        self.assertIn("/me/profile", schema["paths"])
        self.assertIn("/onecli/rule-profiles/default", schema["paths"])
        self.assertIn("/onecli/admin/rule-profiles/default", schema["paths"])
        self.assertIn("/integrations/connectors/{credential_id}/history", schema["paths"])
        self.assertIn("/observability/connectors/history", schema["paths"])
        self.assertIn("/observability/connectors/retention", schema["paths"])
        self.assertIn("/integrations/conversations/channels/{channel_type}/messages", schema["paths"])
        self.assertIn("/tools/contracts", schema["paths"])
        self.assertIn("/tools/contracts/{tool_name}", schema["paths"])
        self.assertIn("/tools/{tool_name}/run", schema["paths"])
        self.assertIn("/persona", schema["paths"])
        self.assertIn("/persona/{persona_id}", schema["paths"])
        self.assertIn("/persona-factory/governance-labels", schema["paths"])
        self.assertIn("/persona-factory/item-types", schema["paths"])
        self.assertIn("/persona-factory/distill", schema["paths"])
        self.assertIn("/persona-factory/runs", schema["paths"])
        self.assertIn("/persona-factory/runs/{run_id}", schema["paths"])
        self.assertIn("/persona-factory/runs/{run_id}/items", schema["paths"])
        self.assertIn("/persona-factory/items/{item_id}", schema["paths"])
        self.assertIn("/persona-factory/items/{item_id}/approve", schema["paths"])
        self.assertIn("/persona-factory/items/{item_id}/reject", schema["paths"])
        self.assertIn("/persona-factory/runs/{run_id}/synthesize-package", schema["paths"])
        self.assertIn("/persona-factory/runs/{run_id}/publish", schema["paths"])
        self.assertNotIn("/personas", schema["paths"])
        self.assertNotIn("/skills", schema["paths"])
        self.assertNotIn("/skill-factory/distill", schema["paths"])
        self.assertNotIn("/api/tools/", schema["paths"])
        self.assertNotIn("/api/tools/list", schema["paths"])
        self.assertNotIn("/api/tools/{tool_id}", schema["paths"])
        self.assertIn("/executions", schema["paths"])
        self.assertIn("/goals", schema["paths"])
        self.assertIn("/goals/{goal_id}/complete", schema["paths"])
        self.assertIn("/workflows/{workflow_id}/versions", schema["paths"])
        self.assertIn("/workflows/{workflow_id}/versions/{revision}", schema["paths"])
        self.assertIn("/workflows/{workflow_id}/shared-memory", schema["paths"])
        self.assertIn("/workflows/{workflow_id}/agents/{agent_id}/promote", schema["paths"])
        self.assertIn("/workflows/{workflow_id}/executions", schema["paths"])
        # The legacy start alias remains callable but is hidden from new clients.
        legacy_start = "/workflows/{workflow_id}/executions/start"
        self.assertNotIn(legacy_start, schema["paths"])
        self.assertTrue(any(getattr(route, "path", None) == legacy_start for route in self.client.app.routes))
        self.assertIn("/executions/{execution_id}/artifacts/images/stream", schema["paths"])
        self.assertIn("/executions/{execution_id}/hitl/stream", schema["paths"])
        self.assertIn("/executions/{execution_id}/hitl/reply", schema["paths"])
        retired_prefixes = ("/api/crew", "/api/history", "/api/artifacts", "/api/hitl")
        for path in schema["paths"]:
            self.assertFalse(path.startswith(retired_prefixes), path)

    def test_disabled_optional_modules_are_omitted_from_openapi(self):
        with patch.dict(
                "os.environ",
                {
                    "SMART_HOME_MODULE_ENABLED": "false",
                    "PHYSICAL_DEVICES_MODULE_ENABLED": "false",
                },
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            response = client.get("/openapi.json")
        reset_settings_cache()

        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        self.assertNotIn("/api/smart-home/module", paths)
        self.assertNotIn("/api/devices", paths)
        self.assertNotIn("/api/device-events", paths)
        self.assertNotIn("/api/physical/events/health", paths)
        self.assertIn("/capabilities", paths)

    def test_uninstalled_optional_module_packages_do_not_block_startup(self):
        with patch("app.modules.registry.entry_points", return_value=[]):
            client = TestClient(create_app(context=create_test_api_context()))
            openapi_response = client.get("/openapi.json")
            capabilities_response = client.get("/capabilities")

        self.assertEqual(openapi_response.status_code, 200)
        paths = openapi_response.json()["paths"]
        self.assertIn("/health", paths)
        self.assertIn("/capabilities", paths)
        self.assertNotIn("/api/smart-home/module", paths)
        self.assertNotIn("/api/devices", paths)
        self.assertNotIn("/api/device-events", paths)
        self.assertNotIn("/api/physical/events/health", paths)

        self.assertEqual(capabilities_response.status_code, 200)
        modules = capabilities_response.json()["modules"]
        self.assertNotIn("smart_home", modules)
        self.assertNotIn("physical_devices", modules)

    def test_core_only_mode_omits_builtin_optional_module_specs(self):
        with patch.dict("os.environ", {"AGENCY_BUILTIN_OPTIONAL_MODULES": ""}, clear=False), patch(
                "app.modules.registry.entry_points", return_value=[]
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=create_test_api_context()))
            health_response = client.get("/health")
            openapi_response = client.get("/openapi.json")
            capabilities_response = client.get("/capabilities")
        reset_settings_cache()

        self.assertEqual(health_response.status_code, 200)
        self.assertEqual(openapi_response.status_code, 200)
        paths = openapi_response.json()["paths"]
        self.assertNotIn("/api/smart-home/module", paths)
        self.assertNotIn("/api/devices", paths)
        self.assertNotIn("/api/device-events", paths)
        self.assertNotIn("/api/physical/events/health", paths)
        self.assertEqual(capabilities_response.status_code, 200)
        self.assertNotIn("smart_home", capabilities_response.json()["modules"])
        self.assertNotIn("physical_devices", capabilities_response.json()["modules"])

    def test_capability_execution_metadata_uses_active_optional_module_specs(self):
        from app.api.routes.capabilities import _execution_metadata

        with patch.dict(
                "os.environ",
                {
                    "AGENCY_BUILTIN_OPTIONAL_MODULES": "",
                    "AGENCY_OPTIONAL_MODULE_SPEC_REFS": "tests.fixtures.optional_module_pack:external_home_pack_specs",
                },
                clear=False,
        ):
            reset_settings_cache()
            metadata = _execution_metadata("agency.device.command")
        reset_settings_cache()

        self.assertTrue(metadata["supportsApprovalRequest"])
        self.assertIn("optional_module:physical_devices", metadata["sideEffects"])
        self.assertIn("module_mutation", metadata["sideEffects"])
        self.assertTrue(metadata["policyNotes"])

    def test_startup_accepts_configured_expected_optional_modules(self):
        with patch.dict(
                "os.environ",
                {
                    "AGENCY_EXPECTED_OPTIONAL_MODULES": "smart_home,physical_devices",
                    "AGENCY_OPTIONAL_MODULE_SPEC_REFS": "tests.fixtures.optional_module_pack:external_home_pack_specs",
                },
                clear=False,
        ):
            reset_settings_cache()
            with TestClient(create_app(context=self.context)) as client:
                response = client.get("/health")
        reset_settings_cache()

        self.assertEqual(response.status_code, 200)

    def test_startup_fails_when_expected_optional_module_is_missing(self):
        with patch.dict("os.environ", {"AGENCY_EXPECTED_OPTIONAL_MODULES": "missing_pack"}, clear=False):
            reset_settings_cache()
            with self.assertRaisesRegex(RuntimeError, "expected optional module 'missing_pack' is not registered"):
                with TestClient(create_app(context=self.context)):
                    pass
        reset_settings_cache()

    def test_startup_fails_when_expected_optional_module_is_disabled(self):
        with patch.dict(
                "os.environ",
                {
                    "AGENCY_OPTIONAL_MODULE_SPEC_REFS": "tests.fixtures.optional_module_pack:external_home_pack_specs",
                    "AGENCY_EXPECTED_OPTIONAL_MODULES": "smart_home",
                    "SMART_HOME_MODULE_ENABLED": "false",
                },
                clear=False,
        ):
            reset_settings_cache()
            with self.assertRaisesRegex(RuntimeError,
                                        "expected optional module 'smart_home' is registered but unavailable"):
                with TestClient(create_app(context=self.context)):
                    pass
        reset_settings_cache()

    def test_route_table_has_no_duplicate_method_path_pairs(self):
        app = create_app(context=self.context)
        seen: set[tuple[str, str]] = set()
        duplicates: list[tuple[str, str]] = []
        for route in app.routes:
            methods = getattr(route, "methods", set())
            path = getattr(route, "path", None)
            if not path:
                continue
            for method in methods:
                if method in {"HEAD", "OPTIONS"}:
                    continue
                key = (method, path)
                if key in seen:
                    duplicates.append(key)
                seen.add(key)
        self.assertEqual(duplicates, [])

    def test_development_cors_allows_localhost_origin_by_default(self):
        with patch.dict(
                "os.environ",
                {
                    "APP_ENV": "development",
                    "AGENCY_ALLOWED_ORIGINS": "",
                },
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            response = client.options(
                "/health",
                headers={
                    "Origin": "http://localhost:3000",
                    "Access-Control-Request-Method": "GET",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "http://localhost:3000")

    def test_production_cors_allows_configured_frontend_origin(self):
        with patch.dict(
                "os.environ",
                {
                    "APP_ENV": "production",
                    "AGENCY_ALLOWED_ORIGINS": "https://agency-fe.example.com",
                },
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            response = client.options(
                "/health",
                headers={
                    "Origin": "https://agency-fe.example.com",
                    "Access-Control-Request-Method": "GET",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "https://agency-fe.example.com")

    def test_production_cors_rejects_unknown_browser_origin(self):
        with patch.dict(
                "os.environ",
                {
                    "APP_ENV": "production",
                    "AGENCY_ALLOWED_ORIGINS": "https://agency-fe.example.com",
                },
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            response = client.options(
                "/health",
                headers={
                    "Origin": "https://unknown.example.com",
                    "Access-Control-Request-Method": "GET",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertNotEqual(response.headers.get("access-control-allow-origin"), "https://unknown.example.com")

    def test_cors_rejects_wildcard_origins_when_credentials_are_enabled(self):
        with patch.dict(
                "os.environ",
                {
                    "AGENCY_ALLOWED_ORIGINS": "*",
                    "AGENCY_CORS_ALLOW_CREDENTIALS": "true",
                },
                clear=False,
        ):
            reset_settings_cache()
            with self.assertRaisesRegex(RuntimeError, "AGENCY_ALLOWED_ORIGINS cannot include"):
                get_settings().ensure_runtime_requirements()

    def test_core_route_groups_are_reachable(self):
        expected_ok = [
            "/",
            "/health",
            "/agents",
            "/conversations",
            "/conversations/main-agent-profile",
            "/credentials/connectors/telegram/schema",
            "/integrations/categories",
            "/integrations/connectors/capabilities",
            "/integrations/connectors/does-not-exist/health",
            "/integrations/connectors/does-not-exist/history",
            "/integrations/conversations/channels/web/resolve",
            "/tools",
            "/model-providers",
            "/model-profiles",
            "/mcp-servers",
            "/schedules",
            "/runtime-adapters",
            "/workflows",
            "/executions",
            "/goals",
            "/observability/connectors/history",
            "/observability/connectors/retention",
            "/observability/models/usage",
            "/.well-known/agent-card.json",
            "/a2a/tasks/does-not-exist",
        ]
        statuses = {}
        for path in expected_ok:
            response = self.client.get(path, headers=self.owner_headers)
            statuses[path] = response.status_code

        self.assertEqual(statuses["/"], 200)
        self.assertEqual(statuses["/health"], 200)
        self.assertEqual(statuses["/agents"], 200)
        self.assertEqual(statuses["/conversations"], 200)
        self.assertEqual(statuses["/conversations/main-agent-profile"], 404)
        self.assertEqual(statuses["/credentials/connectors/telegram/schema"], 200)
        self.assertEqual(statuses["/integrations/categories"], 200)
        self.assertEqual(statuses["/integrations/connectors/capabilities"], 200)
        self.assertEqual(statuses["/integrations/connectors/does-not-exist/health"], 404)
        self.assertEqual(statuses["/integrations/connectors/does-not-exist/history"], 404)
        self.assertEqual(statuses["/integrations/conversations/channels/web/resolve"], 405)
        self.assertEqual(statuses["/tools"], 200)
        self.assertEqual(statuses["/model-providers"], 200)
        self.assertEqual(statuses["/model-profiles"], 200)
        self.assertEqual(statuses["/mcp-servers"], 200)
        self.assertEqual(statuses["/schedules"], 200)
        self.assertEqual(statuses["/runtime-adapters"], 200)
        self.assertEqual(statuses["/workflows"], 200)
        self.assertEqual(statuses["/executions"], 200)
        self.assertEqual(statuses["/goals"], 200)
        self.assertEqual(statuses["/observability/connectors/history"], 200)
        self.assertEqual(statuses["/observability/connectors/retention"], 200)
        self.assertEqual(statuses["/observability/models/usage"], 200)
        self.assertEqual(statuses["/.well-known/agent-card.json"], 200)
        self.assertEqual(statuses["/a2a/tasks/does-not-exist"], 404)

    def test_onecli_health_disabled_returns_sanitized_diagnostics(self):
        with patch.dict(
                "os.environ",
                {
                    "ONECLI_ENABLED": "false",
                    "ONECLI_AGENT_TOKEN_SECRET_REF": "env://ONECLI_AGENT_TOKEN",
                    "ONECLI_EXTERNAL_CALLS_DISABLED": "true",
                },
                clear=False,
        ):
            reset_settings_cache()
            response = self.client.get("/health/onecli")
        reset_settings_cache()

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["configured"])
        self.assertFalse(payload["enabled"])
        self.assertTrue(payload["external_calls_disabled"])
        self.assertFalse(payload["allow_global_agent_token_fallback"])
        self.assertFalse(payload["multi_user_mode"])
        self.assertTrue(payload["agent_token_secret_ref_configured"])
        self.assertNotIn("env://ONECLI_AGENT_TOKEN", str(payload))

    def test_tools_route_seeds_builtin_assignable_tools(self):
        response = self.client.get("/tools", headers=self.owner_headers)
        self.assertEqual(response.status_code, 200)

        tool_ids = {item["id"] for item in response.json()["items"]}
        self.assertIn("agency.command.run", tool_ids)
        self.assertIn("agency.workflow.list", tool_ids)
        self.assertIn("agency.http.request", tool_ids)

    def test_docs_uis_are_reachable(self):
        docs_response = self.client.get("/docs")
        self.assertEqual(docs_response.status_code, 200)
        self.assertIn("Swagger UI", docs_response.text)

        redoc_response = self.client.get("/redoc")
        self.assertEqual(redoc_response.status_code, 200)
        self.assertIn("ReDoc", redoc_response.text)

    def test_production_disables_docs_and_rejects_untrusted_hosts(self):
        with patch.dict(
                "os.environ",
                {
                    "APP_ENV": "production",
                    "AGENCY_INTERNAL_API_KEY": "shared-test-key",
                    "AGENCY_ALLOWED_HOSTS": "testserver",
                },
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            trusted_headers = {**self.owner_headers, "x-agency-internal-api-key": "shared-test-key"}
            self.assertEqual(client.get("/docs", headers=trusted_headers).status_code, 404)
            self.assertEqual(client.get("/openapi.json", headers=trusted_headers).status_code, 404)
            self.assertEqual(client.get("/health", headers={"host": "untrusted.example"}).status_code, 400)

    def test_api_responses_include_baseline_security_headers(self):
        response = self.client.get("/health")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")

    def test_development_api_requires_authenticated_identity(self):
        with patch.dict(
                "os.environ",
                {"APP_ENV": "development", "AGENCY_INTERNAL_API_KEY": ""},
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            self.assertEqual(client.get("/agents").status_code, 403)
            self.assertEqual(client.get("/agents", headers=self.owner_headers).status_code, 403)
            self.assertEqual(
                client.get(
                    "/agents",
                    headers={
                        "x-agency-user-email": self.owner_headers["x-agency-user-email"],
                        "x-agency-internal-api-key": "attacker-chosen-key",
                    },
                ).status_code,
                403,
            )
            self.assertEqual(client.get("/health").status_code, 200)

        with patch.dict(
                "os.environ",
                {"APP_ENV": "development", "AGENCY_INTERNAL_API_KEY": "shared-test-key"},
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            self.assertEqual(
                client.get(
                    "/agents",
                    headers={**self.owner_headers, "x-agency-internal-api-key": "wrong-key"},
                ).status_code,
                403,
            )
            response = client.get(
                "/agents",
                headers={**self.owner_headers, "x-agency-internal-api-key": "shared-test-key"},
            )
            self.assertEqual(response.status_code, 200)

    def test_development_conversations_are_owner_scoped(self):
        self.client.post(
            "/users/sync",
            json={"id": "user-other", "email": "other@example.com", "display_name": "Other User"},
        )
        asyncio.run(
            self.context.conversation_repo.create(
                Conversation(id="owner-scoped-conversation", created_by_user_id="user-main")
            )
        )
        with patch.dict(
                "os.environ",
                {"APP_ENV": "development", "AGENCY_INTERNAL_API_KEY": "shared-test-key"},
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            owner_headers = {**self.owner_headers, "x-agency-internal-api-key": "shared-test-key"}
            other_headers = {
                "x-agency-user-id": "user-other",
                "x-agency-user-email": "other@example.com",
                "x-agency-internal-api-key": "shared-test-key",
            }

            self.assertEqual(
                client.get("/conversations/owner-scoped-conversation", headers=other_headers).status_code,
                404,
            )
            listed = client.get("/conversations", headers=other_headers)
            self.assertEqual(listed.status_code, 200)
            self.assertNotIn(
                "owner-scoped-conversation",
                {item["id"] for item in listed.json()["items"]},
            )
            self.assertEqual(
                client.patch(
                    "/conversations/owner-scoped-conversation",
                    headers=other_headers,
                    json={"title": "cross-owner update"},
                ).status_code,
                404,
            )
            self.assertEqual(
                client.patch(
                    "/conversations/main-agent-profile",
                    headers=owner_headers,
                    json={"name": "unauthorized global change"},
                ).status_code,
                403,
            )

    def test_development_presigned_storage_uses_server_derived_owner_prefix(self):
        with patch.dict(
                "os.environ",
                {"APP_ENV": "development", "AGENCY_INTERNAL_API_KEY": "shared-test-key"},
                clear=False,
        ), patch("app.api.routes.storage.generate_presigned_url",
                 return_value="https://storage.example.test/signed") as signer:
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            headers = {**self.owner_headers, "x-agency-internal-api-key": "shared-test-key"}
            response = client.post(
                "/storage/presigned",
                headers=headers,
                json={"operation": "upload", "filename": "users/another-user/private.txt"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            signer.call_args.kwargs["filename"],
            "users/user-main/users/another-user/private.txt",
        )

    def test_presigned_storage_rejects_unknown_operation(self):
        with patch("app.api.routes.storage.generate_presigned_url") as signer:
            response = self.client.post(
                "/storage/presigned",
                json={"operation": "delete", "filename": "demo.txt"},
            )
        self.assertEqual(response.status_code, 422)
        signer.assert_not_called()

    def test_development_workflow_reads_are_owner_scoped(self):
        self.client.post(
            "/users/sync",
            json={"id": "user-other", "email": "other@example.com", "display_name": "Other User"},
        )
        asyncio.run(
            self.context.workflow_repo.create(
                WorkflowDefinition(
                    id="owner-scoped-workflow",
                    name="Owner Scoped Workflow",
                    entrypoint="manual",
                    metadata={"created_by": "user-main", "owner_ids": ["user-main"]},
                )
            )
        )
        asyncio.run(
            self.context.workflow_repo.create(
                WorkflowDefinition(
                    id="legacy-ownerless-workflow",
                    name="Legacy Ownerless Workflow",
                    entrypoint="manual",
                )
            )
        )
        with patch.dict(
                "os.environ",
                {"APP_ENV": "development", "AGENCY_INTERNAL_API_KEY": "shared-test-key"},
                clear=False,
        ):
            reset_settings_cache()
            client = TestClient(create_app(context=self.context))
            other_headers = {
                "x-agency-user-id": "user-other",
                "x-agency-user-email": "other@example.com",
                "x-agency-internal-api-key": "shared-test-key",
            }
            listed = client.get("/workflows", headers=other_headers)
            self.assertEqual(listed.status_code, 200)
            listed_ids = {item["id"] for item in listed.json()["items"]}
            self.assertNotIn("owner-scoped-workflow", listed_ids)
            self.assertNotIn("legacy-ownerless-workflow", listed_ids)
            self.assertEqual(
                client.get("/workflows/owner-scoped-workflow", headers=other_headers).status_code,
                403,
            )
            self.assertEqual(
                client.put(
                    "/workflows/legacy-ownerless-workflow",
                    headers=other_headers,
                    json={"description": "must not claim"},
                ).status_code,
                403,
            )

        legacy = asyncio.run(self.context.workflow_repo.get("legacy-ownerless-workflow"))
        self.assertIsNotNone(legacy)
        self.assertFalse(legacy.metadata.get("owner_ids"))
        self.assertFalse(legacy.metadata.get("created_by"))

    def test_root_payload_includes_api_docs_links(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "message": "Welcome to Agency",
                "docs": "/docs",
                "openapi": "/openapi.json",
                "redoc": "/redoc",
            },
        )

    def test_workflow_scoped_execution_start_is_reachable(self):
        workflow = {
            "id": "workflow-runtime-route",
            "name": "Runtime Route Workflow",
            "description": "A minimal workflow for execution route tests",
            "entrypoint": "task-1",
            "nodes": [
                {
                    "id": "node-task-1",
                    "name": "Task 1",
                    "node_type": "task",
                    "task_id": "task-1",
                }
            ],
            "edges": [],
            "task_definitions": [
                {
                    "id": "task-1",
                    "name": "Task 1",
                    "description": "Do the thing",
                    "expected_output": "Done",
                }
            ],
            "agent_definitions": [],
            "tool_definitions": [],
            "versioning": {
                "version": "1.0.0",
                "revision": 1,
                "parent_version": None,
                "is_published": False,
                "labels": [],
            },
            "metadata": {},
        }

        response = self.client.post(
            "/workflows/workflow-runtime-route/executions/start",
            headers=self.owner_headers,
            json={
                "input": {"inputs": {"topic": "routing"}},
                "trigger": {"type": "manual"},
                "runtimeAdapterId": "native",
                "workflow_definition": workflow,
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "queued")
        self.assertEqual(payload["process_id"], payload["execution"]["id"])
        self.assertEqual(payload["execution"]["workflow_id"], "workflow-runtime-route")

        external_headers = {**self.owner_headers, "idempotency-key": "workflow-runtime-route-request"}
        external_payload = {
            "inputs": {"topic": "external routing"},
            "trigger": {"type": "api"},
            "metadata": {"correlation_id": "external-routing-test"},
            "runtimeAdapterId": "native",
            "workflow_definition": workflow,
        }
        external_response = self.client.post(
            "/workflows/workflow-runtime-route/executions",
            headers=external_headers,
            json=external_payload,
        )

        self.assertEqual(external_response.status_code, 202)
        external = external_response.json()
        self.assertEqual(external["status"], "queued")
        self.assertEqual(external["correlation_id"], "external-routing-test")
        self.assertEqual(external["result_url"], f"/executions/{external['execution_id']}/result")

        retry_response = self.client.post(
            "/workflows/workflow-runtime-route/executions",
            headers=external_headers,
            json=external_payload,
        )
        self.assertEqual(retry_response.status_code, 202)
        self.assertTrue(retry_response.json()["idempotency_reused"])
        self.assertEqual(retry_response.json()["execution_id"], external["execution_id"])

    def test_management_console_write_request_is_audited(self):
        workflow = {
            "id": "workflow-management-console-audit",
            "name": "Management Console Audit",
            "description": "A minimal workflow for management-console audit tests",
            "entrypoint": "task-1",
            "nodes": [
                {
                    "id": "node-task-1",
                    "name": "Task 1",
                    "node_type": "task",
                    "task_id": "task-1",
                }
            ],
            "edges": [],
            "task_definitions": [
                {
                    "id": "task-1",
                    "name": "Task 1",
                    "description": "Do the thing",
                    "expected_output": "Done",
                }
            ],
            "agent_definitions": [],
            "tool_definitions": [],
            "versioning": {
                "version": "1.0.0",
                "revision": 1,
                "parent_version": None,
                "is_published": False,
                "labels": [],
            },
            "metadata": {},
        }

        response = self.client.post(
            "/workflows",
            headers={**self.owner_headers, "x-agency-client": "agency-fe"},
            json=workflow,
        )

        self.assertEqual(response.status_code, 200)
        actions = self.context.runtime_operations.snapshot_dict()["recent_actions"]
        management_actions = [
            action for action in actions if action["action"] == "management_console.privileged_request"
        ]
        self.assertEqual(len(management_actions), 1)
        self.assertEqual(management_actions[0]["actor_user_id"], "user-main")
        self.assertEqual(management_actions[0]["client"], "agency-fe")
        self.assertEqual(management_actions[0]["identity_mode"], "trusted_identity_headers")
        self.assertEqual(management_actions[0]["method"], "POST")
        self.assertEqual(management_actions[0]["path"], "/workflows")
        self.assertEqual(management_actions[0]["required_scopes"], ["workflows:write"])

    def test_authorization_failure_is_audited_without_secret_material(self):
        response = self.client.get(
            "/agents/agent-missing/executions",
            headers={"authorization": "Bearer sk-secret-1234567890"},
        )

        self.assertEqual(response.status_code, 401)
        actions = self.context.runtime_operations.snapshot_dict()["recent_actions"]
        auth_failures = [action for action in actions if action["action"] == "authorization.failure"]
        self.assertEqual(len(auth_failures), 1)
        failure = auth_failures[0]
        self.assertEqual(failure["reason"], "invalid_or_revoked_api_token")
        self.assertEqual(failure["status_code"], 401)
        self.assertEqual(failure["method"], "GET")
        self.assertEqual(failure["path"], "/agents/agent-missing/executions")
        self.assertEqual(failure["required_scopes"], [])
        self.assertTrue(failure["has_bearer_token"])
        self.assertNotIn("sk-secret", str(failure))

    def test_existing_frontend_paths_remain_reachable(self):
        with patch("app.api.routes.storage.generate_presigned_url", return_value="http://example.test/upload"):
            tools = self.client.get("/tools", headers=self.owner_headers)
            self.assertEqual(tools.status_code, 200)
            self.assertIn("agency.file.write-text", {tool["id"] for tool in tools.json()["items"]})

            contracts = self.client.get("/tools/contracts", headers=self.owner_headers)
            self.assertEqual(contracts.status_code, 200)
            self.assertIn("sandbox-edit", {contract["name"] for contract in contracts.json()["items"]})

            presigned = self.client.post(
                "/storage/presigned",
                json={"operation": "upload", "filename": "demo.txt", "content_type": "text/plain"},
            )
            self.assertEqual(presigned.status_code, 200)
            self.assertEqual(presigned.json()["url"], "http://example.test/upload")

    def test_local_storage_upload_and_download_paths_work(self):
        with patch("app.api.routes.health.get_local_file_path", side_effect=lambda filename: f"/tmp/{filename}"), patch(
                "app.api.routes.health.mock_upload_to_local"
        ) as mock_upload:
            upload = self.client.put(
                "/api/local-storage/upload",
                headers=self.owner_headers,
                params={"file": "demo.txt"},
                content=b"hello",
            )
            self.assertEqual(upload.status_code, 200)
            mock_upload.assert_called_once()

        with patch("app.api.routes.health.get_local_file_path", side_effect=lambda filename: f"/tmp/{filename}"), patch(
                "app.api.routes.health.os.path.exists",
                side_effect=lambda path: path == "/tmp/demo.txt",
        ), patch(
            "app.api.routes.health.FileResponse",
            side_effect=lambda **kwargs: {"path": kwargs["path"], "filename": kwargs["filename"]},
        ):
            download = self.client.get(
                "/api/local-storage/download",
                headers=self.owner_headers,
                params={"file": "demo.txt"},
            )
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download.json()["path"], "/tmp/demo.txt")

    def test_local_storage_upload_rejects_oversized_body_before_write(self):
        with patch("app.api.routes.health.mock_upload_to_local") as mock_upload:
            response = self.client.put(
                "/api/local-storage/upload",
                headers={**self.owner_headers, "content-length": str(10 * 1024 * 1024 + 1)},
                params={"file": "oversized.bin"},
                content=b"x",
            )

        self.assertEqual(response.status_code, 413)
        mock_upload.assert_not_called()


if __name__ == "__main__":
    unittest.main()
