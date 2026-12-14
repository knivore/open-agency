#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "${1:-}" = "voice-setup" ]; then
    if [ "$#" -ne 1 ]; then
        echo "Usage: ./agency voice-setup" >&2
        exit 2
    fi
    cd "${ROOT_DIR}"
    exec docker compose run --rm --no-deps voice-setup python /install/setup_local_speech.py /models
fi

exec "${ROOT_DIR}/scripts/launcher/run-unix.sh" "$@"
