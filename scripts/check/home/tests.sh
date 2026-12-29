#!/usr/bin/env bash
# Param: HOME_LIVE_IMAGE - Home Assistant image the live tests start, the one core pins
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../.."
export WALLE_ROOT="$PWD" XDG_RUNTIME_DIR="$PWD"
set -a
# shellcheck source=/dev/null
. inventory/config.env.example
set +a
PYTHON_BIN="$(command -v python)"
export PYTHON_BIN
exec make test-home HOME_LIVE_IMAGE="$HOME_LIVE_IMAGE"
