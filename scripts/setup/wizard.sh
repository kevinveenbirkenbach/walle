#!/usr/bin/env bash
# Param: ANSIBLE_VAULT_BIN VAULT_PASSWORD_FILE INVENTORY_DIR INSTANCE_HOST  see config.sh
# Param: WIZARD_SECRET  set by ask_secret, read by vault_secret and the wizards; unset on exit

wizard_cleanup() {
  unset WIZARD_SECRET
  stty echo </dev/tty 2>/dev/null ||
    printf 'FAIL: could not switch the terminal echo back on; type reset and press Enter if you cannot see what you type\n' >&2
}

wizard_require() {
  local tool
  for tool in curl jq sed sort; do
    command -v "$tool" >/dev/null || fail "$tool is not installed; install it with your package manager and run the wizard again"
  done
  [ -x "$ANSIBLE_VAULT_BIN" ] || fail "$ANSIBLE_VAULT_BIN is missing; install Infinito.Nexus as README step 1 describes"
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
  read -r -s -p "$1" WIZARD_SECRET </dev/tty
  printf '\n' >/dev/tty
  [ -n "$WIZARD_SECRET" ] || fail "nothing was pasted; run the wizard again"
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
