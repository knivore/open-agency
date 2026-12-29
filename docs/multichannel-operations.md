# Multichannel Operations

This guide captures the operator-facing setup details for the supported chat channels.

The backend treats each channel as a transport adapter over the same main-agent conversation engine.

## Connection and setup support

Transport support and guided credential setup are separate capabilities. The Integrations UI marks a connector
setup-ready only when the backend reports
`setupSupported`. A transport adapter alone does not provide a verified setup flow.

OneCLI compatibility follows the provider auth shape:

- `proxy-compatible`: Telegram on OneCLI v1.40+ with URL-path injection `/bot{value}`; Open Agency sends a placeholder
  and does not store the bot token.
- `direct-capable`: Discord, because the same runtime mirror can support Gateway auth and DMs.
- `proxy-compatible`: WhatsApp Business Cloud API uses a Meta access token injected by OneCLI.
- Slack and Microsoft Teams have transport adapters but their verified guided setup remains guide-only. Twilio
  basic-auth delivery is not currently supported through the OneCLI channel-delivery proxy.
- Personal WhatsApp uses an isolated linked-device session in the managed bridge; it does not use a OneCLI credential.

Each OneCLI-backed connector installation gets its own verified resource reference. Telegram uses OneCLI URL-path
injection and does not copy the bot token into Open Agency. When the launcher publishes
`AGENCY_PUBLIC_WEBHOOK_BASE_URL`, Telegram completion registers the webhook automatically against the public URL. Open
Agency persists that public base URL and re-registers active Telegram webhooks on backend startup, so a restart can
update the bot after the Cloudflare or ngrok URL changes.

## Supported Providers

- Discord
- Telegram
- WhatsApp
- Slack
- Microsoft Teams

## Environment Variables

These are optional operator-owned secret sources for advanced deployments. Guided setup uses OneCLI or the private
linked-device bridge. An environment variable alone does not configure an installation: supply the corresponding
credential or metadata reference, for example `env://WHATSAPP_APP_SECRET`.

### Discord

- `DISCORD_BOT_TOKEN`
- `DISCORD_WEBHOOK_PUBLIC_KEY`

`DISCORD_WEBHOOK_PUBLIC_KEY` should be the Discord application Public Key value from the Discord Developer Portal. It is
not the Discord interaction endpoint URL and not a Discord webhook URL.

### Telegram

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_WEBHOOK_SECRET`

Telegram webhook registration requires a `secret_token` so Telegram can verify the callback. Open Agency generates the
token during connector completion when you do not provide one, so you usually do not need to create a separate Telegram
secret manually. The generated webhook secret is passed directly to Telegram registration; installation metadata retains
only its hash. Startup reconciliation generates a fresh verifier when it re-registers an automatically managed webhook.
Use backend connector completion to register it.

Telegram activation discovers the numeric `bot_user_id` and `bot_username` automatically via `getMe`. To find the bot
user id:

```bash
curl -sS "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/getMe" | jq
```

Use the `result.id` value as `bot_user_id`.

## Telegram Setup

Use **Integrations → Telegram** to start the OneCLI setup. Save the bot token in the OneCLI form; the host, URL-path
injection, and session resource name are prefilled. Click **Verify and activate**. Open Agency calls `getMe` to discover
the bot ID and username, generates a separate webhook verification secret, and registers the credential-scoped webhook
when a public HTTPS backend address is available.

Continue in the Telegram setup panel, also available on **Monitor**:

1. Click **Link my Telegram account**, then **Open Telegram**.
2. Press **Start** in the private bot chat.
3. Tap **Confirm connection** in the test message.
4. Return to Open Agency, check the displayed account, and click **Enable approvals and alerts**.

The signed-in installation owner confirms the captured Telegram identity before Open Agency grants trusted approval
access and saves the notification route. No chat IDs, user IDs, bot IDs, or webhook secrets need to be entered manually.
Links expire after ten minutes and are bound to one connector installation. A reload can resume by generating a fresh
link. Pairing commands are intercepted after webhook verification and never sent to the main-agent model.

A missing public address, wrong webhook destination, unavailable OneCLI connection, expired link, or conflicting account
mapping blocks setup with a recovery message. After reconnecting a bot or changing the public address, verify its
webhook again. Existing approval records remain in their original inbox; the route applies to new notifications. A
public connection and the Open Agency backend must remain running.

### WhatsApp Business Cloud API

- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_APP_SECRET`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_API_VERSION` if you need a version override

### Slack

- `SLACK_BOT_TOKEN`
- `SLACK_SIGNING_SECRET`

### Microsoft Teams

- `TEAMS_BOT_TOKEN`
- `TEAMS_WEBHOOK_SECRET`

## Required Connector Metadata

### Discord

- `webhook_public_key`
- `application_id`
- `bot_user_id`
- `default_guild_id` when you want a default delivery target

`webhook_public_key` must be the Discord application Public Key hex string. Do not paste a Discord webhook URL into that
field.

## Discord Setup

Use this sequence for a working Discord transport:

1. Create or open the Discord application in the Discord Developer Portal.
2. Add a bot to the application.
3. Copy these values from Discord:
    - Bot Token
    - Application ID
    - Public Key
    - Guild ID for the first server you will test in
4. Invite the bot with `bot` and `applications.commands` scopes.
5. Store the bot token as the Agency credential secret.
6. Store `application_id`, `bot_user_id`, `default_guild_id`, and `webhook_public_key` as Agency credential metadata.
7. Set the Discord interactions endpoint URL to the public backend URL ending in:
    - `/integrations/conversations/adapters/discord/webhook`
    - For local development, expose the backend with either Cloudflare Tunnel or ngrok and paste the full public URL
      ending in that path into Discord.
8. Create a trusted channel identity mapping for your Discord user id if you want approvals, workflow edits, tool edits,
   or other protected mutations to resolve as your internal Agency user.
9. Run the backend smoke test:

```bash
./.venv/bin/python -m app.cli smoke-test-discord --owner-user-id YOUR_USER_ID --discord-user-id YOUR_DISCORD_USER_ID
```

10. Send a real Discord message and confirm:
    - a conversation is created or reused
    - the assistant replies in Discord
    - approval buttons work when a protected action is requested

For ordinary Discord channel chat, Agency starts a background Discord listener in addition to the interactions webhook:

- Discord is direct-capable, so the installed integration can work without a raw bot token in backend env while still
  supporting REST-polled channel chat through OneCLI and Gateway-style chat through the runtime mirror.
- Direct or `env://` Discord credentials can still use the optional local overrides below if you want websocket-style
  Gateway handling:

```env
DISCORD_GATEWAY_LISTENER_ENABLED=true
DISCORD_GATEWAY_BOT_TOKEN=PASTE_THE_RAW_BOT_TOKEN
DISCORD_GATEWAY_CREDENTIAL_ID=YOUR_DISCORD_CREDENTIAL_ID
DISCORD_GATEWAY_MENTION_ONLY=true
DISCORD_GATEWAY_RECONNECT_DELAY_SECONDS=5
```

Notes:

- The interactions webhook alone only covers slash commands, buttons, and similar callbacks.
- Plain channel messages still need the background listener path.
- Direct-capable installs satisfy that listener path through the mirrored runtime secret and Gateway auth.
- Discord DMs are supported when the credential is completed in direct mode. `DISCORD_GATEWAY_BOT_TOKEN` remains only as
  a direct-credential fallback if you need true Gateway behavior locally.

Common mistakes:

- putting a Discord webhook URL into `webhook_public_key`
- confusing the Public Key with the Bot Token
- using the backend webhook route as the Public Key value
- enabling the interactions webhook and expecting plain channel messages to arrive without the Gateway listener
- expecting Discord DMs before the credential is completed in direct mode
- skipping the trusted identity mapping and expecting protected mutations to work

### Telegram

- `webhook_secret_ref` or `webhook_secret_token`
- `bot_user_id`
- `bot_username`

If you do not supply a webhook secret token during setup, Agency generates one during completion and stores it in the
connector metadata so the Telegram webhook can still be verified automatically.

### WhatsApp

- `phone_number_id`
- `app_secret_ref` or `app_secret`
- `business_account_id`
- `display_phone_number`

### Slack

- `signing_secret_ref` or `signing_secret`
- `workspace_id`
- `workspace_name`
- `bot_user_id`
- `default_channel_id` if you want a fallback delivery target

### Microsoft Teams

- `webhook_secret_ref` or `webhook_secret`
- `tenant_id`
- `team_id`
- `channel_id`

## Local Webhook Testing

For local development, point provider webhooks at the backend adapter routes:

- `/integrations/conversations/adapters/discord/webhook`
- `/integrations/conversations/adapters/telegram/webhook?credential_id=<installation_id>`
- `/integrations/conversations/adapters/whatsapp/webhook?credential_id=<installation_id>`
- `/integrations/conversations/adapters/slack/webhook`
- `/integrations/conversations/adapters/microsoft-teams/webhook`

For Telegram, include the installation id as `credential_id` so the webhook handler can send replies back through the
same connector installation. The launcher prints the public tunnel endpoint for each provider after startup. For
example, a local ngrok or Cloudflare run will emit a Discord endpoint like
`https://<public-host>/integrations/conversations/adapters/discord/webhook`, Telegram endpoint like
`https://<public-host>/integrations/conversations/adapters/telegram/webhook`, and WhatsApp endpoint like
`https://<public-host>/integrations/conversations/adapters/whatsapp/webhook`.

When you configure a Telegram webhook, use the credential-scoped form:

- `https://<public-host>/integrations/conversations/adapters/telegram/webhook?credential_id=<installation_id>`

This keeps multiple Telegram installations distinct while still letting the webhook handler deliver replies through the
same installation record.

The launcher now exports `AGENCY_PUBLIC_WEBHOOK_BASE_URL` before backend startup so Telegram completion can call
`setWebhook` automatically. It also stores the current public webhook base URL in the backend database and re-applies it
to active Telegram installations during startup reconciliation. If you bypass the launcher, set that env var yourself or
record a public endpoint with `python -m app.cli public-endpoint record --url https://...`.

Discord note:

- Agency can show you the exact current Discord interactions endpoint URL, but Discord still requires you to paste that
  URL into the Developer Portal manually.

Use one public tunnel for the backend as a whole, not one tunnel per provider.

- Prefer Cloudflare Tunnel when the laptop or network already runs through Cloudflare Zero Trust.
- Prefer ngrok when you do not have TLS interception and just need a quick local public URL.
- In cloud or staging deployments, disable both local tunnel options and point providers at the deployed backend host.

Launcher examples:

```bash
AGENCY_PUBLIC_TUNNEL_PROVIDER=cloudflare ./agency start
AGENCY_PUBLIC_TUNNEL_PROVIDER=ngrok ./agency start
AGENCY_PUBLIC_TUNNEL_PROVIDER=none ./agency start
```

Cloudflare local modes:

- Quick tunnel: no extra Cloudflare account wiring in the launcher; `cloudflared` prints a temporary
  `https://<name>.trycloudflare.com` URL.
- Managed tunnel: set both `AGENCY_CLOUDFLARE_TUNNEL_TOKEN` and `AGENCY_CLOUDFLARE_TUNNEL_PUBLIC_URL` before startup so
  the launcher can run `cloudflared tunnel run --token ...` and print the stable public URL.

Recommended local validation loop:

1. Start the backend.
2. Set the provider secret or token in the environment.
3. Create or update the connector credential with the provider metadata.
4. Send a real event payload into the webhook route.
5. Confirm the response includes `handled=true` and the outbound provider messages.

## Production Webhook Setup

Use a provider-specific public webhook endpoint that reaches the same adapter routes in production.

The adapter should verify signatures or shared secrets before payload parsing:

- Discord: Ed25519 request signature
- Telegram: bot secret token
- WhatsApp: HMAC signature
- Slack: signing secret and timestamp
- Microsoft Teams: Teams webhook secret

## Identity Mapping

External channel identities should map to internal Agency users before you allow trusted mutations.

Use the channel identity mapping API:

- `POST /integrations/conversations/channel-identity-mappings` creates or updates a mapping. The body takes
  `channel_type`, `channel_user_id` and `internal_user_id` (all required), plus `channel_display_name`, `trusted`
  (defaults to `true`) and `metadata`. Needs the `integrations:write` scope; invalid input returns 422.
- `GET /integrations/conversations/channel-identity-mappings` lists mappings. Needs `integrations:read`.
- `DELETE /integrations/conversations/channel-identity-mappings/{mapping_id}` removes a mapping and returns
  `{"deleted": true}`, or 404 if the id is unknown. Needs `integrations:write`. Remove a mapping when a channel
  account should lose access to trusted actions.

Use trusted mappings for:

- approvals
- workflow mutations
- agent edits
- tool mutations
- other protected actions

## Delivering Outbound Messages

`POST /integrations/conversations/adapters/{provider}/deliver` sends provider-native outbound messages through a
stored credential. The body is `credential_id` and `provider_outbound_messages` (a list of provider payloads).
It needs the `integrations:write` scope and only uses credentials owned by the calling user.

- 404 `Credential not found`: the credential id does not exist for this owner.
- 422: the credential belongs to a different provider than `{provider}`, is not active, or (for WhatsApp Cloud API)
  the installation is not active for this owner. A personal WhatsApp installation only accepts `whatsapp` or
  `whatsapp-personal` as the provider.
- A credential whose secret ref uses OneCLI needs `ONECLI_ENABLED=true`, otherwise delivery fails with 422.

To deliver to a specific conversation instead, use the conversation-bound variant with the same scope and
`credential_id`, sending `outbound_messages`.

## Approval Testing

End-to-end approval validation should check:

1. a provider message creates an approval request
2. the provider callback resolves the same approval request
3. the approval status is visible in the conversation result
4. the outbound provider payload includes the correct action controls

For Teams, approval prompts should use adaptive card actions. For the other chat providers, use the existing
provider-native interactive payloads.

### Guided WhatsApp setup (personal and Business)

Open **Integrations → Communications** and choose **WhatsApp Personal** or **WhatsApp Cloud API**. The shared panel is
also available on **Monitor**.

Personal WhatsApp uses the managed `whatsapp-bridge` service. Start setup, scan the QR in WhatsApp → Linked devices →
Link a device, and wait for the discovered account to verify. Send the self-message confirmation test, reply with its
CONFIRM code, then enable alerts in Agency. QR data is available only in the authenticated setup screen. The main agent
gets a safe status and supported next actions. The bridge exposes a private MCP surface with `connection_status` and
`send_self_message`; no contact history is imported. It is an unofficial linked-device integration, not Meta's Business
API. Session keys persist in the private `whatsapp_sessions` Docker volume. Disconnect logs out and removes the session;
restarting the bridge reconnects retained sessions.

Business WhatsApp uses OneCLI for the Meta API credential. Verify the sender in Agency; its phone number and display
name are discovered from Meta. A business account with one eligible sender can supply `business_account_id` instead of a
phone-number ID through the backend; multiple senders require an explicit choice. Configure the app signing secret using
a runtime-resolvable `app_secret_ref` for HMAC webhook verification (one-time deployment configuration; do not put it in
chat). Start the Business linking panel, copy the callback and verification token into Meta's WhatsApp configuration,
and subscribe to messages. When a business account ID is configured, Agency also requests its callback subscription
override through OneCLI. Send the provided wa.me linking message from the recipient account and confirm the test reply.
Agency verifies the signature, business sender, recipient and expiring code before accepting pairing proof.

Persistent Business alerts require an approved Meta template. Supply its name and language during setup along with the
business account ID. The supported template has one body variable `{{1}}`, a static text header if any, and no buttons.
Agency checks approval and inserts the alert text into the body parameter, including a reminder to review the Human
Attention Inbox. This avoids relying on the 24-hour customer-service window for monitor notifications. Meta
authentication, app permissions and template approval remain human/provider steps.

Enabling either WhatsApp mode changes the main agent's single primary external notification route. Both connections may
exist, but the current monitor supports one primary external destination at a time. Approval requests remain visible in
Agency's Human Attention Inbox. Personal and template-based Business notifications direct the human there to
review/approve.

`WHATSAPP_BRIDGE_URL` selects the deployment-managed bridge host; browser/model inputs cannot supply a host or session
path. Bridge traffic uses a domain-separated key derived from `BROWSER_RUNTIME_SIGNING_SECRET`, authenticated REST/MCP
calls, and timestamped callback signatures. Session IDs select isolated directories. Production operators should protect
and back up that volume as account credentials.

## Setup recovery and verification

For an expired personal setup session, disconnect it and start fresh. Its QR is hidden and the agent offers no setup
actions. If a confirmation test fails to arrive, use **Resend confirmation test to myself**; the previous code is
replaced. Revoked and disabled installations report that reconnection is required.

Pairing state is durable. Agent summaries exclude QR data and webhook verification tokens; only the authenticated setup
UI receives those values, with
`Cache-Control: no-store`. Account authentication, test confirmation, and monitor routing are separate checks.

Docker compose runs `whatsapp-bridge` on its private service network and stores device keys in the `whatsapp_sessions`
volume. `WHATSAPP_BRIDGE_URL` defaults to
`http://whatsapp-bridge:8020`. A host-mode backend must use an explicitly reachable managed bridge; compose does not
publish a host port. Keep the bridge private.

Focused backend verification from the repository root:

```bash
APP_ENV=test AGENCY_INTERNAL_API_KEY= python -m unittest tests.test_connector_onboarding tests.test_whatsapp_personal tests.test_whatsapp_business tests.test_telegram_setup tests.test_connector_installations_api tests.test_integrations_registry_api
```

Run `npm test` inside `docker/whatsapp-bridge` for bridge authentication, session identifiers and self-message
filtering. In the frontend repository, run the Telegram/WhatsApp component tests and setup browser flows. Mocked tests
verify implementation behavior; real account authorization and delivery are required before completing an account setup
goal.
