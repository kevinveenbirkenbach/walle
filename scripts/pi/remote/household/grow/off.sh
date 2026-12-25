#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in
# Param: $2 - Incus project of that instance
set -uo pipefail
umask 077
INSTANCE="$1"
PROJECT="$2"
LIB=/usr/local/lib/walle-grow
VAR=/var/lib/walle-grow

fail() {
  printf 'FAIL: %s\n' "$*"
  exit 1
}

[ -d "$LIB" ] || [ ! -d "$LIB.old" ] || mv -T "$LIB.old" "$LIB" || fail "could not bring the program back"
[ -d "$LIB" ] || fail "growing was never on"
systemctl disable --now walle-grow.timer || fail "the timer does not stop"
systemctl stop walle-grow.service || fail "the running look does not stop"
(cd "$LIB" && INCUS_CONF="$VAR/incus" python3 -m walle_guard off --instance "$INSTANCE" --project "$PROJECT" \
  --settings /etc/walle-grow/settings.toml --var "$VAR") || fail "the line above says what to do"
