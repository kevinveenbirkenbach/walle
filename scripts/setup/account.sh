#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

SSO_LOGIN="$(dirname "${BASH_SOURCE[0]}")/sso_login.py"

# Param: $1 - the prompt shown to the operator
# Param: $2 - the service name used in the error message
# Param: $3 - an example address used in the error message
ask_https_address() {
  local address
  address="$(ask "$1")"
  address="${address%/}"
  [[ "$address" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] ||
    fail "'$address' is no $2 address; it starts with https:// and has no path, for example $3"
  printf '%s' "$address"
}

# Param: matrix_token - the Matrix access this run was granted, empty once the inventory lines are printed
# Param: app_password - the Nextcloud app password this run was granted, empty once the inventory lines are printed
# Param: open_grant - where the operator ends the access a running browser sign-in may have created, empty while none runs
revoke_unused() {
  if [ -n "$open_grant" ]; then
    printf 'WARN: the sign-in did not finish; if you already allowed it in the browser, end the newest entry under %s\n' "$open_grant" >&2
  fi
  if [ -n "$matrix_token$app_password" ]; then
    printf '%s\n%s\n' "$matrix_token" "$app_password" |
      "$PYTHON_BIN" -I "$SSO_LOGIN" revoke --homeserver "$homeserver" --url "$nextcloud" --account "$account" ||
      printf 'FAIL: not every access of this run is revoked; follow Cut the agent off in docs/guide/revoking.md\n' >&2
  fi
  wizard_cleanup
}

wizard_require
[ -x "$PYTHON_BIN" ] || fail "$PYTHON_BIN is missing; install Infinito.Nexus as step 1 of docs/guide/setup.md describes"
matrix_token=""
app_password=""
open_grant=""
trap revoke_unused EXIT

step "1 of 6: what you need before you start"
tell "The agent gets its own account. You sign in for it twice in a browser; the wizard then receives a Matrix access and a Nextcloud app password by itself. You never type or paste a password into this window." \
  "Before you go on, check these three things:" \
  "  1. The account exists on your single sign-on (Keycloak), for example the user walle. Create it there first if it does not." \
  "  2. Two-factor login is on for it: open a private browser window, sign in to your Keycloak account page as the agent and add an authenticator app under Signing in. Keep that app's codes with the agent's password." \
  "  3. In the same private window, sign in to your Nextcloud as the agent once; this creates its files."
pause

step "2 of 6: addresses and account"
homeserver="$(ask_https_address "Matrix server address (for example https://matrix.example.org): " "Matrix server" "https://matrix.example.org")"
nextcloud="$(ask_https_address "Nextcloud address (for example https://cloud.example.org): " "Nextcloud" "https://cloud.example.org")"
account="$(ask "Account user name on your single sign-on (for example walle): ")"
[[ "$account" =~ ^[a-z0-9._=-]+$ ]] ||
  fail "'$account' is no user name; use only small letters, digits and . _ = -"
host="${homeserver#https://}"
host="${host%%:*}"
suggestion="@$account:${host#matrix.}"
bot="$(ask "Matrix ID of the account, press Enter to accept $suggestion : ")"
if [ -z "$bot" ]; then
  bot="$suggestion"
fi
[[ "$bot" =~ $WIZARD_MATRIX_ID ]] || fail "'$bot' is no Matrix ID; it looks like @name:example.org"

step "3 of 6: sign the agent in to Matrix"
open_grant="Element, All settings, Sessions"
matrix="$("$PYTHON_BIN" -I "$SSO_LOGIN" matrix --homeserver "$homeserver" --user "$bot" </dev/null)" ||
  fail "the Matrix sign-in did not finish; run the wizard again"
matrix_token="$(printf '%s' "$matrix" | jq -r '.access_token')"
open_grant=""
unset matrix
[[ "$matrix_token" =~ ^[A-Za-z0-9._~+/=-]+$ ]] || fail "$homeserver answered with an invalid token"
say "OK: Matrix signed in $bot"

step "4 of 6: give the agent a Nextcloud app password"
open_grant="Nextcloud, Settings, Security"
cloud="$("$PYTHON_BIN" -I "$SSO_LOGIN" nextcloud --url "$nextcloud" --account "$account" </dev/null)" ||
  fail "the Nextcloud grant did not finish; run the wizard again"
app_password="$(printf '%s' "$cloud" | jq -r '.app_password')"
open_grant=""
WIZARD_SECRET="$app_password"
unset cloud
dav_config="$(printf '%s' "$WIZARD_SECRET" | jq -Rrs --arg user "$account" --arg url "$nextcloud/remote.php/dav/files/$account/" \
  '"url = \($url | tojson)\nrequest = \"PROPFIND\"\nheader = \"Depth: 0\"\nuser = \(($user + ":" + .) | tojson)\noutput = \"/dev/null\"\nwrite-out = \"%{http_code}\""')"
dav_code="$(printf '%s\n' "$dav_config" | secret_request)" ||
  fail "could not reach $nextcloud; check the address and your internet connection"
unset dav_config
[ "$dav_code" = 207 ] || fail "Nextcloud answered $dav_code to the new app password of $account; run the wizard again"
say "OK: Nextcloud accepts the app password of $account"

step "5 of 6: choose who may talk to the agent"
ask_matrix_users "$bot"

step "6 of 6: encrypt the secrets"
vaulted_app_password="$(vault_secret vault_nextcloud_app_password)"
WIZARD_SECRET="$matrix_token"
vaulted_token="$(vault_secret matrix_access_token)"
WIZARD_SECRET="$(head -c 48 /dev/urandom | base64 -w0 | tr -d '/+=' | cut -c1-40)"
[ "${#WIZARD_SECRET}" -eq 40 ] || fail "could not generate the vault master password; run the wizard again"
vaulted_master="$(vault_secret vault_master_password)"
{
  tell "applications:" "  web-app-hermes:" "    services:" "      hermes:" \
    "        vault:" "          enabled: true" "          url: \"$nextcloud\"" "          user: \"$account\"" \
    "        matrix:" "          enabled: true" "          homeserver: \"$homeserver\"" "          user: \"$bot\"" \
    "          allowed_users:"
  printf '            - "%s"\n' "${WIZARD_MATRIX_USERS[@]}"
  tell "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted_token" | indent 8
  printf '%s\n' "$vaulted_app_password" | indent 8
  printf '%s\n' "$vaulted_master" | indent 8
} | show_inventory_lines
matrix_token=""
app_password=""
tell "The Matrix access, the Nextcloud app password and the agent's own KeePass master password are encrypted above. None of them was shown." \
  "To cut the agent off later, follow Cut the agent off in docs/guide/revoking.md: it signs in to Matrix by itself, so ending its session alone does not keep it out." \
  "Does your Matrix server or Nextcloud run in your home network? Then also allow the box to reach it: add it under network.lan_egress in access.yml, render and deploy the Pi, as step 7 of docs/guide/extras.md shows."
say "OK: account $account set up for Matrix and Nextcloud with ${#WIZARD_MATRIX_USERS[@]} allowed user(s)"
