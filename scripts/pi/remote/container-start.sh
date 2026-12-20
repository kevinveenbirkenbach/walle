#!/usr/bin/env bash
# Param: $1 - Incus instance of the containers
# Param: $2 - Incus project of that instance
# Param: $3... - containers to recreate from their compose projects, in this order
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
shift 2
IN=(incus exec "$INSTANCE" --project "$PROJECT" --)
[ "$#" -ge 1 ] || { echo "FAIL: name at least one container"; exit 1; }

step() {
  printf '\n== %s\n' "$1"
}

networks_of() {
  "${IN[@]}" docker inspect "$1" --format '{{json .NetworkSettings.Networks}}' | python3 -c 'import json, sys; print(" ".join(json.load(sys.stdin) or {}))'
}

for container in "$@"; do
  step "$container before"
  "${IN[@]}" docker inspect "$container" --format 'status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} finished={{.State.FinishedAt}} error={{printf "%.160s" .State.Error}}' || { echo "FAIL: no container $container"; exit 1; }

  step "$container last server lines (quoted values masked)"
  "${IN[@]}" sh -c "docker logs --tail 15 $container 2>&1 | sed -E 's/\"[^\"]*\"/\"<q>\"/g' | cut -c1-200"

  workdir="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')"
  service="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.service"}}')"
  project="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.project"}}')"
  [ -n "$workdir" ] && [ -n "$service" ] && [ -n "$project" ] || { echo "FAIL: $container carries no compose labels"; exit 1; }
  echo "compose project $project in $workdir, service $service"
  COMPOSE=(incus exec "$INSTANCE" --project "$PROJECT" -- compose --chdir "$workdir" --project "$project" --)

  step "stop and remove $container; its volumes stay"
  "${COMPOSE[@]}" rm -s -f "$service" || { echo "FAIL: compose rm $service"; exit 1; }

  step "drop the endpoint named $container that a hard kill left behind in any network"
  for network in $("${IN[@]}" docker network ls --format '{{.Name}}'); do
    "${IN[@]}" docker network disconnect -f "$network" "$container" 2>/dev/null && echo "dropped stale endpoint in $network"
  done

  step "create $container from its compose project, which attaches its networks"
  "${COMPOSE[@]}" up -d "$service" || { echo "FAIL: compose up $service"; exit 1; }
  echo "networks: $(networks_of "$container")"

  step "wait up to 180 s for $container to report healthy"
  for _ in $(seq 36); do
    "${IN[@]}" docker ps --filter "name=^${container}\$" --format '{{.Status}}' | grep -q '(healthy)' && break
    sleep 5
  done
  "${IN[@]}" docker ps -a --filter "name=^${container}\$" --format '{{.Names}} | {{.Status}}'
done

step "containers"
"${IN[@]}" docker ps -a --format '{{.Names}} | {{.Status}}'
