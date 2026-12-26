#!/usr/bin/env bash
# Param: BENCH_CALLS - file every call is appended to
# Param: BENCH_DOCKER - folder with the answers of docker
# Param: BENCH_DURING - command that runs once while a clone is checked, or empty
# Param: BENCH_ENDS - folder that is made when the first inspect of docker fails, or unset
set -uo pipefail
name=$(basename "$0")
{
  printf '%s' "$name"
  printf ' %q' "$@"
  echo
} >>"$BENCH_CALLS"
case "$name" in
  sudo) exec "$@" ;;
  setpriv)
    shift 3
    exec "$@"
    ;;
  runuser)
    shift 3
    if [ -n "$BENCH_DURING" ] && mkdir "$BENCH_CALLS.once" 2>/dev/null; then
      bash -c "$BENCH_DURING"
    fi
    exec "$@"
    ;;
  docker)
    [ "$1" = inspect ] && [ -n "${BENCH_ENDS-}" ] && mkdir "$BENCH_ENDS" 2>/dev/null && exit 1
    case "$*" in
      "system df") cat "$BENCH_DOCKER/table" ;;
      "system df --format {{.Type}}|{{.Reclaimable}}") cat "$BENCH_DOCKER/rows" ;;
      "ps --all --quiet --no-trunc") cat "$BENCH_DOCKER/names" ;;
      "inspect "*) cat "$BENCH_DOCKER/containers" ;;
      "volume ls --quiet") cat "$BENCH_DOCKER/volume_names" ;;
      "volume inspect "*) cat "$BENCH_DOCKER/volumes" ;;
      *) exit 1 ;;
    esac
    ;;
esac
