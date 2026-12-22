#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

HERE="$WALLE_ROOT/scripts/home"
CONTAINER=homeassistant
[ -f "$INVENTORY_FILE" ] || fail "$INVENTORY_FILE is missing; set walle up first, as the README describes"
[ -f "$HOME_LIVE/stick.yml" ] || fail "$HOME_LIVE/stick.yml is missing; run make setup-home first, it looks for the Zigbee stick"

provision_home() {
  local apps vars="$INVENTORY_DIR/vars/$HOME_HOST.yml"
  if [ -f "$HOME_VARS" ]; then
    say "$HOME_HOST: kept the existing $HOME_VARS"
    return 0
  fi
  "$ANSIBLE_BIN" localhost -i localhost, -c local -m ansible.builtin.template \
    -a "src='$WALLE_ROOT/inventory/host_vars/home.yml.j2' dest='$vars' mode=0600" \
    -e ansible_python_interpreter=auto_silent -e "@$VARS_FILE" -e "INCUS_REMOTE=$INCUS_REMOTE" \
    -e "HOME_PROJECT=$HOME_PROJECT" -e "DOMAIN_PRIMARY=$DOMAIN_PRIMARY" </dev/null || fail "could not render $vars"
  read -r -a apps <<<"$HOME_APPS"
  infinito_cli administration inventory provision "$INVENTORY_DIR" --inventory-file "$INVENTORY_FILE" \
    --host "$HOME_HOST" --vars-file "$vars" --vault-password-file "$VAULT_PASSWORD_FILE" \
    --include "${apps[@]}" </dev/null || fail "could not write the inventory of $HOME_HOST"
}

install_component() {
  tar -C "$HERE" --exclude=__pycache__ -c walle_home |
    in_home docker exec -i "$CONTAINER" sh -c 'mkdir -p /config/custom_components && rm -rf /config/custom_components/walle_home && tar -x -C /config/custom_components' ||
    fail "could not copy walle's part into Home Assistant"
  in_home sh -c 'cat >/root/walle-zigbee-link.sh' <"$HERE/remote/zigbee-link.sh" || fail "could not copy the link script"
  in_home bash -s -- "$CONTAINER" "$(wizard serial)" <"$HERE/remote/install.sh" || fail "Home Assistant does not run with walle's part"
}

give_token() {
  wizard token | in_walle sh -c 'umask 077; mkdir -p /etc/walle && cat >/etc/walle/home-token && chown hermes: /etc/walle/home-token' ||
    fail "could not give walle his token"
  wizard secrets | in_home docker exec -i "$CONTAINER" sh -c 'umask 077; mkdir -p /config/walle_home && cat >/config/walle_home/secrets.yml' ||
    fail "could not give Home Assistant the hash of the token"
}

require_trusted_pi
put_box
provision_home
assert_no_placeholders "$HOME_VARS" "$HOME_PI_VARS"
run_deploy "$PI_HOST" "$PI_LOG"
incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
in_home sh -s -- "home.$DOMAIN_PRIMARY" "$LOCAL_DNS_MARK" <"$WALLE_ROOT/scripts/deploy/etc-hosts.sh" ||
  fail "home.$DOMAIN_PRIMARY does not resolve inside $HOME_HOST"
run_deploy "$HOME_HOST" "$HOME_LOG"
install_component
give_token
if in_walle test -x /usr/bin/python3 && in_walle python3 - list <"$WALLE_ROOT/inner/skills/home/smart-home/scripts/home.py" >/dev/null 2>&1; then
  say "OK: walle reaches his home"
else
  say "walle does not reach his home yet: core still lacks one line, see docs/developer/smart-home.md; the alarms do not need it"
fi
say "OK: $HOME_HOST runs; next: make setup-home"
