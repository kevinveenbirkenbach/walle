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

mounted_volumes() {
  python3 -c 'import json, sys; c = json.load(sys.stdin); print("\n".join(sorted({c["volumes"][m["source"]]["name"] if m.get("source") else "a volume without a name at " + m["target"] for s in c["services"].values() for m in s.get("volumes") or [] if m["type"] == "volume"})))'
}

service_of() {
  python3 -c 'import json, sys; print(next((n for n, s in json.load(sys.stdin)["services"].items() if s.get("container_name", n) == sys.argv[1]), ""))' "$1"
}

for container in "$@"; do
  step "$container before"
  if "${IN[@]}" docker inspect "$container" --format 'status={{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}} finished={{.State.FinishedAt}} error={{printf "%.160s" .State.Error}}'; then
    step "$container error classes in its last 200 log lines (counts only, no log text)"
    "${IN[@]}" sh -c "docker logs --tail 200 $container 2>&1 | grep -i -o -E '(Traceback|[A-Za-z]+Error|FATAL|PANIC|Killed|No space left|out of memory|exited with code [0-9]+)' | sort | uniq -c | sort -rn | head -20"

    workdir="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')"
    service="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.service"}}')"
    project="$("${IN[@]}" docker inspect "$container" --format '{{index .Config.Labels "com.docker.compose.project"}}')"
    [ -n "$workdir" ] && [ -n "$service" ] && [ -n "$project" ] || { echo "FAIL: $container carries no compose labels"; exit 1; }
    services=("$service")
    echo "compose project $project in $workdir, service $service"
    COMPOSE=(incus exec "$INSTANCE" --project "$PROJECT" -- compose --chdir "$workdir" --project "$project" --)

    step "stop and remove $container; its volumes stay"
    "${COMPOSE[@]}" rm -s -f "$service" || { echo "FAIL: compose rm $service"; exit 1; }
  else
    workdir="/opt/compose/$container"
    project="$container"
    echo "no container $container: recreating its deployed compose project $project in $workdir"
    COMPOSE=(incus exec "$INSTANCE" --project "$PROJECT" -- compose --chdir "$workdir" --project "$project" --)

    step "every volume $project mounts has a name and is still present, so no empty database is created"
    config="$("${COMPOSE[@]}" config --format json)" || { echo "FAIL: no compose project in $workdir"; exit 1; }
    needed="$(mounted_volumes <<<"$config")" || { echo "FAIL: cannot read the volumes of $project"; exit 1; }
    present="$("${IN[@]}" docker volume ls -q)" || { echo "FAIL: docker volume ls"; exit 1; }
    missing="$(printf '%s\n' "$needed" | grep -vxF -f <(printf '%s\n' "$present"))"
    echo "needed: ${needed:-none}; missing: ${missing:-none}"
    [ -z "$missing" ] || { echo "FAIL: volumes of $project are gone or cannot be found again; starting it would create empty ones"; exit 1; }
    service="$(service_of "$container" <<<"$config")" && [ -n "$service" ] || { echo "FAIL: no service of $project creates $container"; exit 1; }
    services=("$service")
    echo "service $service"
  fi

  step "drop the endpoint named $container that a hard kill left behind in any network"
  for network in $("${IN[@]}" docker network ls --format '{{.Name}}'); do
    "${IN[@]}" docker network disconnect -f "$network" "$container" 2>/dev/null && echo "dropped stale endpoint in $network"
  done

  step "create $container from its compose project, which attaches its networks"
  "${COMPOSE[@]}" up -d "${services[@]}" || { echo "FAIL: compose up $project ${services[*]}"; exit 1; }
  echo "networks: $(networks_of "$container")"

  step "wait up to 600 s, the longest start period of the stack, for $container to report healthy"
  healthy=false
  for _ in $(seq 120); do
    "${IN[@]}" docker ps --filter "name=^${container}\$" --format '{{.Status}}' | grep -q '(healthy)' && { healthy=true; break; }
    sleep 5
  done
  "${IN[@]}" docker ps -a --filter "name=^${container}\$" --format '{{.Names}} | {{.Status}}'
  $healthy || { echo "FAIL: $container did not report healthy within 600 s; the containers after it were not touched"; exit 1; }
done

step "containers"
"${IN[@]}" docker ps -a --format '{{.Names}} | {{.Status}}'
