#!/usr/bin/env bash
# Param: STAND - folder of the stand-in Pi: pi/<unit> and box/<unit> are the running units, default is the
#   target of the next start, loaded says whether a desktop is installed, fails holds the calls that fail
# Param: $0 - systemctl is the Pi's own one, incus passes a systemctl call into the box
where=pi
if [ "$(basename "$0")" = incus ]; then
  where=box
  shift 6
fi
! grep -qxF "$where $*" "$STAND/fails" || exit 1
case "$1" in
  start) touch "$STAND/$where/$2" ;;
  stop) rm -f "$STAND/$where/$2" ;;
  set-default) echo "$2" >"$STAND/default" ;;
  show) cat "$STAND/loaded" ;;
  is-active) [ -e "$STAND/$where/${!#}" ] ;;
esac
