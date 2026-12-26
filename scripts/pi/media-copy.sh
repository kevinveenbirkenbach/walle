#!/usr/bin/env bash
# Param: $1 - folder on this computer whose content is copied
# Param: $2 - kind of media: films, music, games or photos
set -uo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

HOME_DISK=/srv/homedisk
HOME_DEVICE=/dev/mapper/homedisk
from="${1:-}"
kind="${2:-}"
[ -n "$from" ] || fail "FROM is missing; name the folder to copy, e.g. FROM=/home/you/Videos"
[ -d "$from" ] || fail "FROM is no folder on this computer: $from"
case "$kind" in
  films | music | games | photos) ;;
  "") fail "KIND is missing; it is films, music, games or photos" ;;
  *) fail "KIND is '$kind'; it must be films, music, games or photos" ;;
esac
resolved="$(realpath -- "$from" && printf x)" || fail "FROM cannot be resolved: $from"
from="${resolved%$'\n'x}"
command -v rsync >/dev/null || fail "rsync is not installed on this computer"
[[ "$(rsync --help)" == *--fsync* ]] || fail "rsync on this computer is older than 3.2.4 and cannot make sure that a film is on the disk"
require_trusted_pi
ssh_pi command -v rsync >/dev/null || fail "rsync is not installed on $PI_HOST"
ssh_pi command -v fincore >/dev/null || fail "fincore is not installed on $PI_HOST, so nobody could tell whether the comparison reads the films from the disk; it is part of the package util-linux-extra"
mounts="$(ssh_pi findmnt -cRrnvo SOURCE,TARGET "$HOME_DISK")" || fail "no home disk is mounted at $HOME_DISK of $PI_HOST; plug it in, or run make disk-prepare first"
[ "$mounts" = "$HOME_DEVICE $HOME_DISK" ] || fail "something else is mounted at or below $HOME_DISK of $PI_HOST and could lead the copy elsewhere; unmount it first: $(printf '%q' "$mounts")"
links="$(ssh_pi find "$HOME_DISK/shared/$kind" -type l -xtype d -print -quit)" || fail "a folder or link in $HOME_DISK/shared/$kind of $PI_HOST cannot be read; its name stands above"
[ -z "$links" ] || fail "a link to a folder in $kind on the disk could lead the copy elsewhere; remove it first: $(printf '%q' "$links")"

one_at_a_time="flock --wait 3 $HOME_DISK/shared/$kind"
ssh_pi "$one_at_a_time" true || fail "another copy to $kind is still running; wait until it is over, after a lost connection that takes five minutes"

target="$PI_TARGET:$HOME_DISK/shared/$kind/"
partial=.media-copy-partial-2f5c2a2dc13849b69e9a0a8516141563
shell="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ServerAliveInterval=30 -o UserKnownHostsFile='$SYSTEM_KNOWN_HOSTS'"

copied="$(mktemp)"
compared="$(mktemp)"
trap 'rm -f "$copied" "$compared"' EXIT

readonly SOME_FILES_FAILED=23
say "copying new files of $from to $kind; stop with Ctrl-C and run it again to go on"
rsync --recursive --times --omit-dir-times --chmod=D2775,F664 --fsync \
  --timeout=300 --ignore-existing --partial-dir="$partial" --info=progress2 \
  --log-file="$copied" --log-file-format='item %i' --rsync-path="umask 002 && $one_at_a_time rsync" \
  --rsh="$shell" "$from/" "$target"
copy_status=$?
case "$copy_status" in
  0 | "$SOME_FILES_FAILED") ;;
  *) fail "the copy stopped; run the same command again, it goes on where it stopped" ;;
esac
ssh_pi sync --file-system "$HOME_DISK/shared/$kind" || fail "the disk did not take all files; run the same command again, and look at its health with make disk-look"
ssh_pi find "$HOME_DISK/shared/$kind" -type f -exec dd "if={}" iflag=nocache count=0 status=none "\;" || fail "the Pi stopped answering; run the same command again"
pages_left="$(ssh_pi find "$HOME_DISK/shared/$kind" -type f -readable -exec fincore --noheadings --raw --output PAGES,FILE "{}" +)" || fail "the Pi could not say what it still holds in memory; run the same command again"
held=()
while read -r pages path; do
  name="$(printf '%b.' "${path#*/shared/"$kind"/}")"
  name="${name%.}"
  if [ -n "$path" ] && [ "$pages" != 0 ] && [ -f "$from/$name" ]; then held+=("$name"); fi
done <<<"$pages_left"
say "$(count_matches ' item <f' "$copied") files copied; comparing the checksums of all files"

rsync --recursive --checksum --dry-run --exclude="$partial" \
  --out-format='%i %n' --rsh="$shell" "$from/" "$target" >"$compared"
compare_status=$?
case "$compare_status" in
  0 | "$SOME_FILES_FAILED") ;;
  *) fail "the comparison stopped; run the same command again" ;;
esac
if grep '^<f[^+]' "$compared" | cut -d' ' -f2- | grep . >&2; then
  fail "these files exist on the disk with other content; nothing was overwritten, rename yours and run it again"
fi
if grep '^<f+' "$compared" | cut -d' ' -f2- | grep . >&2; then
  fail "these files did not arrive; the reason stands above, or a link with the same name is in the way on the disk"
fi
if [ "$copy_status" -ne 0 ] || [ "$compare_status" -ne 0 ]; then
  fail "some files or folders could not be read, their names stand above; the others are in $kind with the same checksum"
fi
skipped="$(find "$from/" ! -type f ! -type d | wc -l)"
[ "$skipped" -eq 0 ] || fail "$skipped links or special files in $from were not copied; copy what they point to"
taken="$(find "$from/" -name "$partial" -print -quit)"
[ -z "$taken" ] || fail "$taken was not copied, because this command uses that name itself; rename it"
if [ "${#held[@]}" -gt 0 ]; then
  printf '%q\n' "${held[@]}" >&2
  fail "the Pi still held these files in its memory, so the comparison may not have read them from the disk; close what plays them, and when another user owns them there, make them yours on $PI_HOST with sudo find $HOME_DISK/shared/$kind -mindepth 1 -exec chown -h \"\$USER\" {} +; then run the same command again"
fi
say "OK: every file of $from is in $kind with the same checksum"
