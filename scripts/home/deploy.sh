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
  if grep -q '^ansible_connection:' "$HOME_VARS" 2>/dev/null; then
    say "$HOME_HOST: kept the existing $HOME_VARS"
    return 0
  elif [ -f "$HOME_VARS" ]; then
    say "$HOME_HOST: an earlier run stopped halfway, $HOME_VARS is made again"
    rm -f "$HOME_VARS" || fail "could not remove $HOME_VARS"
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

await_home() {
  local state="" deadline=$((SECONDS + INSTANCE_WAIT))
  say "waiting up to $INSTANCE_WAIT s for $HOME_HOST to run"
  while :; do
    state="$(in_home systemctl is-system-running </dev/null 2>&1)"
    [[ "$state" =~ ^(running|degraded)$ ]] && return 0
    [ "$SECONDS" -lt "$deadline" ] || fail "$HOME_HOST does not run after $INSTANCE_WAIT s: ${state##*$'\n'}"
    sleep 5
  done
}

install_component() {
  tar -C "$HERE" --exclude=__pycache__ -c walle_home |
    in_home docker exec -i "$CONTAINER" sh -c 'mkdir -p /config/custom_components && rm -rf /config/custom_components/walle_home && tar -x -C /config/custom_components' ||
    fail "could not copy walle's part into Home Assistant"
  in_home sh -c 'cat >/root/walle-zigbee-link.sh' <"$HERE/remote/zigbee-link.sh" || fail "could not copy the link script"
  in_home bash -s -- "$CONTAINER" "$(wizard serial)" <"$HERE/remote/install.sh" || fail "Home Assistant does not run with walle's part"
}

into_home() {
  in_home docker exec -i "$CONTAINER" sh -c "umask 077; mkdir -p /config/walle_home && cat >/config/walle_home/$1.new && mv /config/walle_home/$1.new /config/walle_home/$1" ||
    fail "could not write $1 into Home Assistant"
}

give_files() {
  local token secrets policy
  token="$(wizard token)" || fail "the token of walle was not made"
  secrets="$(wizard secrets)" || fail "the token of walle was not made"
  in_walle sh -c 'umask 077; mkdir -p /etc/walle && chmod 0755 /etc/walle && cat >/etc/walle/home-token && chown hermes: /etc/walle/home-token' <<<"$token" ||
    fail "could not give walle his token"
  into_home secrets.yml <<<"$secrets"
  if [ -f "$HOME_LIVE/policy.yml" ]; then
    policy="$(wizard policy)" || fail "$HOME_LIVE/policy.yml is not valid"
    into_home policy.yml <<<"$policy"
  fi
}

door_open() {
  local _
  for _ in $(seq 30); do
    in_home docker exec -i "$CONTAINER" python3 -c 'import socket; socket.create_connection(("127.0.0.1", 8092), 3)' </dev/null 2>/dev/null && return 0
    sleep 2
  done
  return 1
}

say_reach() {
  if [ ! -f "$HOME_LIVE/policy.yml" ]; then
    say "the door for walle stays closed until make setup-home opens it"
  elif ! door_open; then
    fail "the door for walle did not open; run make setup-home again"
  elif in_walle python3 - list <"$WALLE_ROOT/inner/skills/home/smart-home/scripts/home.py" >/dev/null 2>&1; then
    say "OK: walle reaches his home"
  else
    say "walle does not reach his home: core lacks one option, see docs/developer/smart-home.md; the alarms do not need it"
  fi
}

require_trusted_pi
put_box
provision_home
assert_no_placeholders "$HOME_VARS" "$HOME_PI_VARS"
run_deploy "$PI_HOST" "$PI_LOG"
incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
await_home
in_home sh -s -- "home.$DOMAIN_PRIMARY" "$LOCAL_DNS_MARK" <"$WALLE_ROOT/scripts/deploy/etc-hosts.sh" ||
  fail "home.$DOMAIN_PRIMARY does not resolve inside $HOME_HOST"
run_deploy "$HOME_HOST" "$HOME_LOG"
install_component
give_files
say_reach
say "Home Assistant: https://home.$DOMAIN_PRIMARY:8443; a computer knows it with the line '$PI_ADDRESS home.$DOMAIN_PRIMARY' in /etc/hosts"
say "OK: $HOME_HOST runs; next: make setup-home"
