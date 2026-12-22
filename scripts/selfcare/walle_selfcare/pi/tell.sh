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

put() {
  local fresh
  fresh="$(mktemp "$DIR/.$1.XXXXXX")" || return 1
  if printf '%s\n' "$2" >"$fresh" && chmod 0644 "$fresh" && mv -f "$fresh" "$DIR/$1"; then
    return 0
  fi
  rm -f "$fresh"
  return 1
}

field() {
  [ -f "$DIR/state.json" ] || return 0
  tr -d '\n' <"$DIR/state.json" | sed -n "s/.*\"$1\"[[:space:]]*:[[:space:]]*\"\\([^\"]*\\)\".*/\\1/p"
}

mkdir -p "$DIR" || exit 1
put selfcare.json "$VALUES" || exit 1
if [ -e "$DIR/mute" ] || [ -L "$DIR/mute" ]; then
  exit 0
fi
now="$(field state)"
case "$STATE:$now" in
  hot: | hot:idle) put state.json "{\"state\": \"hot\", \"since\": \"$SINCE\", \"by\": \"$BY\"}" ;;
  cool:hot)
    [ "$(field by)" != "$BY" ] || put state.json "{\"state\": \"idle\", \"since\": \"$SINCE\", \"by\": \"$BY\"}"
    ;;
esac
