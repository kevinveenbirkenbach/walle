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

step "postgres container state"
"${IN[@]}" docker inspect postgres --format 'status={{.State.Status}} health={{.State.Health.Status}} restarts={{.RestartCount}} started={{.State.StartedAt}}'

step "last health check results (exit code and first 160 characters)"
"${IN[@]}" docker inspect postgres --format '{{range .State.Health.Log}}{{.ExitCode}} {{printf "%.160s" .Output}}{{"\n"}}{{end}}'

step "health check command"
"${IN[@]}" docker inspect postgres --format '{{json .Config.Healthcheck.Test}}'

step "postgres server lines of the last 3 h: startup, recovery and failures (quoted values masked)"
"${IN[@]}" sh -c 'docker logs --since 3h postgres 2>&1 | grep -E "FATAL|PANIC|ERROR|ready to accept|recover|redo|checkpoint|shut|No space|could not" | sed -E "s/\"[^\"]*\"/\"<q>\"/g" | tail -n 25 | cut -c1-200'

step "disk of the docker volumes inside the instance"
"${IN[@]}" df -h /var/lib/docker
