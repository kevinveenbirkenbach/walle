#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in, passed by run.sh
# Param: $2 - Incus project of that instance, passed by run.sh
set -uo pipefail
ETC=/etc/walle-selfcare
LOCKED="$ETC/locked"
KEPT=/var/lib/walle-selfcare/before
STARTS=/boot
SUMS=/var/lib/initramfs-tools
BOOT=/usr/local/lib/walle-selfcare/boot
TOOLS=/etc/initramfs-tools
HOOK="$TOOLS/hooks/walle-locked"
START="$TOOLS/scripts/init-premount/walle-locked"
STOP="$TOOLS/scripts/init-bottom/walle-locked"
MINE=("$HOOK" "$START" "$STOP" "$LOCKED/target.env" "$LOCKED/known_hosts")
CAREFUL="Do not switch the Pi off and do not restart it. Make room in $STARTS with apt autoremove, then run make setup-lockedsign again. The files from before are in $KEPT"
TRY=""
CHANGED=no

fail() {
  printf 'FAIL: %s\n' "$*"
  exit 1
}

since() {
  sha256sum /proc/sys/kernel/random/boot_id /var/lib/dpkg/status
}

images() {
  find "$STARTS" -maxdepth 2 -type f \( -name 'initrd.img-*' -o -name 'initramfs*' \) "$@"
}

remove_new() {
  local file status=0
  while IFS= read -r file; do
    [ -e "$KEPT$file" ] || rm -f "$file" || status=1
  done
  return "$status"
}

# Param: $@ - words for find that leave some of the kept files out
copy_back() {
  local file status=0
  while IFS= read -r file; do
    cmp -s "$KEPT$file" "$file" || { cp -p "$KEPT$file" "$file"; sync "$file"; } 2>/dev/null
    cmp -s "$KEPT$file" "$file" || {
      printf '== %s is not as it was\n' "$file"
      status=1
    }
  done < <(find "$KEPT" -type f "$@" -printf '/%P\n')
  return "$status"
}

finish() {
  trap '' HUP INT TERM PIPE
  rm -rf "$TRY" "$KEPT.part"
  [ "$CHANGED" = yes ] || return
  if { printf '%s\n' "${MINE[@]}" && images; } | remove_new && copy_back; then
    rm -rf "$KEPT" "$KEPT.since"
    echo "== every file of the start is as it was before"
  else
    echo "FAIL: the way back failed too. $CAREFUL"
  fi
}
trap finish EXIT

for tool in dbclient update-initramfs lsinitramfs getent cmp; do
  command -v "$tool" >/dev/null || fail "$tool is not installed on the Pi"
done
[ -s "$LOCKED/key" ] || fail "$LOCKED/key is missing; run make setup-selfcare"
[ -s "$ETC/known_hosts" ] || fail "$ETC/known_hosts is missing; run make setup-lookout first"
[ -d "$BOOT" ] || fail "$BOOT is missing; run make setup-selfcare"
if [ -d "$KEPT" ]; then
  echo "== an earlier try did not come to its end; put back what was there before it"
  LEAVE=()
  [ "$(since)" = "$(cat "$KEPT.since")" ] || LEAVE=(! -path "$KEPT$STARTS/*" ! -path "$KEPT$SUMS/*")
  { printf '%s\n' "${MINE[@]}" | remove_new && copy_back "${LEAVE[@]}"; } || fail "the way back failed. $CAREFUL"
  [ "${#LEAVE[@]}" -eq 0 ] || update-initramfs -u -k all || fail "the start images could not be built. $CAREFUL"
  rm -rf "$KEPT" "$KEPT.since"
fi

target="$(python3 -c 'import sys, tomllib; sign = tomllib.load(open(sys.argv[1], "rb"))["sign"]; print(sign["target"], sign["port"])' "$ETC/pi.toml")" || fail "cannot read [sign] in $ETC/pi.toml"
read -r login port <<<"$target"
[[ "$login" == *@* ]] || fail "[sign] target is empty in $ETC/pi.toml"
address="$(getent ahostsv4 "${login#*@}" | awk 'NR == 1 { print $1 }')"
[ -n "$address" ] || fail "${login#*@} has no IPv4 address; the boot stage speaks only IPv4"

echo "== leave one sign with the key of the boot stage"
TRY="$(mktemp -d)" || fail "could not make a folder for the trial"
printf 'TARGET=%s\nPORT=%s\n' "${login%@*}@$address" "$port" >"$TRY/target.env" || fail "could not write $TRY/target.env"
install -d -m 0700 "$TRY/.ssh" || fail "could not prepare the trial"
awk -v host="$address" '{ $1 = host; print }' "$ETC/known_hosts" >"$TRY/.ssh/known_hosts" || fail "could not write $TRY/.ssh/known_hosts"
HOME="$TRY" timeout -k 1 30 dbclient -T -I 30 -i "$LOCKED/key" -p "$port" "${login%@*}@$address" locked </dev/null >"$TRY/said" 2>&1 ||
  fail "the second machine does not take the boot sign: $(tr -cd '[:print:]\n' <"$TRY/said" | grep . | head -n 4 | cut -c 1-200)"

echo "== keep the files of today's start"
rm -rf "$KEPT.part"
install -d -m 0700 "$KEPT.part" || fail "could not create $KEPT.part"
while IFS= read -r file; do
  [ ! -e "$file" ] || cp -p --parents "$file" "$KEPT.part/" || fail "there is no room to keep $file; nothing was changed"
done < <(printf '%s\n' "${MINE[@]}" && images && find "$SUMS" -type f)
{ since >"$KEPT.since" && mv "$KEPT.part" "$KEPT"; } || fail "could not keep the files of today's start; nothing was changed"
CHANGED=yes

echo "== build the start images with the sign"
install -m 0600 "$TRY/target.env" "$LOCKED/target.env" || fail "could not write $LOCKED/target.env"
install -m 0600 "$TRY/.ssh/known_hosts" "$LOCKED/known_hosts" || fail "could not write $LOCKED/known_hosts"
install -m 0755 "$BOOT/hook.sh" "$HOOK" || fail "could not install the boot hook"
install -m 0755 "$BOOT/start.sh" "$START" || fail "could not install the boot script"
install -m 0755 "$BOOT/stop.sh" "$STOP" || fail "could not install the boot script"
update-initramfs -u -k all || fail "the start image could not be built"
mapfile -t built < <(images -newer "$LOCKED/target.env")
[ "${#built[@]}" -gt 0 ] || fail "no new start image found under $STARTS"
for image in "${built[@]}"; do
  files="$(lsinitramfs "$image")" || fail "$image cannot be read"
  for need in bin/dbclient etc/walle-locked/key scripts/init-premount/walle-locked bin/cryptroot-unlock; do
    grep -q "$need" <<<"$files" || fail "$need is not in $image"
  done
done
sync "${built[@]}" || fail "the new start images do not reach the disk"
CHANGED=no
rm -rf "$KEPT" "$KEPT.since"
echo "OK: from the next start on he says when he waits for the passphrase"
