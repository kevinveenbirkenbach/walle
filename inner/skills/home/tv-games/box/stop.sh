#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - game ends the running game and waits until it is saved, menu then ends the menu too

owner=walle-games

end() {
  pkill --signal TERM --uid "$owner" "$@" || return 0
  pidwait --uid "$owner" "$@" || return 0
}

case "${1:?pass game or menu}" in
  game) end --full 'tvgames\.game' ;;
  menu)
    end --full 'tvgames\.game'
    end --exact AppRun
    ;;
  *)
    printf "FAIL: stop.sh knows game and menu, not '%s'\n" "$1" >&2
    exit 2
    ;;
esac
