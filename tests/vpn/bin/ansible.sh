#!/usr/bin/env bash
# Param: FAKE_PI - folder: "calls" collects the phases, "<phase>" holds the lines the Pi answers, "<phase>.wait" how many seconds it needs first
# Param: $@ - an ansible ad-hoc call; the argument after -a names the script and its phase
set -uo pipefail
while [ "$1" != -a ]; do shift; done
read -r _ phase _ <<<"$2"
printf '%s\n' "$phase" >>"$FAKE_PI/calls"
[ ! -e "$FAKE_PI/$phase.wait" ] || sleep "$(cat "$FAKE_PI/$phase.wait")"
sleep 0.2
printf 'walle | CHANGED => \n    changed: true\n    stdout: |-\n'
awk '{ printf "        %s\n", $0 }' "$FAKE_PI/$phase"
printf '    stdout_lines: <omitted>\n'
