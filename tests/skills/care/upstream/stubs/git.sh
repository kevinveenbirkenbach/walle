#!/bin/sh
# Param: $@ - words for git
# Param: STAND_IN - the folder of the test: meanwhile.sh holds what happens before the call meanwhile.at names, offline the call that fails
# Param: REAL_GIT - the git that does the work
if [ -f "$STAND_IN/meanwhile.sh" ]; then
  case " $* " in *"$(cat "$STAND_IN/meanwhile.at")"*)
    mv "$STAND_IN/meanwhile.sh" "$STAND_IN/meanwhile.done"
    sh -e "$STAND_IN/meanwhile.done" >/dev/null 2>&1 || echo "it went wrong" >"$STAND_IN/meanwhile.failed" ;;
  esac
fi
if [ -f "$STAND_IN/offline" ]; then
  case "$*" in *" $(cat "$STAND_IN/offline") "*)
    echo "fatal: unable to access 'https://github.com/': Could not resolve host: github.com" >&2
    exit 128 ;;
  esac
fi
exec "$REAL_GIT" "$@"
