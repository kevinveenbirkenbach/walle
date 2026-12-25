#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - voice for the whole voice, privacy for mute and the shared state in a home without a room microphone
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
# shellcheck source=/dev/null
. "$here/../config.sh" || exit 1
# shellcheck source=/dev/null
. "$here/../lib.sh" || exit 1

case "${1:?usage: voice.sh voice|privacy}" in
  voice) name="voice" checkout=/opt/walle-voice-source parts=(scripts/household/voice tests/household/voice) installer=scripts/household/voice/box/install.sh ;;
  privacy) name="mute guard" checkout=/opt/walle-privacy-source parts=(scripts/household/voice scripts/household/privacy) installer=scripts/household/privacy/install.sh ;;
  *) fail "usage: voice.sh voice|privacy" ;;
esac
in_box=(incus exec "$INCUS_REMOTE:$INSTANCE_HOST" --project "$INCUS_PROJECT" --)

incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
"${in_box[@]}" true </dev/null || fail "$INSTANCE_HOST does not answer; run make deploy-instance first"

if [ "$1" = voice ]; then
  say "$INSTANCE_HOST: he stops listening until the new voice is ready"
  "${in_box[@]}" sh -c 'if systemctl cat walle-voice.service >/dev/null 2>&1; then systemctl disable --now walle-voice.service; fi' </dev/null \
    || fail "walle-voice.service in $INSTANCE_HOST cannot be stopped"
fi

say "$INSTANCE_HOST: copying the $name"
"${in_box[@]}" rm -rf "$checkout" </dev/null || fail "$checkout in $INSTANCE_HOST cannot be removed"
"${in_box[@]}" mkdir -p "$checkout" </dev/null || fail "$checkout cannot be created in $INSTANCE_HOST"
tar -C "$WALLE_ROOT" --exclude=__pycache__ -cf - "${parts[@]}" | "${in_box[@]}" tar -C "$checkout" --no-same-owner -xf - \
  || fail "the $name could not be copied into $INSTANCE_HOST"

say "$INSTANCE_HOST: installing it"
"${in_box[@]}" bash "$checkout/$installer" </dev/null || fail "the $name is not ready in $INSTANCE_HOST; read the lines above, then run this again"
