#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
IN=(incus exec "$INSTANCE" --project "$PROJECT" --)
MASK='s/(sk-|Bearer |syt_|token=|key=|password=)[A-Za-z0-9._~+\/=-]+/\1***/g'

step() {
  printf '\n== %s\n' "$1"
}

step "containers inside $INSTANCE"
"${IN[@]}" docker ps -a --format '{{.Names}}  {{.Status}}'

step "load and memory inside $INSTANCE"
"${IN[@]}" uptime
"${IN[@]}" free -h

step "error, timeout and rate-limit lines of every container (last 30 min, masked, cut to 220 chars)"
for container in $("${IN[@]}" docker ps --format '{{.Names}}'); do
  echo "-- $container"
  "${IN[@]}" docker logs --since 30m "$container" 2>&1 \
    | grep -iE 'error|exception|timeout|timed out|429|rate.?limit|cooldown|fallback|no space|errno' \
    | tail -n 25 | cut -c1-220 | sed -E "$MASK"
done

step "container-removing commands in the hermes log (last 5 h)"
"${IN[@]}" sh -c 'docker logs --since 5h hermes 2>&1 | grep -nE "docker (system |container |volume |image )?(prune|rm)|compose down" | tail -n 15 | cut -c1-200' | sed -E "$MASK"
