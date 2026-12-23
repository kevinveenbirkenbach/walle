#!/usr/bin/env bash
# Param: STUB_LOG - file every call is appended to
# Param: STUB_CONFIG - what `compose config --format json` answers
# Param: STUB_VOLUMES - what `docker volume ls` answers
set -uo pipefail
shift 5
echo "$*" >>"$STUB_LOG"
case "$*" in
  "docker inspect"*) exit 1 ;;
  compose*" config --format json") echo "$STUB_CONFIG" ;;
  "docker volume ls"*) [ -z "$STUB_VOLUMES" ] || echo "$STUB_VOLUMES" ;;
  "docker ps --filter"*) echo "Up 5 seconds (healthy)" ;;
esac
exit 0
