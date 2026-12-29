# Testing

## Overview

The backend test suite is split across:

- API startup and route registration tests
- domain model serialization tests
- repository and database foundation tests
- Alembic migration tests
- runtime, scheduler, tool, MCP, and A2A tests
- architecture checks for migrated import boundaries

Tests are designed to avoid real cloud LLM calls. Runtime and provider behavior is mocked or exercised through local
fake implementations.

## Prerequisites

Create and activate the project virtual environment, then install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` lists neither `pytest` nor `vulture`. The unittest commands below need nothing extra, but the
`-m pytest` commands (including `make check-module-separation`) and the dead-code pass need those tools installed
in the same environment first.

## Environment variables

Most tests only need:

```bash
APP_ENV=test
AGENCY_INTERNAL_API_KEY=
```

Database-backed tests use an isolated SQLite URL automatically, but the app also supports:

```bash
DATABASE_URL=sqlite+aiosqlite:///:memory:
DATABASE_ECHO=false
DATABASE_POOL_SIZE=5
DATABASE_MAX_OVERFLOW=10
```

You do not need real cloud LLM credentials to run the test suite.

## Run all tests

```bash
make test
```

Or directly:

```bash
APP_ENV=test AGENCY_INTERNAL_API_KEY= ./.venv/bin/python -m unittest discover -s tests -t . -q
```

Windows PowerShell equivalent:

```powershell
$env:APP_ENV="test"
$env:AGENCY_INTERNAL_API_KEY=""
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -q
```

Long-chat budgeting, provider error redaction, conversation continuation and Stop regressions:

```bash
python -m unittest tests.test_runtime_governance tests.test_openai_codex_enhanced_auth tests.conversations.test_main_agent tests.conversations.test_history_token_estimation tests.conversations.test_workflow_proposals tests.test_execution_read_access
```

Installer supply-chain tests create local Git repositories and verify exact revision selection, invalid-pin rejection
and preservation of dirty checkouts. The PowerShell execution fixture skips on Linux when PowerShell is unavailable;
run it on Windows as well:

```powershell
python -m unittest tests.test_installer_supply_chain -v
```

## Run database and migration tests

Database foundation and repository tests:

```bash
./.venv/bin/python -m unittest tests.test_database_foundation tests.test_postgres_schema tests.test_storage_migration
```

Alembic migration validation is covered by:

```bash
./.venv/bin/python -m unittest tests.test_postgres_schema
```

Optional module persistence manifests can be validated without applying migrations. The validator reports migration
source and removal policy, and fails on invalid manifest, ref, path, ordering, or expected-module metadata:

```bash
make check-optional-modules
./.venv/bin/python scripts/validate_optional_module_persistence.py --check-paths
AGENCY_OPTIONAL_MODULE_SPEC_REFS=tests.fixtures.external_module_pack.manifest:module_spec AGENCY_EXPECTED_OPTIONAL_MODULES=external_example_pack ./.venv/bin/python scripts/validate_optional_module_persistence.py --check-paths
AGENCY_OPTIONAL_MODULE_SPEC_REFS=tests.fixtures.external_module_pack.manifest:module_spec ./.venv/bin/python scripts/validate_optional_module_persistence.py --check-paths --expect-module external_example_pack
./.venv/bin/python -m unittest tests.test_optional_module_registry tests.test_optional_module_persistence_validator
```

Generic CI should run `make check-optional-modules` to validate discovered module manifests without requiring every
optional pack to be installed. Deployment or release jobs that require specific packs should also set
`AGENCY_EXPECTED_OPTIONAL_MODULES` or pass `--expect-module`.

## Run API and runtime tests

```bash
./.venv/bin/python -m unittest tests.test_api_main tests.test_workflow_builder_api tests.test_execution_control_plane tests.test_native_execution_engine tests.test_scheduler
```

## Run unified browser checks

```bash
make check-browser-runtime
./.venv/bin/python -m pytest -q tests/test_browser_runtime.py tests/test_browser_tool.py
```

These deterministic checks use fake adapters and stored content. Opt-in live checks should target only explicitly
approved domains.

Workflow and tool-registry focused checks:

```bash
make check-tool-registry
./.venv/bin/python -m unittest tests.test_tool_contract_runtime tests.test_tool_migration tests.test_tool_cli
```

## Run architecture checks

```bash
make check-architecture
```

Or directly:

```bash
./.venv/bin/python -m unittest tests.test_documentation_consistency tests.test_legacy_import_check tests.test_architecture_validation
```

Windows PowerShell equivalent:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_documentation_consistency tests.test_legacy_import_check tests.test_architecture_validation
```

## Run compile and architecture validation

```bash
make lint
```

This currently performs:

- Python bytecode compilation for `app` and `tests`
- documentation consistency and architecture guard checks
- optional module persistence manifest validation for discovered module packs

For a lightweight dead-code pass during local cleanup work, use:

```bash
./.venv/bin/python -m vulture app/tools app/services/agent_tools.py app/api/context.py app/cli.py --min-confidence 90
```

Windows PowerShell equivalent:

```powershell
.\.venv\Scripts\python.exe -m compileall app tests
.\.venv\Scripts\python.exe -m unittest tests.test_documentation_consistency tests.test_legacy_import_check tests.test_architecture_validation
```

## Run Evaluation Smoke Suite

The default eval suite is deterministic and does not require a live backend or LLM credentials:

```bash
make eval
```

Or directly:

```bash
./.venv/bin/python scripts/run_evals.py
```

Useful options:

```bash
./.venv/bin/python scripts/run_evals.py --suite smoke --json
```

```bash
make eval EVAL_ARGS="--suite smoke --json --no-write"
```

```bash
./.venv/bin/python scripts/run_evals.py --base-url http://localhost:8000 --judge-agent
```

The runner loads cases from `evals/cases`, evaluates deterministic assertions, appends JSONL results to
`.data/evals/results.jsonl`, and can invoke the read-only Evaluation agent as a semantic judge for backend-backed runs.
Eval cases can run from offline fixtures, an existing execution id, or a live workflow start through `http_workflow`.
The default cases under `evals/cases` should stay offline and CI-safe; put backend-specific one-off cases elsewhere and
pass them with `--cases`.

## Local development server

```bash
make dev
```

## Validate runtime paths against a running backend

Use the runtime validation script when you want to exercise the real canonical HTTP execution routes instead of only the
in-process test suite.

Default command:

```bash
make validate-runtimes
```

This script:

- creates temporary canonical workflow and model-profile payloads
- starts executions through `/workflows/{workflow_id}/executions/start`
- polls `/executions/{execution_id}`
- fetches `/events` and `/artifacts`
- can exercise `/executions/{execution_id}/stream`, `/hitl/stream`, and `/hitl/reply` for CrewAI validation
- exits non-zero if a selected runtime does not complete successfully

Examples:

```bash
./.venv/bin/python scripts/validate_runtime_paths.py --runtime native --provider ollama --model llama3:8b
```

```bash
./.venv/bin/python scripts/validate_runtime_paths.py --runtime crewai --provider openai_compatible --model my-model --model-base-url http://localhost:1234/v1 --api-key local-key
```

```bash
./.venv/bin/python scripts/validate_runtime_paths.py --runtime crewai --provider ollama --model gpt-oss:20b --model-base-url http://host.docker.internal:11434 --exercise-hitl
```

## Run isolated runtime integration tests

Docker-backed isolated runtime tests are opt-in:

```bash
ENABLE_DOCKER_INTEGRATION_TESTS=1 ./.venv/bin/python -m unittest tests.test_docker_worker_integration
```

Windows PowerShell equivalent:

```powershell
$env:ENABLE_DOCKER_INTEGRATION_TESTS = "1"
.\.venv\Scripts\python.exe -m unittest tests.test_docker_worker_integration
```

## Run a recorded conversation turn with local speech

The focused route regression lives in `tests.conversations.test_api`. It checks that an uploaded
transcript follows the normal main-agent turn and that only its owner can request the spoken reply.
The [recorded turn API](frontend-api.md#recorded-conversation-turns) describes the upload and playback requests.

On a native Windows backend, leave `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR` empty to use an installed Windows
language recognizer. Install FFmpeg on the backend's PATH for compressed formats such as WebM recordings.
Playback uses a Windows system voice. On macOS or Linux, run
`python -m pip install -r requirements-local-speech.txt` and point
`AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR` at a local Faster Whisper CTranslate2 model directory. Install or download
the speech model before submitting a request. The model directory must include its local `tokenizer.json` so
inference can start offline. Playback uses `say` on macOS and `espeak-ng` or `espeak` on Linux.
Final chat replies use a slower rate and wider word spacing with eSpeak. Progress and approval audio retain
the system voice settings.

For a Docker Compose backend, set `AGENCY_INSTALL_LOCAL_SPEECH=true` in the Compose environment and rebuild
the backend. Set `AGENCY_LOCAL_TRANSCRIPTION_MODEL_DIR` to the model path inside the container. A model in the
checkout's `local_storage/whisper-base` directory is visible at
`/workspace/open-agency/local_storage/whisper-base` through the repository bind mount.
The English recorded-turn fixture used Systran `base.en` with the model files and tokenizer staged together.
[Faster Whisper base.en](https://huggingface.co/Systran/faster-whisper-base.en)

For an isolated Ollama profile, `parameters.num_gpu=0` selects CPU execution and `parameters.num_ctx` sets
the context length in tokens. Omit these parameters to use the Ollama server's runner defaults.

## Verify the Windows desktop companion

Run the companion check from the repository in an interactive Windows session with the desktop dependencies
installed. It opens a disposable editor, checks that an unselected window is blocked, verifies protected-field
exclusion and a literal edit, and closes its fixture when done.

```powershell
.\.venv-desktop\Scripts\python.exe -m desktop_companion.selftest
```

For the complete voice journey, select only a disposable inventory editor in Local Access. Follow the
[app and terminal comparison](ollama-voice-assistant-uat.md#acceptance-runs-and-sign-off), then use Stop and
verify that the connection is stopped. The [native Windows trial evidence](main-agent-capability-trials.md#native-windows-companion-and-powershell-by-voice-2026-12-08)
records the exact authorized read and the independent checks for owner and window scope.

## Verify the Chrome extension and Local Access pairing

Run the extension's permission, consent, and Stop checks with Node:

```bash
node --test extensions/agency-chrome/background.test.cjs extensions/agency-chrome/connect.test.cjs
```

For the full pairing test, use an unpacked Agency extension in a disposable Chromium profile. Open one fixture
page to allow and a second site to leave out. Start Connect Chrome from Local Access, deny the browser prompt
once, then retry and allow just the selected fixture site. Ask Agency by voice for the tab's title and visible
heading. Start a screenshot review and press Stop in the extension before approving the capture. Verify the
browser receipt contains only the permitted tab, the spoken result matches its content, and the pending capture
ends without an image. [Chrome extension trial](main-agent-capability-trials.md#chrome-extension-consent-and-spoken-tab-read-2026-12-08)

## Verify the Main Agent's native terminal with local Ollama

Run this on the host with the repository's Python dependencies installed and Ollama listening locally on port
11434. The default model is `qwen3.5:9b`. Set `AGENCY_UAT_OLLAMA_MODEL` to select a different installed model.
Agency accepts the standard Ollama URL `http://localhost:11434` or `http://127.0.0.1:11434` with the default
settings. Configure `MODEL_PROVIDER_ALLOWED_HOSTS` when using an Ollama endpoint at a custom host or port.

On macOS, run the following from the repository in a terminal on the Mac.

```bash
APP_ENV=test AGENCY_RUN_LOCAL_OLLAMA_UAT=1 \
  python3 -m unittest tests.test_local_ollama_native_shell -v
```

On Windows, run the equivalent from PowerShell.

```powershell
$env:APP_ENV = 'test'
$env:AGENCY_RUN_LOCAL_OLLAMA_UAT = '1'
py -3.12 -m unittest tests.test_local_ollama_native_shell -v
```

The test uses an in-memory Agency conversation and a disposable directory. It saves an Ollama profile, discovers the
installed model, and checks provider health. It then sends a request through the Main Agent and approves the exact
scratch-file read and host probe. It checks the receipt's `host_os`, `shell`, `cwd`, and `exit_code` against the
running host and the command output. It also checks that the final reply belongs to the original turn and contains
the value from the file. Save the JSON result for each run. For macOS acceptance, verify `Darwin` and `bash` from
a process started directly on the Mac.

## Continuous integration

Pull requests run `PR Smoke` on Python 3.12. The workflow runs terminal tests on macOS and
Windows. Linux jobs exercise the browser runtime and run the runtime, capability, module
separation, optional module and tool registry checks. See [the workflow](../.github/workflows/pr-smoke.yml)
for the exact test groups.

## Notes

- The legacy root tool folder has been removed. Architecture checks now enforce that app-owned modules do not
  reintroduce imports from deleted roots such as `models`, `routers`, `tools_directory`, or `database`.
- The CrewAI runtime path now uses model-profile configuration rather than an Azure-only env assumption, but successful
  live `crewai` validation still requires a reachable provider endpoint and valid credentials for the selected profile.
- When the backend runs on the host with `./run.sh start`, use `localhost` for host Ollama. When the backend runs inside
  Docker and Ollama runs on the host machine, prefer `host.docker.internal` over `localhost`.
- When Redis is unavailable in local or test runs, the HITL channel layer now falls back to an in-process pubsub
  implementation so the validation script can still exercise the canonical HITL APIs.
