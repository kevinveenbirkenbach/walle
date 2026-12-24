#!/usr/bin/env bash
# Param: WIZARD_SECRET - set by ask_secret, read by vault_secret and the wizards; unset on exit
# Param: WIZARD_MATRIX_USERS - set by ask_matrix_users, the Matrix IDs allowed to talk to the agent

SSO_LOGIN="$(dirname "${BASH_SOURCE[0]}")/sso_login.py"
WIZARD_MATRIX_ID='^@[A-Za-z0-9._=/+-]+:[A-Za-z0-9.-]+(:[0-9]{1,5})?$'

ask_matrix_users() {
  local agent="$1" user
  WIZARD_MATRIX_USERS=()
  tell "Type the Matrix IDs of the people who may give the agent orders, one per line, for example @alice:example.org" \
    "You may list several accounts, also on different servers. The agent ignores everybody else." \
    "Press Enter on an empty line when you are done."
  while :; do
    user="$(ask "Matrix ID (empty line to finish): ")"
    if [ -z "$user" ]; then
      if [ "${#WIZARD_MATRIX_USERS[@]}" -gt 0 ]; then
        return 0
      fi
      tell "Please type at least one Matrix ID."
      continue
    fi
    if [[ ! "$user" =~ $WIZARD_MATRIX_ID ]]; then
      tell "'$user' is no Matrix ID; it looks like @name:example.org"
      continue
    fi
    if [ "$user" = "$agent" ]; then
      tell "That is the agent itself; type the people who may talk to it."
      continue
    fi
    [[ " ${WIZARD_MATRIX_USERS[*]} " == *" $user "* ]] || WIZARD_MATRIX_USERS+=("$user")
  done
}

wizard_cleanup() {
  unset WIZARD_SECRET
  stty echo </dev/tty 2>/dev/null ||
    printf 'FAIL: could not switch the terminal echo back on; type reset and press Enter if you cannot see what you type\n' >&2
}

# Param: matrix_token - the Matrix access this run was granted, empty once the inventory lines are printed
# Param: app_password - the Nextcloud app password this run was granted, empty once the inventory lines are printed
# Param: homeserver, nextcloud, account - where those two belong to; homeserver may be empty without a matrix_token
# Param: open_grant - where the operator ends the access a running browser sign-in may have created, empty while none runs
homeserver=""
nextcloud=""
account=""
matrix_token=""
app_password=""
open_grant=""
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

wizard_require() {
  local tool
  for tool in curl jq sed sort; do
    command -v "$tool" >/dev/null || fail "$tool is not installed; install it with your package manager and run the wizard again"
  done
  [ -x "$ANSIBLE_VAULT_BIN" ] || fail "$ANSIBLE_VAULT_BIN is missing; install Infinito.Nexus as step 1 of docs/guide/setup.md describes"
  [ -s "$VAULT_PASSWORD_FILE" ] || fail "$VAULT_PASSWORD_FILE is missing; run make render and make provision first"
  (exec </dev/tty) 2>/dev/null || fail "the wizard needs a terminal to ask you questions"
  trap wizard_cleanup EXIT
  trap 'exit 130' INT TERM
}

step() {
  printf '\n=== Step %s ===\n' "$1"
}

tell() {
  printf '%s\n' "$@"
}

ask() {
  local reply
  read -r -p "$1" reply </dev/tty
  printf '%s' "$reply"
}

ask_secret() {
  WIZARD_SECRET=""
  until [ -n "$WIZARD_SECRET" ]; do
    read -r -s -p "$1" WIZARD_SECRET </dev/tty
    printf '\n' >/dev/tty
    [ -n "$WIZARD_SECRET" ] || printf 'Nothing was pasted; paste it again, or press Ctrl+C to stop.\n' >/dev/tty
  done
}

pause() {
  local reply
  read -r -p "Press Enter when you are done. " reply </dev/tty
}

secret_request() {
  curl -sS --proto =https --max-time 40 --config -
}

vault_secret() {
  local name="$1" block
  block="$(printf '%s' "$WIZARD_SECRET" | "$ANSIBLE_VAULT_BIN" encrypt_string \
    --vault-password-file "$VAULT_PASSWORD_FILE" --stdin-name "$name" 2>/dev/null)" ||
    fail "ansible-vault could not encrypt $name with $VAULT_PASSWORD_FILE"
  [[ "$block" == "$name: !vault |"* ]] || fail "ansible-vault returned no vaulted $name"
  printf '%s\n' "$block"
}

indent() {
  local pad
  pad="$(printf '%*s' "$1" '')"
  sed "s/^/$pad/"
}

show_inventory_lines() {
  local target="$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml"
  tell "" "=== Done: add these lines to your inventory ===" \
    "Open $target in a text editor and merge the lines below into it:" \
    "put each key under the entry of the same name that is already there, and keep every other key." \
    "Every secret in them is encrypted with your vault password, so the lines are safe to paste." ""
  cat
  tell "" "Then install the change with: make deploy-instance"
}
