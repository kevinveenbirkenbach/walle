#!/usr/bin/env bash
# Param: $1 - folder on this computer whose content is copied
# Param: $2 - kind of media: films, music, games or photos
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

HOME_DISK=/srv/homedisk
from="${1:-}"
kind="${2:-}"
[ -n "$from" ] || fail "FROM is missing; name the folder to copy, e.g. FROM=~/Videos"
[ -d "$from" ] || fail "FROM is no folder on this computer: $from"
case "$kind" in
  films | music | games | photos) ;;
  "") fail "KIND is missing; it is films, music, games or photos" ;;
  *) fail "KIND is '$kind'; it must be films, music, games or photos" ;;
esac
command -v rsync >/dev/null || fail "rsync is not installed on this computer"
require_trusted_pi
ssh_pi command -v rsync >/dev/null || fail "rsync is not installed on $PI_HOST"
ssh_pi mountpoint -q "$HOME_DISK" || fail "no home disk is mounted at $HOME_DISK of $PI_HOST; plug it in, or run make disk-prepare first"

target="$PI_TARGET:$HOME_DISK/shared/$kind/"
shell="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ServerAliveInterval=30 -o UserKnownHostsFile='$SYSTEM_KNOWN_HOSTS'"
partial=.media-copy-partial

copied="$(mktemp)"
differs="$(mktemp)"
trap 'rm -f "$copied" "$differs"' EXIT

say "copying new files of $from to $kind; stop with Ctrl-C and run it again to go on"
rsync --recursive --times --omit-dir-times --chmod=D2775,F664 \
  --ignore-existing --partial-dir="$partial" --info=progress2 \
  --log-file="$copied" --log-file-format='item %i' --rsync-path='umask 002 && rsync' \
  --rsh="$shell" "$from/" "$target" \
  || fail "the copy stopped; run the same command again, it goes on where it stopped"
say "$(count_matches ' item <f' "$copied") files copied; comparing the checksums of all files"

rsync --recursive --checksum --dry-run --exclude="$partial" \
  --out-format='%i %n' --rsh="$shell" "$from/" "$target" | grep '^<f' >"$differs"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "the comparison stopped; run the same command again"
if [ -s "$differs" ]; then
  cut -d' ' -f2- "$differs" >&2
  fail "these files exist on the disk with other content; nothing was overwritten, rename yours and run it again"
fi
skipped="$(find "$from" ! -type f ! -type d | wc -l)"
[ "$skipped" -eq 0 ] || fail "$skipped links or special files in $from were not copied; copy what they point to"
say "OK: every file of $from is in $kind with the same checksum"
