#!/bin/bash
# Param: ACT_<name> - which part below the stand-in for the program <name> plays
# Param: BENCH_REAL - PATH the real programs are found on
# Param: BENCH_ROOT - folder of the test
# Param: BENCH_LOG, BENCH_LOGS, BENCH_OTHER, BENCH_FOREIGN, BENCH_MOVED - places a part needs
set -u
name=${0##*/}
chosen="ACT_$name"
real="$(PATH=$BENCH_REAL command -v "$name")"

swap_logs() {
  mv "$BENCH_LOGS" "$BENCH_MOVED"
  ln -s "${BENCH_FOREIGN%/*}" "$BENCH_LOGS"
}

case "${!chosen}" in
  as_it_is) ;;
  foreign_owner)
    export GIT_CONFIG_NOSYSTEM=1 GIT_TEST_ASSUME_DIFFERENT_OWNER=1
    shift 3
    "$@"
    exit
    ;;
  warns)
    echo 'warning: could not open directory' >&2
    shift 3
    "$@"
    exit
    ;;
  rotates_log)
    "$real" "$@" && { [ "$1" = -t ] || {
      mv "$BENCH_LOG" "$BENCH_LOG.kept"
      echo 'new lines' >"$BENCH_LOG"
    }; }
    exit
    ;;
  brings_young_log) [ -e "$BENCH_OTHER" ] && mv "$BENCH_OTHER" "$BENCH_LOG" ;;
  opens_log)
    [ -e "$BENCH_ROOT/pid" ] || {
      sleep 60 3>>"$BENCH_LOG" >/dev/null 2>&1 &
      echo $! >"$BENCH_ROOT/pid"
      ln -s "/proc/$!" "$BENCH_ROOT/proc/$!"
    }
    ;;
  takes_log_away) mv "$BENCH_LOG" "$BENCH_ROOT/moved" ;;
  takes_name) echo mine >"$BENCH_OTHER" ;;
  writes_half)
    head -c 100 /dev/zero
    exit 1
    ;;
  is_killed) kill -9 $$ ;;
  never_ends)
    echo began >"$BENCH_OTHER"
    sleep 60
    ;;
  cannot_be_read_back)
    [ "$1" = -t ] && exec "$real" "$@"
    echo half
    exit
    ;;
  fails_once) mkdir "$BENCH_ROOT/once" && exit 1 ;;
  links_pack_elsewhere)
    [ "$1" = -t ] && {
      rm "$BENCH_OTHER"
      ln -s "$BENCH_FOREIGN" "$BENCH_OTHER"
    }
    ;;
  pipes_pack)
    [ "$1" = -c ] && {
      rm "$BENCH_OTHER"
      mkfifo "$BENCH_OTHER"
    }
    ;;
  moves_logs_while_packing) [ "$1" = -c ] && swap_logs ;;
  moves_logs_after_listing)
    "$real" "$@"
    [ -e "$BENCH_MOVED" ] || swap_logs
    exit
    ;;
  swaps_archive)
    mv "$BENCH_OTHER" "$BENCH_OTHER.moved"
    ln -s "${BENCH_FOREIGN%/*}" "$BENCH_OTHER"
    ;;
  kills_run)
    head -c 100 /dev/zero
    kill -9 "$(cat "$BENCH_ROOT/run")"
    exit
    ;;
  *)
    echo "no part for the stand-in $name" >&2
    exit 99
    ;;
esac
exec "$real" "$@"
