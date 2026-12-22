#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in, passed by run.sh
# Param: $2 - Incus project of that instance, passed by run.sh
set -uo pipefail
ETC=/etc/walle-selfcare
LOCKED="$ETC/locked"
BOOT=/usr/local/lib/walle-selfcare/boot
TOOLS=/etc/initramfs-tools

fail() {
  printf 'FAIL: %s\n' "$*"
  exit 1
}

remove() {
  rm -f "$TOOLS/hooks/walle-locked" "$TOOLS/scripts/init-premount/walle-locked" "$TOOLS/scripts/init-bottom/walle-locked"
}

undo() {
  remove
  update-initramfs -u -k all
  fail "$1; the boot sign is removed again and the start is as before"
}

for tool in dbclient update-initramfs lsinitramfs getent; do
  command -v "$tool" >/dev/null || fail "$tool is not installed on the Pi"
done
[ -s "$LOCKED/key" ] || fail "$LOCKED/key is missing; run make setup-selfcare"
[ -s "$ETC/known_hosts" ] || fail "$ETC/known_hosts is missing; run make setup-lookout first"
[ -d "$BOOT" ] || fail "$BOOT is missing; run make setup-selfcare"

target="$(python3 -c 'import sys, tomllib; sign = tomllib.load(open(sys.argv[1], "rb"))["sign"]; print(sign["target"], sign["port"])' "$ETC/pi.toml")" || fail "cannot read [sign] in $ETC/pi.toml"
read -r login port <<<"$target"
[[ "$login" == *@* ]] || fail "[sign] target is empty in $ETC/pi.toml"
address="$(getent ahostsv4 "${login#*@}" | awk 'NR == 1 { print $1 }')"
[ -n "$address" ] || fail "${login#*@} has no IPv4 address; the boot stage speaks only IPv4"

printf 'TARGET=%s\nPORT=%s\n' "${login%@*}@$address" "$port" >"$LOCKED/target.env" || fail "could not write $LOCKED/target.env"
# Exception: dbclient looks for the plain address, whatever the port
awk -v host="$address" '{ $1 = host; print }' "$ETC/known_hosts" >"$LOCKED/known_hosts" || fail "could not write $LOCKED/known_hosts"

echo "== leave one sign with the key of the boot stage"
TRY="$(mktemp -d)" || fail "could not make a folder for the trial"
trap 'rm -rf "$TRY"' EXIT
install -D -m 0600 "$LOCKED/known_hosts" "$TRY/.ssh/known_hosts" || fail "could not prepare the trial"
HOME="$TRY" timeout -k 1 30 dbclient -T -I 30 -i "$LOCKED/key" -p "$port" "${login%@*}@$address" locked </dev/null >"$TRY/said" 2>&1 ||
  fail "the second machine does not take the boot sign: $(tr -cd '[:print:]\n' <"$TRY/said" | grep . | head -n 4 | cut -c 1-200)"

install -m 0755 "$BOOT/hook.sh" "$TOOLS/hooks/walle-locked" || undo "could not install the boot hook"
install -m 0755 "$BOOT/start.sh" "$TOOLS/scripts/init-premount/walle-locked" || undo "could not install the boot script"
install -m 0755 "$BOOT/stop.sh" "$TOOLS/scripts/init-bottom/walle-locked" || undo "could not install the boot script"
update-initramfs -u -k all || undo "the start image could not be built"
mapfile -t images < <(find /boot -maxdepth 2 -type f \( -name 'initrd.img-*' -o -name 'initramfs*' \) -newer "$LOCKED/target.env")
[ "${#images[@]}" -gt 0 ] || undo "no new start image found under /boot"
for image in "${images[@]}"; do
  files="$(lsinitramfs "$image")" || undo "$image cannot be read"
  for need in bin/dbclient etc/walle-locked/key scripts/init-premount/walle-locked bin/cryptroot-unlock; do
    grep -q "$need" <<<"$files" || undo "$need is not in $image"
  done
done
echo "OK: from the next start on he says when he waits for the passphrase"
