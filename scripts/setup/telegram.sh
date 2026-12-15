#!/usr/bin/env bash
# Param: ANSIBLE_VAULT_BIN VAULT_PASSWORD_FILE INVENTORY_DIR INSTANCE_HOST  see config.sh; read through wizard.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

wizard_require

ids=()
names=()
last_update=""

telegram_call() {
  printf 'url = "https://api.telegram.org/bot%s/%s"\n' "$WIZARD_SECRET" "$1" | secret_request
}

telegram_ok() {
  printf '%s' "$1" | jq -e '.ok == true' >/dev/null 2>&1
}

telegram_error() {
  printf '%s' "$1" | jq -r '.description // "no answer"' 2>/dev/null || printf 'no answer\n'
}

fetch_senders() {
  local updates id name
  updates="$(telegram_call 'getUpdates?timeout=0')" || fail "could not reach Telegram; check your internet connection"
  telegram_ok "$updates" ||
    fail "Telegram refused to list the messages ($(telegram_error "$updates")); stop every program that already uses this bot, for example the agent, and run the wizard again"
  last_update="$(printf '%s' "$updates" | jq -r '[.result[].update_id] | max // empty')"
  ids=()
  names=()
  while IFS=$'\t' read -r id name; do
    [ -n "$id" ] || continue
    ids+=("$id")
    names+=("$name")
  done < <(printf '%s' "$updates" | jq -r '.result[] | (.message // .edited_message // empty) | .from // empty
      | select(.is_bot | not) | [(.id | tostring), ((.first_name // "?") | gsub("[[:cntrl:]]"; ""))] | @tsv' |
    sort -u -t $'\t' -k1,1)
}

list_senders() {
  local i
  if [ "${#ids[@]}" -eq 0 ]; then
    tell "Nobody has written to @$bot yet. Wait a moment, then press Enter again."
    return 0
  fi
  tell "These people have written to @$bot so far:"
  for i in "${!ids[@]}"; do
    printf '  %d) %s (Telegram user id %s)\n' "$((i + 1))" "${names[$i]}" "${ids[$i]}"
  done
}

step "1 of 5: create the bot"
tell "The agent gets its own Telegram bot. You create it in the Telegram app on your phone or computer:" \
  "  1. Search for @BotFather (it has a blue check mark) and open the chat with it." \
  "  2. Send: /newbot" \
  "  3. BotFather asks for a name. Type any name people will see, for example: Our House Robot" \
  "  4. BotFather asks for a username. It must end in 'bot', for example: our_house_robot_bot" \
  "     If the name is taken, try another one." \
  "  5. BotFather answers with a token: a long line like 123456789:AAH... Keep that chat open." \
  "The token is the bot's password. Never send it to anybody and never paste it into a chat."
pause

step "2 of 5: paste the token"
tell "Copy the token from BotFather's message and paste it here. You will not see it while you paste; that is normal."
ask_secret "Token: "
[[ "$WIZARD_SECRET" =~ ^[0-9]{5,}:[A-Za-z0-9_-]{30,}$ ]] ||
  fail "this does not look like a bot token (digits, a colon, then about 35 letters); copy it again from BotFather and run the wizard again"
me="$(telegram_call getMe)" || fail "could not reach Telegram; check your internet connection"
telegram_ok "$me" || fail "Telegram refused the token ($(telegram_error "$me")); copy it again from BotFather and run the wizard again"
bot="$(printf '%s' "$me" | jq -r '.result.username')"
say "OK: the token works; it belongs to the bot @$bot"

step "3 of 5: say hello to the bot"
tell "Privacy note: this wizard reads the numeric Telegram user ID and the first name of everybody who writes to @$bot," \
  "only to build the list of people allowed to talk to the agent. It keeps them in memory, and only the IDs you pick end up in the inventory." \
  "Tell the people you ask to write to the bot about this before they do." \
  "" \
  "Now everybody who should be allowed to talk to the agent does this on their own phone:" \
  "  1. Open Telegram and search for @$bot, or open https://t.me/$bot" \
  "  2. Tap Start, or send any message, for example: hello" \
  "The bot does not answer yet; that is normal. It only collects who wrote."
while :; do
  choice="$(ask "Press Enter to see who has written, or type done when everybody is listed: ")"
  if [ "$choice" = "done" ]; then
    break
  fi
  fetch_senders
  list_senders
done
[ "${#ids[@]}" -gt 0 ] || fail "nobody has written to @$bot yet; run the wizard again and press Enter after the messages were sent"

step "4 of 5: choose who may talk to the agent"
tell "Only the people you choose here can give the agent orders over Telegram. The bot ignores everybody else."
list_senders
while :; do
  read -r -a picks -p "Type the numbers of the allowed people, separated by spaces (for example: 1 2): " </dev/tty
  allowed=()
  valid=true
  for pick in "${picks[@]}"; do
    if [[ "$pick" =~ ^[0-9]+$ ]] && [ "$pick" -ge 1 ] && [ "$pick" -le "${#ids[@]}" ]; then
      id="${ids[$((pick - 1))]}"
      [[ " ${allowed[*]} " == *" $id "* ]] || allowed+=("$id")
    else
      tell "'$pick' is not a number from the list."
      valid=false
    fi
  done
  if [ "$valid" = true ] && [ "${#allowed[@]}" -gt 0 ]; then
    break
  fi
  tell "Please try again."
done
if [ -n "$last_update" ]; then
  telegram_call "getUpdates?timeout=0&offset=$((last_update + 1))" >/dev/null ||
    tell "Could not clear the hello messages; the agent may answer them once it starts."
fi

step "5 of 5: encrypt the token"
vaulted="$(vault_secret telegram_bot_token)"
allowed_list="$(printf '%s, ' "${allowed[@]}")"
{
  tell "applications:" "  web-app-hermes:" "    services:" "      hermes:" "        telegram:" \
    "          enabled: true" "          allowed_users: [${allowed_list%, }]" "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted" | indent 8
} | show_inventory_lines
say "OK: Telegram set up for @$bot with ${#allowed[@]} allowed user(s)"
