#!/usr/bin/env bash
# Param: $1 - file the program for the Pi is written to
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:?usage: build.sh <file>}"
stage="$(mktemp -d)" || exit 1
trap 'rm -rf "$stage"' EXIT
FORGET="$HERE/../../../inner/skills/care/walle-person-forget/scripts"
if ! { mkdir -p "$stage/forget" "$stage/program/walle_backup" &&
  cp "$FORGET"/*.py "$stage/forget/" &&
  cp "$HERE"/pi/walle_backup/*.py "$HERE/pi/in_box/inside.py" "$HERE/pi/in_box/links.py" "$HERE/pi/in_box/messages.sql" "$stage/program/walle_backup/" &&
  python3 -m zipapp "$stage/forget" -m forget:main -o "$stage/program/walle_backup/forget.pyz" &&
  python3 -m zipapp "$stage/program" -m walle_backup.cli:main -o "$OUT"; }; then
  echo "FAIL: could not build $OUT" >&2
  exit 1
fi
