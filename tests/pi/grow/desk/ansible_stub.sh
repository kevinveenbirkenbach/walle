#!/usr/bin/env bash
# Param: DESK - folder: "calls" collects what runs on the Pi, "new" is the program it gets, "page" what it answers, no page means no answer
# Param: $1... - an ansible ad-hoc call: the Pi, then -m with the module and -a with its arguments
set -euo pipefail
while [ "$1" != -m ]; do shift; done
module="$2"
given="$4"

case "$module" in
  ansible.builtin.copy)
    source="${given#src=}"
    cp -R "${source%% *}" "$DESK/new"
    ;;
  ansible.builtin.script)
    printf '%s\n' "$given" >>"$DESK/calls"
    [ ! -e "$DESK/refuses" ]
    ;;
  ansible.builtin.command)
    printf 'walle | CHANGED | rc=0 >>\n'
    cat "$DESK/page"
    ;;
esac
