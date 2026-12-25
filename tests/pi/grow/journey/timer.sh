#!/usr/bin/env bash
set -uo pipefail
unit=/etc/systemd/system/walle-grow.service
trap 'exit 0' TERM
for tool in incus systemctl; do install -m 0755 "/walle/tests/pi/grow/journey/$tool.sh" "/usr/local/bin/$tool"; done

while :; do
  if [ -e /run/walle-grow.timer ]; then
    (
      set -a
      # shellcheck source=/dev/null
      . /etc/walle-grow/box.env
      cd "$(sed -n 's/^WorkingDirectory=//p' "$unit")" || exit 1
      eval "$(sed -n 's/^ExecStart=//p' "$unit" | sed 's|/usr/bin/python3|python3|')"
    )
  fi
  sleep 1
done
