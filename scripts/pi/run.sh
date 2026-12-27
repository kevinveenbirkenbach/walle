#!/usr/bin/env bash
# Param: $1 - name of a script under scripts/pi/remote, run as root on the Pi with the instance and its project as first arguments
# Param: $2... - further arguments of that script
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

[ "$#" -ge 1 ] || fail "usage: run.sh <remote script name> [arguments]"
remote="$WALLE_ROOT/scripts/pi/remote/$1.sh"
[ -f "$remote" ] || fail "no remote script $remote"
shift
log="$LOG_DIR/pi-$(basename "$remote" .sh).log"
mkdir -p "$LOG_DIR"
find "$LOG_DIR" -maxdepth 1 -type f '(' -name 'pi-*.log' -o -name ask.log ')' -mtime +7 -delete
exec > >(tee "$log") 2>&1
say "$(basename "$remote") as root on $PI_HOST for $INSTANCE_HOST; log $log"
words="$("$PYTHON_BIN" "$WALLE_ROOT/scripts/pi/words.py" "$remote" "$INSTANCE_HOST" "$INCUS_PROJECT" "$@")"
ANSIBLE_REMOTE_TEMP=/dev/shm ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.script -a "$words"
