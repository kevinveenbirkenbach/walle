#!/usr/bin/env bash
# Param: $1 - hot to show the state hot, cool to take it back
# Param: $2 - UTC time of the change
# Param: $3 - values of the Pi as one line of JSON
set -uo pipefail
STATE="${1:?usage: tell.sh hot|cool <UTC time> <values>}"
SINCE="${2:?usage: tell.sh hot|cool <UTC time> <values>}"
VALUES="${3:?usage: tell.sh hot|cool <UTC time> <values>}"
DIR=/run/walle
BY=selfcare
SHOWN="$DIR/state.json"
ASIDE="$DIR/.state.json.$BY"

draft() {
  local fresh
  fresh="$(mktemp "$DIR/.$BY.XXXXXX")" || return 1
  if printf '%s\n' "$1" >"$fresh" && chmod 0644 "$fresh"; then
    printf '%s\n' "$fresh"
    return 0
  fi
  rm -f "$fresh"
  return 1
}

field() {
  [ -f "$1" ] || return 0
  tr -d '\n' <"$1" | sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p"
}

may_change() {
  if [ -e "$DIR/mute" ] || [ -L "$DIR/mute" ]; then
    return 1
  fi
  case "$STATE:$(field "$1" state)" in
    hot: | hot:idle) return 0 ;;
    cool:hot) [ "$(field "$1" by)" = "$BY" ] ;;
    *) return 1 ;;
  esac
}

give_back() {
  [ ! -e "$ASIDE" ] || mv -n "$ASIDE" "$SHOWN" 2>/dev/null
  rm -f "$ASIDE"
}

change() {
  local fresh why="nobody has looked whether guests are here"
  [ -z "$(field "$SHOWN" state)" ] || why="$(field "$SHOWN" why)"
  fresh="$(draft "{\"state\": \"$1\", \"since\": \"$SINCE\", \"by\": \"$BY\"${why:+, \"why\": \"$why\"}}")" || return 1
  [ ! -e "$SHOWN" ] || mv -f "$SHOWN" "$ASIDE"
  if may_change "$ASIDE"; then
    mv -n "$fresh" "$SHOWN" 2>/dev/null
  fi
  case "$(field "$ASIDE" state)" in
    muted | guest) mv -f "$ASIDE" "$SHOWN" ;;
  esac
  give_back
  rm -f "$fresh"
}

mkdir -p "$DIR" || exit 1
values="$(draft "$VALUES")" || exit 1
mv -f "$values" "$DIR/selfcare.json" || exit 1
give_back
may_change "$SHOWN" || exit 0
if [ "$STATE" = hot ]; then change hot; else change idle; fi
