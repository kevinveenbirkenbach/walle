#!/usr/bin/env bash
# Param: $1 - container name of Home Assistant
# Param: $2 - serial number of the leading Zigbee stick, empty when it has none
set -uo pipefail

CONTAINER="$1"
SERIAL="$2"
COMPOSE=/usr/local/bin/compose

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[ -x "$COMPOSE" ] || fail "$COMPOSE is missing; is the deploy of this box green?"
folder="$(docker inspect "$CONTAINER" --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')" ||
  fail "there is no container $CONTAINER"
service="$(docker inspect "$CONTAINER" --format '{{index .Config.Labels "com.docker.compose.service"}}')"
project="$(docker inspect "$CONTAINER" --format '{{index .Config.Labels "com.docker.compose.project"}}')"
[ -n "$folder" ] && [ -n "$service" ] && [ -n "$project" ] || fail "$CONTAINER carries no compose labels"

cat >"$folder/compose.override.yml" <<YAML
services:
  $service:
    volumes:
      - /dev:/dev:rslave
    tmpfs:
      - /dev/pts
      - /dev/incus
    device_cgroup_rules:
      - "c 188:* rmw"
      - "c 166:* rmw"
    ports:
      - "127.0.0.1:8092:8092"
YAML

install -m 0755 /root/walle-zigbee-link.sh /usr/local/sbin/walle-zigbee-link || fail "the link script is missing"
printf '%s\n' "$SERIAL" >/etc/walle-zigbee-serial
cat >/etc/systemd/system/walle-zigbee.service <<'UNIT'
[Unit]
Description=Give the Zigbee stick one name
StartLimitIntervalSec=0

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'exec /usr/local/sbin/walle-zigbee-link "$(cat /etc/walle-zigbee-serial)"'

[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/systemd/system/walle-zigbee.path <<'UNIT'
[Unit]
Description=Watch for the Zigbee stick

[Path]
PathChanged=/dev

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload || fail "the stick cannot be watched"
systemctl enable walle-zigbee.service walle-zigbee.path || fail "the stick cannot be watched"
systemctl restart walle-zigbee.service walle-zigbee.path || fail "the stick cannot be watched"

"$COMPOSE" --chdir "$folder" --project "$project" up -d "$service" || fail "Home Assistant did not start"
docker restart "$CONTAINER" >/dev/null || fail "Home Assistant did not restart"
for _ in $(seq 90); do
  if docker exec "$CONTAINER" python3 -c 'import urllib.request as u; u.urlopen("http://127.0.0.1:8123/manifest.json")' 2>/dev/null; then
    printf 'OK: Home Assistant runs with the part for walle\n'
    exit 0
  fi
  sleep 2
done
fail "Home Assistant does not answer after 3 minutes; read: docker logs $CONTAINER"
