# Module Manager

[Backend guides](index.md) · [Documentation website](http://localhost:3000/docs)

Module Manager controls which read tools the main agent can discover in your conversations. Start the
[local stack](../README.md#existing-checkout) and complete administrator and model setup first.

## Choose an integration

| What you have | What to use |
| --- | --- |
| A public repository with a root `agency-module.json` and a JSON feed or WebAssembly binary | [Install from GitHub](#install-from-github) |
| A trusted Python extension such as Device Gateway or Home Assistant Sensors | [Install a local pack](#install-a-local-pack) after an operator deploys it |
| An MCP server, including AI Media Lab MCP | [Configure MCP](mcp-integration.md) |
| A service such as Home Assistant or Frigate | Run the service separately. Connect selected readings through a local pack or a compatible feed. |

## Sign in as an administrator

1. Sign in to the frontend and expand **Automation keys** in [Profile](http://localhost:3000/profile#automation-keys).
2. Name the key, select `integrations:write` and clear the default `workflows:run` scope.
   Choose **Create automation key** and copy the value while it is visible.
3. Open [Module Manager](http://localhost:8000/module-manager) on the backend. Paste the key into
   **API token** and choose **Sign in**. This console uses a separate sign-in from the frontend.

Use HTTPS outside localhost. Keep the key out of source files and conversations. Signing out clears
the key from the tab. To revoke the key, return to **Automation keys** in Profile. Revoke a tool
grant separately in Module Manager when the main agent should lose access.

## Install from GitHub

1. Enter the public GitHub repository URL. Leave the revision blank for the default branch, or supply a branch,
   tag or full lowercase commit SHA. Select **Review module**.
2. Check the linked commit, permissions, data sources and dependency versions. Only install trusted releases.
   Repository text, module output and sensor responses can become model input, including for cloud models.
3. Review and install required repositories individually, then review the original module again. Dependencies
   use lowercase GitHub `owner/repository` keys and Python packaging version constraints such as
   `"requires": {"example/device-core": ">=1.2,<2"}`. An enabled dependent blocks disabling, removing or
   replacing a requirement with an incompatible version. Dependencies grant no access to each other's tools.
4. Select the tools to grant and choose **Install module**. Every permission starts unchecked. A module with
   zero grants exposes zero tools. To update or roll back, review a different revision of the same repository.
   Re-select the grants for that release. An unsuccessful install leaves the installed revision intact.
5. Ask your main agent to search for the module and use a tool. The main agent receives the current administrator's tools
   on each turn. Specialists, workflows and other accounts receive no grants. Expand an installed row to change
   permissions, disable, re-enable or remove it. Changed grants invalidate previously discovered handles.

## Install a local pack

An operator can deploy trusted Python packs alongside the backend. In **Available locally**, choose
**Review pack**, check individual tools and select **Install module**. The grants apply to your account.
An enabled pack with no grants can still provide its own authenticated APIs. Disable the pack to suspend
its managed installation. Check the pack's retention instructions before removing it.

Native packs run with backend privileges. Review their code before deployment. The separate
[`agency-modules` repository](https://github.com/knivore/agency-modules) contains the following adapters.

| Adapter | Data flow | Setup in the modules checkout |
| --- | --- | --- |
| Device Gateway | A paired device sends readings over WebSocket. Grant inventory, current status or history separately. | `docker-compose.gateway.yml` and `agency-physical-devices-pack/docs/gateway.md` |
| Home Assistant Sensors | The main agent reads one mapped entity on demand. Map a count, presence or motion reading for each grant. | Apply `docker-compose.sensors.yml` after the gateway overlay. Follow `agency-smart-home-pack/docs/sensors.md`. |

For Home Assistant Sensors, use **Backend User ID** from [Profile](http://localhost:3000/profile) for
the owner. The operator configures `AGENCY_SENSOR_CONFIG` and a separate Home Assistant credential
in `AGENCY_SENSOR_TOKEN`. The optional sensors module reads both variables. The core
backend does not. Keep this credential on the backend. A reported count of zero is different
from an unknown or unavailable reading. Compare the value and update time with Home Assistant.

The catalog exposes local contracts under `GET /modules` → `local`. Install with
`POST /modules/local/{key}` and the reviewed `digest`, `grants` and current `revision` for updates.
The digest covers the manifest and handler reference. It does not verify the deployed Python source.
A changed contract or missing deployment suspends discovery and calls until the reviewed contract is available.
An operator can bind a pack to a particular account and source. The digest then also covers the source binding.
The `setup` list contains guidance for packs that still need configuration. Expand **Setup required**
in the local section to see the prerequisites. A configured pack still needs review and grants.

## Try a sensor

The **Room Feed Demo** shows how to read a single service without a native pack. Copy
[agency-module.json](../examples/home-sensors/agency-module.json) to the root of a public repository.
Run your sensor service separately. Configure the backend environment with the exact URL of its read-only endpoint.
For example, in the Compose project's `.env` when the service is running on the Docker host, use

```dotenv
AGENCY_MODULE_SOURCES='{"room":"http://host.docker.internal:8787/status"}'
```

Recreate the backend using the same Compose files and environment as your deployment. Keep any voice,
gateway and sensor overrides in their original order. For example, if your only overrides are the two
sensor-related files in a sibling checkout, run this from the backend directory.

```sh
docker compose -f docker-compose.yml -f ../agency-modules/docker-compose.gateway.yml -f ../agency-modules/docker-compose.sensors.yml up -d --no-deps backend
```

Use a feed returning a JSON object under 64 KiB, for example `{"people": 1, "motion": true, "observed_at": "2026-12-20T08:00:00Z"}`.
Install your example repository, grant **room_status**, and ask in [Assistant](http://localhost:3000/assistant),
“Use Room Feed Demo to check the room and tell me when it was last observed.” Check the tool call for
`module.room_feed_demo.room_status` and compare its result with your service. To test revocation, uncheck
**room_status**, choose **Save permissions**, and ask for a fresh reading in a new conversation.
Hardware drivers, model weights, processes and historical storage belong to the sensor service.

Source names are shared across administrators. Configure only endpoints safe for all administrators and their
connected conversations. No cookies, redirects or arbitrary query parameters are supported. Avoid secrets in URLs or
responses. Keep a name bound to the same purpose. Revoke its grants before changing what it exposes.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Sign-in fails | Confirm the account is an active administrator and the key has `integrations:write`. |
| Setup required | Expand the local pack, supply its backend settings and recreate the service with all overrides. Refresh the catalog. |
| Source unavailable | Check the source alias in `AGENCY_MODULE_SOURCES` and verify the backend can reach the exact endpoint. |
| Module ID belongs to a different repository | Choose a unique ID for a new package. Older copies of the feed example used `home_sensors`, now used by the native pack. Review and remove the old demo before reinstalling under `room_feed_demo`. |
| The main agent cannot find a tool | Confirm the same account is using the main agent, the pack is enabled and the tool is checked. Review any changed local mapping and start a new turn. |

## Package contract

The installer reads a root `agency-module.json` of at most 64 KiB at an immutable commit. It checks the reviewed
manifest SHA-256 again on install. GitHub revision resolution uses the [GitHub commits API](https://docs.github.com/en/rest/commits/commits#get-a-commit).
Use a full commit SHA to skip that lookup. Pinning identifies the selected bytes and does not verify the publisher.

- Use schema version 1, a stable `id`, a human-readable `name`, a three-part numeric `version` and 1–24 tools.
  Identifiers start with a lowercase ASCII letter and contain up to 23 lowercase letters, digits or underscores.
  Each tool requires a unique `name` and a short `description`.
- For a JSON feed, specify `source`. A tool without a binary returns that source directly and takes no arguments.
- For calculations, publish a root `module.wasm` (max 2 MiB) and set the manifest's `wasm_sha256` to its lowercase
  SHA-256 hex digest. Each tool may declare a source and up to 16 required primitive arguments, for example
  `"arguments": {"threshold": "number"}`. Supported types are string, integer, number and boolean.
- The binary exports `memory` (at least two 64 KiB pages) and one function per tool with signature
  `(offset: i32, length: i32) -> i32`. Reserve 64 KiB at offset 65536 for the shared input/output buffer.
  Read UTF-8 JSON `{"arguments": {...}, "source": {...}}` there. The source field is omitted when unused.
  Write a JSON object back at the same offset and return its byte length. Keep input and output within 64 KiB.
- Node.js runs each calculation in a new worker with no guest imports or WASI, a four-second timeout and
  an eight MiB limit per linear memory. Use a maintained Node runtime. Native Python packs, pip/npm install
  scripts, direct device access and background services are outside this format. For trusted backend extensions
  see [Python packs](../app/modules/README.md).

## Operations

The API exposes `GET /modules`, `POST /modules/preview`, `POST /modules`, `PATCH /modules/{key}` and
`DELETE /modules/{key}?revision=...`. An install needs the reviewed URL, commit, digest, selected grants and
the current revision for updates. Edits replace both enabled state and grants. Stale revisions return 409.
Management changes are recorded in runtime operations.

Packages, binaries and grants are stored together in a local SQLite database. Compose uses the
`module_packages` volume. Direct launches use `.data/modules.sqlite3` by default, configurable via the
`AGENCY_MODULE_DB` process environment variable. Use a single backend host and back up this database
with its corresponding user database. Do not share it across unrelated installations.
