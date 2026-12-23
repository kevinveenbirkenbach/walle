#!/usr/bin/env bash
# Param: 1 - folder that lies on a full disk while the command runs
# Param: 2 - folder that gets a copy of it afterwards
# Param: 3 - free bytes of the full disk
# Param: 4 - how many files and folders can still be made there
set -uo pipefail
data=$1
after=$2
free=$3
places=$4
shift 4
cp -a "$data" "$after.before"
mount -t tmpfs -o size=4m,nr_inodes=300 none "$data" || exit 99
cp -a "$after.before/." "$data"
head -c "$free" /dev/zero >"$data/reserve"
cat /dev/zero >"$data/.fill" 2>/dev/null
rm "$data/reserve"
made=0
while : >"$data/.full$made"; do made=$((made + 1)); done 2>/dev/null
for place in $(seq 1 "$places"); do rm "$data/.full$place"; done
"$@"
code=$?
rm "$data"/.fill "$data"/.full*
cp -a "$data" "$after"
exit "$code"
