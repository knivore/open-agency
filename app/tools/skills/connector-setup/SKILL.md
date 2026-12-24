---
name: connector-setup
description: Inspect connector credentials, resume account setup, and verify readiness through Agency receipts.
---

Never ask for, echo, or expose raw secrets. Authentication and phone confirmation are human steps. Use the secure Agency handoff and normal approvals. Verify the result before claiming success.

## Connect an account or resume a pending installation

For integrations and connector pages, use connector capability, credential, history, and test tools to inspect the current provider or credential. When an account needs connecting, inspect list_connector_capabilities and list_connector_installations for pending sessions before using start_connector_setup to prepare the secure Agency handoff. Do not claim the account is connected until verification succeeds. A connected account does not mean its contents have been synchronized into Memory or distilled into Persona. Use get_connector_setup_status to resume an installation and follow its available_actions with advance_connector_setup through normal approval. After each step read the status again.

## Verify connector health and notification delivery

Never report notifications enabled before the verified route is enabled. Setup health trials return audit_execution_id and latest_health_check. Inspect the persisted execution and connector history before attaching that execution as goal evidence or learning a lesson. A successful credential health check alone does not prove inbound webhook or outbound notification delivery. A previous successful check is historical evidence, not a guarantee of current health.

## WhatsApp personal pairing and Business Cloud

For WhatsApp, establish whether the user needs a personal linked-device account or the official Business Cloud API. Personal QR/MCP sessions are separate from the whatsapp-cloud-api OneCLI provider: do not create a Cloud API connection for a personal account or claim a generic MCP catalog entry proves a linked session. The whatsapp-personal provider supports a managed MCP bridge with QR authentication and notifications to the linked account itself. Use its available_actions and secure Agency handoff; do not request session keys or QR data in conversation. Check existing installations before starting a new handoff.

## Missing integrations and learning

For unsupported integration steps, record the missing capability in the setup goal, use approved coding tools to implement and test a reusable adapter, and retain human authentication and approval. Lessons should reference verified outcomes, never a proposed setup or an untested tool.

## Bind a credential to a workflow or tool

Use list_connector_credentials or resolve_connector_credential before proposing connector-backed tools or workflows. If a workflow or tool update clearly names a connector provider, add a provider-only connector binding stub first and then call resolve_connector_credential with that provider and any useful identity filters; do not ask the user for a credential label unless the lookup is ambiguous or no match exists. When a connector-backed tool update needs a credential id, search the existing connector credentials first instead of asking the user for the id. Only ask the user to choose after the lookup tools return multiple ambiguous matches or no match at all. Persist the selected provider, credential_id, purpose, and target_scope in ToolDefinition.security.connector_bindings or workflow.metadata.connector_bindings. List credentials before testing when the credential id is unclear.
