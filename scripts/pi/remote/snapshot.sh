#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
# Param: $3 - snapshot name, e.g. pre-deploy-20261216-1448
set -euo pipefail
INSTANCE="$1"
PROJECT="$2"
NAME="${3:?usage: snapshot.sh <instance> <project> <name>}"
[[ "$NAME" =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || { echo "FAIL: snapshot name '$NAME' must match ^[a-z0-9][a-z0-9-]{0,62}\$" >&2; exit 1; }
incus snapshot create "$INSTANCE" "$NAME" --project "$PROJECT"
incus snapshot list "$INSTANCE" --project "$PROJECT" -f compact
incus snapshot list "$INSTANCE" --project "$PROJECT" -f csv -c n | grep -qx "$NAME"
echo "== snapshot $NAME of $INSTANCE is listed"
