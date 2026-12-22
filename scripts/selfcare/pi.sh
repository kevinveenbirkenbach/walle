#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=stage.sh
. "$(dirname "${BASH_SOURCE[0]}")/stage.sh"

settings="$INVENTORY_DIR/selfcare/pi.toml"
[ -f "$settings" ] || fail "$settings is missing; copy scripts/selfcare/example/pi.toml to it and fill it in"
make_stage "$settings"
ask_token "the Pi"
cp -R "$SELFCARE_DIR/boot" "$STAGE/" || fail "could not copy $SELFCARE_DIR/boot"
ansible_pi -m ansible.builtin.copy \
  -a "src=$STAGE/ dest=/usr/local/lib/walle-selfcare.new/ mode=0600 directory_mode=0700" >/dev/null ||
  fail "could not copy the program to $PI_HOST"
bash "$WALLE_ROOT/scripts/pi/run.sh" selfcare/install || fail "the watcher is not installed on $PI_HOST; read the line that starts with FAIL"
say "OK: walle looks after himself on $PI_HOST; next: make setup-lookout LOOKOUT=user@host"
