"""FastAPI application factory and startup orchestration.

This module owns process-level concerns: middleware, route registration, seed
data, background loops, and graceful task cancellation. Business behavior is
delegated to services hanging off `ApiContext`.
"""

from __future__ import annotations

import asyncio
import httpx
import logging
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.context import ApiContext, get_default_api_context
from app.api.identity import resolve_current_user
from app.api.routes import create_api_router
from app.api.routes.voice_companion import VOICE_COMPANION_PATHS, create_voice_companion_router
from app.api.routes.modules import ASSETS as MODULE_ASSETS
from app.core.config import get_settings
from app.core.time import utc_now
from app.modules.registry import validate_expected_optional_modules
from app.services.connector_installations import ConnectorInstallationService
from app.services.connector_retention import ConnectorRetentionService
from app.services.conversation_daily_summary import (
    ConversationDailySummaryService,
    DailySummaryScheduleCoordinator,
)
from app.services.conversations.core import ConversationService
from app.services.conversations.discord_gateway import DiscordGatewayListenerService
from app.services.execution_waits import ExecutionWaitService
from app.services.goals import GoalStartupReconciler
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup.service import (
    MainAgentModelProfileRequiredError,
    MainAgentSetupInvalidError,
    MainAgentSetupRequiredError,
    MainAgentSetupService,
)
from app.services.main_agent_workflow_monitor import MainAgentWorkflowMonitorService
from app.services.recorded_speech import (
    TranscriptionUnavailable,
    local_transcript_preview_available,
    recheck_address_audio, warm_local_transcription_model,
)
from app.services.streamed_speech import PiperStandby, warm_speech_cues

logger = logging.getLogger(__name__)

PUBLIC_API_PATHS = {
    "/auth/bootstrap",
    "/auth/login",
    "/setup/status",
}
DOCUMENTATION_PATHS = {"/docs", "/openapi.json", "/redoc"}


async def _recover_stale_local_executions(
        runtime_context: ApiContext,
        *,
        execution_isolation_enabled: bool,
) -> None:
    """Restart local runs stranded by a process reload or unexpected shutdown."""
    if execution_isolation_enabled:
        return

    active_executions = await runtime_context.execution_store.list_active_executions()
    for execution in active_executions:
        metadata = execution.metadata if isinstance(execution.metadata, dict) else {}
        if execution.container_id or metadata.get("execution_host") == "docker":
            continue
        tasks = getattr(runtime_context.control_plane, "_tasks", {})
        local_task = tasks.get(execution.id) if isinstance(tasks, dict) else None
        if local_task is not None and not local_task.done():
            continue
        repaired = await runtime_context.control_plane.repair_stale_executions(execution_id=execution.id)
        if not any(item.get("repair_action") == "requeued" for item in repaired):
            continue
        try:
            await runtime_context.control_plane.queue_start(execution.id)
        except Exception:
            logger.exception("Failed to restart stale local execution %s", execution.id)


def _is_public_http_request(request: Request) -> bool:
    """Keep only bootstrap, diagnostics, docs, and signed webhooks outside the API auth boundary."""

    path = request.url.path.rstrip("/") or "/"
    if request.method.upper() == "OPTIONS" or path in PUBLIC_API_PATHS:
        return True
    if request.method.upper() == "GET" and (path in VOICE_COMPANION_PATHS or path in MODULE_ASSETS):
        return True
    # Webhook trigger tokens and optional signatures authenticate these exact ingress routes.
    if request.method.upper() == "POST" and path.startswith("/triggers/webhooks/"):
        parts = path.removeprefix("/triggers/webhooks/").split("/")
        if parts[0] and (len(parts) == 1 or (len(parts) == 2 and parts[1] == "feedback")):
            return True
    # These routes authenticate a narrowly scoped extension pairing token themselves.
    if request.method.upper() == "POST" and path in {
        "/conversations/voice/pair",
        "/desktop-browser/extension/pair", "/desktop-browser/extension/poll",
        "/desktop-browser/extension/authorize", "/desktop-browser/extension/result", "/desktop-browser/extension/stop",
        "/desktop-apps/companion/pair", "/desktop-apps/companion/poll",
        "/desktop-apps/companion/authorize", "/desktop-apps/companion/result", "/desktop-apps/companion/stop",
    }:
        return True
    # These exact ingress routes authenticate a bridge signature or Meta's
    # one-time webhook challenge token in their handlers, not an Agency login.
    if request.method.upper() == "POST" and path == "/integrations/connectors/personal-whatsapp/events":
        return True
    if request.method.upper() == "GET" and path == "/integrations/conversations/adapters/whatsapp/webhook":
        return True
    if path in DOCUMENTATION_PATHS and get_settings().app_env != "production":
        return True
    if path == "/health" or path.startswith("/health/"):
        return True
    return (
            request.method.upper() == "POST"
            and path.startswith("/integrations/conversations/adapters/")
            and path.endswith("/webhook")
    )


def create_app(context: ApiContext | None = None) -> FastAPI:
    """Build the API app and attach lifecycle tasks for the supplied context."""
    settings = get_settings()
    explicit_context_supplied = context is not None

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ARG001
        settings.ensure_runtime_requirements()
        _ensure_expected_optional_modules(settings.parsed_agency_expected_optional_modules)
        logger.info("OneCLI credential gateway diagnostics: %s", settings.sanitized_onecli_diagnostics)
        runtime_context = context
        workflow_scheduler_task: asyncio.Task | None = None
        operator_scheduler_task: asyncio.Task | None = None
        approval_continuation_task: asyncio.Task | None = None
        execution_wait_task: asyncio.Task | None = None
        reconcile_task: asyncio.Task | None = None
        connector_retention_task: asyncio.Task | None = None
        daily_summary_task: asyncio.Task | None = None
        main_agent_monitor_task: asyncio.Task | None = None
        model_inventory_task: asyncio.Task | None = None
        main_agent_review_task: asyncio.Task | None = None
        discord_gateway_listener_task: asyncio.Task | None = None
        stale_execution_recovery_task: asyncio.Task | None = None
        workflow_webhook_task: asyncio.Task | None = None
        # Production calls create_app() without injecting a context. Resolve it before
        # seeding so package-owned tool definitions reconcile during normal startup.
        runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
        if runtime_context is not None:
            app.state.api_context = runtime_context
            if not explicit_context_supplied:
                from app.llm.model_access import load_access
                await load_access(runtime_context)
            await runtime_context.ensure_builtin_tool_seed_data()
            await runtime_context.ensure_builtin_mcp_servers_seed_data()
            if not explicit_context_supplied:
                interactive_startup = sys.stdin.isatty() and sys.stdout.isatty()
                setup_service = MainAgentSetupService(runtime_context)
                try:
                    await setup_service.ensure_startup_ready(
                        interactive=interactive_startup,
                        settings=settings,
                        default_agent_instructions=extract_prompt_from_doc(),
                    )
                except (MainAgentModelProfileRequiredError, MainAgentSetupRequiredError) as exc:
                    # The browser creates its first model and agent through this API.
                    # Explicit provisioning errors must still stop a headless deployment.
                    if settings.main_agent_bootstrap_enabled or interactive_startup:
                        raise RuntimeError(setup_service.startup_guidance(exc)) from exc
                    logger.info("Waiting for main-agent onboarding at /setup.")
                except MainAgentSetupInvalidError as exc:
                    raise RuntimeError(setup_service.startup_guidance(exc)) from exc
            for server_id in runtime_context.builtin_mcp_server_ids_for_startup_discovery():
                try:
                    await runtime_context.sync_mcp_catalog(server_id=server_id)
                except Exception as exc:
                    # Third-party exception messages may contain credentials or endpoint URLs.
                    logger.warning("Startup MCP catalog sync failed for %s (%s)", server_id, type(exc).__name__)
            try:
                await MainAgentSetupService(runtime_context).sync_main_agent_tool_access()
            except Exception:
                logger.exception("Startup main-agent tool-access reconciliation failed")
            try:
                await ConnectorInstallationService(runtime_context).reconcile_startup_integrations()
            except Exception:
                logger.exception("Startup connector reconciliation failed")
            try:
                await GoalStartupReconciler(runtime_context).reconcile_once()
            except Exception:
                logger.exception("Startup goal reconciliation failed")
        runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
        app.state.api_context = runtime_context
        try:
            await ExecutionWaitService(runtime_context).wake_due_waits()
        except Exception:
            logger.exception("Startup execution wait reconciliation failed")

        execution_wait_service = ExecutionWaitService(runtime_context)

        try:
            await _recover_stale_local_executions(
                runtime_context,
                execution_isolation_enabled=settings.execution_isolation_enabled,
            )
        except Exception:
            logger.exception("Startup stale local execution recovery failed")

        try:
            await ConversationService(runtime_context).recover_queued_voice_responses()
        except Exception:
            logger.exception("Startup queued voice response recovery failed")

        async def stale_execution_recovery_loop() -> None:
            while True:
                await asyncio.sleep(10.0)
                try:
                    await _recover_stale_local_executions(
                        runtime_context,
                        execution_isolation_enabled=settings.execution_isolation_enabled,
                    )
                except Exception:
                    logger.exception("Stale local execution recovery loop failed")

        stale_execution_recovery_task = asyncio.create_task(stale_execution_recovery_loop())

        async def execution_wait_loop() -> None:
            # Durable continuations are required for local and isolated runs, so
            # their wake cadence must not depend on the optional container reconciler.
            while True:
                try:
                    await execution_wait_service.wake_due_waits()
                except Exception:
                    logger.exception("Execution wait loop failed")
                await asyncio.sleep(settings.execution_wait_poll_interval_seconds)

        execution_wait_task = asyncio.create_task(execution_wait_loop())
        if runtime_context.workflow_webhook_repo is not None:
            from app.services.workflow_webhooks import WorkflowWebhookService
            webhook_service = WorkflowWebhookService(runtime_context.workflow_webhook_repo, context=runtime_context)

            async def workflow_webhook_loop() -> None:
                async with httpx.AsyncClient(follow_redirects=False) as client:
                    while True:
                        try:
                            await webhook_service.process_due_deliveries(client)
                        except Exception:
                            logger.exception("Workflow webhook delivery loop failed")
                        await asyncio.sleep(1.0)

            workflow_webhook_task = asyncio.create_task(workflow_webhook_loop())
        if settings.workflow_scheduler_enabled:
            runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
            app.state.api_context = runtime_context
            if not runtime_context.scheduler.fire_claim_support_available():
                logger.warning(
                    "Workflow scheduler fire-claim support is unavailable; due schedules may duplicate across workers"
                )
                runtime_context.runtime_operations.increment("scheduler.fire_claim_support_missing")

            async def workflow_scheduler_loop() -> None:
                while True:
                    try:
                        await runtime_context.scheduler.run_due_schedules()
                    except Exception:
                        logger.exception("Workflow scheduler loop failed")
                    await asyncio.sleep(settings.workflow_scheduler_interval_seconds)

            workflow_scheduler_task = asyncio.create_task(workflow_scheduler_loop())
            from app.scheduler.operators import OperatorScheduler
            operator_scheduler = OperatorScheduler(runtime_context)

            async def operator_scheduler_loop() -> None:
                while True:
                    try:
                        await operator_scheduler.run_due()
                    except Exception:
                        logger.exception("Operator scheduler loop failed")
                    await asyncio.sleep(settings.workflow_scheduler_interval_seconds)

            operator_scheduler_task = asyncio.create_task(operator_scheduler_loop())
        if settings.approval_continuation_recovery_enabled:
            from app.services.approval_continuations import ApprovalContinuationRecovery
            continuation_recovery = ApprovalContinuationRecovery(runtime_context)

            async def approval_continuation_loop() -> None:
                while True:
                    try:
                        await continuation_recovery.run_once()
                    except Exception:
                        logger.exception("Approval continuation recovery failed")
                    await asyncio.sleep(settings.approval_continuation_recovery_interval_seconds)

            approval_continuation_task = asyncio.create_task(approval_continuation_loop())
        if settings.main_agent_workflow_monitor_enabled:
            runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
            app.state.api_context = runtime_context
            monitor_service = MainAgentWorkflowMonitorService(runtime_context, settings=settings)

            async def main_agent_monitor_loop() -> None:
                while True:
                    try:
                        result = await monitor_service.run_once()
                        runtime_context.runtime_operations.record_action(
                            "main_agent_monitor.tick",
                            occurred_at=utc_now().isoformat(),
                            finding_count=result.get("finding_count", 0),
                            proposal_count=result.get("proposal_count", 0),
                            approval_request_count=result.get("approval_request_count", 0),
                            steering_request_count=result.get("steering_request_count", 0),
                        )
                    except Exception as exc:
                        runtime_context.runtime_operations.record_action(
                            "main_agent_monitor.tick_failed",
                            occurred_at=utc_now().isoformat(),
                            error=str(exc),
                        )
                        logger.exception("Main-agent workflow monitor loop failed")
                    await asyncio.sleep(settings.main_agent_workflow_monitor_interval_seconds)

            main_agent_monitor_task = asyncio.create_task(main_agent_monitor_loop())
            # A slow catalog must not delay workflow monitoring or active agents.
            model_inventory_task = asyncio.create_task(runtime_context.model_inventory.run(runtime_context))
        if settings.main_agent_workflow_monitor_enabled and settings.main_agent_workflow_review_enabled:
            from app.services.workflow_reviews import WorkflowReviewService
            review_service = WorkflowReviewService(runtime_context)

            async def main_agent_review_loop() -> None:
                while True:
                    try:
                        await review_service.reconcile()
                        await review_service.process_once()
                    except Exception:
                        logger.exception("Main-agent workflow review loop failed")
                    await asyncio.sleep(settings.main_agent_workflow_monitor_interval_seconds)

            main_agent_review_task = asyncio.create_task(main_agent_review_loop())
        if settings.runtime_reconciler_enabled:
            runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
            app.state.api_context = runtime_context

            async def reconcile_loop() -> None:
                while True:
                    try:
                        await runtime_context.runtime_reconciler.reconcile_once()
                    except Exception:
                        logger.exception("Runtime reconciliation loop failed")
                    await asyncio.sleep(settings.runtime_reconciler_interval_seconds)

            reconcile_task = asyncio.create_task(reconcile_loop())
        if settings.connector_health_history_retention_enabled:
            runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
            app.state.api_context = runtime_context
            connector_retention_service = ConnectorRetentionService(runtime_context)

            async def connector_retention_loop() -> None:
                while True:
                    try:
                        await connector_retention_service.run_once(settings)
                    except Exception as exc:
                        logger.warning("Connector retention run failed (%s)", type(exc).__name__)
                    await asyncio.sleep(settings.connector_health_history_retention_interval_seconds)

            connector_retention_task = asyncio.create_task(connector_retention_loop())
        if settings.memory_daily_summary_enabled:
            runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
            app.state.api_context = runtime_context
            summary_service = ConversationDailySummaryService(runtime_context)
            coordinator = DailySummaryScheduleCoordinator(
                timezone_name=settings.memory_daily_summary_timezone,
                target_hour=settings.memory_daily_summary_target_hour,
                target_minute=settings.memory_daily_summary_target_minute,
            )

            async def daily_summary_loop() -> None:
                completed = set()
                lookback = settings.memory_daily_learning_lookback_days if settings.memory_daily_learning_enabled else 1
                while True:
                    interval = settings.memory_daily_summary_interval_seconds
                    try:
                        target_date = coordinator.due_target_date()
                        if target_date is not None:
                            dates = [target_date - timedelta(days=offset) for offset in range(lookback)]
                            completed.intersection_update(dates)
                            for day in dates:
                                if day in completed:
                                    continue
                                result = await summary_service.summarize_day(
                                    target_date=day, timezone_name=settings.memory_daily_summary_timezone,
                                )
                                if result.get("status") == "ok" and not settings.memory_daily_learning_enabled:
                                    completed.add(day)
                                elif result.get("status") == "deferred":
                                    interval = min(interval, 30)
                                    break
                                elif any(result.get(key) for key in (
                                        "workflow_pages_pending", "message_pages_pending", "goal_pages_pending",
                                        "workspace_pages_queued",
                                )):
                                    interval = min(interval, 30)
                        interval = coordinator.next_check_seconds(interval)
                    except Exception:
                        logger.exception("Daily summary scheduling failed")
                    await asyncio.sleep(interval)

            daily_summary_task = asyncio.create_task(daily_summary_loop())
        runtime_context = runtime_context or getattr(app.state, "api_context", None) or get_default_api_context()
        app.state.api_context = runtime_context
        # A Discord credential alone must not start background polling. OneCLI
        # credentials need an owner-scoped agent-token context, which may not be
        # present after a restart. Honor the explicit listener switch so an
        # unavailable integration cannot create a recurring startup warning.
        if settings.discord_gateway_listener_enabled:
            discord_gateway_listener = DiscordGatewayListenerService(runtime_context, settings=settings)
            discord_gateway_listener_task = asyncio.create_task(discord_gateway_listener.run_forever())
        speech_model_task = None
        if local_transcript_preview_available():
            async def load_local_speech_model() -> None:
                try:
                    await asyncio.to_thread(warm_local_transcription_model)
                    logger.info("Local speech model ready.")
                    app.state.piper_standby = PiperStandby()
                    async with asyncio.TaskGroup() as speech:
                        speech.create_task(warm_speech_cues())
                        speech.create_task(asyncio.to_thread(recheck_address_audio))
                        speech.create_task(app.state.piper_standby.maintain())
                except TranscriptionUnavailable:
                    # Voice requests retain their normal retry and error handling.
                    logger.warning("Could not warm the configured local speech model.", exc_info=True)

            speech_model_task = asyncio.create_task(load_local_speech_model())
        try:
            yield
        finally:
            if speech_model_task is not None:
                speech_model_task.cancel()
                await asyncio.gather(speech_model_task, return_exceptions=True)
            if approval_continuation_task is not None:
                approval_continuation_task.cancel()
                try:
                    await approval_continuation_task
                except asyncio.CancelledError:
                    pass
            if workflow_webhook_task is not None:
                workflow_webhook_task.cancel()
                try:
                    await workflow_webhook_task
                except asyncio.CancelledError:
                    pass
            if operator_scheduler_task is not None:
                operator_scheduler_task.cancel()
                try:
                    await operator_scheduler_task
                except asyncio.CancelledError:
                    pass
            if workflow_scheduler_task is not None:
                workflow_scheduler_task.cancel()
                try:
                    await workflow_scheduler_task
                except asyncio.CancelledError:
                    pass
            if execution_wait_task is not None:
                execution_wait_task.cancel()
                try:
                    await execution_wait_task
                except asyncio.CancelledError:
                    pass
            if stale_execution_recovery_task is not None:
                stale_execution_recovery_task.cancel()
                try:
                    await stale_execution_recovery_task
                except asyncio.CancelledError:
                    pass
            if reconcile_task is not None:
                reconcile_task.cancel()
                try:
                    await reconcile_task
                except asyncio.CancelledError:
                    pass
            if connector_retention_task is not None:
                connector_retention_task.cancel()
                try:
                    await connector_retention_task
                except asyncio.CancelledError:
                    pass
            if daily_summary_task is not None:
                daily_summary_task.cancel()
                try:
                    await daily_summary_task
                except asyncio.CancelledError:
                    pass
            if main_agent_review_task is not None:
                main_agent_review_task.cancel()
                try:
                    await main_agent_review_task
                except asyncio.CancelledError:
                    pass
            if model_inventory_task is not None:
                model_inventory_task.cancel()
                try:
                    await model_inventory_task
                except asyncio.CancelledError:
                    pass
            if main_agent_monitor_task is not None:
                main_agent_monitor_task.cancel()
                try:
                    await main_agent_monitor_task
                except asyncio.CancelledError:
                    pass
            if discord_gateway_listener_task is not None:
                discord_gateway_listener_task.cancel()
                try:
                    await discord_gateway_listener_task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(
        title="Agency API",
        description="Backend API for defining and running agents, tools, workflows, schedules, and executions.",
        version="0.1.0",
        docs_url=None if settings.app_env == "production" else "/docs",
        redoc_url=None if settings.app_env == "production" else "/redoc",
        openapi_url=None if settings.app_env == "production" else "/openapi.json",
        swagger_ui_parameters={
            "displayRequestDuration": True,
            "persistAuthorization": True,
        },
        lifespan=lifespan,
    )
    if context is not None:
        app.state.api_context = context

    if settings.app_env == "production":
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.parsed_agency_allowed_hosts)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=settings.agency_cors_allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def require_api_identity(request: Request, call_next):  # noqa: ANN001
        # Tests exercise route behavior with lightweight in-memory contexts. Real
        # development and production deployments fail closed at one shared edge.
        if settings.app_env == "test" or _is_public_http_request(request):
            return await call_next(request)

        runtime_context = context or getattr(request.app.state, "api_context", None) or get_default_api_context()
        try:
            request.state.authenticated_user = await resolve_current_user(request, runtime_context)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):  # noqa: ANN001
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request, exc):  # noqa: ANN001
        logger.exception("Unhandled API exception", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    app.include_router(create_voice_companion_router())
    app.include_router(create_api_router(context))
    return app


def _ensure_expected_optional_modules(expected_modules: list[str]) -> None:
    if not expected_modules:
        return
    errors = validate_expected_optional_modules(expected_modules)
    if errors:
        raise RuntimeError("Optional module expectation check failed: " + "; ".join(errors))
