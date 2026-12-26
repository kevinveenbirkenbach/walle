#!/usr/bin/env bash
# Param: $1 - tool under scripts/pi, a Python package with a __main__.py, run as root on the Pi in this terminal with the instance and its project as first arguments
# Param: $2... - further arguments of that tool
set -uo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

[ "$#" -ge 2 ] || fail "usage: terminal.sh <tool> <arguments>"
tool="$1"
[ -f "$WALLE_ROOT/scripts/pi/$tool/__main__.py" ] || fail "no tool scripts/pi/$tool/__main__.py"
shift
if ! [ -t 0 ] || ! [ -t 1 ]; then
  fail "this needs a terminal, because it asks its owner"
fi
require_trusted_pi

ship() {
  tar -C "$WALLE_ROOT/scripts/pi" --exclude=__pycache__ -cf - "$tool" | ssh -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" "$PI_TARGET" \
    'folder="$(mktemp -d /tmp/homedisk.XXXXXXXXXX)" && tar -xf - -C "$folder" && printf "%s" "$folder"'
}

folder="$(ship)" || fail "could not copy $tool to $PI_HOST"
[[ "$folder" =~ ^/tmp/homedisk\.[A-Za-z0-9]{10}$ ]] || fail "$PI_HOST answered with something else than the folder of $tool: $(printf '%q' "$folder")"
printf -v arguments '%q ' "$INSTANCE_HOST" "$INCUS_PROJECT" "$@"
ssh -t -o StrictHostKeyChecking=yes -o ServerAliveInterval=30 -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" \
  "$PI_TARGET" "trap 'rm -rf $folder' EXIT HUP INT TERM; cd $folder && sudo python3 -B -m $tool $arguments"
