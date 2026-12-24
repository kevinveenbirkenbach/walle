#!/usr/bin/env bash
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
# shellcheck source=/dev/null
. "$here/../config.sh" || exit 1
# shellcheck source=/dev/null
. "$here/../lib.sh" || exit 1

checkout=/opt/walle-voice-source
in_box=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
"${in_box[@]}" true </dev/null || fail "$INSTANCE_HOST does not answer; run make deploy-instance first"

say "$INSTANCE_HOST: he stops listening until the new voice is ready"
"${in_box[@]}" sh -c 'if systemctl cat walle-voice.service >/dev/null 2>&1; then systemctl disable --now walle-voice.service; fi' </dev/null \
  || fail "walle-voice.service in $INSTANCE_HOST cannot be stopped"

say "$INSTANCE_HOST: copying the voice"
"${in_box[@]}" rm -rf "$checkout" </dev/null || fail "$checkout in $INSTANCE_HOST cannot be removed"
"${in_box[@]}" mkdir -p "$checkout" </dev/null || fail "$checkout cannot be created in $INSTANCE_HOST"
tar -C "$WALLE_ROOT" --exclude=__pycache__ -cf - scripts/household/voice tests/household/voice | "${in_box[@]}" tar -C "$checkout" --no-same-owner -xf - \
  || fail "the voice could not be copied into $INSTANCE_HOST"

say "$INSTANCE_HOST: installing it"
"${in_box[@]}" bash "$checkout/scripts/household/voice/box/install.sh" </dev/null || fail "the voice is not ready in $INSTANCE_HOST; read the lines above, then run this again"
