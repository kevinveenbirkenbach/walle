#!/usr/bin/env bash
# Param: HOME_LIVE_IMAGE - Home Assistant image the live tests start, the one core pins
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

[ -n "${HOME_LIVE_IMAGE:-}" ] || fail "HOME_LIVE_IMAGE is empty; give the image, for example make test-home HOME_LIVE_IMAGE=ghcr.io/home-assistant/home-assistant:2026.7"
docker info >/dev/null 2>&1 || fail "docker does not answer on this computer"

cd "$WALLE_ROOT" || exit 1
"$PYTHON_BIN" -m unittest discover -v -s tests/home/live -t . </dev/null
