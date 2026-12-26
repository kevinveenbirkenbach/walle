#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
# Param: $3 - new size of the storage pool holding the instance's root disk, e.g. 200GiB
set -euo pipefail
INSTANCE="$1"
PROJECT="$2"
SIZE="${3:?usage: pool-grow.sh <instance> <project> <size, e.g. 200GiB>}"
[[ "$SIZE" =~ ^[1-9][0-9]*GiB$ ]] || { echo "FAIL: size '$SIZE' must look like 200GiB" >&2; exit 1; }
POOL="$(incus query "/1.0/instances/$INSTANCE?project=$PROJECT" | python3 -c 'import json, sys; print(json.load(sys.stdin)["expanded_devices"]["root"]["pool"])')"
echo "== growing pool $POOL to $SIZE"
incus storage set "$POOL" size="$SIZE"
incus storage info "$POOL" | grep -E 'space used|total space'
df -h "/var/lib/incus/storage-pools/$POOL"
incus exec "$INSTANCE" --project "$PROJECT" -- df -h /
