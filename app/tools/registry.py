"""Runtime dispatch registry for enabled tool definitions."""

from __future__ import annotations

from datetime import datetime
from jsonschema import validate
from typing import Any

from app.domain import ToolDefinition, ToolGroupDescriptor, ToolType
from app.protocols.mcp.registry import MCPClientRegistry
from app.runtime.native.approvals import ApprovalManager
from app.runtime.native.errors import ToolExecutionError
from app.tools.consolidation import normalize_browser_arguments, normalize_desktop_arguments
from app.tools.contracts.builtins import generated_builtin_contracts
from app.tools.contracts.models import ToolContract
from app.tools.contracts.registry import ToolContractRegistry
from .definitions import get_tool_catalog_specs
from .discovery import discover_allowed_python_tool_modules
from .executors import (
    A2ARemoteAgentToolExecutor,
    HttpRequestToolExecutor,
    HumanApprovalToolExecutor,
    McpToolExecutor,
    PythonFunctionToolExecutor,
    ShellCommandToolExecutor,
    SqlQueryToolExecutor,
    ToolExecutionContext,
    WorkflowToolExecutor,
)
from .routing import compact_tool_groups, resolve_tool_groups, tool_catalogue_version


def normalize_tool_arguments(tool: ToolDefinition, arguments: dict[str, Any]) -> dict[str, Any]:
    """Normalize known shorthand before validating the original contract."""
    if not isinstance(arguments, dict) or not isinstance(tool.input_schema, dict):
        return arguments

    properties = tool.input_schema.get("properties")
    if not isinstance(properties, dict):
        return arguments

    normalized = dict(normalize_desktop_arguments(tool.id, normalize_browser_arguments(tool.id, arguments)))
    for name, property_schema in properties.items():
        if not isinstance(property_schema, dict):
            continue
        value = arguments.get(name)
        items_schema = property_schema.get("items")
        field_type = property_schema.get("type")
        is_array = field_type == "array" or (
                isinstance(field_type, list) and "array" in field_type
        )
        is_string_item = isinstance(items_schema, dict) and items_schema.get("type") == "string"
        if is_array and is_string_item and isinstance(value, str):
            normalized[name] = [value]
    return normalized


class ToolRegistry:
    """Validate tool inputs and route executions to the matching executor implementation."""

    def __init__(
            self,
            contracts: list[ToolContract] | ToolContractRegistry | None = None,
            *,
            approval_manager: ApprovalManager | None = None,
            runtime_registry: Any | None = None,
            mcp_registry: MCPClientRegistry | None = None,
            execution_store: Any | None = None,
            tool_repository: Any | None = None,
            api_tool_runtime_executor: Any | None = None,
    ):
        if isinstance(contracts, ToolContractRegistry):
            self.contract_registry = contracts
        else:
            contract_list = list(contracts or [])
            existing_contract_names = {contract.name for contract in contract_list}
            contract_list.extend(generated_builtin_contracts(existing_names=existing_contract_names))
            self.contract_registry = ToolContractRegistry(contract_list)
        app_modules = discover_allowed_python_tool_modules()
        migrated_modules = sorted(
            {
                spec.tool_definition.implementation.module
                for spec in get_tool_catalog_specs().values()
            }
        )
        self.approval_manager = approval_manager
        self.runtime_registry = runtime_registry
        self.mcp_registry = mcp_registry
        self.execution_store = execution_store
        self.tool_repository = tool_repository
        self.api_tool_runtime_executor = api_tool_runtime_executor
        self.default_python_allowlist = ["tests.native_test_tools", *app_modules, *migrated_modules]
        self._executors: dict[ToolType, Any] = {
            ToolType.PYTHON_FUNCTION: PythonFunctionToolExecutor(self.default_python_allowlist),
            ToolType.HTTP_REQUEST: HttpRequestToolExecutor(),
            ToolType.SQL_QUERY: SqlQueryToolExecutor(),
            ToolType.SHELL_COMMAND: ShellCommandToolExecutor(),
            ToolType.MCP_TOOL: McpToolExecutor(),
            ToolType.A2A_REMOTE_AGENT: A2ARemoteAgentToolExecutor(),
            ToolType.WORKFLOW_TOOL: WorkflowToolExecutor(),
            ToolType.HUMAN_APPROVAL: HumanApprovalToolExecutor(),
        }

    def register_executor(self, tool_type: ToolType, executor: Any) -> None:
        self._executors[tool_type] = executor

    def validate_input(self, tool: ToolDefinition, arguments: dict[str, Any]) -> None:
        validate(instance=arguments, schema=tool.input_schema)

    async def list_enabled_tools(self) -> list[ToolDefinition]:
        if self.tool_repository is None:
            return []
        return await self.tool_repository.list()

    async def get_tool_definition(self, tool_id: str) -> ToolDefinition | None:
        if self.tool_repository is None:
            return None
        return await self.tool_repository.get(tool_id)

    def describe_tool_groups(self, tools: list[ToolDefinition]) -> list[ToolGroupDescriptor]:
        """Return router-safe metadata for an already permission-scoped tool set."""
        return compact_tool_groups(tools)

    def resolve_tool_groups(self, tools: list[ToolDefinition], group_ids: list[str]) -> list[ToolDefinition]:
        """Resolve selected groups without bypassing the caller's agent/user allowlist."""
        return resolve_tool_groups(tools, group_ids)

    def tool_catalogue_version(self, tools: list[ToolDefinition]) -> str:
        """Expose the compact-catalogue hash for routing cache invalidation."""
        return tool_catalogue_version(tools)

    async def execute(
            self,
            tool: ToolDefinition,
            arguments: dict[str, Any],
            *,
            execution_id: str,
            workflow_id: str | None = None,
            task_id: str | None = None,
            agent_id: str | None = None,
            tool_call_id: str | None = None,
            connector_binding: dict[str, Any] | None = None,
            actor_user_id: str | None = None,
            generated_grant_metadata: dict[str, Any] | None = None,
            workspace_fingerprint: str | None = None,
            node_id: str | None = None,
            invocation_iteration: int | None = None,
            deadline_at: datetime | None = None,
            task_attempt: int = 1,
    ) -> dict[str, Any]:
        arguments = normalize_tool_arguments(tool, arguments)
        self.validate_input(tool, arguments)
        is_trial = False
        api_context = getattr(self.api_tool_runtime_executor, "context", None)
        if tool.implementation.target.startswith("generated_tools.") or "generated_tool" in tool.tags:
            # All composed chat/workflow calls share this evidence boundary.
            # The low-level Python loader independently checks source bytes.
            from app.services.generated_tool_tools import require_generated_runtime_evidence
            api_context = getattr(self.api_tool_runtime_executor, "context", None)
            if api_context is None:
                raise ToolExecutionError("Generated tool runtime evidence context is unavailable")
            is_trial = await require_generated_runtime_evidence(api_context, tool,
                                                                execution_id=execution_id, workflow_id=workflow_id,
                                                                actor_user_id=actor_user_id)
        if not is_trial:
            grant_metadata = generated_grant_metadata
            grant_tool_ids = None
            if grant_metadata is None and workflow_id is None and agent_id and api_context:
                acting_agent = await api_context.agent_repo.get(agent_id)
                grant_metadata = acting_agent.metadata if acting_agent else {}
                grant_tool_ids = acting_agent.tool_ids if acting_agent else []
            if grant_metadata is not None:
                from app.services.agent_tool_assignments import require_equipped_generated_revision
                require_equipped_generated_revision(tool, grant_metadata, tool_ids=grant_tool_ids)
        executor = self._executors.get(tool.tool_type)
        if executor is None:
            raise ToolExecutionError(f"Unsupported tool type '{tool.tool_type.value}'")
        context = ToolExecutionContext(
            execution_id=execution_id,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_id=agent_id,
            tool_call_id=tool_call_id,
            actor_user_id=actor_user_id,
            runtime_registry=self.runtime_registry,
            approval_manager=self.approval_manager,
            mcp_registry=self.mcp_registry,
            execution_store=self.execution_store,
            api_tool_runtime_executor=self.api_tool_runtime_executor,
            connector_binding=connector_binding,
            node_id=node_id,
            invocation_iteration=invocation_iteration,
            deadline_at=deadline_at,
            task_attempt=task_attempt,
            workspace_fingerprint=workspace_fingerprint,
        )
        if (tool.id == "agency.http.request" and connector_binding
                and connector_binding.get("provider") == "discord-bot"
                and connector_binding.get("purpose") == "workflow_delivery"):
            from app.tools.implementations.discord_delivery import resolve_delivery_identity
            context.discord_identity = await resolve_delivery_identity(context, arguments)
        if getattr(executor, "async_execution", False):
            return await executor.aexecute(tool, arguments, context)
        return executor.execute(tool, arguments, context)
