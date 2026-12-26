#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
# Param: $3 - new size of the instance's root disk quota, e.g. 120GiB; must fit into its storage pool
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
SIZE="${3:?usage: disk-grow.sh <instance> <project> <size, e.g. 120GiB>}"
[[ "$SIZE" =~ ^[1-9][0-9]*GiB$ ]] || { echo "FAIL: size '$SIZE' must look like 120GiB" >&2; exit 1; }

step() {
  printf '\n== %s\n' "$1"
}

step "root disk quota before"
before="$(incus config device get "$INSTANCE" root size --project "$PROJECT")"
echo "$before"
if [[ "$before" =~ ^([0-9]+)GiB$ ]] && [ "${SIZE%GiB}" -le "${BASH_REMATCH[1]}" ]; then
  echo "FAIL: $SIZE does not grow the current quota $before" >&2
  exit 1
fi

step "set root disk quota to $SIZE"
incus config device set "$INSTANCE" root size="$SIZE" --project "$PROJECT" || { echo "FAIL: incus refused the new size"; exit 1; }
incus config device get "$INSTANCE" root size --project "$PROJECT"

step "instance disk use against the new quota"
incus exec "$INSTANCE" --project "$PROJECT" -- sh -c 'du -xsh / 2>/dev/null'
