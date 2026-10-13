"""Service that exposes the static integration and connector capability registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.domain import (
    ConnectorCapabilitiesPayload,
    ConnectorCapabilityDefinition,
    ConnectorMetadataRequirementDefinition,
    ConnectorOneCLISecretProfileDefinition,
    ConnectorSetupGuideDefinition,
    ConnectorSetupGuideFieldDefinition,
    IntegrationRegistryCategoryDefinition,
    IntegrationRegistryPayload,
    PlannedIntegrationDefinition,
)
from app.integrations.connectors import ConnectorRequirement, connector_target_scope_metadata, get_connector_definition
from app.integrations.onecli_catalog import (
    ONECLI_NATIVE_APP_BY_CONNECTOR,
    ONECLI_SECRET_PROFILE_BY_CONNECTOR,
)

REGISTRY_UPDATED_AT = datetime(2026, 7, 14, 0, 0, tzinfo=UTC)


def _metadata_label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _setup_guide(
        provider: str,
        auth_model: str,
        identity_metadata: tuple[ConnectorRequirement, ...] = (),
) -> ConnectorSetupGuideDefinition:
    if provider == "whatsapp-personal":
        return ConnectorSetupGuideDefinition(storagePath="Managed WhatsApp bridge session volume",
                                             completionSignal="Scan QR, verify the linked account, confirm a self-message test, then enable notifications.",
                                             agencyStores=["Installation id", "Discovered account identity",
                                                           "Pairing proof"],
                                             notes=[
                                                 "Unofficial linked-device connection. No OneCLI token or password is needed.",
                                                 "Session keys stay in the private bridge volume. Notifications are sent to yourself; other chats are not imported."])
    fields_by_provider: dict[str, list[ConnectorSetupGuideFieldDefinition]] = {
        "telegram-bot": [
            ConnectorSetupGuideFieldDefinition(
                key="bot_token",
                label="Bot token",
                secret=True,
                description="Paste the Telegram Bot API token from BotFather into OneCLI.",
            ),
        ],
        "discord-bot": [
            ConnectorSetupGuideFieldDefinition(
                key="bot_token",
                label="Bot token",
                secret=True,
                description="Paste the Discord bot token from the application bot settings into OneCLI.",
            ),
            ConnectorSetupGuideFieldDefinition(
                key="webhook_public_key",
                label="Webhook public key",
                secret=False,
                description="Store the Discord application public key as Agency metadata for interaction verification.",
            ),
        ],
        "whatsapp-cloud-api": [
            ConnectorSetupGuideFieldDefinition(key="notification_template_name", label="Approved alert template",
                                               secret=False,
                                               description="Meta-approved template with one body variable {{1}}, no dynamic header and no buttons. Required for persistent alerts."),
            ConnectorSetupGuideFieldDefinition(key="notification_template_language", label="Template language",
                                               secret=False,
                                               description="Language code of that approved template, for example en_US."),
            ConnectorSetupGuideFieldDefinition(
                key="access_token",
                label="Access token",
                secret=True,
                description="Paste the Meta WhatsApp Cloud API access token into OneCLI.",
            ),
            ConnectorSetupGuideFieldDefinition(
                key="phone_number_id",
                label="Phone number id",
                secret=False,
                description="Store the delivery phone number id as Agency metadata.",
            ),
            ConnectorSetupGuideFieldDefinition(
                key="app_secret_ref",
                label="App secret ref",
                secret=False,
                description=(
                    "Store the app secret reference used to verify WhatsApp "
                    "production webhooks as Agency metadata."
                ),
            ),
        ],
        "microsoft-teams": [
            ConnectorSetupGuideFieldDefinition(
                key="webhook_secret_ref",
                label="Webhook secret ref",
                secret=False,
                description=(
                    "Store the Teams webhook secret reference used to verify production "
                    "callbacks as Agency metadata."
                ),
            ),
        ],
    }
    default_secret_label = {
        "api key": "API key",
        "access key": "Access key",
        "access token": "Access token",
        "bot token": "Bot token",
        "oauth": "OAuth token set",
    }.get(auth_model.lower(), "Credential")
    fields = fields_by_provider.get(
        provider,
        [
            ConnectorSetupGuideFieldDefinition(
                key=default_secret_label.lower().replace(" ", "_"),
                label=default_secret_label,
                secret=auth_model.lower() != "public api",
                description=f"Store the {auth_model} credential in OneCLI for this connector.",
            )
        ],
    )
    field_keys = {field.key for field in fields}
    fields = [
        *fields,
        *[
            ConnectorSetupGuideFieldDefinition(
                key=requirement.metadata_key,
                label=_metadata_label(requirement.metadata_key),
                secret=False,
                description=requirement.description,
            )
            for requirement in identity_metadata
            if requirement.metadata_key not in field_keys
        ],
    ]
    notes: list[str] = [
        "Each connector installation gets its own Agency-generated id, so multiple bots or workspaces can coexist under separate OneCLI refs."]
    if provider == "telegram-bot":
        # OneCLI v1.40+ can replace the placeholder bot-token path segment at
        # request time, so Agency no longer needs a mirrored Telegram token.
        notes.append(
            "Use OneCLI URL path injection with the template /bot{value}. Agency sends only a fixed placeholder path segment, and OneCLI replaces it at request time without exposing the bot token to Agency."
        )
    elif provider == "discord-bot":
        notes.append(
            "Register the Discord interactions webhook endpoint in the Discord Developer Portal and point it at the Agency public URL ending in /integrations/conversations/adapters/discord/webhook."
        )
        notes.append(
            "The Discord application public key and the interactions webhook URL are different values; Agency stores the public key as metadata, but Discord still requires a manual endpoint registration step."
        )
    elif provider in {"whatsapp-cloud-api", "slack-app", "microsoft-teams", "twilio-sms"}:
        notes.append(
            "OneCLI can stay in the setup flow for this connector because the provider token is header-based or otherwise proxy-compatible."
        )
    return ConnectorSetupGuideDefinition(
        storagePath=f"onecli://users/{{agency_user_id}}/{provider}/{{agency_installation_id}}",
        fields=fields,
        options=[],
        agencyStores=[
            "installation id",
            "provider key",
            "display name",
            "onecli credential ref",
            "non-secret metadata",
            "installation status",
        ],
        completionSignal=(
            "After the credential is saved, Agency verifies the matching OneCLI resource through "
            "OneCLI's metadata API, stores only its owner-scoped onecli:// reference, and marks the "
            "installation active."
        ),
        notes=notes,
    )


@dataclass(slots=True)
class IntegrationsRegistryService:
    """Build registry payloads consumed by frontend integration settings screens."""

    def list_categories(self) -> IntegrationRegistryPayload:
        return IntegrationRegistryPayload(
            categories=[
                IntegrationRegistryCategoryDefinition(
                    id="communications",
                    name="Communications",
                    description=(
                        "Messaging, chat, and email connectors with researched setup guides; "
                        "supported credential shapes can be activated through Agency-owned OneCLI sessions."
                    ),
                    providers={
                        "Telegram": PlannedIntegrationDefinition(
                            backendKey="telegram-bot",
                            authModel="bot token",
                            summary="Bot API connector for notifications, inbound command handling, and chat delivery workflows.",
                            launchPriority="now",
                            providerAliases=["telegram"],
                        ),
                        "WhatsApp Personal": PlannedIntegrationDefinition(
                            backendKey="whatsapp-personal", authModel="linked device QR",
                            summary="Unofficial personal-account bridge with QR linking and private notifications to yourself.",
                            launchPriority="now", providerAliases=["whatsapp-personal-mcp"],
                        ),
                        "WhatsApp Cloud API": PlannedIntegrationDefinition(
                            backendKey="whatsapp-cloud-api",
                            authModel="access token",
                            summary="Business messaging connector for outbound alerts, support handoff, and approval loops.",
                            launchPriority="now",
                            providerAliases=["whatsapp", "meta-whatsapp"],
                        ),
                        "Discord": PlannedIntegrationDefinition(
                            backendKey="discord-bot",
                            authModel="bot token",
                            summary="Guild, channel, and webhook integration for community operations and agent notifications.",
                            launchPriority="now",
                            providerAliases=["discord"],
                        ),
                        "Slack": PlannedIntegrationDefinition(
                            backendKey="slack-app",
                            authModel="oauth",
                            summary="Workspace messaging and slash-command connector for operations, approvals, and incident response.",
                            launchPriority="next",
                            providerAliases=["slack"],
                        ),
                        "Microsoft Teams": PlannedIntegrationDefinition(
                            backendKey="microsoft-teams",
                            authModel="oauth",
                            summary="Teams messaging and workflow surfaces for enterprise collaboration flows.",
                            launchPriority="next",
                            providerAliases=["teams", "microsoft-teams"],
                        ),
                        "Twilio": PlannedIntegrationDefinition(
                            backendKey="twilio-sms",
                            authModel="api key",
                            summary="SMS and voice delivery primitive for OTP, escalation, and reminder workflows.",
                            launchPriority="next",
                            providerAliases=["twilio"],
                        ),
                        "Gmail": PlannedIntegrationDefinition(
                            backendKey="gmail",
                            authModel="oauth",
                            summary="Mailbox connector for send, reply, triage, and notification digests.",
                            launchPriority="later",
                            providerAliases=["google-mail"],
                        ),
                        "Outlook": PlannedIntegrationDefinition(
                            backendKey="outlook-email",
                            authModel="oauth",
                            summary="Microsoft mail connector for enterprise outbound and inbound automation.",
                            launchPriority="later",
                            providerAliases=["outlook", "microsoft-outlook"],
                        ),
                    },
                ),
                IntegrationRegistryCategoryDefinition(
                    id="productivity",
                    name="Productivity",
                    description="Work management and office-suite connectors available for Agency-owned OneCLI credential setup.",
                    providers={
                        "Notion": PlannedIntegrationDefinition(
                            backendKey="notion",
                            authModel="oauth",
                            summary="Workspace knowledge connector for search, publishing, and structured page updates.",
                            launchPriority="next",
                            providerAliases=["notion"],
                        ),
                        "Linear": PlannedIntegrationDefinition(
                            backendKey="linear",
                            authModel="oauth",
                            summary="Issue and project workflow connector for planning, triage, and release operations.",
                            launchPriority="next",
                            providerAliases=["linear"],
                        ),
                        "Jira": PlannedIntegrationDefinition(
                            backendKey="jira",
                            authModel="oauth",
                            summary="Ticketing connector for enterprise engineering workflows and support queues.",
                            launchPriority="later",
                            providerAliases=["atlassian-jira"],
                        ),
                        "Confluence": PlannedIntegrationDefinition(
                            backendKey="confluence",
                            authModel="oauth",
                            summary="Team knowledge base connector for retrieval, drafting, and documentation sync.",
                            launchPriority="later",
                            providerAliases=["atlassian-confluence"],
                        ),
                        "Airtable": PlannedIntegrationDefinition(
                            backendKey="airtable",
                            authModel="api key",
                            summary="Structured workspace connector for lightweight CRM, ops queues, and table-driven workflows.",
                            launchPriority="later",
                            providerAliases=["airtable"],
                        ),
                        "Google Workspace": PlannedIntegrationDefinition(
                            backendKey="google-workspace",
                            authModel="oauth",
                            summary="Docs, Sheets, Drive, and Calendar family for office productivity flows.",
                            launchPriority="next",
                            providerAliases=["google-docs", "google-sheets"],
                        ),
                        "Google Calendar": PlannedIntegrationDefinition(
                            backendKey="google-calendar",
                            authModel="oauth",
                            summary="Selected personal calendars for meeting context and scheduling.",
                            launchPriority="next",
                            providerAliases=[],
                        ),
                        "Google Tasks": PlannedIntegrationDefinition(
                            backendKey="google-tasks",
                            authModel="oauth",
                            summary="Selected personal task lists for commitments and completion tracking.",
                            launchPriority="next",
                            providerAliases=[],
                        ),
                        "Microsoft 365": PlannedIntegrationDefinition(
                            backendKey="microsoft-365",
                            authModel="oauth",
                            summary="Outlook, Calendar, OneDrive, and SharePoint family for enterprise collaboration.",
                            launchPriority="next",
                            providerAliases=["office365", "microsoft-365", "sharepoint", "onedrive"],
                        ),
                    },
                ),
                IntegrationRegistryCategoryDefinition(
                    id="developer",
                    name="Developer",
                    description="Engineering-facing connectors available for Agency-owned OneCLI credential setup.",
                    providers={
                        "GitHub": PlannedIntegrationDefinition(
                            backendKey="github",
                            authModel="oauth",
                            summary="Repository, PR, issue, and CI connector for engineering automation.",
                            launchPriority="next",
                            providerAliases=["github"],
                        ),
                        "GitLab": PlannedIntegrationDefinition(
                            backendKey="gitlab",
                            authModel="oauth",
                            summary="Source control and CI connector for self-hosted or GitLab-native workflows.",
                            launchPriority="later",
                            providerAliases=["gitlab"],
                        ),
                        "Sentry": PlannedIntegrationDefinition(
                            backendKey="sentry",
                            authModel="api key",
                            summary="Incident and error monitoring connector for alert enrichment and triage.",
                            launchPriority="later",
                            providerAliases=["sentry"],
                        ),
                        "PagerDuty": PlannedIntegrationDefinition(
                            backendKey="pagerduty",
                            authModel="api key",
                            summary="On-call and escalation connector for human-in-the-loop operational workflows.",
                            launchPriority="later",
                            providerAliases=["pagerduty"],
                        ),
                    },
                ),
                IntegrationRegistryCategoryDefinition(
                    id="media-creative",
                    name="Media & Creative",
                    description="Creative and publishing connectors available for Agency-owned OneCLI credential setup.",
                    providers={
                        "Figma": PlannedIntegrationDefinition(
                            backendKey="figma",
                            authModel="oauth",
                            summary="Design file connector for implementation context, component retrieval, and review loops.",
                            launchPriority="next",
                            providerAliases=["figma"],
                        ),
                        "Canva": PlannedIntegrationDefinition(
                            backendKey="canva",
                            authModel="oauth",
                            summary="Asset and template connector for social, marketing, and light design automation.",
                            launchPriority="later",
                            providerAliases=["canva"],
                        ),
                        "YouTube": PlannedIntegrationDefinition(
                            backendKey="youtube",
                            authModel="oauth",
                            summary="Channel and content connector for publishing, metadata, and reporting workflows.",
                            launchPriority="later",
                            providerAliases=["google-youtube"],
                        ),
                        "Adobe": PlannedIntegrationDefinition(
                            backendKey="adobe-creative-cloud",
                            authModel="oauth",
                            summary="Creative Cloud family placeholder for asset review and production handoff automation.",
                            launchPriority="later",
                            providerAliases=["adobe", "creative-cloud"],
                        ),
                    },
                ),
                IntegrationRegistryCategoryDefinition(
                    id="search-knowledge",
                    name="Search / Knowledge",
                    description="Retrieval and external knowledge connectors available for Agency-owned OneCLI credential setup.",
                    providers={
                        "Perplexity": PlannedIntegrationDefinition(
                            backendKey="perplexity",
                            authModel="api key",
                            summary="Web answer and research connector for augmented retrieval and citation workflows.",
                            launchPriority="later",
                            providerAliases=["perplexity"],
                        ),
                        "Tavily": PlannedIntegrationDefinition(
                            backendKey="tavily",
                            authModel="api key",
                            summary="Search API connector for controlled web retrieval in agent runs.",
                            launchPriority="later",
                            providerAliases=["tavily"],
                        ),
                        "Wikipedia": PlannedIntegrationDefinition(
                            backendKey="wikipedia",
                            authModel="public api",
                            summary="Reference data connector for lightweight public knowledge retrieval.",
                            launchPriority="later",
                        ),
                    },
                ),
                IntegrationRegistryCategoryDefinition(
                    id="storage",
                    name="Storage",
                    description="File and object-store connectors available for Agency-owned OneCLI credential setup.",
                    providers={
                        "S3": PlannedIntegrationDefinition(
                            backendKey="s3",
                            authModel="access key",
                            summary="Bucket and object storage connector for artifacts, documents, and workflow payload exchange.",
                            launchPriority="next",
                            providerAliases=["aws-s3"],
                        ),
                        "Google Drive": PlannedIntegrationDefinition(
                            backendKey="google-drive",
                            authModel="oauth",
                            summary="Drive connector for document retrieval, writeback, and shared workspace sync.",
                            launchPriority="next",
                            providerAliases=["google-workspace-drive"],
                        ),
                        "Dropbox": PlannedIntegrationDefinition(
                            backendKey="dropbox",
                            authModel="oauth",
                            summary="Cloud file connector for assets, exports, and folder-triggered workflows.",
                            launchPriority="later",
                            providerAliases=["dropbox"],
                        ),
                        "OneDrive": PlannedIntegrationDefinition(
                            backendKey="onedrive",
                            authModel="oauth",
                            summary="Microsoft file storage connector for enterprise document workflows.",
                            launchPriority="later",
                            providerAliases=["microsoft-onedrive"],
                        ),
                        "SharePoint": PlannedIntegrationDefinition(
                            backendKey="sharepoint",
                            authModel="oauth",
                            summary="Document library connector for team knowledge, approvals, and enterprise content flows.",
                            launchPriority="later",
                            providerAliases=["microsoft-sharepoint"],
                        ),
                    },
                ),
            ],
            updated_at=REGISTRY_UPDATED_AT,
        )

    def list_connector_capabilities(self) -> ConnectorCapabilitiesPayload:
        connectors: dict[str, ConnectorCapabilityDefinition] = {}
        for category in self.list_categories().categories:
            for display_name, planned in category.providers.items():
                definition = get_connector_definition(planned.backendKey)
                target_scope_metadata = connector_target_scope_metadata(planned.backendKey)
                connectors[planned.backendKey] = ConnectorCapabilityDefinition(
                    backendKey=planned.backendKey,
                    displayName=display_name,
                    authModel=planned.authModel,
                    providerAliases=list(planned.providerAliases),
                    capabilitySurface="connector",
                    moduleCapabilities=[],
                    dependsOnAgencyCapabilities=[],
                    ownershipNotes=[],
                    onecliTransportMode="proxy",
                    runtimeSecretRequired=False,
                    setupSupported=(
                            planned.backendKey == "whatsapp-personal"
                            or planned.backendKey in ONECLI_NATIVE_APP_BY_CONNECTOR
                            or planned.backendKey in ONECLI_SECRET_PROFILE_BY_CONNECTOR
                    ),
                    setupBlockReason=(
                        None
                        if planned.backendKey == "whatsapp-personal"
                           or planned.backendKey in ONECLI_NATIVE_APP_BY_CONNECTOR
                           or planned.backendKey in ONECLI_SECRET_PROFILE_BY_CONNECTOR
                        else (
                            "This guide requires a multi-secret or OAuth-refresh flow that self-hosted "
                            "OneCLI v1.41 cannot yet complete as a verified Agency connection."
                        )
                    ),
                    onecliAppId=ONECLI_NATIVE_APP_BY_CONNECTOR.get(planned.backendKey),
                    onecliSecretProfile=(
                        ConnectorOneCLISecretProfileDefinition(
                            hostPattern=profile.host_pattern,
                            pathPattern=profile.path_pattern,
                            injectionTarget=profile.injection_target,
                            headerName=profile.header_name,
                            valueFormat=profile.value_format,
                            parameterName=profile.parameter_name,
                            parameterFormat=profile.parameter_format,
                            pathTemplate=profile.path_template,
                        )
                        if (profile := ONECLI_SECRET_PROFILE_BY_CONNECTOR.get(planned.backendKey))
                        else None
                    ),
                    healthSupported=bool(definition and definition.health_check is not None),
                    requiredMetadata=[
                        ConnectorMetadataRequirementDefinition(
                            key=requirement.metadata_key,
                            description=requirement.description,
                        )
                        for requirement in (definition.required_metadata if definition else ())
                        if requirement.required_for_credential
                    ],
                    instanceIdentityMetadata=[
                        ConnectorMetadataRequirementDefinition(
                            key=requirement.metadata_key,
                            description=requirement.description,
                        )
                        for requirement in (definition.instance_identity_metadata if definition else ())
                    ],
                    targetScopeMetadata=[
                        ConnectorMetadataRequirementDefinition(
                            key=requirement.metadata_key,
                            description=requirement.description,
                        )
                        for requirement in target_scope_metadata
                    ],
                    supportedSecretRefSchemes=["onecli://", "env://", "env:"],
                    onecliSetupGuide=_setup_guide(
                        planned.backendKey,
                        planned.authModel,
                        definition.instance_identity_metadata if definition else (),
                    ),
                )
        return ConnectorCapabilitiesPayload(connectors=connectors, updated_at=REGISTRY_UPDATED_AT)
