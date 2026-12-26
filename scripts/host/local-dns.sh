#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

line="$PI_ADDRESS $HERMES_FQDN $LOCAL_DNS_MARK"
say "control host: $HERMES_FQDN -> $PI_ADDRESS"
if grep -qxF "$line" /etc/hosts; then
  say "control host: entry already present"
elif grep -qF "$LOCAL_DNS_MARK" /etc/hosts; then
  fail "/etc/hosts holds another line marked '$LOCAL_DNS_MARK'; remove it by hand, this script never rewrites foreign lines"
else
  printf '%s\n' "$line" | sudo tee -a /etc/hosts >/dev/null
fi
getent hosts "$HERMES_FQDN"

if [ "$HOSTS_SELF_RESOLVE" = true ]; then
  say "$PI_HOST: skipped, the inventory maps $HERMES_FQDN through sys-hostname (requirement 150)"
  exit 0
fi
say "$PI_HOST: $HERMES_FQDN -> 127.0.0.1"
ansible_pi -m ansible.builtin.lineinfile \
  -a "path=/etc/hosts regexp='${LOCAL_DNS_MARK}\$' line='127.0.0.1 ${HERMES_FQDN} ${LOCAL_DNS_MARK}'"
say "OK: $HERMES_FQDN resolves on the control host and on $PI_HOST"
