#!/usr/bin/env bash
# Param: $1 - your own login on the server of BACKUP_SECOND that may use sudo, such as anna@server
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
require_backup_config

ADMIN="${1:-}"
[ "$BACKUP_SECOND" != none ] || fail "BACKUP_SECOND is none; write <user>@<server> there first"
[[ "$ADMIN" =~ ^[a-z_][a-z0-9_-]{0,31}@[A-Za-z0-9][A-Za-z0-9.-]*$ ]] ||
  fail "ADMIN '$ADMIN' is no login such as anna@server; use make backup-second ADMIN=<your login>@<server>"
public="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.command \
  -a "cat /etc/walle-backup/second_key.pub" | grep -m1 '^ssh-ed25519 ')" ||
  fail "the Pi has no key for the second place yet; run make backup-install first"
[[ "$public" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._-]+)?$ ]] || fail "the Pi gave no clean public key"
login=(-o "UserKnownHostsFile=$SYSTEM_KNOWN_HOSTS" -o StrictHostKeyChecking=yes)
work="$(ssh -n "${login[@]}" -p "$BACKUP_SECOND_PORT" "$ADMIN" mktemp -d)" || fail "could not log in as $ADMIN"
[[ "$work" =~ ^/[A-Za-z0-9._/-]+$ ]] || fail "the server gave no temporary folder"
scp -q "${login[@]}" -P "$BACKUP_SECOND_PORT" "$BACKUP_HERE"/second/*.sh "$ADMIN:$work/" || fail "could not copy the scripts"
ssh -t "${login[@]}" -p "$BACKUP_SECOND_PORT" "$ADMIN" \
  "sudo bash $work/setup.sh '${BACKUP_SECOND%@*}' '$public'; status=\$?; rm -rf $work; exit \$status" ||
  fail "the second place is not ready; the lines above say why"
say "OK: the second place is ready; make backup-now sends the first copy"
