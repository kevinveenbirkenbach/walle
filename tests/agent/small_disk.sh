#!/usr/bin/env bash
# Param: 1 - folder that lies on a full disk while the command runs
# Param: 2 - folder that gets a copy of it afterwards
# Param: 3 - free bytes of the full disk
set -uo pipefail
data=$1
after=$2
free=$3
shift 3
cp -a "$data" "$after.before"
mount -t tmpfs -o size=4m none "$data" || exit 99
cp -a "$after.before/." "$data"
head -c "$free" /dev/zero >"$data/reserve"
cat /dev/zero >"$data/fill" 2>/dev/null
rm "$data/reserve"
"$@"
code=$?
rm "$data/fill"
cp -a "$data" "$after"
exit "$code"
