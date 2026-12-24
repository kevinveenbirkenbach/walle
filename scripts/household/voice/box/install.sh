#!/usr/bin/env bash
set -uo pipefail

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)" || fail "cannot find the checkout above ${BASH_SOURCE[0]}"
box="$root/scripts/household/voice/box"
target=/usr/local/lib/walle-voice
python=/opt/walle-voice
settings=/etc/walle-voice
home=/var/lib/walle-voice
account=walle-voice
group=walle
orders=walle-orders
screen=/usr/local/bin/walle-screen
service=walle-voice.service
guard=walle-mute.service
forget=walle-forget

[ "$(id -u)" -eq 0 ] || fail "run this as root in walle's box, or run make deploy-voice on your computer"

# Param: $1 - file that holds an Authorization header
protect() {
  chown "root:$account" "$settings/$1" || fail "cannot give $settings/$1 to the group $account"
  chmod 0640 "$settings/$1" || fail "cannot protect $settings/$1"
}

# Param: $1 - file that holds the Authorization header
# Param: $2 - name of the variable in the hermes container that holds the key
header() {
  local key
  if [ ! -s "$settings/$1" ]; then
    if ! key="$(docker exec hermes printenv "$2" 2>/dev/null)" || [ -z "$key" ]; then
      printf 'NEXT: write the line "Authorization: Bearer <key>" to %s, then run this again\n' "$settings/$1"
      return 1
    fi
    (umask 0077 && printf 'Authorization: Bearer %s\n' "$key" >"$settings/$1") || fail "cannot write $settings/$1"
  fi
  protect "$1"
}

if systemctl cat "$service" >/dev/null 2>&1; then
  systemctl disable --now "$service" || fail "cannot stop $service"
fi

apt-get -o Acquire::Retries=3 install -y --no-install-recommends alsa-utils gpiod python3-venv curl bzip2 ca-certificates tzdata \
  || fail "apt-get could not install the packages; read its output above"

for name in "$group" "$account"; do
  getent group "$name" >/dev/null || groupadd --system "$name" || fail "cannot create the group $name"
done
id "$account" >/dev/null 2>&1 \
  || useradd --system --gid "$account" --groups "$group" --home-dir "$home" --shell /usr/sbin/nologin "$account" \
  || fail "cannot create the user $account"
usermod -aG "$group" "$account" || fail "cannot add $account to the group $group"
groupadd --system --force "$orders" || fail "cannot create the group $orders, which may switch guest mode on and fill the shopping list"
if getent group walle-screen >/dev/null; then
  usermod -aG walle-screen "$account" || fail "cannot let $account show cards"
fi

install -d -m 0755 "$target/scripts/household" "$home" || fail "cannot create $target"
install -d -m 0750 -o root -g "$account" "$settings" || fail "cannot create $settings"
install -d -m 0750 -o "$account" -g "$account" "$home/keep" || fail "cannot create $home/keep"
bash "$box/models.sh" "$home/models" || exit 1
[ -x "$python/bin/pip" ] || python3 -m venv --clear "$python" || fail "cannot create $python"
"$python/bin/pip" install --quiet --require-hashes --only-binary :all: --requirement "$box/requirements.txt" \
  || fail "the Python packages could not be installed"
install -m 0644 "$box/listen.service" "/etc/systemd/system/$service" || fail "cannot install $service"
install -m 0644 "$box/guard.service" "/etc/systemd/system/$guard" || fail "cannot install $guard"
install -m 0644 "$box/room/forget.service" "/etc/systemd/system/$forget.service" || fail "cannot install $forget.service"
install -m 0644 "$box/room/forget.timer" "/etc/systemd/system/$forget.timer" || fail "cannot install $forget.timer"
systemctl daemon-reload || fail "systemctl daemon-reload failed"
systemctl disable --now "$service" || fail "cannot stop $service"
rm -rf "$target/scripts/household/voice"
cp -r "$root/scripts/household/voice" "$target/scripts/household/voice" || fail "cannot copy the program to $target"
chmod -R u=rwX,go=rX "$target" || fail "cannot open $target for reading"
install -m 0755 "$box/command.sh" /usr/local/bin/walle-voice || fail "cannot install the walle-voice command"
install -m 0644 "$box/tmpfiles.conf" /etc/tmpfiles.d/walle.conf || fail "cannot install /etc/tmpfiles.d/walle.conf"
if [ ! -e "$settings/voice.toml" ]; then
  install -m 0644 "$box/voice.toml.example" "$settings/voice.toml" || fail "cannot write $settings/voice.toml"
  if [ -x "$screen" ]; then
    sed -i -e "s|^command = \[\]\$|command = [\"$screen\", \"say\"]|" -e "s|^seen = \[\]\$|seen = [\"bash\", \"$target/scripts/household/voice/box/sign.sh\"]|" \
      "$settings/voice.toml" || fail "cannot write $settings/voice.toml"
    printf 'the screen shows when he hears, because %s is there\n' "$screen"
  fi
fi
systemd-tmpfiles --create /etc/tmpfiles.d/walle.conf || fail "cannot create /run/walle"

systemctl enable "$guard" || fail "cannot enable $guard"
systemctl restart "$guard" || fail "$guard did not start; read journalctl -u $guard"

header speech.header OLLAMA_API_KEY || exit 1
rm -f "$settings/agent.header" || fail "cannot remove $settings/agent.header, which opens more than the room may ask for"
bash "$box/room/room.sh" "$settings/room.header" || exit 1
protect room.header
systemctl enable --now "$forget.timer" || fail "cannot start $forget.timer, which deletes the old questions every day"
bash "$box/room/forget.sh" || exit 1

bash "$box/start.sh" "$service"
