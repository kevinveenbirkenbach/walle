#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - file with the line "Authorization: Bearer <key>" that opens only walle's profile for the room; it is made when it is missing

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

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

if [ ! -s "$header" ]; then
  key="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')" && [ "${#key}" -eq 64 ] || fail "cannot make a key"
  (umask 0077 && printf 'Authorization: Bearer %s\n' "$key" >"$header") || fail "cannot write $header"
fi

# shellcheck disable=SC2016
sed -n 's/^Authorization: Bearer //p' "$header" | "${as_walle[@]}" sh -c '
  set -u
  umask 077
  read -r key && [ -n "$key" ] || exit 1
  {
    printf "API_SERVER_KEY=%s\n" "$key"
    env | grep -E "^(OLLAMA_API_KEY|OLLAMA_BASE_URL)="
  } >"$1/.env.new" && mv "$1/.env.new" "$1/.env" && ln -sfn ../../SOUL.md "$1/SOUL.md"
' sh "$folder" || fail "cannot give the profile $profile its key; $header must hold the line \"Authorization: Bearer <key>\""
