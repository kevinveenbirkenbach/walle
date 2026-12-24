#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_green "$PI_LOG" "$PI_HOST"
assert_no_placeholders "$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml"
check_access instance "$INSTANCE_HOST"
incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"

open_incus_tunnel
incus info "$INCUS_REMOTE:" >/dev/null </dev/null || fail "incus on $PI_HOST does not answer through $INCUS_SOCKET"

say "waiting up to $INSTANCE_WAIT s for $INSTANCE_HOST to run (autostart after a Pi boot)"
state=""
deadline=$((SECONDS + INSTANCE_WAIT))
while [ "$SECONDS" -lt "$deadline" ]; do
  state="$(incus list "$INCUS_REMOTE:" --project "$INCUS_PROJECT" --format csv -c ns </dev/null | awk -F, -v n="$INSTANCE_HOST" '$1==n{print $2}')"
  if [ "$state" = "RUNNING" ]; then
    break
  fi
  sleep 5
done
if [ "$state" != "RUNNING" ]; then
  [ -n "$state" ] || fail "instance $INSTANCE_HOST does not exist in project $INCUS_PROJECT; check the deploy of $PI_HOST"
  say "$INSTANCE_HOST is $state after $INSTANCE_WAIT s; starting it"
  incus start "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" </dev/null
  sleep 15
fi
incus list "$INCUS_REMOTE:" --project "$INCUS_PROJECT" --format csv -c ns </dev/null

if [ "$HOSTS_SELF_RESOLVE" = true ]; then
  say "$INSTANCE_HOST: the inventory resolves $HERMES_FQDN itself (requirement 150)"
else
  say "$INSTANCE_HOST: $HERMES_FQDN -> 127.0.0.1"
  incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" -- sh -s -- \
    "$HERMES_FQDN" "$LOCAL_DNS_MARK" <"$(dirname "${BASH_SOURCE[0]}")/etc-hosts.sh" || fail "$HERMES_FQDN does not resolve inside $INSTANCE_HOST; check /etc/hosts there"
fi

in_box=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

end_deploy() {
  "${in_box[@]}" systemctl stop 'walle-deploy*' </dev/null || say "NOTE: walle-deploy still runs in $INSTANCE_HOST; it ends by itself after six hours"
  if kill -0 "$TUNNEL_PID" 2>/dev/null; then
    kill "$TUNNEL_PID"
  fi
}

trap end_deploy EXIT
"${in_box[@]}" systemctl stop 'walle-deploy*' </dev/null
"${in_box[@]}" systemd-run --quiet --collect --unit=walle-deploy --property=RuntimeMaxSec=6h sleep infinity </dev/null \
  || say "NOTE: the watcher of the Pi does not know about this deploy, so it may restart an ill service meanwhile"

run_deploy "$INSTANCE_HOST" "$INSTANCE_LOG"
