#!/usr/bin/env bash
# Param: BOX - folder that stands for walle's box
# Param: $1... - what the watcher asks Incus: exec INSTANCE --project PROJECT -T -- and a command
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
[ "$1 $2 $3 $4 $5 $6" = "exec walle-robot --project home-walle-robot -T --" ] || exit 64
shift 6
[ ! -e "$BOX/away" ] || exit 1
printf '%s\n' "$1 $2" >>"$BOX/calls"

case "$1 $2" in
  "docker exec")
    [ ! -e "$BOX/down" ] || exit 1
    shift 3
    exec "$@"
    ;;
  "docker run")
    [[ " $* " == *" --network none --user 0:0 --volumes-from hermes --entrypoint "* ]] || exit 64
    while [ "$1" != --entrypoint ]; do shift; done
    program="$2"
    shift 3
    exec "$program" "$@"
    ;;
  "docker inspect")
    if [[ "$4" == *Health* ]]; then cat "$BOX/health"; else printf 'sha256:%064d\n' 7; fi
    ;;
  "docker restart")
    echo restart >>"$BOX/restarts"
    exec bash "$HERE/loader_stub.sh"
    ;;
  "sh -c") exec "$@" ;;
  systemctl* | systemd-run*) exec bash "$HERE/sign_stub.sh" "$@" ;;
  *) exit 64 ;;
esac
