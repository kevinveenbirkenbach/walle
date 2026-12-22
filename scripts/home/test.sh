#!/usr/bin/env bash
# Param: HOME_LIVE_IMAGE - Home Assistant image the live tests start, the one core pins
set -uo pipefail

[ -n "${HOME_LIVE_IMAGE:-}" ] || { echo "FAIL: HOME_LIVE_IMAGE is empty; give the image, for example make test-home HOME_LIVE_IMAGE=ghcr.io/home-assistant/home-assistant:2026.7" >&2; exit 1; }
[ -n "${PYTHON_BIN:-}" ] || { echo "FAIL: PYTHON_BIN is not set; name a Python 3 with PyYAML and ruamel.yaml" >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "FAIL: docker does not answer on this computer" >&2; exit 1; }

cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
"$PYTHON_BIN" -m unittest discover -v -s tests/home/live -t . </dev/null
