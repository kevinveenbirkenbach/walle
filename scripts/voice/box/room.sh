#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - file with the line "Authorization: Bearer <key>" that opens only walle's profile for the room; it is made when it is missing

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

box="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || fail "cannot find the folder of ${BASH_SOURCE[0]}"
[ $# -eq 1 ] || fail "usage: room.sh <header file>"
header="$1"
profile=room
folder="/opt/data/profiles/$profile"
in_walle=(docker exec hermes)
as_walle=(docker exec -i -u hermes hermes)

"${in_walle[@]}" true </dev/null || fail "the container hermes does not answer; run make deploy-hermes first"

if ! "${in_walle[@]}" test -d "$folder"; then
  "${in_walle[@]}" hermes profile create "$profile" --no-alias --no-skills --no-credentials \
    --description "Answers questions spoken in the room; anybody may ask" </dev/null >/dev/null \
    || fail "cannot create walle's profile $profile"
fi

for name in model.provider model.default; do
  value="$("${in_walle[@]}" hermes config get "$name" </dev/null)" && [ -n "$value" ] || fail "walle has no $name; run make deploy-hermes first"
  "${in_walle[@]}" hermes -p "$profile" config set "$name" "$value" </dev/null >/dev/null || fail "cannot set $name in the profile $profile"
done
# Exception: a profile without a list of tools may use all of them, so both lists come before the key.
while read -r name tools; do
  "${in_walle[@]}" hermes -p "$profile" config get "$name" </dev/null >/dev/null 2>&1 \
    || "${in_walle[@]}" hermes -p "$profile" config set "$name" "$tools" </dev/null >/dev/null \
    || fail "cannot set $name in the profile $profile"
done <<'EOT'
platform_toolsets.api_server ["web","no_mcp"]
platform_toolsets.cron []
EOT

# Exception: walle names only these groups when the service asks what the room may use. A server of tools or a group of groups would stay hidden.
plain="no_mcp web browser terminal file code_execution vision video image_gen video_gen x_search tts stt skills todo kanban memory context_engine session_search connections clarify delegation cronjob discord discord_admin computer_use"
list="$("${in_walle[@]}" hermes -p "$profile" config get platform_toolsets.api_server </dev/null)" || fail "cannot read platform_toolsets.api_server in the profile $profile"
read -ra names <<<"$(tr -cs 'A-Za-z0-9_*' ' ' <<<"$list")"
[[ " ${names[*]} " == *" no_mcp "* ]] || fail "platform_toolsets.api_server in the profile $profile needs no_mcp; without it the room gets tools that nobody checks"
for name in "${names[@]}"; do
  [[ " $plain " == *" $name "* ]] || fail "platform_toolsets.api_server in the profile $profile names $name, and nobody can check which tools that brings; take it away"
done

if [ ! -s "$header" ]; then
  key="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')" && [ "${#key}" -eq 64 ] || fail "cannot make a key"
  (umask 0077 && printf 'Authorization: Bearer %s\n' "$key" >"$header") || fail "cannot write $header"
fi

sed -n 's/^Authorization: Bearer //p' "$header" | "${as_walle[@]}" sh -c "$(cat "$box/key.sh")" sh "$folder" \
  || fail "cannot give the profile $profile its key; $header must hold the line \"Authorization: Bearer <key>\""
