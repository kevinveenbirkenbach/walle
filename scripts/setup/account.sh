#!/usr/bin/env bash
# Param: ANSIBLE_VAULT_BIN VAULT_PASSWORD_FILE INVENTORY_DIR INSTANCE_HOST  see config.sh; read through wizard.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

# Param: $1 prompt  $2 label  $3 example  prints the validated https address without a trailing slash
ask_https_address() {
  local address
  address="$(ask "$1")"
  address="${address%/}"
  [[ "$address" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] ||
    fail "'$address' is no $2 address; it starts with https:// and has no path, for example $3"
  printf '%s' "$address"
}

wizard_require
matrix_id='^@[A-Za-z0-9._=/+-]+:[A-Za-z0-9.-]+(:[0-9]{1,5})?$'

step "1 of 5: what you need before you start"
tell "The agent signs in with its own account, the same way you sign in to your cloud. You give the wizard only the account's user name and password." \
  "Before you go on, check these three things:" \
  "  1. The account already exists on your single sign-on (Keycloak), for example the user walle. Create it there first if it does not." \
  "  2. Open your Nextcloud in a browser and sign in with that account once. This creates its files and proves the password works." \
  "  3. Two-factor login is switched off for this account; a program cannot type the second code." \
  "The password is the agent's key to its account. Never send it to anybody and never paste it into a chat. The wizard asks for it only in this window, does not show it and stores it only encrypted."
pause

step "2 of 5: addresses and account"
homeserver="$(ask_https_address "Matrix server address (for example https://matrix.example.org): " "Matrix server" "https://matrix.example.org")"
nextcloud="$(ask_https_address "Nextcloud address (for example https://cloud.example.org): " "Nextcloud" "https://cloud.example.org")"
account="$(ask "Account user name on your single sign-on (for example walle): ")"
[[ "$account" =~ ^[a-z0-9._=-]+$ ]] ||
  fail "'$account' is no user name; use only small letters, digits and . _ = -"
host="${homeserver#https://}"
host="${host%%:*}"
suggestion="@$account:${host#matrix.}"
bot="$(ask "Matrix ID of the account [$suggestion] (press Enter to accept): ")"
bot="${bot:-$suggestion}"
[[ "$bot" =~ $matrix_id ]] || fail "'$bot' is no Matrix ID; it looks like @name:example.org"
tell "Type the account's password. You will not see it while you type; that is normal."
ask_secret "Password: "

step "3 of 5: test the sign-in"
login_body="$(printf '%s' "$WIZARD_SECRET" | jq -Rrs --arg user "$bot" --arg url "$homeserver/_matrix/client/v3/login" \
  '{type: "m.login.password", identifier: {type: "m.id.user", user: $user}, password: ., initial_device_display_name: "walle setup check"}
   | tojson as $json
   | "url = \($url | tojson)\nheader = \"Content-Type: application/json\"\ndata = \($json | tojson)"')"
login="$(printf '%s\n' "$login_body" | secret_request)" ||
  fail "could not reach $homeserver; check the address and your internet connection"
unset login_body
token="$(printf '%s' "$login" | jq -r '.access_token // empty' 2>/dev/null)" ||
  fail "$homeserver gave no Matrix answer; check that the address is your Matrix server and run the wizard again"
if [ -z "$token" ]; then
  errcode="$(printf '%s' "$login" | jq -r '.errcode // "no error code"')"
  fail "Matrix refused the sign-in of $bot ($errcode). Either the user name or the password is wrong, or this server lets this account sign in only through the single sign-on page; then use make setup-matrix with an access token instead"
fi
unset login
[[ "$token" =~ ^[A-Za-z0-9._~+/=-]+$ ]] || fail "$homeserver answered with an invalid token"
printf 'url = "%s/_matrix/client/v3/logout"\nrequest = "POST"\nheader = "Authorization: Bearer %s"\ndata = "{}"\noutput = "/dev/null"\n' \
  "$homeserver" "$token" | secret_request ||
  tell "Note: the test device of $bot could not be signed out again; remove it in Element under All settings, then Sessions."
unset token
say "OK: Matrix accepts the password of $bot"

dav_config="$(printf '%s' "$WIZARD_SECRET" | jq -Rrs --arg user "$account" --arg url "$nextcloud/remote.php/dav/files/$account/" \
  '"url = \($url | tojson)\nrequest = \"PROPFIND\"\nheader = \"Depth: 0\"\nuser = \(($user + ":" + .) | tojson)\noutput = \"/dev/null\"\nwrite-out = \"%{http_code}\""')"
dav_code="$(printf '%s\n' "$dav_config" | secret_request)" ||
  fail "could not reach $nextcloud; check the address and your internet connection"
unset dav_config
case "$dav_code" in
207) say "OK: Nextcloud accepts the password of $account" ;;
401) fail "Nextcloud answered 401: the password is wrong, or two-factor login is on for $account; switch it off for this account and run the wizard again" ;;
*) fail "Nextcloud answered with the unexpected code $dav_code; check the Nextcloud address and that $account has signed in there once" ;;
esac

step "4 of 5: choose who may talk to the agent"
tell "Type the Matrix IDs of the people who may give the agent orders, one per line, for example @alice:example.org" \
  "You may list several accounts, also on different servers. The agent ignores everybody else." \
  "Press Enter on an empty line when you are done."
allowed=()
while :; do
  user="$(ask "Matrix ID (empty line to finish): ")"
  if [ -z "$user" ]; then
    if [ "${#allowed[@]}" -gt 0 ]; then
      break
    fi
    tell "Please type at least one Matrix ID."
    continue
  fi
  if [[ ! "$user" =~ $matrix_id ]]; then
    tell "'$user' is no Matrix ID; it looks like @name:example.org"
    continue
  fi
  if [ "$user" = "$bot" ]; then
    tell "That is the agent itself; type the people who may talk to it."
    continue
  fi
  [[ " ${allowed[*]} " == *" $user "* ]] || allowed+=("$user")
done

step "5 of 5: encrypt the secrets"
password="$WIZARD_SECRET"
master="$(head -c 48 /dev/urandom | base64 -w0 | tr -d '/+=' | cut -c1-40)"
[ "${#master}" -eq 40 ] || fail "could not generate the vault master password; run the wizard again"
vaulted_password="$(vault_secret account_password)"
WIZARD_SECRET="$master"
unset master
vaulted_master="$(vault_secret vault_master_password)"
WIZARD_SECRET="$password"
unset password
{
  tell "applications:" "  web-app-hermes:" "    services:" "      hermes:" \
    "        vault:" "          enabled: true" "          url: \"$nextcloud\"" "          user: \"$account\"" \
    "        matrix:" "          enabled: true" "          homeserver: \"$homeserver\"" "          user: \"$bot\"" \
    "          allowed_users:"
  printf '            - "%s"\n' "${allowed[@]}"
  tell "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted_password" | indent 8
  printf '%s\n' "$vaulted_master" | indent 8
} | show_inventory_lines
tell "The account password and the agent's own KeePass master password are encrypted above. The master password was generated for you and is never shown." \
  "Does your Matrix server or Nextcloud run in your home network? Then also allow the box to reach it: see INSTANCE_LAN_EGRESS in README step 7."
say "OK: account $account set up for Matrix and Nextcloud with ${#allowed[@]} allowed user(s)"
