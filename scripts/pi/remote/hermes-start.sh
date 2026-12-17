#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
IN=(incus exec "$INSTANCE" --project "$PROJECT" --)

step() {
  printf '\n== %s\n' "$1"
}

step "hermes container before"
"${IN[@]}" docker ps -a --filter name=hermes --format '{{.Names}} | {{.Status}}'

step "drop stale network endpoints a hard kill left behind"
networks="$("${IN[@]}" docker inspect hermes --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json, sys; print(" ".join(json.load(sys.stdin)))')"
for network in $networks; do
  echo "network $network"
  "${IN[@]}" docker network disconnect -f "$network" hermes || echo "no stale endpoint in $network"
done

step "start hermes"
"${IN[@]}" docker start hermes || { echo "FAIL: docker start hermes"; exit 1; }

step "wait up to 180 s for hermes to report healthy"
for _ in $(seq 36); do
  "${IN[@]}" docker ps --filter name=hermes --format '{{.Status}}' | grep -q '(healthy)' && break
  sleep 5
done

step "hermes container after"
"${IN[@]}" docker ps -a --filter name=hermes --format '{{.Names}} | {{.Status}}'
