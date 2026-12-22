#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in
# Param: $2 - Incus project of that instance
set -uo pipefail
LIB=/usr/local/lib/walle-selfcare
cd "$LIB" || { echo "FAIL: $LIB is missing; run make setup-selfcare"; exit 1; }
python3 -m walle_selfcare why --root / --instance "$1" --project "$2" --etc /etc/walle-selfcare --var /var/lib/walle-selfcare 2>&1
