#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR source=../setup/wizard.sh
. "$BACKUP_HERE/../setup/wizard.sh"

normal() {
  tr -d ' -' <<<"$1" | tr '[:lower:]' '[:upper:]' | sed 's/..../&-/g; s/-$//'
}

target="$INVENTORY_DIR/host_vars/$PI_HOST.yml"
[ -f "$target" ] || fail "$target is missing; run make render and make provision first"
grep -q '^BACKUP_KEY:' "$target" &&
  fail "$target holds a BACKUP_KEY already; another key could not open the copies you have"
wizard_require

tell "Every copy is locked with one key. Without it nobody can open a copy, and nobody can give it back to you." \
  "Do you have the key on paper from an earlier setup? Then type it now. Otherwise press Enter for a new one."
old="$(ask "Key from your paper, or Enter: ")"
if [ -n "$old" ]; then
  key="$(normal "$old")"
else
  key="$(normal "$(head -c 20 /dev/urandom | base32)")"
  tell "" "Write this key on paper now and keep the paper in another place than the Pi:" "" "    $key" ""
  again="$(ask "Type the key from your paper, so that you know it is right: ")"
  [ "$(normal "$again")" = "$key" ] || fail "that is another key; nothing was saved, run make backup-key again"
fi
[[ "$key" =~ ^([A-Z2-7]{4}-){7}[A-Z2-7]{4}$ ]] || fail "this is no key: it has 8 groups of 4 signs, only A to Z and 2 to 7"
WIZARD_SECRET="$key"
block="$(vault_secret BACKUP_KEY)" || exit 1
[ -z "$(tail -c1 "$target")" ] || echo >>"$target"
printf '%s\n' "$block" >>"$target" || fail "could not write $target"
say "OK: the key is locked with your vault password in $target; next: make backup-install"
