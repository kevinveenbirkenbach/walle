#!/usr/bin/env bash
# Param: $1 - file the program for the Pi is written to
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:?usage: build.sh <file>}"
stage="$(mktemp -d)" || exit 1
trap 'rm -rf "$stage"' EXIT
FORGET="$HERE/../../inner/skills/home/forget-person/scripts/forget.py"
if ! { mkdir "$stage/walle_backup" &&
  cp "$HERE"/pi/walle_backup/*.py "$HERE/pi/in_box/inside.py" "$FORGET" "$stage/walle_backup/" &&
  python3 -m zipapp "$stage" -m walle_backup.cli:main -o "$OUT"; }; then
  echo "FAIL: could not build $OUT" >&2
  exit 1
fi
