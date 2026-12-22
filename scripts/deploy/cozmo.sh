#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
. "$HERE/../config.sh" || exit 1
# shellcheck source=/dev/null
. "$HERE/../lib.sh" || exit 1

SOURCE=/opt/walle-cozmo/source
IN=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

lines="$(PYTHONPATH="$WALLE_ROOT/scripts/agent/cozmo" "$PYTHON_BIN" "$WALLE_ROOT/scripts/setup/cozmo/read_inventory.py" --pi "$INVENTORY_DIR/host_vars/$PI_HOST.yml" \
  --instance "$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml" --instance-host "$INSTANCE_HOST" \
  --vault-password-file "$VAULT_PASSWORD_FILE")" || fail "the inventory does not know the robot yet; run make setup-cozmo first"

incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
"${IN[@]}" true </dev/null || fail "$INSTANCE_HOST does not answer; run make deploy-instance first"

say "$INSTANCE_HOST: copying the program for the robot"
"${IN[@]}" rm -rf "$SOURCE" </dev/null || fail "the old program in $INSTANCE_HOST cannot be removed"
"${IN[@]}" mkdir -p "$SOURCE" </dev/null || fail "$SOURCE cannot be created in $INSTANCE_HOST"
tar -C "$WALLE_ROOT/scripts/agent/cozmo" --exclude=__pycache__ -cf - . | "${IN[@]}" tar -C "$SOURCE" --no-same-owner -xf - ||
  fail "the program could not be copied into $INSTANCE_HOST"

say "$INSTANCE_HOST: installing it"
printf '%s\n' "$lines" | "${IN[@]}" bash "$SOURCE/box/install.sh" || fail "the install in $INSTANCE_HOST failed; read the lines above"
say "OK: walle-cozmo is installed in $INSTANCE_HOST; put Cozmo on its charger and ask: walle-cozmo status"
