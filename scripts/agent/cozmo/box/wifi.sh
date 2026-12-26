#!/usr/bin/env bash
# Param: WIFI_INTERFACE - the adapter that belongs to the robot alone
# Param: WIFI_NETWORK - the network name on the face of the robot
# Param: CREDENTIALS_DIRECTORY - set by systemd, holds the file wifi-key with the password
# Param: RUNTIME_DIRECTORY - set by systemd, gets the file state: absent, listening, deaf, asleep, refused or joined
set -uo pipefail

FENCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/fence.nft"
OWN_ADDRESS=172.31.1.172
ROBOT_ADDRESS=172.31.1.1
SCAN_SECONDS=60
LOOK_AGAIN=1
STICK_ROUNDS=5
DEAF_LOOKS=20
WAKES=5
client=""
round=0
deaf=0
woken=0

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

network() {
  local key
  key="$(<"$CREDENTIALS_DIRECTORY/wifi-key")" || return 1
  printf 'autoscan=periodic:%s\nnetwork={\n  ssid="%s"\n  psk="%s"\n  key_mgmt=WPA-PSK\n  proto=RSN\n  pairwise=CCMP\n  group=CCMP TKIP\n}\n' \
    "$SCAN_SECONDS" "$WIFI_NETWORK" "$key"
}

adapter_is_here() {
  ip -o link show dev "$WIFI_INTERFACE" >/dev/null 2>&1
}

fence_in() {
  nft list table inet walle_cozmo >/dev/null 2>&1 || nft -D adapter="$WIFI_INTERFACE" -f "$FENCE" ||
    fail "the fence around $WIFI_INTERFACE does not load"
}

rest() {
  sleep "$LOOK_AGAIN" &
  wait $!
}

note() {
  local file="$RUNTIME_DIRECTORY/state"
  if ! { printf '%s\n' "$1" >"$file.new" && mv "$file.new" "$file"; }; then
    fail "$file cannot be written"
  fi
}

nobody_else_steers() {
  local line
  for line in /proc/[0-9]*/cmdline; do
    grep -qzxE -- "(-i)?$WIFI_INTERFACE" "$line" 2>/dev/null || continue
    case "$(cat "${line%cmdline}comm" 2>/dev/null)" in
      wpa_supplicant | dhclient | dhcpcd | udhcpc)
        fail "process $(basename "${line%/cmdline}") already steers $WIFI_INTERFACE; end it, this service does its work"
        ;;
    esac
  done
}

keep_ready() {
  ip link set "$WIFI_INTERFACE" up || return 1
  [[ "$(ip -o -4 address show dev "$WIFI_INTERFACE")" == *" $OWN_ADDRESS "* ]] ||
    ip address replace "$OWN_ADDRESS" peer "$ROBOT_ADDRESS/32" dev "$WIFI_INTERFACE"
}

save_no_power() {
  iw dev "$WIFI_INTERFACE" set power_save off ||
    printf 'WARN: %s keeps its power saving and may fall asleep\n' "$WIFI_INTERFACE" >&2
}

hearing() {
  local air
  if [[ "$(iw dev "$WIFI_INTERFACE" link)" == 'Connected to '* ]]; then
    printf 'joined\n'
    return
  fi
  air="$(iw dev "$WIFI_INTERFACE" scan dump)"
  if [ -z "$air" ]; then
    printf 'deaf\n'
  elif grep -qxF -- $'\tSSID: '"$WIFI_NETWORK" <<<"$air"; then
    printf 'refused\n'
  else
    printf 'asleep\n'
  fi
}

wake_stick() {
  printf '%s hears no network at all; switching it off and on, %s of %s\n' "$WIFI_INTERFACE" "$woken" "$WAKES"
  ip link set "$WIFI_INTERFACE" down
  rest
  keep_ready
  save_no_power
}

look_after_stick() {
  local heard
  keep_ready || fail "$WIFI_INTERFACE takes no address"
  heard="$(hearing)"
  if [ "$heard" != deaf ]; then
    deaf=0
    woken=0
    note "$heard"
    return
  fi
  deaf=$((deaf + 1))
  [ "$deaf" -ge "$DEAF_LOOKS" ] || return 0
  deaf=0
  note deaf
  [ "$woken" -lt "$WAKES" ] || return 0
  woken=$((woken + 1))
  wake_stick
}

wait_for_adapter() {
  adapter_is_here && return 0
  note absent
  printf 'waiting for the adapter %s\n' "$WIFI_INTERFACE"
  until adapter_is_here; do
    rest
  done
}

for name in WIFI_INTERFACE WIFI_NETWORK CREDENTIALS_DIRECTORY RUNTIME_DIRECTORY; do
  [ -n "${!name-}" ] || fail "$name is not set; start this script with walle-cozmo-wifi.service"
done
[ -s "$CREDENTIALS_DIRECTORY/wifi-key" ] || fail "the credential wifi-key is missing; run make deploy-cozmo"

trap 'kill "$client" 2>/dev/null; exit 0' TERM INT
fence_in
wait_for_adapter
nobody_else_steers
note listening
ip address flush dev "$WIFI_INTERFACE" || fail "the old addresses of $WIFI_INTERFACE stay"
keep_ready || fail "$WIFI_INTERFACE takes no address"
save_no_power
wpa_supplicant -i "$WIFI_INTERFACE" -D nl80211 -c <(network) &
client=$!
while kill -0 "$client" 2>/dev/null; do
  fence_in
  adapter_is_here || fail "the adapter $WIFI_INTERFACE is gone"
  [ $((round % STICK_ROUNDS)) -ne 0 ] || look_after_stick
  round=$((round + 1))
  rest
done
fail "the WiFi client ended; read the lines above"
