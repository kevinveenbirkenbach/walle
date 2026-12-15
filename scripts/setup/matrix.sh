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

step "1 of 4: sign in as the bot"
tell "The agent needs its own Matrix account, separate from yours. If it has none yet, register one on your Matrix server like any new user." \
  "Then copy that account's access token:" \
  "  1. Open a private browser window and go to your Element, for example https://app.element.io" \
  "  2. Sign in with the bot's account, not with your own." \
  "  3. Click the round picture at the top left, then All settings, then Help & About." \
  "  4. Under Advanced, note the Homeserver address, then click Access Token to show it and copy it." \
  "  5. Close the private window. Do NOT click Sign out: signing out makes the token useless." \
  "The token is the bot's password. Never send it to anybody and never paste it into a chat."
pause

step "2 of 4: homeserver and token"
homeserver="$(ask "Homeserver address as Element shows it (for example https://matrix.example.org): ")"
homeserver="${homeserver%/}"
[[ "$homeserver" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] ||
  fail "'$homeserver' is no homeserver address; it starts with https:// and has no path, for example https://matrix.example.org"
tell "Paste the bot's access token. You will not see it while you paste; that is normal."
ask_secret "Access token: "
[[ "$WIZARD_SECRET" =~ ^[A-Za-z0-9._~+/=-]+$ ]] || fail "this does not look like an access token; copy it again and run the wizard again"
whoami="$(printf 'url = "%s/_matrix/client/v3/account/whoami"\nheader = "Authorization: Bearer %s"\n' \
  "$homeserver" "$WIZARD_SECRET" | secret_request)" || fail "could not reach $homeserver; check the address and your internet connection"
bot="$(printf '%s' "$whoami" | jq -r '.user_id // empty' 2>/dev/null)" ||
  fail "$homeserver gave no Matrix answer; check that the address is your Matrix server and run the wizard again"
if [ -z "$bot" ]; then
  errcode="$(printf '%s' "$whoami" | jq -r '.errcode // "no error code"')"
  fail "$homeserver refused the token ($errcode); copy it again, check that you did not sign the bot out, and run the wizard again"
fi
[[ "$bot" =~ $WIZARD_MATRIX_ID ]] || fail "$homeserver answered with an invalid user id"
say "OK: the token works; it belongs to $bot"
confirm="$(ask "Is $bot the bot's account and not your own? Type yes to go on: ")"
[ "$confirm" = yes ] ||
  fail "stopped. If you pasted the token of your own account, sign that session out in Element so the token stops working, then run the wizard again as the bot"

step "3 of 4: choose who may talk to the agent"
ask_matrix_users "$bot"

step "4 of 4: encrypt the token"
vaulted="$(vault_secret matrix_access_token)"
{
  tell "applications:" "  web-app-hermes:" "    services:" "      hermes:" "        matrix:" \
    "          enabled: true" "          homeserver: \"$homeserver\"" "          user: \"$bot\"" "          allowed_users:"
  printf '            - "%s"\n' "${WIZARD_MATRIX_USERS[@]}"
  tell "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted" | indent 8
} | show_inventory_lines
tell "Does your Matrix server run in your home network? Then also allow the box to reach it: add it under network.lan_egress in access.yml, as README step 7 shows."
say "OK: Matrix set up for $bot with ${#WIZARD_MATRIX_USERS[@]} allowed user(s)"
