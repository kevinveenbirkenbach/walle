#!/usr/bin/env bash
set -uo pipefail
exec /opt/walle-cozmo/venv/bin/python -I -m walle_cozmo "$@"
