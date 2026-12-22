#!/usr/bin/env bash
# Param: FAKE_PI - folder: "calls" collects the phases, "<phase>" holds the lines the Pi answers, "<phase>.wait" makes it take 20 seconds
# Param: $@ - an ansible ad-hoc call; the argument after -a names the script and its phase
set -uo pipefail
while [ "$1" != -a ]; do shift; done
read -r _ phase _ <<<"$2"
printf '%s\n' "$phase" >>"$FAKE_PI/calls"
[ ! -e "$FAKE_PI/$phase.wait" ] || sleep 20
sleep 0.2
printf 'walle | CHANGED => {\n    "stdout": "'
awk '{ printf "%s\\r\\n", $0 }' "$FAKE_PI/$phase"
printf '",\n    "stdout_lines": [\n'
awk '{ printf "        \"%s\",\n", $0 }' "$FAKE_PI/$phase"
printf '    ]\n}\n'
