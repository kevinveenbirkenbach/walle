#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - game ends the running game and waits until it is saved, menu then ends the menu too
# Param: XDG_RUNTIME_DIR - runtime folder of the unit; the file stop in it keeps session.sh from starting the menu again

owner=walle-games

# Exception: ES-DE throws away a SIGTERM that comes while it starts, so ask until it is gone.
end() {
  while pkill --signal TERM --uid "$owner" "$@"; do
    timeout 2 pidwait --uid "$owner" "$@"
  done
  return 0
}

case "${1:?pass game or menu}" in
  game) end --full 'tvgames\.game' ;;
  menu)
    touch "${XDG_RUNTIME_DIR:?systemd sets XDG_RUNTIME_DIR for the unit}/stop"
    end --full 'tvgames\.game'
    end --exact AppRun
    ;;
  *)
    printf "FAIL: stop.sh knows game and menu, not '%s'\n" "$1" >&2
    exit 2
    ;;
esac
