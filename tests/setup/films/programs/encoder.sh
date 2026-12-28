#!/usr/bin/env bash
# Param: $@ - words for ffmpeg; every line that comes in counts as one picture
set -euo pipefail
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "-progress" ]]; then
    report="$2"
  fi
  shift
done
film="$(cat)"
printf 'frame=0\nframe=%s\nprogress=end\n' "$(wc --lines <<<"$film")" >"$report"
printf '%s\n' "$film"
