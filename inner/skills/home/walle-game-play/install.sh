#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - settings file, a filled copy of box/games.env.example; it is kept as /etc/walle/games.env

changes=0
work=""
trap '[ -z "$work" ] || rm -rf "$work"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

changed() {
  changes=$((changes + 1))
  printf 'changed: %s\n' "$1"
}

place() {
  local mode="$1" from="$2" to="$3"
  [ -f "$from" ] || fail "$from is missing; take the whole folder tv-games from the repository"
  if [ -f "$to" ] && cmp -s "$from" "$to" && [ "$(stat -c %a "$to")" = "$mode" ]; then
    return 0
  fi
  install -D -m "$mode" "$from" "$to" || fail "cannot write $to"
  changed "$to"
}

folder() {
  local mode="$1" owner="$2" path="$3"
  [ ! -d "$path" ] || return 0
  install -d -m "$mode" -o "${owner%%:*}" -g "${owner##*:}" "$path" || fail "cannot create $path"
  changed "$path"
}

pinned() {
  awk -F '\t' -v name="$1" -v field="$2" '$1 == name { print $field }' "$box/downloads.tsv"
}

check_machine() {
  [ "$(id -u)" -eq 0 ] || fail "run this as root inside the box: sudo bash install.sh $settings"
  [ "$(dpkg --print-architecture)" = arm64 ] || fail "the pinned downloads are for arm64, this machine is $(dpkg --print-architecture)"
  grep -qx 'VERSION_CODENAME=trixie' /etc/os-release || fail "the pinned packages are for Debian 13 (trixie), this is another system"
  command -v python3 >/dev/null || fail "python3 is missing; install it with apt-get install python3"
  command -v curl >/dev/null || fail "curl is missing; install it with apt-get install curl"
}

read_settings() {
  local name
  # shellcheck source=/dev/null
  . "$settings" || fail "$settings is no settings file"
  for name in GAMES_ROMS_DIR GAMES_SAVES_DIR GAMES_PICTURES_DIR GAMES_NON_FREE GAMES_OLLAMA_CONTAINER GAMES_SOUND_DEVICE \
    GAMES_PAD_GRACE_SECONDS GAMES_CONNECTOR GAMES_BACKENDS GAMES_SEAT; do
    [ -n "${!name:-}" ] || fail "$name is not set in $settings"
  done
  for name in GAMES_ROMS_DIR GAMES_SAVES_DIR GAMES_PICTURES_DIR; do
    case "${!name}" in /*) ;; *) fail "$name is '${!name}'; write the whole path, starting with /" ;; esac
    [ -d "$(dirname "${!name}")" ] || fail "$name: the folder $(dirname "${!name}") is missing; is its disk plugged in?"
  done
  case "$GAMES_NON_FREE" in yes | no) ;; *) fail "GAMES_NON_FREE is '$GAMES_NON_FREE'; write yes or no" ;; esac
}

set_non_free_source() {
  local list=/etc/apt/sources.list.d/walle-tv-games.sources
  if [ "$GAMES_NON_FREE" = yes ]; then
    place 644 "$box/non-free.sources" "$list"
  elif [ -e "$list" ]; then
    rm -f "$list" || fail "cannot remove $list"
    changed "$list removed"
  fi
}

wanted_packages() {
  printf '%s\n' cage retroarch retroarch-assets libretro-core-info procps
  python3 "$box/tvgames/platforms.py" packages no && python3 "$box/tvgames/platforms.py" non-free-packages "$GAMES_NON_FREE"
}

check_offered() {
  local name offers offered tested
  offers="$(apt-cache show --no-all-versions "$@" | awk '/^Package:/ { p = $2 } /^Version:/ { v = $2 } /^SHA256:/ { print p "\t" v " " $2 }')"
  for name in "$@"; do
    tested="$(pinned "$name" 2) $(pinned "$name" 3)"
    [ "$tested" != " " ] || fail "$name has no line in box/downloads.tsv; add its tested version and sha256"
    offered="$(awk -F '\t' -v name="$name" '$1 == name { print $2; exit }' <<<"$offers")"
    [ "$offered" = "$tested" ] || fail "$name: Debian offers '$offered', tested was '$tested'; test the new one and update box/downloads.tsv"
  done
}

install_packages() {
  local name wanted missing=()
  wanted="$(wanted_packages)" || fail "cannot read the list of packages from $box/platforms.json"
  for name in $wanted; do
    [ "$(dpkg-query -W -f '${db:Status-Status}' "$name" 2>/dev/null)" = installed ] || missing+=("$name")
  done
  [ "${#missing[@]}" -gt 0 ] || return 0
  apt-get update || fail "apt-get update failed; read its output above"
  check_offered "${missing[@]}"
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing[@]}" || fail "apt-get install failed; read its output above"
  changed "packages: ${missing[*]}"
}

fetch_menu() {
  local sha url
  sha="$(pinned es-de 3)" url="$(pinned es-de 4)"
  [ ! -d "$menu" ] || return 0
  install -d -m 755 /opt/walle-tv-games || fail "cannot create /opt/walle-tv-games"
  work="$(mktemp -d /opt/walle-tv-games/.new.XXXXXX)" || fail "cannot create a work folder in /opt/walle-tv-games"
  curl -fsSL --retry 3 --retry-all-errors -o "$work/menu.AppImage" "$url" || fail "cannot download $url; nothing was installed"
  printf '%s  %s\n' "$sha" "$work/menu.AppImage" | sha256sum --check --quiet || fail "$url is not the tested file; nothing was installed"
}

install_menu() {
  if [ -n "$work" ]; then
    chmod 755 "$work/menu.AppImage" || fail "cannot make $work/menu.AppImage executable"
    chown nobody "$work" || fail "cannot hand $work to the user nobody"
    (cd "$work" && runuser -u nobody -- ./menu.AppImage --appimage-extract >/dev/null) || fail "cannot unpack $work/menu.AppImage"
    chown -R root:root "$work" || fail "cannot take $work back from the user nobody"
    [ -x "$work/squashfs-root/AppRun" ] || fail "$work/menu.AppImage holds no menu"
    chmod -R u=rwX,go=rX "$work/squashfs-root/" || fail "cannot open $work/squashfs-root for reading"
    mv "$(realpath "$work/squashfs-root")" "$menu" || fail "cannot create $menu"
    changed "$menu"
  fi
  if [ "$(readlink /opt/walle-tv-games/es-de)" != "$menu" ]; then
    ln -sfn "$menu" /opt/walle-tv-games/es-de || fail "cannot link /opt/walle-tv-games/es-de"
    changed /opt/walle-tv-games/es-de
  fi
}

create_account() {
  local account=walle-games home=/var/lib/walle-tv-games group
  if ! id "$account" >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$home" --shell /usr/sbin/nologin "$account" \
      || fail "cannot create the user $account"
    changed "user $account"
  fi
  for group in video input; do
    getent group "$group" >/dev/null || continue
    case " $(id -nG "$account") " in *" $group "*) continue ;; esac
    usermod --append --groups "$group" "$account" || fail "cannot add the user $account to the group $group"
    changed "group $group"
  done
  folder 750 "$account:$account" "$home"
}

saves_folder() {
  local path="$GAMES_SAVES_DIR/$1"
  if [ ! -d "$path" ]; then
    runuser -u walle-games -- mkdir -m 2775 "$path" || fail "the user walle-games cannot create $path"
    changed "$path"
  fi
  runuser -u walle-games -- test -w "$path" || fail "the user walle-games cannot write $path; allow it with chgrp walle-games and chmod g+w"
}

create_folders() {
  local platform platforms
  platforms="$(python3 "$box/tvgames/platforms.py" folders "$GAMES_NON_FREE")" || fail "cannot read the list of platforms from $box/platforms.json"
  folder 755 root:root "$GAMES_ROMS_DIR"
  folder 755 root:root "$GAMES_PICTURES_DIR"
  folder 2775 walle-games:walle-games "$GAMES_SAVES_DIR"
  for platform in $platforms; do
    [ ! -w "$GAMES_ROMS_DIR" ] || folder 755 root:root "$GAMES_ROMS_DIR/$platform"
    saves_folder "$platform"
  done
  [ -w "$GAMES_ROMS_DIR" ] || printf 'the box only reads %s; make the folders there yourself: %s\n' "$GAMES_ROMS_DIR" "${platforms//$'\n'/ }"
  runuser -u walle-games -- test -r "$GAMES_ROMS_DIR" || fail "the user walle-games cannot read $GAMES_ROMS_DIR"
}

install_files() {
  local file target=/usr/local/lib/walle-tv-games before="$changes"
  [ "$(realpath "$settings")" = /etc/walle/games.env ] || place 644 "$settings" /etc/walle/games.env
  for file in menu.sh session.sh stop.sh retroarch.cfg platforms.json; do
    place 644 "$box/$file" "$target/$file"
  done
  for file in "$box"/tvgames/*.py; do
    place 644 "$file" "$target/tvgames/$(basename "$file")"
  done
  place 644 "$box/units/menu.service" /etc/systemd/system/walle-tv-games.service
  place 644 "$box/units/models.service" /etc/systemd/system/walle-tv-games-models.service
  place 644 "$box/units/gamepads.conf" /etc/tmpfiles.d/walle-tv-games.conf
  if [ ! -d /dev/input/walle-tv-games ]; then
    mkdir -p /dev/input/walle-tv-games || fail "cannot create /dev/input/walle-tv-games"
    changed /dev/input/walle-tv-games
  fi
  if [ "$changes" -ne "$before" ] && [ -d /run/systemd/system ]; then
    systemctl daemon-reload || fail "systemctl daemon-reload failed"
  fi
}

settings="${1:?pass the settings file, a filled copy of box/games.env.example}"
[ -f "$settings" ] || fail "the settings file $settings is missing; copy box/games.env.example there and fill it in"
box="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/box" || fail "cannot find the folder of ${BASH_SOURCE[0]}"
menu="/opt/walle-tv-games/es-de-$(pinned es-de 2)"
check_machine
read_settings
fetch_menu
set_non_free_source
install_packages
install_menu
create_account
create_folders
install_files
printf 'OK: %s change(s) in %s seconds; start the menu with: walle-screen run walle-tv-games.service\n' "$changes" "$SECONDS"
