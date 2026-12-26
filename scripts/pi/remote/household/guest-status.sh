#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"

incus exec "$INSTANCE" --project "$PROJECT" -- walle-guest status
