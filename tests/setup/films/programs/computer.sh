#!/usr/bin/env bash
# Param: $@ - what the laptop would run under the name this file has
set -euo pipefail
printf '%s %s\n' "${0##*/}" "$*" >>"$CALLS"
case "${0##*/} $*" in
  "docker image inspect "*) grep -q '^docker build ' "$CALLS" ;;
  "docker image rm "*) [[ -z "${STUCK:-}" ]] ;;
  "docker run "*"--gpus=all"*) [[ -n "$HAS_GPU" ]] ;;
  "docker ps "*) printf '%s' "${RUNNING:-}" ;;
  "systemctl --user list-timers "*) echo "the next look" ;;
  "journalctl "*) echo "the last lines" ;;
esac
