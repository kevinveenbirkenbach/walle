#!/usr/bin/env bash
# Param: $1 - the day of the copy to bring back, such as 2026-12-21, or its day and time, such as 2026-12-21T22:00
# Param: $2 - no to replace the present state without a copy of it, for a full data disk or a state nobody trusts
# Param: $3 - empty to put an empty folder in the copy where the folder of a deleted person is a link that leads nowhere
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
require_backup_config

DATE="${1:-}"
[[ "$DATE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}(T[0-9]{2}:[0-9]{2})?$ ]] ||
  fail "DATE '$DATE' is no day such as 2026-12-21; make backup-list shows the copies, then use make backup-restore DATE=<day>"
unsaved=()
case "${2:-}" in
  "") ;;
  no) unsaved=(--unsaved) ;;
  *) fail "SAVE '$2' is not no; leave it out to save the present state first" ;;
esac
emptied=()
case "${3:-}" in
  "") ;;
  empty) emptied=(--empty-links) ;;
  *) fail "LINKS '$3' is not the word empty; use LINKS=empty only when a restore asked for it" ;;
esac
(exec </dev/tty) 2>/dev/null || fail "a restore needs a terminal, because you type the date again"
plan="$(on_pi plan "$DATE" "${unsaved[@]}")"
planned=$?
printf '%s\n' "$plan"
[ "$planned" -eq 0 ] || fail "nothing was replaced"
copy="$(sed -n 's/^copy: //p' <<<"$plan")"
[[ "$copy" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$ ]] || fail "the Pi named no copy; nothing was replaced"
read -r -p "Type the date again to replace all of this (anything else stops): " typed </dev/tty
[ "$typed" = "${DATE%T*}" ] || fail "'$typed' is not ${DATE%T*}; nothing was replaced"
say "bringing back the copy of $copy; walle keeps running while the copy is checked, then he is away for some minutes"
on_pi restore "$copy" "$typed" "${unsaved[@]}" "${emptied[@]}" || fail "the copy was not brought back; the lines above say why and how walle is now"
