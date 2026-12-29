#!/usr/bin/env bash
# Param: $0 - name of the command it stands in for, given by the link that starts it
# Param: STAND - folder with the made-up machine
# Param: IN_BOX - yes while the command runs inside the stand-in box
set -uo pipefail
STAND="${STAND:?the stand-in machine is missing}"
ME="${0##*/}"
exec 2>>"$STAND/complaints"
printf '%s\n' "${IN_BOX:+box }$ME $*" >>"$STAND/calls"
[ ! -e "$STAND/broken/$ME" ] || exit 1

list() {
  local file
  for file in "$STAND"/containers/*; do
    [ -e "$file" ] || continue
    printf '%s\t%s\n' "${file##*/}" "$(cat "$file")"
  done
}

put() {
  [ -e "$STAND/containers/$1" ] || exit 1
  printf '%s' "$2" >"$STAND/containers/$1"
}

docker_does() {
  [ ! -e "$STAND/broken/docker-$1" ] || exit 1
  case "$1" in
    ps) list ;;
    pause) put "$2" $'paused\tUp 2 hours (Paused)' ;;
    unpause) put "$2" $'running\tUp 2 hours (healthy)' ;;
    restart) put "$2" "$(cat "$STAND/after-restart")" ;;
    exec) models "${@:4}" ;;
  esac
  [ ! -e "$STAND/hang/$1" ] || { touch "$STAND/hangs"; sleep 60; }
}

models() {
  if [ "$1" = ps ]; then
    printf 'NAME ID SIZE\n'
    cat "$STAND/models"
  else
    grep -v "^$3 " "$STAND/models" >"$STAND/models.new"
    mv "$STAND/models.new" "$STAND/models"
  fi
}

meanwhile() {
  printf '\n' >>"$STAND/moves"
  local late
  late="$STAND/meanwhile/$(wc -l <"$STAND/moves")"
  [ ! -d "$late" ] || mv "$late"/* "$STAND/run/walle/"
}

case "$ME" in
  mv)
    PATH="${PATH#*"$STAND/bin:"}"
    [[ "$*" != *state.json* ]] || meanwhile
    exec mv "$@"
    ;;
  vcgencmd) printf 'throttled=%s\n' "$(cat "$STAND/throttled")" ;;
  btrfs) cat "$STAND/btrfs" ;;
  incus)
    while [ "$1" != -- ]; do shift; done
    shift
    export IN_BOX=yes
    set -- "${@//\/usr\/local\/lib/$STAND/box/usr/local/lib}"
    case "$1 $2" in
      "bash -s") sed "s#^DIR=/run/walle#DIR=$STAND/run/walle#" | "$@" ;;
      "find /run") "${@/#\/run/$STAND/box/run}" ;;
      "docker "* | "systemctl "*) "$@" ;;
      *) python3 "$(dirname "$(readlink -f "$0")")/memory/_shut.py" "${@//\/run\/walle/$STAND/run/walle}" ;;
    esac
    ;;
  docker) docker_does "$@" ;;
  systemctl)
    case "$1" in
      list-units) cat "$STAND/backup${IN_BOX:+-box}" ;;
      list-jobs) cat "$STAND/jobs" ;;
      --version) cat "$STAND/systemd" ;;
      show)
        file=began
        for word in "$@"; do
          case "$word" in --property=Restart* | --property=TriggeredBy) file="${word#--property=}" ;; esac
        done
        [ ! -e "$STAND/$file" ] || cat "$STAND/$file"
        ;;
    esac
    ;;
  curl)
    way=default
    [[ " $* " != *" --interface "* ]] || way="${*: -1}"
    [ ! -e "$STAND/closed/$way" ] || exit 7
    [[ " $* " != *" --head "* ]] || exit 0
    sent="$(cat)"
    sed -n 's/^data = //p' <<<"$sent" >>"$STAND/messages"
    sed -n 's/^url = //p' <<<"$sent" >>"$STAND/urls"
    [ ! -e "$STAND/late/$way" ] || exit 28
    ;;
  ping) [ ! -e "$STAND/gone/${*: -1}" ] ;;
  ssh) cat >>"$STAND/signs" && printf '\n' >>"$STAND/signs" ;;
  journalctl) cat "$STAND/journal/$2" ;;
esac
