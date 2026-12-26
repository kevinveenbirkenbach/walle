#!/usr/bin/env bash
# Param: $1 - install or remove
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
. "$HERE/../config.sh" || exit 1
# shellcheck source=/dev/null
. "$HERE/../lib.sh" || exit 1

BOX="$WALLE_ROOT/scripts/agent/cozmo"
SOURCE=/opt/walle-cozmo/source
IN=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

reach_box() {
  incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
  open_incus_tunnel
  "${IN[@]}" true </dev/null || fail "$INSTANCE_HOST does not answer; run make deploy-instance first"
}

install_robot() {
  local lines
  lines="$(PYTHONPATH="$BOX" "$PYTHON_BIN" "$WALLE_ROOT/scripts/household/cozmo/read_inventory.py" \
    --pi "$INVENTORY_DIR/host_vars/$PI_HOST.yml" --instance "$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml" \
    --instance-host "$INSTANCE_HOST" --vault-password-file "$VAULT_PASSWORD_FILE")" ||
    fail "the inventory does not know the robot yet; run make setup-cozmo first"
  [ -f "$INVENTORY_FILE" ] || fail "$INVENTORY_FILE is missing; run make render and make provision first"
  reach_box
  say "$INSTANCE_HOST: copying the program for the robot"
  "${IN[@]}" rm -rf "$SOURCE" </dev/null || fail "the old program in $INSTANCE_HOST cannot be removed"
  "${IN[@]}" mkdir -p "$SOURCE" </dev/null || fail "$SOURCE cannot be created in $INSTANCE_HOST"
  tar -C "$BOX" --exclude=__pycache__ -cf - . | "${IN[@]}" tar -C "$SOURCE" --no-same-owner -xf - ||
    fail "the program could not be copied into $INSTANCE_HOST"
  say "$INSTANCE_HOST: installing it"
  printf '%s\n' "$lines" | "${IN[@]}" bash "$SOURCE/box/install.sh" || fail "the install in $INSTANCE_HOST failed; read the lines above"
  say "OK: walle-cozmo is installed in $INSTANCE_HOST; put Cozmo on its charger and ask: walle-cozmo status"
  [[ "$(<"$INVENTORY_FILE")" == *svc-ai-speech* ]] ||
    say "NOTE: $INVENTORY_FILE does not name svc-ai-speech, so walle has no voice for Cozmo; docs/household/cozmo.md says how to add it"
}

remove_robot() {
  reach_box
  "${IN[@]}" bash -s <"$BOX/box/remove.sh" || fail "something of walle-cozmo is left in $INSTANCE_HOST; read the lines above"
  say "OK: walle-cozmo is gone from $INSTANCE_HOST; docs/household/cozmo.md names the lines to take out of the inventory"
}

[ "$#" -eq 1 ] || fail "usage: cozmo.sh install|remove"
case "$1" in
  install) install_robot ;;
  remove) remove_robot ;;
  *) fail "cozmo.sh knows install and remove, not '$1'" ;;
esac
