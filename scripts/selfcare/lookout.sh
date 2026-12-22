#!/usr/bin/env bash
# Param: $1 - user@host of the second machine, as this computer reaches it over SSH; the user may use sudo there
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=stage.sh
. "$(dirname "${BASH_SOURCE[0]}")/stage.sh"

lookout="${1:-}"
[[ "$lookout" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*@[A-Za-z0-9][A-Za-z0-9.:-]*$ ]] || fail "LOOKOUT is missing; run make setup-lookout LOOKOUT=user@host"
settings="$INVENTORY_DIR/selfcare/lookout.toml"
[ -f "$settings" ] || fail "$settings is missing; copy scripts/selfcare/example/lookout.toml to it and fill it in"
make_stage "$settings"
ask_token "$lookout"
cp "$SELFCARE_DIR/second/install.sh" "$STAGE/" || fail "could not copy $SELFCARE_DIR/second/install.sh"
for key in sign_key locked_key; do
  ansible_pi -m ansible.builtin.fetch \
    -a "src=/etc/walle-selfcare/$key.pub dest=$STAGE/$key.pub flat=yes fail_on_missing=no" >/dev/null ||
    fail "could not read $key.pub on $PI_HOST"
done
[ -s "$STAGE/sign_key.pub" ] || fail "$PI_HOST has no sign_key.pub; run make setup-selfcare first"

remote=walle-lookout.new
tar -C "$STAGE" -cf - . | ssh -o StrictHostKeyChecking=yes "$lookout" "rm -rf $remote && mkdir -m 700 $remote && tar -C $remote -xf -" ||
  fail "could not copy the program to $lookout; connect once by hand and check its host key first"
ssh -t -o StrictHostKeyChecking=yes "$lookout" "bash $remote/install.sh" </dev/tty || fail "$lookout is not set up; read the line that starts with FAIL"

mkdir -m 700 "$STAGE/pi" || fail "could not make a folder for the host key"
ssh -n -o StrictHostKeyChecking=yes "$lookout" "cat /etc/ssh/ssh_host_*_key.pub" | awk 'NF >= 2 { print "walle-lookout", $1, $2 }' >"$STAGE/pi/known_hosts"
[ -s "$STAGE/pi/known_hosts" ] || fail "could not read the host keys of $lookout"
ansible_pi -m ansible.builtin.copy \
  -a "src=$STAGE/pi/known_hosts dest=/etc/walle-selfcare/known_hosts mode=0600" >/dev/null || fail "could not give $PI_HOST the host key of $lookout"
bash "$WALLE_ROOT/scripts/pi/run.sh" selfcare/join || fail "$PI_HOST cannot leave a sign on $lookout"
say "OK: $lookout notices when walle falls silent"
