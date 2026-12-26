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

step "containers inside $INSTANCE"
"${IN[@]}" docker ps -a --format '{{.Names}}  {{.Status}}'

step "load and memory inside $INSTANCE"
"${IN[@]}" uptime
"${IN[@]}" free -h

CLASSES=(error exception timeout 'timed out' 429 'rate.?limit' cooldown fallback 'no space' errno)

step "count of matching log lines per error class and container (last 30 min, no message text)"
for container in $("${IN[@]}" docker ps --format '{{.Names}}'); do
  echo "-- $container"
  logs="$("${IN[@]}" docker logs --since 30m "$container" 2>&1)"
  for class in "${CLASSES[@]}"; do
    count="$(printf '%s\n' "$logs" | grep -ciE "$class")"
    [ "$count" -eq 0 ] || echo "$class: $count"
  done
done

step "count of container-removing commands in the hermes log (last 5 h, no message text)"
"${IN[@]}" sh -c 'docker logs --since 5h hermes 2>&1 | grep -cE "docker (system |container |volume |image )?(prune|rm)|compose down"'
