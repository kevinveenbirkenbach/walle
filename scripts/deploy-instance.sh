#!/usr/bin/env bash
# Param: PI_HOST PI_LOG INSTANCE_HOST INSTANCE_LOG INCUS_REMOTE INCUS_PROJECT INCUS_SOCKET INSTANCE_WAIT HERMES_FQDN HOSTS_SELF_RESOLVE INVENTORY_DIR DEPLOY_EXTRA_ARGS  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_green "$PI_LOG" "$PI_HOST"
assert_no_placeholders "$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml"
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
  # shellcheck disable=SC2016
  incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" -- sh -c \
    'line="127.0.0.1 $1 $2"; grep -qxF "$line" /etc/hosts || { sed -i "/ $2\$/d" /etc/hosts; printf "%s\n" "$line" >> /etc/hosts; }; getent hosts "$1"' \
    sh "$HERMES_FQDN" "$LOCAL_DNS_MARK" </dev/null || fail "$HERMES_FQDN does not resolve inside $INSTANCE_HOST; check /etc/hosts there"
fi

run_deploy "$INSTANCE_HOST" "$INSTANCE_LOG"
