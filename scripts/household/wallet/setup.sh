#!/usr/bin/env bash
# Param: $1 - test, opened, gift, copies or real
# Param: $2 - with opened: bitcoin or handshake; with gift: an address of walle for Handshake play money
# Param: $3 - with opened: the first address of the wallet the owner built from the sealed copy
# Env: WALLET_* - the settings of inventory/config.env.example that start with WALLET_
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
. "$HERE/../../config.sh" || exit 1
# shellcheck source=/dev/null
. "$HERE/../../lib.sh" || exit 1

SOURCE=/opt/walle-wallet/source
SHARED=/srv/walle-shared
BANK=/opt/walle-wallet/bank/bank.sh
IN_USE=/etc/walle-wallet/settings.json
WALLET_SETTINGS=(
  WALLET_OWNER_KEY WALLET_OWNERS WALLET_CHAT WALLET_TOR WALLET_BITCOIN_SERVER WALLET_HANDSHAKE_NODE WALLET_LIGHTNING_MOST
  WALLET_BITCOIN_A_DAY WALLET_HANDSHAKE_A_DAY WALLET_COPIES
)
IN=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

require_settings() {
  local name
  for name in "${WALLET_SETTINGS[@]}"; do
    [[ -v $name && -n ${!name} ]] || fail "$name is not set; copy its line from inventory/config.env.example to config.env and fill it in"
    export "${name?}"
  done
}

reach_box() {
  incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
  open_incus_tunnel
  "${IN[@]}" true </dev/null || fail "$INSTANCE_HOST does not answer; run make deploy-instance first"
}

install_way() {
  (cd "$INFINITO_DIR" && "$ANSIBLE_BIN-playbook" -i "$INVENTORY_FILE" -l "$PI_HOST" \
    --vault-password-file "$VAULT_PASSWORD_FILE" "$HERE/pi/install.yml" </dev/null) ||
    fail "the Pi cannot tell the box whether the VPN runs; the lines above say why"
}

# Param: $1 - practice or real
install_wallet() {
  local lines
  lines="$("$PYTHON_BIN" -I "$HERE/write_settings.py" "$1" "$SHARED")" || fail "the settings of the wallet do not fit; read the line above"
  say "$INSTANCE_HOST: copying the wallet"
  "${IN[@]}" rm -rf "$SOURCE" </dev/null || fail "the old wallet program in $INSTANCE_HOST cannot be removed"
  "${IN[@]}" mkdir -p "$SOURCE" "$SHARED" </dev/null || fail "$SOURCE cannot be created in $INSTANCE_HOST"
  tar -C "$HERE" --exclude=__pycache__ -cf - box walle_wallet | "${IN[@]}" tar -C "$SOURCE" --no-same-owner -xf - ||
    fail "the wallet could not be copied into $INSTANCE_HOST"
  say "$INSTANCE_HOST: installing it; building hsd takes some minutes the first time"
  printf '%s\n' "$lines" | "${IN[@]}" bash "$SOURCE/box/install.sh" || fail "the install in $INSTANCE_HOST failed; read the lines above"
}

# Param: $@ - what walle-wallet in the box shall do
wallet() {
  "${IN[@]}" walle-wallet "$@" </dev/null
}

# Param: $1 - practice or real
holds() {
  "${IN[@]}" grep -qs "\"stage\": \"$1\"" "$IN_USE" </dev/null
}

need_play_money() {
  "${IN[@]}" test ! -e "$IN_USE" </dev/null && return 0
  holds practice ||
    fail "the settings in $INSTANCE_HOST do not say that this is play money; a wallet with real money does not go back to play money"
}

open_wallets() {
  wallet open bitcoin || fail "the wallet for Bitcoin is not open; the line above says why"
  if [ "$1" = practice ] || [ "$WALLET_HANDSHAKE_NODE" != none ]; then
    wallet open handshake || fail "the wallet for Handshake is not open; the line above says why"
  else
    say "NOTE: WALLET_HANDSHAKE_NODE is none, so there is no wallet for real Handshake money"
  fi
}

# Param: $1 - a file that arrived from the box
keep_copy() {
  local kept
  kept="$WALLET_COPIES/$(basename "$1")"
  [ -f "$1" ] && [ ! -L "$1" ] || return 0
  case "$1" in
    *.age) cmp -s "$1" "$kept" || cp --backup=numbered "$1" "$kept" || fail "$kept cannot be written" ;;
    *.html | *.png) cp "$1" "$kept" || fail "$kept cannot be written" ;;
  esac
}

fetch_copies() {
  local file arriving="$WALLET_COPIES/.arriving"
  rm -rf "$arriving" || fail "$arriving cannot be removed"
  (umask 077 && mkdir -p "$arriving") || fail "$arriving cannot be created"
  "${IN[@]}" tar -C "$SHARED" -cf - . </dev/null |
    tar -C "$arriving" --no-same-owner --no-same-permissions --wildcards -xf - './walle-wallet-*' ||
    fail "the sealed copies did not arrive"
  for file in "$arriving"/walle-wallet-*; do
    keep_copy "$file"
  done
  rm -rf "$arriving" || fail "$arriving cannot be removed"
  say "OK: the sealed copies and the page with all payments lie in $WALLET_COPIES; keep a second copy in another place"
}

require_settings
reach_box
case "$1" in
  test)
    need_play_money
    install_way
    install_wallet practice
    open_wallets practice
    fetch_copies
    ;;
  opened) wallet opened "$2" "$3" || exit 1 ;;
  gift) "${IN[@]}" bash "$BANK" give "$2" </dev/null || fail "the play bank gave nothing; the line above says why" ;;
  copies) fetch_copies ;;
  real)
    holds real || wallet ready || fail "nothing was changed; the lines above name what is missing"
    install_wallet real
    open_wallets real
    fetch_copies
    ;;
  *) fail "setup.sh knows test, opened, gift, copies and real, not '$1'" ;;
esac
