#!/usr/bin/env bash
# Param: VARS_FILE INVENTORY_DIR ANSIBLE_BIN PI_HOST INSTANCE_HOST PI_ADDRESS PI_ADMIN_USER DOMAIN_PRIMARY HERMES_FQDN INCUS_REMOTE INCUS_PROJECT HOSTS_SELF_RESOLVE  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

[ -f "$VARS_FILE" ] || fail "$VARS_FILE is missing; copy inventory/vars.example.yml to it and fill it in"
[ -f "$WALLE_ROOT/access.yml" ] || fail "$WALLE_ROOT/access.yml is missing; it lists every access of the box"
mkdir -p "$INVENTORY_DIR/vars" "$INVENTORY_DIR/group_vars"

render() {
  cd "$WALLE_ROOT"
  "$ANSIBLE_BIN" localhost -i localhost, -c local -m ansible.builtin.template \
    -a "src='$1' dest='$2' mode=0600" \
    -e ansible_python_interpreter=auto_silent -e "@$VARS_FILE" -e "{\"ACCESS_FILE\": \"$WALLE_ROOT/access.yml\"}" \
    -e "PI_HOST=$PI_HOST" -e "INSTANCE_HOST=$INSTANCE_HOST" -e "PI_ADDRESS=$PI_ADDRESS" \
    -e "PI_ADMIN_USER=$PI_ADMIN_USER" -e "DOMAIN_PRIMARY=$DOMAIN_PRIMARY" -e "HERMES_FQDN=$HERMES_FQDN" \
    -e "INCUS_REMOTE=$INCUS_REMOTE" -e "INCUS_PROJECT=$INCUS_PROJECT" \
    -e "{\"HOSTS_SELF_RESOLVE\": $HOSTS_SELF_RESOLVE}" </dev/null
  say "rendered $2"
}

[[ "$HOSTS_SELF_RESOLVE" =~ ^(true|false)$ ]] || fail "HOSTS_SELF_RESOLVE must be true or false"
render "$WALLE_ROOT/inventory/host_vars/pi.yml.j2" "$INVENTORY_DIR/vars/$PI_HOST.yml"
render "$WALLE_ROOT/inventory/host_vars/instance.yml.j2" "$INVENTORY_DIR/vars/$INSTANCE_HOST.yml"
render "$WALLE_ROOT/inventory/group_vars/all.yml.j2" "$INVENTORY_DIR/group_vars/all.yml"
say "OK: rendered the templates into $INVENTORY_DIR; next: make provision"
