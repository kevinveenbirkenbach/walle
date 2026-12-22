#!/usr/bin/env bash
HOME_CONFIG_KEYS=(HOME_HOST HOME_IPV4 HOME_APPS HOME_PI_RESERVE_MB)

declare -A home_given=()
for home_key in "${HOME_CONFIG_KEYS[@]}"; do
  if [[ -v $home_key ]]; then
    home_given[$home_key]="${!home_key}"
  fi
done
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
for home_key in "${!home_given[@]}"; do
  printf -v "$home_key" '%s' "${home_given[$home_key]}"
done
for home_key in "${HOME_CONFIG_KEYS[@]}"; do
  [ -n "${!home_key:-}" ] || fail "$home_key is not set; copy its line from config.env.example to $WALLE_CONFIG_FILE"
  export "${home_key?}"
done
unset home_given home_key

[[ "$HOME_HOST" =~ ^[a-z][a-z0-9-]{0,30}$ ]] || fail "HOME_HOST '$HOME_HOST' must match ^[a-z][a-z0-9-]{0,30}\$"
[[ "$HOME_IPV4" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || fail "HOME_IPV4 '$HOME_IPV4' is no IPv4 address"
[[ "$HOME_PI_RESERVE_MB" =~ ^[0-9]+$ ]] || fail "HOME_PI_RESERVE_MB '$HOME_PI_RESERVE_MB' is no number"
[ "$HOME_HOST" != "$PI_HOST" ] && [ "$HOME_HOST" != "$INSTANCE_HOST" ] || fail "HOME_HOST must differ from PI_HOST and INSTANCE_HOST"

export HOME_PROJECT="home-$HOME_HOST"
export HOME_LIVE="$INVENTORY_DIR/home"
export HOME_VARS="$INVENTORY_DIR/host_vars/$HOME_HOST.yml"
export HOME_LOG="$LOG_DIR/deploy-$HOME_HOST.log"
export HOME_ACCESS="$WALLE_ROOT/access.yml"
export HOME_PI_VARS="$INVENTORY_DIR/host_vars/$PI_HOST.yml"

in_home() {
  incus exec "$INCUS_REMOTE:$HOME_HOST" --project "$HOME_PROJECT" -- "$@"
}

in_walle() {
  incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" -- "$@"
}

wizard() {
  (cd "$WALLE_ROOT" && "$PYTHON_BIN" -m scripts.home.wizard "$@")
}

find_stick() {
  wizard stick -- ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" \
    "$PI_TARGET" "set -- /sys/bus/usb/devices; $(<"$WALLE_ROOT/scripts/home/remote/usb-list.sh")"
}

put_box() {
  local memory
  memory="$(ssh_pi cat /proc/meminfo)" || fail "could not read the memory of $PI_HOST"
  wizard box <<<"$memory" || fail "the inventory of $PI_HOST was not changed"
}

with_hub() {
  wizard "$1" -- incus exec "$INCUS_REMOTE:$HOME_HOST" --project "$HOME_PROJECT" -- docker exec -i homeassistant python3
}
