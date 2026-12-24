#!/usr/bin/env bash
set -uo pipefail

UNITS=(walle-cozmo walle-cozmo-wifi)
left=0

gone() {
  "$@" || {
    printf 'WARN: this did not work: %s\n' "$*" >&2
    left=1
  }
}

for unit in "${UNITS[@]}"; do
  if [ -e "/etc/systemd/system/$unit.service" ]; then
    gone systemctl disable --now "$unit"
    gone rm -f "/etc/systemd/system/$unit.service"
  fi
  gone rm -rf "/etc/systemd/system/$unit.service.d"
done
gone systemctl daemon-reload
if nft list table inet walle_cozmo >/dev/null 2>&1; then
  gone nft delete table inet walle_cozmo
fi
gone rm -rf /etc/walle-cozmo /opt/walle-cozmo /usr/local/bin/walle-cozmo
if getent passwd walle-cozmo >/dev/null; then
  gone userdel walle-cozmo
fi
[ "$left" -eq 0 ] || exit 1
printf 'OK: walle-cozmo is gone from the box, with the password of the robot\n'
