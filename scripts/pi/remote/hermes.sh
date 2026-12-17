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

step "instance state and memory"
incus list "$INSTANCE" --project "$PROJECT" --format csv -c ns
"${IN[@]}" free -h

step "hermes containers"
"${IN[@]}" docker ps -a --filter name=hermes --format '{{.Names}} | {{.Status}} | {{.Image}}'

step "state of each hermes container"
"${IN[@]}" sh -c 'docker ps -aq --filter name=hermes | xargs -r docker inspect --format "{{.Name}} status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} restarts={{.RestartCount}} started={{.State.StartedAt}} finished={{.State.FinishedAt}} health={{if .State.Health}}{{.State.Health.Status}}{{end}}"'

step "error classes in the hermes logs of the last 60 minutes (counts only)"
"${IN[@]}" sh -c 'docker ps -aq --filter name=hermes | xargs -r -n1 docker logs --since 60m 2>&1 | grep -i -o -E "(Traceback|[A-Za-z]+Error|Killed|disk I/O error|database is locked|out of memory|exited with code [0-9]+)" | sort | uniq -c | sort -rn | head -20'
