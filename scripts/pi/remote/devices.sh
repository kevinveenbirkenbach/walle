#!/usr/bin/env bash
# Param: $1 - Incus instance of Hermes
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
IN=(incus exec "$INSTANCE" --project "$PROJECT" --)

step() {
  printf '\n== %s\n' "$1"
}

step "USB devices on the Pi"
lsusb | grep -v 'root hub'

step "USB ids Incus passes into $INSTANCE on plug-in"
incus config device show "$INSTANCE" --project "$PROJECT" | grep -E '^[a-z0-9_-]+:|type: unix-hotplug|vendorid|productid'

step "camera nodes inside $INSTANCE"
"${IN[@]}" sh -c 'ls -l /dev/video* 2>/dev/null || echo "none: camera unplugged or switched off"'

step "devices hermes got when it was created"
"${IN[@]}" docker inspect hermes --format '{{range .HostConfig.Devices}}{{.PathOnHost}} {{end}}'

step "hint"
echo "Camera plugged in or switched on after hermes started: run 'make hermes-start' to recreate hermes with it."
