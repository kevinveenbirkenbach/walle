#!/usr/bin/env bash
# Param: $1 - file holding the message to walle; the message without a signed order and his answer are appended to $LOG_DIR/ask.log
# Param: $2 - name of the server-side conversation walle keeps between messages
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

# Param: $1 - HTTP status of the answer, 000 without one
unanswered() {
  if [[ "$1" == 4?? ]]; then
    say "HTTP $1: walle did not take the message; send it again once make status is green"
  else
    say "HTTP $1: walle may have got the message all the same; ask him in this conversation whether it arrived before you send it again"
  fi
  exit 1
}

message_file="${1:?usage: ask.sh <message file> <conversation name>}"
conversation="${2:?usage: ask.sh <message file> <conversation name>}"
[ -s "$message_file" ] || fail "message file $message_file is missing or empty"
[ -s "$HERMES_CLIENT_DIR/auth.header" ] || fail "$HERMES_CLIENT_DIR/auth.header is missing; it holds the Authorization header of the Hermes API"
[ -s "$HERMES_CLIENT_DIR/ca.crt" ] || fail "$HERMES_CLIENT_DIR/ca.crt is missing; it holds the CA that signed $HERMES_FQDN"
mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/ask.log") 2>&1
say "message to walle (conversation $conversation)"
jq -Rrs 'rtrimstr("\n") | sub("(?s)-----BEGIN WALLE ORDER-----.*-----END SSH SIGNATURE-----"; "[a signed order]") | sub("(?s)-----BEGIN WALLE ORDER-----.*"; "[a signed order]")' "$message_file"
say "walle's answer"
body="$(jq -n --rawfile text "$message_file" --arg conv "$conversation" '{model: "hermes-agent", input: $text, conversation: $conv}')"
answer="$(mktemp)"
trap 'rm -f "$answer"' EXIT
if ! code="$(curl -sS --max-time 1800 --cacert "$HERMES_CLIENT_DIR/ca.crt" -H @"$HERMES_CLIENT_DIR/auth.header" \
  -H 'Content-Type: application/json' -d "$body" -o "$answer" -w '%{http_code}' "https://$HERMES_FQDN/v1/responses")"; then
  unanswered "$code"
fi
if jq -e . "$answer" >/dev/null 2>&1; then
  jq -r '. as $r | [$r.output[]? | select(.type == "message") | .content[]? | .text? // empty] | join("\n") as $t | if $t == "" then ($r.error // $r) else $t end' "$answer"
  [ "$code" -lt 400 ] || unanswered "$code"
else
  head -c 200 "$answer" | tr -d '\r' | sed -e 's/<[^>]*>//g'
  echo
  unanswered "$code"
fi
say "done"
