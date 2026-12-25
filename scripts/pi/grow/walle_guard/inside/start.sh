#!/bin/sh
# Param: $1 - folder of Hermes
set -eu
job="$1/skills/charter/care/walle-skill-grow/job.sh"
[ -f "$job" ]
[ -d "$1/scripts" ] || { mkdir "$1/scripts"; chown --reference="$1" "$1/scripts"; }
printf '#!/usr/bin/env bash\nexec bash %s\n' "$job" >"$1/scripts/skill-grow.sh"
chmod 0755 "$1/scripts/skill-grow.sh"
jobs="$(hermes cron list)"
case "$jobs" in
  *skill-grow*) hermes cron resume skill-grow ;;
  *) hermes cron create "5,25,45 * * * *" --name skill-grow --script skill-grow.sh --no-agent --deliver local ;;
esac
