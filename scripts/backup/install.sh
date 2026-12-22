#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
require_backup_config

PLAYBOOK_BIN="$ANSIBLE_BIN-playbook"
[ -x "$PLAYBOOK_BIN" ] || fail "$PLAYBOOK_BIN is missing; it comes with the ansible of $ANSIBLE_BIN"
grep -q '^BACKUP_KEY:' "$INVENTORY_DIR/host_vars/$PI_HOST.yml" 2>/dev/null ||
  fail "$INVENTORY_DIR/host_vars/$PI_HOST.yml holds no BACKUP_KEY; run make backup-key first"
[ "$BACKUP_NEWS" = none ] || grep -q '^BACKUP_NEWS_TOKEN:' "$INVENTORY_DIR/host_vars/$PI_HOST.yml" ||
  fail "$INVENTORY_DIR/host_vars/$PI_HOST.yml holds no BACKUP_NEWS_TOKEN; run make backup-account first"

BACKUP_STAGE="$(mktemp -d)" || fail "could not create a temporary folder"
export BACKUP_STAGE
trap 'rm -rf "$BACKUP_STAGE"' EXIT
bash "$BACKUP_HERE/build.sh" "$BACKUP_STAGE/walle-backup.pyz" || exit 1
: >"$BACKUP_STAGE/known_hosts"
if [ "$BACKUP_SECOND" != none ]; then
  server="${BACKUP_SECOND#*@}"
  [ "$BACKUP_SECOND_PORT" = 22 ] || server="[$server]:$BACKUP_SECOND_PORT"
  ssh-keygen -F "$server" -f "$SYSTEM_KNOWN_HOSTS" | grep -v '^#' >"$BACKUP_STAGE/known_hosts"
  [ -s "$BACKUP_STAGE/known_hosts" ] ||
    fail "$SYSTEM_KNOWN_HOSTS holds no key of the server of BACKUP_SECOND; log in to it once from this computer and check its key"
fi
require_trusted_pi
(cd "$INFINITO_DIR" && "$PLAYBOOK_BIN" -i "$INVENTORY_FILE" -l "$PI_HOST" \
  --vault-password-file "$VAULT_PASSWORD_FILE" "$BACKUP_HERE/install.yml" </dev/null) ||
  fail "the backup is not installed; the lines above say why"
say "OK: the copies start tonight at 22:00; make backup-now makes the first one at once"
