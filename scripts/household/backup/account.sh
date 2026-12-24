#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source=/dev/null
. "$BACKUP_HERE/../../setup/wizard.sh"
require_backup_config

ask_matrix() {
  local answer
  require_news_server
  tell "Sign in to $BACKUP_NEWS_SERVER with the new account, in a private browser window of your Element." \
    "Accept the invitation to the room that shall get the messages." \
    "Then open All settings, Help & About, Advanced, and copy the Access Token." \
    "Close the window and do NOT click Sign out, because that ends the token."
  ask_secret "Access token (you will not see it): "
  [[ "$WIZARD_SECRET" =~ ^[A-Za-z0-9._~+/=-]+$ ]] || fail "this is no access token; nothing was saved"
  answer="$(printf 'url = "%s/_matrix/client/v3/account/whoami"\nheader = "Authorization: Bearer %s"\n' \
    "$BACKUP_NEWS_SERVER" "$WIZARD_SECRET" | secret_request)" || fail "could not reach $BACKUP_NEWS_SERVER; nothing was saved"
  account="$(jq -r '.user_id // empty' <<<"$answer" 2>/dev/null)" ||
    fail "$BACKUP_NEWS_SERVER gave no Matrix answer; check BACKUP_NEWS_SERVER, nothing was saved"
  [[ "$account" =~ $WIZARD_MATRIX_ID ]] || fail "$BACKUP_NEWS_SERVER refused the token; nothing was saved"
}

telegram_answer() {
  printf 'url = "https://api.telegram.org/bot%s/%s"\n' "$WIZARD_SECRET" "$1" | secret_request ||
    fail "could not reach Telegram; nothing was saved"
}

ask_telegram() {
  local answer chats
  tell "Open the chat with @BotFather in Telegram, send /newbot and follow it. It answers with a token."
  ask_secret "Token (you will not see it): "
  [[ "$WIZARD_SECRET" =~ ^[0-9]{5,}:[A-Za-z0-9_-]{30,}$ ]] || fail "this is no bot token; nothing was saved"
  answer="$(telegram_answer getMe)" || exit 1
  account="$(jq -r 'select(.ok == true) | .result.id' <<<"$answer" 2>/dev/null)"
  [ "$account" = "${WIZARD_SECRET%%:*}" ] || fail "Telegram refused the token; nothing was saved"
  tell "Now open the chat with your new bot, tap Start and send it any word. A bot may not write to you before."
  pause
  answer="$(telegram_answer 'getUpdates?timeout=0')" || exit 1
  chats="$(jq -r '[.result[].message // empty | select(.chat.type == "private") | "  \(.chat.id)  \(.chat.first_name // "?" | gsub("[[:cntrl:]]"; ""))"]
    | unique[]' <<<"$answer" 2>/dev/null)"
  [ -n "$chats" ] || fail "nobody has written to the new bot; send it a word and run make backup-account again, nothing was saved"
  tell "These people wrote to the bot. Write your number into BACKUP_NEWS_TO of $WALLE_CONFIG_FILE:" "$chats"
}

[ "$BACKUP_NEWS" != none ] || fail "BACKUP_NEWS is none; set it to matrix or telegram first"
target="$INVENTORY_DIR/host_vars/$PI_HOST.yml"
[ -f "$target" ] || fail "$target is missing; run make render and make provision first"
target="$(readlink -f "$target")" || fail "could not find the file behind $target"
wizard_require
tell "The messages of the backup need an account of their own. Never take walle's account:" \
  "his box knows its token, so a broken walle could silence the alarm about himself."
"ask_$BACKUP_NEWS"
sure="$(ask "Is $account the new account, and neither your own nor walle's? Type yes to go on: ")"
[ "$sure" = yes ] || fail "stopped; nothing was saved. Was it the token of your own account? Then end that session, so that the token stops working"
block="$(vault_secret BACKUP_NEWS_TOKEN)" || exit 1
kept="$(awk '/^\.\.\.[ \r]*$/ {next} /^BACKUP_NEWS_(TOKEN|ACCOUNT):/ {skip = 1; next} /^[^ ]/ {skip = 0} !skip' "$target")" ||
  fail "could not read $target"
printf '%s\nBACKUP_NEWS_ACCOUNT: "%s"\n%s\n' "$kept" "$account" "$block" >"$target.new" || fail "could not write $target.new"
mv "$target.new" "$target" || fail "could not write $target"
say "OK: the token of $account is locked with your vault password in $target; next: make backup-install"
