"""Shared generated-package operations for authorized chat and workflow callers.

Assignment, user identity and approval checks belong to the calling harness.
This handler never grants a tool to an agent or claims code was runtime-tested.
"""
import re

from app.services.generated_tool_workspace import GeneratedToolWorkspaceService

GENERATED_WORKSPACE_TOOL_IDS = frozenset({
    "agency.tool.workspace.list", "agency.tool.workspace.scaffold", "agency.tool.workspace.publish",
    "agency.tool.workspace.test", "agency.tool.workspace.verify",
})


async def run_generated_workspace_tool(context, *, tool, arguments, owner_user_id=None, parent_execution_id=None,
                                       expected_fingerprint=None):
    # Validate at the shared boundary so chat and workflow callers cannot drift
    # on accepted arguments; authorization remains the caller's responsibility.
    context.tool_service.tool_registry.validate_input(tool, arguments)
    if parent_execution_id:
        from app.services.workflow_proposals import execution_can_propose
        if not await execution_can_propose(context, parent_execution_id, owner_user_id):
            return {"status": "blocked",
                    "error": "An active owned source execution and runnable source goal are required for generated workspace operations."}
    service = GeneratedToolWorkspaceService(context)
    if tool.id == "agency.tool.workspace.verify":
        return await inspect_generated_tool_verification(context, arguments, owner_user_id=owner_user_id)
    if tool.id == "agency.tool.workspace.test":
        return await test_generated_tool(context, arguments, owner_user_id=owner_user_id,
                                         parent_execution_id=parent_execution_id,
                                         expected_fingerprint=expected_fingerprint)
    if tool.id == "agency.tool.workspace.list":
        if arguments.get("include_details"):
            package = await service.inspect_package(arguments["package_id"])
            return {"status": "ok", "package": package, "code_executed": False, "runtime_tests_verified": False}
        result = await service.list_packages_with_registry()
        package_id = arguments.get("package_id")
        if package_id:
            result["packages"] = [item for item in result.get("packages", []) if
                                  str(item.get("package_id") or "") == package_id]
            result["count"] = len(result["packages"])
        return {"status": "ok", **result}
    if tool.id == "agency.tool.workspace.scaffold":
        return {"status": "ok", "package": service.scaffold_package(**arguments), "code_executed": False}
    if tool.id == "agency.tool.workspace.publish":
        published = await service.publish_tool(expected_fingerprint=expected_fingerprint, **arguments)
        return {"status": "ok", "tool": published.model_dump(mode="json"), "code_executed": False,
                "runtime_tests_verified": False}
    raise ValueError("Unsupported generated workspace tool")


async def test_generated_tool(context, arguments, *, owner_user_id, parent_execution_id=None, expected_fingerprint=None):
    """Retain case-specific runtime evidence without claiming general correctness."""
    from app.core.time import utc_now
    from app.domain import ToolType
    from app.domain.goals import GoalStatus, TERMINAL_GOAL_STATUSES
    from app.tools.service import ToolTestFailure
    target = await context.tool_repo.get(arguments["tool_id"])
    if not owner_user_id or await context.user_repo.get(owner_user_id) is None:
        return {"status": "blocked", "error": "A valid owner is required"}
    goal = await context.goal_repo.get(arguments["goal_id"])
    if goal is None or goal.owner_actor != owner_user_id:
        return {"status": "not_found", "error": "Owned test goal not found"}
    if goal.status in TERMINAL_GOAL_STATUSES or goal.status == GoalStatus.PAUSED:
        return {"status": "blocked", "error": "Test goal no longer permits work"}
    if target is None or target.tool_type != ToolType.PYTHON_FUNCTION or not target.implementation.target.startswith(
            "generated_tools."):
        return {"status": "blocked", "error": "Select a registered generated Python tool"}
    if expected_fingerprint is not None and not _matches_workspace_revision(target, expected_fingerprint):
        return {"status": "blocked", "error": WORKSPACE_REVISION_CHANGED}
    validation = context.tool_service.validate_definition(target)
    if not validation.valid:
        return {"status": "blocked", "error": "Tool definition validation failed"}
    import asyncio
    from uuid import uuid4
    batch_id = str(uuid4())
    contract_fingerprint = generated_tool_contract_fingerprint(target)
    deadline = asyncio.get_running_loop().time() + arguments.get("max_runtime_seconds", 30)
    results = []
    for index, case in enumerate(arguments["cases"]):
        current_goal = await context.goal_repo.get(goal.id)
        if current_goal is None or current_goal.owner_actor != owner_user_id or current_goal.status in TERMINAL_GOAL_STATUSES or current_goal.status == GoalStatus.PAUSED:
            break
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        try:
            generated_case = {"index": index, "expected_output": case["expected_output"], "batch_id": batch_id,
                              "contract_fingerprint": contract_fingerprint}
            trial = await context.tool_service.test_tool(
                target, case["input"], actor_user_id=owner_user_id, goal_id=goal.id,
                parent_execution_id=parent_execution_id, max_runtime_seconds=remaining, generated_case=generated_case,
            )
            verdict = trial["case_verdict"]
            results.append({"index": index, "execution_id": trial["execution_id"], "passed": verdict["passed"],
                            "output_schema_valid": verdict["output_schema_valid"]})
        except ToolTestFailure as exc:
            results.append({"index": index, "execution_id": exc.execution_id, "passed": False,
                            "cancelled": exc.cancelled,
                            "error": "Runtime test failed; inspect the owned test execution"})
            break
    passed = len(results) == len(arguments["cases"]) and all(item["passed"] for item in results)
    # A passing individual case cannot stand in for a failed or interrupted
    # batch. Retain the complete batch assertion on each owned test execution;
    # inspection cross-checks all members rather than trusting a single flag.
    batch = {"id": batch_id, "passed": passed, "requested_cases_count": len(arguments["cases"]),
             "execution_ids": [item["execution_id"] for item in results],
             "contract_fingerprint": contract_fingerprint}
    for item in results:
        run = await context.execution_store.get_execution(item["execution_id"])
        if run is not None:
            run.metadata["generated_test_batch"] = batch
            await context.execution_store.update_execution(run)
    evidence = {"tested_at": utc_now().isoformat(), "owner_actor": owner_user_id, "goal_id": goal.id,
                "execution_ids": [item["execution_id"] for item in results], "cases_count": len(results),
                "passed": passed,
                "verification_scope": "Supplied cases and output schema only", "batch_id": batch_id,
                "contract_fingerprint": contract_fingerprint}
    evidence["source_validation"] = target.framework_hints.metadata.get("generated_tool", {}).get("source_validation")
    # Evidence stays in owned execution records; writing a fetched ToolDefinition
    # back here could overwrite a concurrently republished source revision.
    return {"status": "passed" if passed else "failed", "tool_id": target.id, "results": results,
            "runtime_tests_verified": passed, "registry_evidence_updated": False, "evidence": evidence}


def generated_tool_contract_fingerprint(tool):
    """Bind runtime assertions to source bytes and execution-relevant contract."""
    import hashlib
    import json
    source = (tool.framework_hints.metadata or {}).get("generated_tool", {}).get("source_validation") or {}
    contract = {"tool_id": tool.id, "tool_type": tool.tool_type.value,
                "implementation": tool.implementation.model_dump(mode="json"),
                "input_schema": tool.input_schema, "output_schema": tool.output_schema,
                "security": tool.security.model_dump(mode="json"),
                "source_files": sorted(source.get("files") or [], key=lambda item: item.get("file", ""))}
    return hashlib.sha256(json.dumps(contract, sort_keys=True, allow_nan=False).encode()).hexdigest()


def generated_source_snapshot_current(tool):
    """Read registered hashes without importing or executing package code."""
    import hashlib
    from pathlib import Path
    from app.tools.generated_python import generated_tools_root
    generated = (tool.framework_hints.metadata or {}).get("generated_tool") or {}
    validation = generated.get("source_validation") or {}
    files = validation.get("files")
    package_id = generated.get("package_id")
    if validation.get("status") != "static_checks_passed" or not isinstance(files, list) or not files:
        return False
    if not isinstance(package_id, str) or not package_id.isidentifier():
        return False
    prefix = "generated_tools." + package_id
    if generated.get("module_name") != tool.implementation.target or not tool.implementation.target.startswith(
            prefix + "."):
        return False
    root = generated_tools_root().resolve()
    package = (root / package_id).resolve()
    if not package.is_relative_to(root) or not package.is_dir():
        return False
    names = set()
    try:
        for item in files:
            name = item.get("file")
            if not isinstance(name, str) or Path(name).name != name or not name.endswith(".py") or name in names:
                return False
            names.add(name)
            path = (package / name).resolve()
            if not path.is_relative_to(package) or not path.is_file() or hashlib.sha256(
                    path.read_bytes()).hexdigest() != item.get("sha256"):
                return False
        return {path.name for path in package.glob("*.py")} == names
    except (OSError, AttributeError, TypeError):
        return False


async def inspect_generated_tool_verification(context, arguments, *, owner_user_id):
    """Shared read-only evidence inspection, never an execution or tool grant.

    Read only the caller's test goal and its execution IDs. Do not expose case
    input/output or count another owner's passing tests as the caller's proof.
    Old per-case records remain historical, but cannot prove a complete batch.
    """
    from app.domain import ExecutionStatus, ToolType
    if not owner_user_id or await context.user_repo.get(owner_user_id) is None:
        return {"status": "blocked", "error": "A valid owner is required"}
    if "candidate_name" in arguments:
        return await _inspect_named_candidate(context, arguments, owner_user_id=owner_user_id)
    goal = await context.goal_repo.get(arguments["goal_id"])
    if goal is None or goal.owner_actor != owner_user_id:
        return {"status": "not_found", "error": "Owned test goal not found"}
    tool = await context.tool_repo.get(arguments["tool_id"])
    if tool is None or tool.tool_type != ToolType.PYTHON_FUNCTION or not tool.implementation.target.startswith(
            "generated_tools."):
        return {"status": "not_found", "error": "Registered generated Python tool not found"}
    fingerprint = generated_tool_contract_fingerprint(tool)
    source_current = generated_source_snapshot_current(tool)
    runs = []
    for execution_id in goal.execution_ids:
        run = await context.execution_store.get_execution(execution_id)
        if (run is not None and run.created_by == owner_user_id and run.goal_id == goal.id
                and run.metadata.get("mode") == "tool_test" and run.metadata.get("tool_id") == tool.id):
            runs.append(run)
    runs.sort(key=lambda run: run.started_at.isoformat() if run.started_at else "")
    candidates = [run for run in runs if isinstance(run.metadata.get("generated_test_batch"), dict)
                  and run.metadata["generated_test_batch"].get("contract_fingerprint") == fingerprint]
    latest = candidates[-1] if candidates else None
    batch = latest.metadata["generated_test_batch"] if latest else None
    members = {run.id: run for run in runs}
    verified = bool(source_current and batch and batch.get("passed") is True
                    and isinstance(batch.get("execution_ids"), list)
                    and all(isinstance(item, str) and item for item in batch["execution_ids"])
                    and type(batch.get("requested_cases_count")) is int and 1 <= batch["requested_cases_count"] <= 20
                    and len(batch["execution_ids"]) == batch.get("requested_cases_count")
                    and len(set(batch["execution_ids"])) == len(batch["execution_ids"]) and len(
        batch["execution_ids"]) > 0)
    indices = set()
    if verified:
        for execution_id in batch["execution_ids"]:
            run = members.get(execution_id)
            case = (run.metadata.get("generated_test_case") or {}) if run else {}
            if (run is None or run.status != ExecutionStatus.COMPLETED
                    or run.metadata.get("generated_test_batch") != batch
                    or case.get("passed") is not True or case.get("output_schema_valid") is not True
                    or case.get("contract_fingerprint") != fingerprint or case.get("batch_id") != batch.get("id")
                    or type(case.get("index")) is not int):
                verified = False
                break
            indices.add(case.get("index"))
        verified = verified and indices == set(range(batch["requested_cases_count"]))
    return {"status": "ok", "tool_id": tool.id, "goal_id": goal.id,
            "contract_fingerprint": fingerprint, "source_snapshot_current": source_current,
            "runtime_tests_verified": verified, "latest_matching_batch": batch,
            "historical_test_execution_count": len(runs), "code_executed": False,
            "verification_scope": "Complete supplied case batch and output schema for current source/contract only; not general correctness, safety or permission"}


async def _inspect_named_candidate(context, arguments, *, owner_user_id):
    """Resolve spoken names using only goals that contain this owner's evidence."""
    from app.domain import ToolType

    def name_key(value):
        return " ".join(re.findall(r"[^\W_]+", value.casefold()))

    if "goal_id" in arguments:
        goal = await context.goal_repo.get(arguments["goal_id"])
        if goal is None or goal.owner_actor != owner_user_id:
            return {"status": "not_found", "error": "Owned test goal not found"}
        goals = [goal]
    else:
        goals = [goal for goal in await context.goal_repo.list() if goal.owner_actor == owner_user_id]

    key = name_key(arguments["candidate_name"])
    exact = set()
    prefixes = set()
    if key:
        for tool in await context.tool_repo.list():
            if tool.tool_type != ToolType.PYTHON_FUNCTION or not tool.implementation.target.startswith("generated_tools."):
                continue
            names = {name_key(label) for label in (tool.id, tool.id.removeprefix("generated."),
                                                   tool.name, tool.display_name or "") if label}
            if key in names:
                exact.add(tool.id)
            elif len(key) >= 3 and any(name.startswith(f"{key} ") for name in names):
                prefixes.add(tool.id)
    tool_ids = exact | prefixes
    choices = []
    if tool_ids:
        for goal in goals:
            found = set()
            for execution_id in goal.execution_ids:
                run = await context.execution_store.get_execution(execution_id)
                tool_id = run.metadata.get("tool_id") if run is not None else None
                if (run is not None and run.created_by == owner_user_id and run.goal_id == goal.id
                        and run.metadata.get("mode") == "tool_test"
                        and isinstance(tool_id, str) and tool_id in tool_ids):
                    found.add(tool_id)
            choices.extend({"tool_id": tool_id, "goal_id": goal.id, "goal_objective": goal.objective}
                           for tool_id in sorted(found))
    exact_choices = [choice for choice in choices if choice["tool_id"] in exact]
    choices = exact_choices or choices
    if not choices:
        return {"status": "not_found", "error": "No owned test evidence matches that candidate name"}
    if len(choices) > 1:
        return {"status": "ambiguous", "error": "Select the test goal or give the exact tool and goal IDs",
                "matches": choices[:8], "total_matches": len(choices)}
    choice = choices[0]
    return await inspect_generated_tool_verification(
        context, {"tool_id": choice["tool_id"], "goal_id": choice["goal_id"]}, owner_user_id=owner_user_id,
    )


async def require_generated_runtime_evidence(context, tool, *, execution_id, workflow_id, actor_user_id):
    """Recheck current owned evidence at shared dispatch, without granting tools.

    Case trials must be able to execute before they have passing evidence. Only
    a persisted, running ToolService trial for this exact tool/source gets that
    exception; an argument or an execution-ID prefix is not a test grant.
    """
    from app.domain import ExecutionStatus
    from app.runtime.native.errors import ToolExecutionError
    fingerprint = generated_tool_contract_fingerprint(tool)
    registered = await context.tool_repo.get(tool.id)
    if (registered is None
            or generated_tool_contract_fingerprint(registered) != fingerprint):
        raise ToolExecutionError(
            "Generated tool differs from its registered contract; refresh, test and review the current definition")
    run = await context.execution_store.get_execution(execution_id)
    if run is not None and run.metadata.get("mode") == "tool_test":
        if (workflow_id is not None or run.workflow_id is not None
                or run.status != ExecutionStatus.RUNNING or not actor_user_id or run.created_by != actor_user_id
                or run.metadata.get("tool_id") != tool.id
                or run.metadata.get("generated_source") != (tool.framework_hints.metadata or {}).get("generated_tool",
                                                                                                     {}).get(
                    "source_validation")):
            raise ToolExecutionError("Generated tool test source or owner is no longer valid")
        # ToolService owns the continuous child/parent/goal Stop checks.
        return True

    owner = actor_user_id
    if workflow_id is not None:
        if (run is None or run.workflow_id != workflow_id or not run.created_by
                or actor_user_id is not None and actor_user_id != run.created_by):
            raise ToolExecutionError(
                "Generated tool requires a matching owned source execution; actor hints cannot replace its owner")
        owner = run.created_by
        from app.services.workflow_proposals import execution_can_propose
        if not await execution_can_propose(context, execution_id, owner):
            raise ToolExecutionError("Generated tool source execution or goal no longer permits work")
    if not owner or await context.user_repo.get(owner) is None:
        raise ToolExecutionError("Generated tool runtime requires a valid owner")
    # Evidence remains in owned goal/execution records rather than a mutable
    # registry flag that could overwrite a concurrently published revision.
    # Reuse the complete-batch verifier so publication and old grants cannot
    # turn historical assertions into evidence for new code.
    for goal in await context.goal_repo.list():
        if goal.owner_actor != owner:
            continue
        checked = await inspect_generated_tool_verification(context,
                                                            {"tool_id": tool.id, "goal_id": goal.id},
                                                            owner_user_id=owner)
        if (checked.get("runtime_tests_verified") is True
                and checked.get("contract_fingerprint") == fingerprint):
            return False
    raise ToolExecutionError(
        "Generated tool lacks current owned passing batch evidence; run approved case tests and inspect verification before use")


GENERATED_APPROVAL_FINGERPRINT = "generated_tool_contract_fingerprint"
WORKSPACE_APPROVAL_FINGERPRINT = "workspace_target_fingerprint"
WORKSPACE_REVIEW_TOOL_IDS = frozenset({"agency.tool.workspace.publish", "agency.tool.workspace.test"})
WORKSPACE_REVISION_CHANGED = "Generated package source or contract changed; request fresh review"


def _matches_workspace_revision(tool, fingerprint):
    return generated_tool_contract_fingerprint(tool) == fingerprint and generated_source_snapshot_current(tool)


async def generated_workspace_review_metadata(context, tool_id, arguments):
    from app.runtime.native.errors import ToolExecutionError

    if tool_id == "agency.tool.workspace.publish":
        target = GeneratedToolWorkspaceService(context).prepare_tool_definition(**arguments)
    elif tool_id == "agency.tool.workspace.test":
        target = await context.tool_repo.get(arguments["tool_id"])
        if target is None or not generated_source_snapshot_current(target):
            raise ToolExecutionError("Select a registered generated tool with current source files")
    else:
        return {}
    return {WORKSPACE_APPROVAL_FINGERPRINT: generated_tool_contract_fingerprint(target)}


async def require_reviewed_generated_workspace(context, tool_id, arguments, metadata):
    from app.runtime.native.errors import ToolExecutionError

    try:
        current = await generated_workspace_review_metadata(context, tool_id, arguments)
    except (ToolExecutionError, ValueError, OSError, SyntaxError) as exc:
        raise ToolExecutionError(WORKSPACE_REVISION_CHANGED) from exc
    if current and current[WORKSPACE_APPROVAL_FINGERPRINT] != metadata.get(WORKSPACE_APPROVAL_FINGERPRINT):
        raise ToolExecutionError(WORKSPACE_REVISION_CHANGED)


def generated_tool_approval_metadata(tool):
    """Persist only a digest, never package source or case data, in reviews."""
    if tool.implementation.target.startswith("generated_tools.") or "generated_tool" in tool.tags:
        return {GENERATED_APPROVAL_FINGERPRINT: generated_tool_contract_fingerprint(tool)}
    return {}


def require_reviewed_generated_tool(tool, approval_metadata):
    """A tool ID and passing tests cannot substitute for the reviewed revision."""
    from app.runtime.native.errors import ToolExecutionError
    reviewed = (approval_metadata or {}).get(GENERATED_APPROVAL_FINGERPRINT)
    current = generated_tool_approval_metadata(tool).get(GENERATED_APPROVAL_FINGERPRINT)
    # Also reject replacing a previously generated target with an ordinary one.
    if reviewed is not None or current is not None:
        if not isinstance(reviewed, str) or reviewed != current:
            raise ToolExecutionError("Generated tool no longer matches its reviewed revision; request a fresh approval")
