#!/usr/bin/env bash
set -uo pipefail
cat "$6" >"$CLIENT_SAW"
exec sleep 60
