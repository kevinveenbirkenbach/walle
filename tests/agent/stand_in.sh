#!/usr/bin/env bash
# Param: BENCH_CALLS - file every call is appended to
# Param: BENCH_DOCKER - folder with the answers of docker
# Param: BENCH_DURING - command that runs once while a clone is checked, or empty
set -uo pipefail
name=$(basename "$0")
printf '%s' "$name" >>"$BENCH_CALLS"
printf ' %q' "$@" >>"$BENCH_CALLS"
echo >>"$BENCH_CALLS"
case "$name" in
  sudo) exec "$@" ;;
  runuser)
    shift 3
    if [ -n "$BENCH_DURING" ] && mkdir "$BENCH_CALLS.once" 2>/dev/null; then
      bash -c "$BENCH_DURING"
    fi
    exec "$@"
    ;;
  docker)
    case "$*" in
      "system df") cat "$BENCH_DOCKER/table" ;;
      "system df --format {{.Type}}|{{.Reclaimable}}") cat "$BENCH_DOCKER/rows" ;;
      *) exit 1 ;;
    esac
    ;;
esac
