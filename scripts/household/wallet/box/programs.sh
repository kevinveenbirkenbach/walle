#!/usr/bin/env bash
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKPORTS=trixie-backports
ELECTRUM=4.8.4+dfsg-1~bpo13+1
HSD=/opt/walle-wallet/hsd

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

is_installed() {
  [ "$(dpkg-query -W -f '${db:Status-Status} ${Version}' "$1" 2>/dev/null)" = "installed $2" ]
}

install_electrum() {
  if is_installed electrum "$ELECTRUM" && is_installed python3-electrum "$ELECTRUM"; then
    return 0
  fi
  install -m 0644 "$HERE/backports.sources" /etc/apt/sources.list.d/walle-wallet.sources ||
    fail "the list with the packages of Debian cannot be written"
  apt-get update -q || fail "apt-get update failed"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends -t "$BACKPORTS" --allow-change-held-packages \
    "electrum=$ELECTRUM" "python3-electrum=$ELECTRUM" || fail "Debian does not hand out Electrum $ELECTRUM with a good signature"
  apt-mark hold electrum python3-electrum || fail "the version of Electrum cannot be kept"
}

install_packages() {
  local missing=() package
  for package in age g++ libnode-dev make node-gyp nodejs npm python3-cryptography python3-qrcode; do
    [ "$(dpkg-query -W -f '${db:Status-Status}' "$package" 2>/dev/null)" = installed ] || missing+=("$package")
  done
  [ "${#missing[@]}" -gt 0 ] || return 0
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "${missing[@]}" ||
    fail "apt-get could not install ${missing[*]}"
}

install_hsd() {
  local wanted
  wanted="$(cat "$HERE/hsd/package-lock.json" <(node --version) | sha256sum)" || fail "the list of hsd cannot be read"
  if [ -f "$HSD/made-from" ] && [ "$(<"$HSD/made-from")" = "$wanted" ]; then
    return 0
  fi
  python3 -I "$HERE/hsd/check_signatures.py" "$HERE/hsd" || fail "a part of hsd has no good signature of the npm registry"
  rm -rf "$HSD.new" || fail "$HSD.new cannot be removed"
  install -d -m 0755 "$HSD.new" || fail "$HSD.new cannot be created"
  install -m 0644 "$HERE/hsd/package.json" "$HERE/hsd/package-lock.json" "$HSD.new/" || fail "$HSD.new cannot be written"
  (cd "$HSD.new" && npm ci --omit=optional --nodedir=/usr --no-audit --no-fund --cache "$HSD.new/cache") ||
    fail "hsd cannot be built, or a part of it does not match its checksum"
  rm -rf "$HSD.new/cache" "$HSD" || fail "the old hsd cannot be removed"
  printf '%s\n' "$wanted" >"$HSD.new/made-from" || fail "$HSD.new cannot be written"
  chmod -R u=rwX,go=rX "$HSD.new" || fail "the rights of $HSD.new cannot be set"
  mv "$HSD.new" "$HSD" || fail "$HSD cannot be written"
}

[ "$(id -u)" -eq 0 ] || fail "programs.sh needs root in the box"
install_electrum
install_packages
install_hsd
