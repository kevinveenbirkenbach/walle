#!/usr/bin/env bash
# Param: $1 - file holding the message to walle; the message and his answer are appended to $LOG_DIR/ask.log
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

message_file="${1:?usage: ask.sh <message file>}"
[ -s "$message_file" ] || fail "message file $message_file is missing or empty"
[ -s "$HERMES_CLIENT_DIR/auth.header" ] || fail "$HERMES_CLIENT_DIR/auth.header is missing; it holds the Authorization header of the Hermes API"
[ -s "$HERMES_CLIENT_DIR/ca.crt" ] || fail "$HERMES_CLIENT_DIR/ca.crt is missing; it holds the CA that signed $HERMES_FQDN"
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/ask.log") 2>&1
say "message to walle"
cat "$message_file"
say "walle's answer"
body="$(jq -n --rawfile text "$message_file" '{model: "hermes-agent", messages: [{role: "user", content: $text}]}')"
curl -sS --max-time 600 --cacert "$HERMES_CLIENT_DIR/ca.crt" -H @"$HERMES_CLIENT_DIR/auth.header" \
  -H 'Content-Type: application/json' -d "$body" "https://$HERMES_FQDN/v1/chat/completions" \
  | jq -r '.choices[0].message.content // .error // .'
say "done"
