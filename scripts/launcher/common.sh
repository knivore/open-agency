#!/usr/bin/env bash

# Shared launcher helpers keep tunnel/onboarding behavior consistent across the
# macOS/Linux and Windows shell entrypoints while leaving platform bootstrapping
# details inside the caller scripts.

command_exists() {
  command -v "$1" >/dev/null 2>&1
}

# Supply only hardware labels and capacity, never a machine ID, hostname or
# user information. A remote Docker daemon cannot use this client's hardware.
report_local_inference_host() {
  local endpoint system arch ram
  endpoint="${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)}"
  case "${endpoint}" in
    unix://*|npipe://*) ;;
    *) return 0 ;;
  esac
  system="$(uname -s)"
  arch="$(uname -m)"
  case "${system}" in
    MINGW*|MSYS*|CYGWIN*) system="Windows" ;;
    Darwin) arch="$(sysctl -n hw.optional.arm64 2>/dev/null | grep -q '^1$' && echo arm64 || echo "${arch}")" ;;
    Linux) ;;
    *) return 0 ;;
  esac
  {
    printf '%s\n%s\n' "${system}" "${arch}"
    if [ "${system}" = Darwin ]; then
      ram="$(sysctl -n hw.memsize 2>/dev/null || echo 0)"
      printf '%s\n' "${ram}"
      sysctl -n machdep.cpu.brand_string 2>/dev/null || true
    else
      printf '0\n'
      if command_exists nvidia-smi; then
        nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>/dev/null || true
      fi
    fi
  } | docker compose exec -T backend python -c 'from app.services.inference_environment import record_launcher; record_launcher()'
}

# Call after loading .env so configured/quoted values keep shell semantics.
# A generated delegation key must be persisted before any public tunnel starts;
# an in-memory fallback could leave frontend and backend with different identities.
ensure_internal_api_key() {
  local internal_key="${AGENCY_INTERNAL_API_KEY:-}"
  local python_bin=""
  local env_file="${ROOT_DIR}/.env"

  if [ -n "${internal_key}" ]; then
    export AGENCY_INTERNAL_API_KEY="${internal_key}"
    return 0
  fi
  python_bin="$(host_python || true)"
  if [ -z "${python_bin}" ]; then
    echo "Python is required to generate AGENCY_INTERNAL_API_KEY." >&2
    return 1
  fi
  internal_key="$("${python_bin}" -c 'import secrets; print(secrets.token_urlsafe(48))')" || return 1
  if ! upsert_env_value "${env_file}" "AGENCY_INTERNAL_API_KEY" "${internal_key}"; then
    echo "Cannot persist AGENCY_INTERNAL_API_KEY; startup stopped before opening a public tunnel." >&2
    return 1
  fi
  rm -f "${env_file}.bak"
  export AGENCY_INTERNAL_API_KEY="${internal_key}"
  echo "Generated the frontend/backend identity key in .env."
}

saved_tunnel_preference_path() {
  local configured="${AGENCY_TUNNEL_PREFERENCE_PATH:-}"

  if [ -z "${configured}" ]; then
    printf '%s\n' "${ROOT_DIR}/.agency/tunnel-preference.json"
    return 0
  fi

  case "${configured}" in
    /*)
      printf '%s\n' "${configured}"
      ;;
    [A-Za-z]:[\\/]*)
      if command_exists cygpath; then
        cygpath -u "${configured}"
      else
        printf '%s\n' "${configured}"
      fi
      ;;
    ~/*)
      printf '%s/%s\n' "${HOME}" "${configured#~/}"
      ;;
    *)
      # Relative values in .env are workspace-relative, independent of the
      # directory from which the launcher was invoked.
      printf '%s/%s\n' "${ROOT_DIR}" "${configured#./}"
      ;;
  esac
}

load_dotenv() {
  if [ -f "${ROOT_DIR}/.env" ]; then
    set -a
    # shellcheck disable=SC1091
    . "${ROOT_DIR}/.env"
    set +a
  fi
}

load_dotenv_preserving_cli_tunnel_overrides() {
  local cli_tunnel_override="${AGENCY_TUNNEL_CLI_OVERRIDE:-false}"
  local cli_tunnel_provider="${AGENCY_PUBLIC_TUNNEL_PROVIDER:-}"
  local cli_tunnel_domain="${AGENCY_TUNNEL_CUSTOM_DOMAIN:-}"
  local cli_tunnel_domain_set="${AGENCY_TUNNEL_CUSTOM_DOMAIN+x}"

  load_dotenv

  if [ "${cli_tunnel_override}" = "true" ]; then
    if [ -n "${cli_tunnel_provider}" ]; then
      export AGENCY_PUBLIC_TUNNEL_PROVIDER="${cli_tunnel_provider}"
    fi
    if [ "${cli_tunnel_domain_set}" = "x" ]; then
      export AGENCY_TUNNEL_CUSTOM_DOMAIN="${cli_tunnel_domain}"
    fi
    export AGENCY_TUNNEL_CLI_OVERRIDE="true"
  fi
}

tunnel_auto_install_enabled() {
  # Automatic installation is opt-out so fresh starts and saved setup
  # preferences behave the same on macOS and Windows.
  [ "${AGENCY_TUNNEL_AUTO_INSTALL:-true}" = "true" ]
}

detected_tunnel_provider() {
  if [ -n "${AGENCY_CLOUDFLARE_TUNNEL_TOKEN:-}" ] || command_exists cloudflared || [ -x "${HOME}/.local/bin/cloudflared" ]; then
    printf '%s\n' "cloudflare"
    return 0
  fi
  if [ -n "${AGENCY_NGROK_AUTHTOKEN:-}" ] || command_exists ngrok || [ -x "${HOME}/.local/bin/ngrok" ]; then
    printf '%s\n' "ngrok"
    return 0
  fi
  # Default fresh starts should try a public tunnel. Platform-specific launchers
  # degrade to local-only if the selected provider cannot be installed or run.
  printf '%s\n' "${AGENCY_DEFAULT_TUNNEL_PROVIDER:-cloudflare}"
}

apply_saved_or_detected_tunnel_preference() {
  local preference_file=""
  local python_bin=""
  local saved_provider=""
  local saved_domain=""
  local configured_provider="${AGENCY_PUBLIC_TUNNEL_PROVIDER:-auto}"

  if [ "${AGENCY_TUNNEL_CLI_OVERRIDE:-false}" = "true" ]; then
    export AGENCY_TUNNEL_PREFERENCE_SOURCE="cli"
  elif [ "${AGENCY_IGNORE_SAVED_TUNNEL_PREFERENCE:-false}" != "true" ]; then
    preference_file="$(saved_tunnel_preference_path)"
    if [ -f "${preference_file}" ]; then
      python_bin="$(_setup_status_python)"
      if [ -n "${python_bin}" ]; then
        saved_provider="$("${python_bin}" -c '
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    payload = json.load(handle)
print(str(payload.get("provider") or "auto").strip().lower())
' "${preference_file}" 2>/dev/null || true)"
        saved_domain="$("${python_bin}" -c '
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    payload = json.load(handle)
print(str(payload.get("custom_domain") or "").strip().lower())
' "${preference_file}" 2>/dev/null || true)"
      fi
    fi
  fi

  if [ "${AGENCY_TUNNEL_CLI_OVERRIDE:-false}" != "true" ]; then
    case "${saved_provider}" in
      auto|none|ngrok|cloudflare)
        configured_provider="${saved_provider}"
        export AGENCY_TUNNEL_CUSTOM_DOMAIN="${saved_domain}"
        export AGENCY_TUNNEL_PREFERENCE_SOURCE="browser"
        ;;
      *)
        saved_provider=""
        export AGENCY_TUNNEL_PREFERENCE_SOURCE="launcher"
        ;;
    esac
  fi

  if [ -z "${saved_provider}" ] && [ "${AGENCY_TUNNEL_CLI_OVERRIDE:-false}" != "true" ]; then
    export AGENCY_TUNNEL_PREFERENCE_SOURCE="launcher"
  fi

  if [ "${configured_provider}" = "auto" ]; then
    configured_provider="$(detected_tunnel_provider)"
  fi

  export AGENCY_PUBLIC_TUNNEL_PROVIDER="${configured_provider}"
}

public_tunnel_provider_mode() {
  printf '%s\n' "${AGENCY_PUBLIC_TUNNEL_PROVIDER:-auto}"
}

normalize_tunnel_provider() {
  case "$1" in
    none|local)
      printf '%s\n' "none"
      ;;
    ngrok)
      printf '%s\n' "ngrok"
      ;;
    cloudflare)
      printf '%s\n' "cloudflare"
      ;;
    auto)
      printf '%s\n' "auto"
      ;;
    *)
      return 1
      ;;
  esac
}

normalize_tunnel_domain() {
  local domain="$1"

  domain="${domain#https://}"
  domain="${domain#http://}"
  domain="${domain%%/*}"
  domain="${domain%%:*}"
  printf '%s\n' "${domain}"
}

parse_cli() {
  COMMAND="${1:-start}"
  shift $(( $# > 0 ? 1 : 0 ))

  local tunnel_provider_override=""
  local arg=""
  while [ "$#" -gt 0 ]; do
    arg="$1"
    case "${arg}" in
      -local|--local)
        tunnel_provider_override="none"
        ;;
      -cloudflare|--cloudflare)
        tunnel_provider_override="cloudflare"
        ;;
      -ngrok|--ngrok)
        tunnel_provider_override="ngrok"
        ;;
      --tunnel-provider=*)
        tunnel_provider_override="$(normalize_tunnel_provider "${arg#*=}")" || {
          echo "Unknown tunnel provider: ${arg#*=}" >&2
          usage >&2
          return 2
        }
        ;;
      --tunnel-provider)
        shift
        if [ "$#" -eq 0 ]; then
          echo "Missing value for --tunnel-provider" >&2
          usage >&2
          return 2
        fi
        tunnel_provider_override="$(normalize_tunnel_provider "$1")" || {
          echo "Unknown tunnel provider: $1" >&2
          usage >&2
          return 2
        }
        ;;
      --domain=*)
        export AGENCY_TUNNEL_CUSTOM_DOMAIN
        AGENCY_TUNNEL_CUSTOM_DOMAIN="$(normalize_tunnel_domain "${arg#*=}")"
        export AGENCY_TUNNEL_CLI_OVERRIDE="true"
        ;;
      --domain|--tunnel-domain)
        shift
        if [ "$#" -eq 0 ]; then
          echo "Missing value for ${arg}" >&2
          usage >&2
          return 2
        fi
        export AGENCY_TUNNEL_CUSTOM_DOMAIN
        AGENCY_TUNNEL_CUSTOM_DOMAIN="$(normalize_tunnel_domain "$1")"
        export AGENCY_TUNNEL_CLI_OVERRIDE="true"
        ;;
      *)
        echo "Unexpected extra argument: ${arg}" >&2
        usage >&2
        return 2
        ;;
    esac
    shift
  done

  if [ -n "${tunnel_provider_override}" ]; then
    export AGENCY_PUBLIC_TUNNEL_PROVIDER="${tunnel_provider_override}"
    export AGENCY_TUNNEL_CLI_OVERRIDE="true"
  fi
}

print_chat_endpoints() {
  local base_url="$1"

  echo "Discord endpoint: ${base_url}/integrations/conversations/adapters/discord/webhook"
  echo "Telegram endpoint: ${base_url}/integrations/conversations/adapters/telegram/webhook"
  echo "Telegram credential-scoped endpoint: ${base_url}/integrations/conversations/adapters/telegram/webhook?credential_id=<installation_id>"
  echo "WhatsApp endpoint: ${base_url}/integrations/conversations/adapters/whatsapp/webhook"
  echo "Telegram webhook auto-registration: enabled when AGENCY_PUBLIC_WEBHOOK_BASE_URL is provided."
}

_setup_status_python() {
  local python_bin=""

  if command_exists host_python; then
    python_bin="$(host_python 2>/dev/null || true)"
  fi
  if [ -z "${python_bin}" ]; then
    python_bin="$(command -v python3 2>/dev/null || command -v python 2>/dev/null || true)"
  fi
  printf '%s\n' "${python_bin}"
}

setup_next_path() {
  local python_bin=""

  if ! command_exists curl; then
    printf '%s\n' "/setup"
    return 0
  fi

  python_bin="$(_setup_status_python)"
  if [ -z "${python_bin}" ]; then
    printf '%s\n' "/setup"
    return 0
  fi

  curl -fsS --max-time 2 "http://127.0.0.1:${BACKEND_PORT}/setup/status" 2>/dev/null | "${python_bin}" -c '
import json
import sys

try:
    payload = json.load(sys.stdin)
except Exception:
    print("/setup")
    raise SystemExit(0)

path = str(payload.get("next_path") or "").strip()
if not path.startswith("/"):
    path = "/setup"
print(path)
' 2>/dev/null || printf '%s\n' "/setup"
}

startup_url_for_frontend() {
  printf 'http://localhost:%s%s\n' "${FRONTEND_PORT}" "$(setup_next_path)"
}

agency_frontend_reachable() {
  command_exists curl &&
    curl -fsS --max-time 2 "http://127.0.0.1:${FRONTEND_PORT}/login" 2>/dev/null |
      grep -E '<title>(Open )?Agency</title>' >/dev/null
}

# The gateway runs on the Windows host even when the frontend runs in Docker.
# Only an existing USB pairing opts a laptop in. Never pair or open a tunnel here.
workspace_wifi_gateway() {
  local action="$1"
  local script="${FE_DIR}/mobile/wifi.ps1"
  local state="${LOCALAPPDATA:-}/OpenAgency/workspace-wifi"
  local script_win
  if [ -z "${LOCALAPPDATA:-}" ] || [ ! -f "$script" ] || ! command_exists cygpath; then
    return 0
  fi
  if [ "$action" = start ]; then
    [ -f "$state/phone.pem" ] || return 0
    [ "${AGENCY_WORKSPACE_WIFI_AUTO_START:-true}" != false ] || return 0
    # The mobile proxy only targets 127.0.0.1:3000. Never proxy an unrelated port.
    if [ "$FRONTEND_PORT" != 3000 ]; then
      echo "Workspace Wi-Fi skipped. The gateway requires frontend port 3000." >&2
      return 0
    fi
  elif [ ! -f "$state/phone.pem" ] && [ ! -f "$state/gateway.pid" ]; then
    return 0
  fi
  if ! script_win="$(cygpath -aw "$script")" ||
     ! powershell.exe -NoProfile -NonInteractive -File "$script_win" "$action"; then
    echo "Workspace Wi-Fi $action failed. Check the Wi-Fi connection and mobile/wifi.ps1." >&2
  fi
}

record_public_endpoint_if_present() {
  local public_url="$1"
  shift

  if [ -z "${public_url}" ]; then
    return 0
  fi

  "$@" -m app.cli public-endpoint record \
    --provider "$(public_tunnel_provider_mode)" \
    --url "${public_url}" >/dev/null || true
}

clear_public_endpoint() {
  "$@" -m app.cli public-endpoint clear >/dev/null || true
}

run_startup_onboarding_sync() {
  local backend_only_hint="$1"
  local operator_hint="$2"
  shift 2

  if [ "${AGENCY_AUTO_SETUP_AGENTS:-true}" != "true" ]; then
    return 0
  fi

  echo "Running startup onboarding sync checks..."
  set +e
  "$@" main-agent --non-interactive
  local main_status=$?
  local recommended_status=0
  if [ "${main_status}" -eq 0 ]; then
    "$@" recommended-agents
    recommended_status=$?
  fi
  set -e

  if [ "${main_status}" -eq 0 ] && [ "${recommended_status}" -eq 0 ]; then
    echo "Startup onboarding sync checks complete."
    return 0
  fi

  echo "Warning: headless startup sync did not complete." >&2
  echo "Normal local onboarding can continue in the frontend at /setup." >&2
  echo "For backend-only runs, use: ${backend_only_hint}" >&2
  echo "For the operator path, ${operator_hint}" >&2
  if [ "${AGENCY_AUTO_SETUP_AGENTS_STRICT:-false}" = "true" ]; then
    if [ "${main_status}" -ne 0 ]; then
      return "${main_status}"
    fi
    return "${recommended_status}"
  fi
  echo "Continuing startup because AGENCY_AUTO_SETUP_AGENTS_STRICT is not true." >&2
  return 0
}
