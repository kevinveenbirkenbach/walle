#!/usr/bin/env bash
set -uo pipefail
export WALLE_SCREEN_CONFIG=/etc/walle/screen.env
export PYTHONPATH=/usr/local/lib/walle-screen
exec python3 -P -B -m scripts.household.screen.cli "$@"
