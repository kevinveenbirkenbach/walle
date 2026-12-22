#!/usr/bin/env bash
set -uo pipefail
# Param: GAMES_CONNECTOR - glob of the projector's connector folders, from the settings file
# Param: GAMES_BACKENDS - wlroots backends, from the settings file
# Param: GAMES_SEAT - libseat backend, from the settings file
# Param: GAMES_SOUND_DEVICE - ALSA device, from the settings file

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

settings="the settings file, in the box /etc/walle/games.env"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || fail "cannot find the folder of ${BASH_SOURCE[0]}"
pattern="${GAMES_CONNECTOR:?set GAMES_CONNECTOR in $settings}"
export WLR_BACKENDS="${GAMES_BACKENDS:?set GAMES_BACKENDS in $settings}"
export LIBSEAT_BACKEND="${GAMES_SEAT:?set GAMES_SEAT in $settings}"
export AUDIODEV="${GAMES_SOUND_DEVICE:?set GAMES_SOUND_DEVICE in $settings}"
export SDL_AUDIODRIVER=alsa
export WLR_LIBINPUT_NO_DEVICES=1
export SDL_JOYSTICK_DISABLE_UDEV=1

python3 -m tvgames.menu || exit 1

case ",$WLR_BACKENDS," in
  *,drm,*)
    card=""
    for candidate in $pattern; do
      if [ -r "$candidate/status" ] && [ "$(cat "$candidate/status")" = connected ]; then
        card="${candidate##*/}"
        break
      fi
    done
    [ -n "$card" ] || fail "no connector matching $pattern is connected; plug the projector in"
    export WLR_DRM_DEVICES="/dev/dri/${card%%-*}"
    ;;
esac

exec cage -d -- /bin/bash "$here/session.sh"
