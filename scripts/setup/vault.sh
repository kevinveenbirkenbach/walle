#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/wizard.sh"

# Param: $1 - curl config line with the agent's login
# Param: $2 - URL of the request
# Param: $3 - file the response body is written to
# Param: $4 - optional extra curl config lines, such as the request method
dav_request() {
  printf '%s\nurl = %s\noutput = %s\nwrite-out = "%%{http_code}"\n%s\n' "$1" \
    "$(jq -rn --arg value "$2" '$value | tojson')" "$(jq -rn --arg value "$3" '$value | tojson')" "${4:-}" | secret_request
}

# Param: $1 - path in the form a web address has
plain_path() {
  printf '%b' "${1//%/\\x}"
}

wizard_require
[ -x "$PYTHON_BIN" ] || fail "$PYTHON_BIN is missing; install Infinito.Nexus as step 1 of docs/guide/setup.md describes"
command -v keepassxc-cli >/dev/null || fail "keepassxc-cli is not installed; install KeePassXC with your package manager and run the wizard again"
database="$(mktemp)"
trap 'rm -f "$database"; revoke_unused' EXIT

step "1 of 6: share the password database with the agent"
tell "The agent keeps its secrets in your KeePass database, for example Passwords.kdbx." \
  "  1. In your Nextcloud, open the Share panel of the file or of its folder and share it with the agent's account (for example walle)." \
  "  2. Allow editing: the agent writes new entries into it." \
  "  3. Click Update share, so the edit right is saved." \
  "The wizard finds the file in the agent's account by itself."
pause

step "2 of 6: addresses and account"
nextcloud="$(ask "Nextcloud address, only the start (for example https://cloud.example.org): ")"
nextcloud="${nextcloud%/}"
[[ "$nextcloud" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] ||
  fail "'$nextcloud' is no Nextcloud address; type only the start, such as https://cloud.example.org, without anything after it"
account="$(ask "The agent's account name (for example walle): ")"
[[ "$account" =~ ^[a-z0-9._=-]+$ ]] || fail "'$account' is no user name; use only small letters, digits and . _ = -"
dav_root="/remote.php/dav/files/$account"

step "3 of 6: give the agent a new Nextcloud app password"
open_grant="Nextcloud, Settings, Security"
cloud="$("$PYTHON_BIN" -I "$SSO_LOGIN" nextcloud --url "$nextcloud" --account "$account" </dev/null)" ||
  fail "the Nextcloud grant did not finish; run the wizard again"
app_password="$(printf '%s' "$cloud" | jq -r '.app_password')"
open_grant=""
WIZARD_SECRET="$app_password"
unset cloud
auth="$(printf '%s' "$WIZARD_SECRET" | jq -Rrs --arg user "$account" '"user = \(($user + ":" + .) | tojson)"')"
vaulted_app_password="$(vault_secret vault_nextcloud_app_password)"

step "4 of 6: find the database"
code="$(dav_request "$auth" "$nextcloud$dav_root/" "$database" $'request = "PROPFIND"\nheader = "Depth: infinity"')" ||
  fail "could not reach $nextcloud; check the address and your internet connection"
[ "$code" = 207 ] || fail "Nextcloud answered $code to the agent's new app password; run the wizard again"
mapfile -t found < <(grep -oE '<d:href>[^<]*\.kdbx</d:href>' "$database" | sed -E "s#</?d:href>##g; s#^$dav_root##")
[ "${#found[@]}" -gt 0 ] ||
  fail "the agent sees no .kdbx file; share the database or its folder with $account, click Update share, and run the wizard again"
tell "The agent sees these databases:"
for index in "${!found[@]}"; do
  tell "  $((index + 1)). $(plain_path "${found[index]}" | tr -d '[:cntrl:]')"
done
pick="$(ask "Number of the database the agent should use: ")"
if [[ ! "$pick" =~ ^[0-9]+$ ]] || [ "$pick" -lt 1 ] || [ "$pick" -gt "${#found[@]}" ]; then
  fail "'$pick' is no number from the list; run the wizard again"
fi
href="${found[pick - 1]}"
path="$(plain_path "$href")"
[[ ! "$path" =~ [[:cntrl:]\"\\] ]] || fail "the name of this database holds a quote, a backslash or a hidden character; rename the file and run the wizard again"
code="$(dav_request "$auth" "$nextcloud$dav_root$href" "$database")" ||
  fail "could not reach $nextcloud; check the address and your internet connection"
unset auth
[ "$code" = 200 ] || fail "the agent cannot read $path (Nextcloud answered $code); check the share, then run the wizard again"
say "OK: the agent's new app password reads $path"

step "5 of 6: the database's master password"
tell "Type the master password of the database. You will not see it while you type; that is normal."
ask_secret "Master password: "
printf '%s\n' "$WIZARD_SECRET" | keepassxc-cli db-info -q "$database" >/dev/null 2>&1 ||
  fail "this master password does not open $path; run the wizard again"
rm -f "$database"
say "OK: the master password opens $path"
vaulted_master="$(vault_secret vault_master_password)"

step "6 of 6: remove the old app passwords"
tell "In the private browser window the wizard opened, still signed in as $account, open Settings, then Security." \
  "Under Devices and sessions, delete every app password except the newest one, which this wizard just created." \
  "Then sign out and close the private window."
pause

{
  tell "applications:" "  web-app-hermes:" "    services:" "      hermes:" \
    "        vault:" "          enabled: true" "          url: \"$nextcloud\"" "          user: \"$account\"" "          path: \"$path\"" \
    "    secrets:" "      credentials:"
  printf '%s\n' "$vaulted_app_password" | indent 8
  printf '%s\n' "$vaulted_master" | indent 8
} | show_inventory_lines
app_password=""
tell "Replace the old vault_nextcloud_app_password and vault_master_password lines with these; none of the secrets was shown."
say "OK: the agent's vault points to $path"
