# Personal second brain: connection readiness

Agency's Memory stores source knowledge; Persona Factory extracts reviewed style, preferences, judgment, and workflows.
Connecting an account does not automatically import its contents or publish a Persona.

## Personal connections

| Source            | Connection setup                                                               | Memory ingestion                                                        |
|-------------------|--------------------------------------------------------------------------------|-------------------------------------------------------------------------|
| Notion            | Existing OneCLI OAuth setup; share only selected pages                         | Continuous ingestion not implemented by this change                     |
| GitHub            | Existing OneCLI OAuth setup; select repositories                               | Continuous ingestion not implemented by this change                     |
| Google Drive      | Dedicated `google-drive` OneCLI connection                                     | Continuous ingestion not implemented by this change                     |
| Google Calendar   | Dedicated `google-calendar` OneCLI connection                                  | Continuous ingestion not implemented by this change                     |
| Google Tasks      | Dedicated `google-tasks` OneCLI connection                                     | Continuous ingestion not implemented by this change                     |
| Outlook           | Installed self-hosted OneCLI catalog marks Outlook Mail cloud-only/unavailable | Needs a supported OAuth and refresh-token path before mailbox ingestion |
| Telegram          | Bot credential setup and incoming/outgoing adapter                             | Historical personal chats require a separate import                     |
| Personal WhatsApp | No personal inbox connector; existing adapter is Business Cloud API            | Selected exports require a separate import                              |

Calendar and Tasks provider IDs were checked against the installed OneCLI app catalog on 2026-09-27. Do not route
personal Calendar through `google-workspace`, which maps to Google Admin. Existing installations labeled
`google-workspace`
are not migrated: reconnect a personal calendar using its dedicated provider. The installed Calendar and Tasks OAuth
defaults include write access. Review provider permissions before consent; account authorization alone does not enforce
a read-only workflow or automatically establish memory scope.

## Operator sequence

1. Sign in to Agency and open Integrations.
2. Select the provider and create an installation setup session.
3. Open the returned OneCLI setup link and authorize the intended account.
4. Complete setup in Agency so the matching OneCLI connection is verified.
5. Select pages, repositories, folders, calendars, or task lists before ingestion.
6. Add synchronization with stable source IDs, author/date/link provenance, deduplication, edit/deletion handling, and
   visible freshness.
7. Feed selected source memories into Persona Factory; review extracted items before approving and publishing a private
   self Persona.

Steps 6 and account-specific import adapters remain implementation work. Keep source facts separate from inferred
preferences; never treat a correspondent's message as evidence of the user's own beliefs without attribution.

## Deferred company access

The existing `agency.browser.*` runtime already offers retained owner-scoped sessions, screenshots, clicks, typing,
extraction, and human handoff. It does not automatically inherit a desktop browser login and currently rejects private
network targets. Company-hosted Jira/Confluence/GitLab need a separately designed network policy and authenticated
browser setup. Keep that work deferred; do not relax network restrictions globally to enable it. Work/personal
separation must be enforced by retrieval authorization, not merely a metadata tag.

### Shared connector setup and inspection

All registered `agency.system.connector` tools now share owner-scoped handlers between main chat and equipped workflow
agents: capabilities, installation/credential discovery, credential resolution/history/health, setup, onboarding and
desktop connections. Main chat resolves its conversation owner. Workflow calls resolve the matching persisted execution
owner and require a runnable source/owned goal; model-provided actor hints cannot select another account. The shared
dispatcher calls the same credential-summary/redaction and setup services, without creating a fake conversation or user
message. Desktop calls retain continuous pending-command Stop checks.

Setup remains an approval-required tool and creates a pending installation/setup link, not provider consent or a
connected account. Credential health tests may contact the selected provider and retain their existing service checks.
These source checks are preflight, not a transaction spanning a provider request or setup commit: a Stop cannot undo a
request already submitted. This change does not provide personal Chrome screenshots; managed browser viewing and desktop
text/element observations remain distinct capabilities.
