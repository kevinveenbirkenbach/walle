#!/usr/bin/env bash
set -uo pipefail

# shellcheck source-path=SCRIPTDIR source=base.sh
. "$(dirname "${BASH_SOURCE[0]}")/base.sh" || exit 1
: "${account:?} ${box:?} ${group:?} ${guard:?} ${home:?} ${target:?} ${units:?}"
python=/opt/walle-voice
settings=/etc/walle-voice
service=walle-voice.service
orders=walle-orders
screen=/usr/local/bin/walle-screen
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

make_accounts
usermod -aG "$group" "$account" || fail "cannot add $account to the group $group"
groupadd --system --force "$orders" || fail "cannot create the group $orders, which may switch guest mode on and fill the shopping list"
if getent group walle-screen >/dev/null; then
  usermod -aG walle-screen "$account" || fail "cannot let $account show cards"
fi

make_folders
install -d -m 0750 -o root -g "$account" "$settings" || fail "cannot create $settings"
bash "$box/models.sh" "$home/models" || exit 1
[ -x "$python/bin/pip" ] || python3 -m venv --clear "$python" || fail "cannot create $python"
"$python/bin/pip" install --quiet --require-hashes --only-binary :all: --requirement "$box/requirements.txt" \
  || fail "the Python packages could not be installed"
install -m 0644 "$box/listen.service" "$units/$service" || fail "cannot install $service"
install_guard
rm -f "$units/$guard.d/alone.conf" /run/walle/mute-guard || fail "cannot remove $units/$guard.d/alone.conf, which keeps the state file in a home without a voice"
install -m 0644 "$box/room/forget.service" "$units/$forget.service" || fail "cannot install $forget.service"
install -m 0644 "$box/room/forget.timer" "$units/$forget.timer" || fail "cannot install $forget.timer"
systemctl daemon-reload || fail "systemctl daemon-reload failed"
systemctl disable --now "$service" || fail "cannot stop $service"
copy_program
if [ ! -e "$settings/voice.toml" ]; then
  install -m 0644 "$box/voice.toml.example" "$settings/voice.toml" || fail "cannot write $settings/voice.toml"
  if [ -x "$screen" ]; then
    sed -i -e "s|^command = \[\]\$|command = [\"$screen\", \"say\"]|" -e "s|^seen = \[\]\$|seen = [\"bash\", \"$target/scripts/household/voice/box/sign.sh\"]|" \
      "$settings/voice.toml" || fail "cannot write $settings/voice.toml"
    printf 'the screen shows when he hears, because %s is there\n' "$screen"
  fi
fi
start_guard

header speech.header OLLAMA_API_KEY || exit 1
rm -f "$settings/agent.header" || fail "cannot remove $settings/agent.header, which opens more than the room may ask for"
bash "$box/room/room.sh" "$settings/room.header" || exit 1
protect room.header
systemctl enable --now "$forget.timer" || fail "cannot start $forget.timer, which deletes the old questions every day"
bash "$box/room/forget.sh" || exit 1

bash "$box/start.sh" "$service"
