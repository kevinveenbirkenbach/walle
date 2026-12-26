#!/usr/bin/env bash
set -uo pipefail
# Param: SCREEN_CONNECTOR - glob of the projector's connector folders, from the settings file
# Param: SCREEN_BACKENDS - wlroots backends, from the settings file
# Param: SCREEN_SEAT - libseat backend, from the settings file

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

settings="the settings file, in the box /etc/walle/screen.env"
pattern="${SCREEN_CONNECTOR:?set SCREEN_CONNECTOR in $settings}"
export WLR_BACKENDS="${SCREEN_BACKENDS:?set SCREEN_BACKENDS in $settings}"
export LIBSEAT_BACKEND="${SCREEN_SEAT:?set SCREEN_SEAT in $settings}"
export WLR_LIBINPUT_NO_DEVICES=1

connector=""
for candidate in $pattern; do
  if [ -r "$candidate/status" ] && [ "$(cat "$candidate/status")" = connected ]; then
    connector="$candidate"
    break
  fi
done

case ",$WLR_BACKENDS," in
  *,drm,*)
    [ -n "$connector" ] || fail "no connector matching $pattern is connected; plug the projector in"
    card="${connector##*/}"
    export WLR_DRM_DEVICES="/dev/dri/${card%%-*}"
    ;;
esac

exec cage -- python3 -P -B -m scripts.household.screen.kiosk.session
