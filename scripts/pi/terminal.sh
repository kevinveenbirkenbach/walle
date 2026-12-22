#!/usr/bin/env bash
# Param: $1 - tool under scripts/pi, a folder with a __main__.py, run as root on the Pi in this terminal with the instance and its project as first arguments
# Param: $2... - further arguments of that tool
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

[ "$#" -ge 2 ] || fail "usage: terminal.sh <tool> <arguments>"
tool="$WALLE_ROOT/scripts/pi/$1"
[ -f "$tool/__main__.py" ] || fail "no tool $tool/__main__.py"
shift
if ! [ -t 0 ] || ! [ -t 1 ]; then
  fail "this needs a terminal, because it asks its owner"
fi
require_trusted_pi

ship() {
  tar -C "$tool" --exclude=__pycache__ -cf - . | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" "$PI_TARGET" \
    'folder="$(mktemp -d)" && tar -xf - -C "$folder" && printf "%s" "$folder"'
}

folder="$(ship)" || fail "could not copy $tool to $PI_HOST"
[ -n "$folder" ] || fail "$PI_HOST named no folder for $tool"
printf -v arguments '%q ' "$INSTANCE_HOST" "$INCUS_PROJECT" "$@"
ssh -t -o StrictHostKeyChecking=yes -o ServerAliveInterval=30 -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" \
  "$PI_TARGET" "trap 'rm -rf $folder' EXIT HUP INT TERM; sudo python3 -B $folder $arguments"
