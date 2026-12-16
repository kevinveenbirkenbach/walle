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

wait_healthy() {
  local status
  for attempt in $(seq 1 36); do
    status="$("${IN[@]}" docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null)"
    echo "$attempt $1 $status"
    [ "$status" = healthy ] && return 0
    sleep 5
  done
  return 1
}

step "postgres data volume"
"${IN[@]}" docker volume inspect -f '{{.Name}} {{.CreatedAt}}' postgres_data || { echo "FAIL: volume postgres_data is gone; starting postgres would create an empty database" >&2; exit 1; }
"${IN[@]}" du -sh /var/lib/docker/volumes/postgres_data/_data

step "drop a stale postgres endpoint a removed container left in its network"
if [ "$("${IN[@]}" docker inspect -f '{{.State.Status}}' postgres)" = created ]; then
  "${IN[@]}" docker rm postgres
fi
if ! "${IN[@]}" docker inspect postgres >/dev/null; then
  "${IN[@]}" docker network disconnect -f postgres postgres || echo "no stale endpoint"
fi

start_postgres() {
  "${IN[@]}" sh -c 'cd /opt/compose/postgres && docker compose up -d'
}

step "start postgres from its deployed compose project"
if ! start_postgres; then
  step "docker still holds the endpoint of the removed container; members of network postgres, then one restart of dockerd"
  "${IN[@]}" docker network inspect -f '{{range .Containers}}{{.Name}} {{end}}' postgres
  "${IN[@]}" systemctl restart docker || exit 1
  start_postgres || exit 1
fi

step "wait for postgres to report healthy (max 180 s)"
wait_healthy postgres || exit 1

step "restart litellm so it reconnects to its database, then wait for healthy (max 180 s)"
"${IN[@]}" docker restart litellm || exit 1
wait_healthy litellm || exit 1
wait_healthy hermes || exit 1

step "postgres recovery lines"
"${IN[@]}" sh -c 'docker logs --since 10m postgres 2>&1 | grep -iE "ready to accept|recover|redo|PANIC|FATAL|No space" | tail -n 10 | cut -c1-200'

step "litellm database errors since the restart"
"${IN[@]}" sh -c 'docker logs --since 5m litellm 2>&1 | grep -ciE "no_db_connection|All connection attempts failed"'

step "containers"
"${IN[@]}" docker ps -a --format '{{.Names}}  {{.Status}}'
