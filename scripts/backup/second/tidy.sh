#!/usr/bin/env bash
# Param: $1 - how many months stay, 7 or more
set -uo pipefail
STORE="$HOME/walle-copies"
KEEP="${1:?usage: tidy.sh <months to keep>}"
if [[ ! "$KEEP" =~ ^[0-9]{1,3}$ ]] || [ "$KEEP" -lt 7 ]; then
  echo "FAIL: '$KEEP' is no number of 7 or more" >&2
  exit 1
fi

filled() {
  local month
  for month in "$STORE"/[0-9][0-9][0-9][0-9]-[0-9][0-9]; do
    [ -z "$(find "$month/snapshots" -type f -print -quit 2>/dev/null)" ] || basename "$month"
  done | sort -r
}

mapfile -t months < <(filled)
for month in "${months[@]:$KEEP}"; do
  rm -rf -- "${STORE:?}/$month" || { echo "FAIL: could not delete $month" >&2; exit 1; }
  echo "deleted $month"
done
