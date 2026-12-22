#!/usr/bin/env bash
# Param: WIFI_INTERFACE - the adapter that belongs to the robot alone
# Param: WIFI_NETWORK - the network name on the face of the robot
# Param: CREDENTIALS_DIRECTORY - set by systemd, holds the file wifi-key with the password
set -uo pipefail

FENCE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/fence.nft"
OWN_ADDRESS=172.31.1.172
ROBOT_ADDRESS=172.31.1.1
SCAN_SECONDS=10
LOOK_AGAIN=1
client=""

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

network() {
  local key
  key="$(<"$CREDENTIALS_DIRECTORY/wifi-key")" || return 1
  # Exception: the robot sends its broadcasts with TKIP, so a client that insists on CCMP for them never joins.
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

wait_for_adapter() {
  adapter_is_here && return 0
  printf 'waiting for the adapter %s\n' "$WIFI_INTERFACE"
  until adapter_is_here; do
    rest
  done
}

for name in WIFI_INTERFACE WIFI_NETWORK CREDENTIALS_DIRECTORY; do
  [ -n "${!name-}" ] || fail "$name is not set; start this script with walle-cozmo-wifi.service"
done
[ -s "$CREDENTIALS_DIRECTORY/wifi-key" ] || fail "the credential wifi-key is missing; run make deploy-cozmo"

trap 'kill "$client" 2>/dev/null; exit 0' TERM INT
fence_in
wait_for_adapter
ip address replace "$OWN_ADDRESS" peer "$ROBOT_ADDRESS/32" dev "$WIFI_INTERFACE" ||
  fail "$WIFI_INTERFACE takes no address"
wpa_supplicant -i "$WIFI_INTERFACE" -D nl80211 -c <(network) &
client=$!
while kill -0 "$client" 2>/dev/null; do
  fence_in
  adapter_is_here || fail "the adapter $WIFI_INTERFACE is gone"
  rest
done
fail "the WiFi client ended; read the lines above"
