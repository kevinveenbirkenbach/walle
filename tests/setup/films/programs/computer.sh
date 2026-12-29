#!/usr/bin/env bash
# Param: $@ - what the laptop would run under the name this file has
set -euo pipefail
printf '%s %s\n' "${0##*/}" "$*" >>"$CALLS"
images="${0%/*}/images"
case "${0##*/} $*" in
  "docker build "*)
    mkdir -p "$images/names" && printf '%s\n' "$BUILT" | tee -a "$images/all" >"$images/names/$3"
    ;;
  "docker tag "*) cp "$images/names/$2" "$images/names/$3" ;;
  "docker image ls --filter dangling=true "*)
    awk 'NR == FNR { named[$0]; next } !($0 in named)' <(cat "$images"/names/*) <(sort -u "$images/all")
    ;;
  "docker image ls "*" walle-films:latest")
    if [[ -e "$images/names/walle-films" ]]; then cat "$images/names/walle-films"; fi
    ;;
  "docker image inspect "*) grep -q '^docker build ' "$CALLS" ;;
  "docker image rm "*)
    [[ -z "${STUCK:-}" ]] || exit 1
    rm -f "$images/names/$3"
    sed -i "/^$3$/d" "$images/all"
    ;;
  "docker run "*"--gpus=all"*) [[ -n "$HAS_GPU" ]] ;;
  "docker ps "*) printf '%s' "${RUNNING:-}" ;;
  "systemctl --user list-timers "*) echo "the next look" ;;
  "journalctl "*) echo "the last lines" ;;
esac
