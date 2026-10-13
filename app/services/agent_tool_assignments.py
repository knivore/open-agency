"""Construct an additive tool patch without asking a model to copy existing grants."""


def expand_tool_additions(current_tool_ids, patch):
    if "add_tool_ids" not in patch:
        return dict(patch)
    if "tool_ids" in patch:
        raise ValueError("Use add_tool_ids or tool_ids, not both")
    additions = patch["add_tool_ids"]
    if not isinstance(additions, list) or not all(isinstance(item, str) and item.strip() for item in additions):
        raise ValueError("add_tool_ids must be a list of non-empty tool IDs")
    result = {key: value for key, value in patch.items() if key != "add_tool_ids"}
    # Preserve order and existing grants; duplicate additions are idempotent.
    result["tool_ids"] = list(dict.fromkeys([*current_tool_ids, *additions]))
    return result


async def validate_added_tools(tool_repo, current_tool_ids, proposed_tool_ids, *, context=None, owner_user_id=None,
                               test_goal_id=None):
    """Validate new grants only; legacy grants remain editable/removable.

    Repeat at approval because a tool can be removed while the user reviews the
    proposal. Registry existence is not a runtime test or a permission grant.
    """
    existing = set(current_tool_ids)
    missing = []
    for tool_id in dict.fromkeys(proposed_tool_ids):
        if tool_id in existing:
            continue
        tool = await tool_repo.get(tool_id)
        if tool is None:
            missing.append(tool_id)
            continue
        if tool.implementation.target.startswith("generated_tools."):
            # Registration permits reviewed testing, not automatic adoption.
            # Repeat against current bytes/contract at proposal and approval.
            if context is None or not owner_user_id or not test_goal_id:
                raise ValueError(
                    "new generated tool grants require tool_test_goal_id with owned passing batch evidence; test and inspect the tool first")
            from app.services.generated_tool_tools import inspect_generated_tool_verification
            verification = await inspect_generated_tool_verification(context,
                                                                     {"tool_id": tool_id, "goal_id": test_goal_id},
                                                                     owner_user_id=owner_user_id)
            from app.services.generated_tool_tools import generated_tool_contract_fingerprint
            if (verification.get("runtime_tests_verified") is not True
                    or verification.get("contract_fingerprint") != generated_tool_contract_fingerprint(tool)):
                raise ValueError(
                    "generated tool " + tool_id + " lacks current owned passing batch evidence; run approved case tests and inspect verification before equipping it")
    if missing:
        raise ValueError("new tool IDs are not registered: " + ", ".join(missing))


async def validate_workflow_generated_grants(context, current, proposed, *, owner_user_id, test_goal_id=None,
                                             reviewed=False):
    """Apply the same adoption gate to each workflow task/agent recipient.

    Moving an existing workflow tool to a new agent is a new grant. Inline
    definition changes are also reviewed against the tested registry contract.
    Ordinary tools and unchanged legacy grants retain their existing behavior.
    """
    from app.services.generated_tool_tools import generated_tool_contract_fingerprint
    additions = set()
    for field in ("agent_definitions", "task_definitions"):
        before = {item.id: item for item in getattr(current, field)} if current else {}
        for recipient in getattr(proposed, field):
            previous = before.get(recipient.id)
            additions.update(set(recipient.tool_ids) - set(previous.tool_ids if previous else []))
    before_nodes = {node.id: node for node in current.nodes} if current else {}
    for node in proposed.nodes:
        previous = before_nodes.get(node.id)
        if node.tool_id and (previous is None or previous.tool_id != node.tool_id):
            additions.add(node.tool_id)
    before_definitions = {tool.id: tool for tool in current.tool_definitions} if current else {}
    inline = {tool.id: tool for tool in proposed.tool_definitions}
    assigned = {tool_id for item in [*proposed.agent_definitions, *proposed.task_definitions] for tool_id in
                item.tool_ids}
    assigned.update(node.tool_id for node in proposed.nodes if node.tool_id)
    for tool_id in assigned:
        tool = inline.get(tool_id)
        before = before_definitions.get(tool_id)
        if test_goal_id and tool is not None and tool.implementation.target.startswith("generated_tools."):
            additions.add(tool_id)
        if tool and (
                before is None or generated_tool_contract_fingerprint(before) != generated_tool_contract_fingerprint(
                tool)):
            registered = await context.tool_repo.get(tool_id)
            # An inline replacement must not escape review by changing a
            # generated implementation target to an ordinary tool target.
            if any(candidate and candidate.implementation.target.startswith("generated_tools.")
                   for candidate in (tool, before, registered)):
                additions.add(tool_id)
    generated = []
    for tool_id in sorted(additions):
        registered = await context.tool_repo.get(tool_id)
        definition = inline.get(tool_id) or registered
        if definition is None or not (definition.implementation.target.startswith("generated_tools.")
                                      or registered is not None and registered.implementation.target.startswith(
                    "generated_tools.")):
            continue
        if registered is None:
            raise ValueError("Generated workflow tools must be registered and case-tested before equipping")
        if generated_tool_contract_fingerprint(definition) != generated_tool_contract_fingerprint(registered):
            raise ValueError(
                "Generated workflow tool differs from its registered contract; publish and test that contract first")
        generated.append(tool_id)
    await validate_added_tools(context.tool_repo, [], generated, context=context,
                               owner_user_id=owner_user_id, test_goal_id=test_goal_id)
    for field in ("agent_definitions", "task_definitions"):
        before = {item.id: item for item in getattr(current, field)} if current else {}
        recipients = []
        for recipient in getattr(proposed, field):
            if reviewed:
                await validate_reviewed_generated_grants(context, recipient, current=before.get(recipient.id),
                                                         owner_user_id=owner_user_id, test_goal_id=test_goal_id)
                recipients.append(recipient)
            else:
                pinned = await prepare_generated_grants(context, before.get(recipient.id), recipient,
                                                        owner_user_id=owner_user_id, test_goal_id=test_goal_id)
                previous_pins = ((before.get(recipient.id).metadata or {}).get(GENERATED_GRANTS) or {}) if before.get(
                    recipient.id) else {}
                generated.extend(
                    tool_id for tool_id, fingerprint in (pinned.metadata.get(GENERATED_GRANTS) or {}).items()
                    if previous_pins.get(tool_id) != fingerprint)
                recipients.append(pinned)
        setattr(proposed, field, recipients)
    # Direct tool nodes are independent recipients, not grants to an agent.
    before_nodes = {node.id: node for node in current.nodes} if current else {}
    nodes = []
    from types import SimpleNamespace
    for node in proposed.nodes:
        if not node.tool_id:
            nodes.append(node)
            continue
        recipient = SimpleNamespace(tool_ids=[node.tool_id], metadata=node.metadata)
        if reviewed:
            old = before_nodes.get(node.id)
            old_recipient = SimpleNamespace(tool_ids=[old.tool_id] if old and old.tool_id else [],
                                            metadata=old.metadata) if old else None
            await validate_reviewed_generated_grants(context, recipient, current=old_recipient,
                                                     owner_user_id=owner_user_id, test_goal_id=test_goal_id)
            nodes.append(node)
        else:
            old = before_nodes.get(node.id)
            old_recipient = SimpleNamespace(tool_ids=[old.tool_id] if old and old.tool_id else [],
                                            metadata=old.metadata) if old else None
            # Reuse recipient normalization without inventing a persistent agent.
            from app.domain import AgentDefinition
            proxy = AgentDefinition(id=node.id, name=node.name, tool_ids=[node.tool_id], metadata=node.metadata)
            pinned = await prepare_generated_grants(context, old_recipient, proxy,
                                                    owner_user_id=owner_user_id, test_goal_id=test_goal_id)
            nodes.append(node.model_copy(update={"metadata": pinned.metadata}))
    proposed.nodes = nodes
    return sorted(set(generated))


GENERATED_GRANTS = "generated_tool_grants"


async def prepare_generated_grants(context, current, proposed, *, owner_user_id, test_goal_id=None):
    """Server-managed revision pins; arbitrary metadata cannot mint a grant.

    Preserve existing pins on unrelated edits. A supplied test goal explicitly
    requests reviewed adoption/refresh of current registered generated tools.
    Legacy unpinned grants can be removed or edited but cannot execute as pins.
    """
    from app.services.generated_tool_tools import generated_tool_contract_fingerprint
    old_pins = (current.metadata or {}).get(GENERATED_GRANTS, {}) if current else {}
    old_pins = old_pins if isinstance(old_pins, dict) else {}
    old_ids = set(current.tool_ids) if current else set()
    pins = {}
    for tool_id in proposed.tool_ids:
        registered = await context.tool_repo.get(tool_id)
        is_generated = registered is not None and registered.implementation.target.startswith("generated_tools.")
        if is_generated and (tool_id not in old_ids or test_goal_id):
            await validate_added_tools(context.tool_repo, [], [tool_id], context=context,
                                       owner_user_id=owner_user_id, test_goal_id=test_goal_id)
            pins[tool_id] = generated_tool_contract_fingerprint(registered)
        elif tool_id in old_pins:
            pins[tool_id] = old_pins[tool_id]
    metadata = {key: value for key, value in proposed.metadata.items() if key != GENERATED_GRANTS}
    if pins:
        metadata[GENERATED_GRANTS] = pins
    return proposed.model_copy(update={"metadata": metadata})


async def validate_reviewed_generated_grants(context, recipient, *, current=None, owner_user_id=None,
                                             test_goal_id=None):
    """Repeat at acceptance/application without silently refreshing a review."""
    from app.services.generated_tool_tools import generated_tool_contract_fingerprint
    pins = recipient.metadata.get(GENERATED_GRANTS) or {}
    old_pins = (current.metadata.get(GENERATED_GRANTS) or {}) if current else {}
    for tool_id in recipient.tool_ids:
        if tool_id not in pins:
            registered = await context.tool_repo.get(tool_id)
            if (registered is not None and registered.implementation.target.startswith("generated_tools.")
                    and (current is None or tool_id not in current.tool_ids or test_goal_id)):
                raise ValueError(
                    "New or refreshed generated grants require a reviewed equipped revision; request a fresh assignment proposal")
            continue
        registered = await context.tool_repo.get(tool_id)
        if registered is None or generated_tool_contract_fingerprint(registered) != pins[tool_id]:
            raise ValueError(
                "Generated tool no longer matches its reviewed equipped revision; test and request a fresh assignment review")
        if old_pins.get(tool_id) != pins[tool_id]:
            await validate_added_tools(context.tool_repo, [], [tool_id], context=context,
                                       owner_user_id=owner_user_id, test_goal_id=test_goal_id)


def require_equipped_generated_revision(tool, metadata, *, tool_ids=None):
    from app.runtime.native.errors import ToolExecutionError
    from app.services.generated_tool_tools import generated_tool_contract_fingerprint
    pins = (metadata or {}).get(GENERATED_GRANTS) or {}
    generated = tool.implementation.target.startswith("generated_tools.") or "generated_tool" in tool.tags
    if generated or tool.id in pins:
        if (tool_ids is not None and tool.id not in tool_ids
                or pins.get(tool.id) != generated_tool_contract_fingerprint(tool)):
            raise ToolExecutionError(
                "Generated tool does not match its equipped revision; test and request a reviewed assignment refresh")
