#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps, under the name his container has for it
# Param: $2 - so many seconds a git that still works there may take to end
# Param: $3 - after so many seconds of work a git counts as one that hangs, and nobody waits for it
set -eu
began() {
  facts="$(cat "$1" 2>/dev/null)" || return 1
  echo "${facts##*) }" | cut -d ' ' -f 20
}
works() {
  for one in /proc/[0-9]*; do
    name="$(cat "$one/comm" 2>/dev/null)" || continue
    case "$name" in
      git*) ;;
      *) continue ;;
    esac
    place="$(readlink "$one/cwd" 2>/dev/null)" || place=
    words="$(tr '\0' ' ' 2>/dev/null <"$one/cmdline")" || words=
    since="$(began "$one/stat")" || continue
    case "$place/ $words " in
      *"$1/"* | *"$1 "*) [ $((($(began /proc/self/stat) - since) / 100)) -ge "$2" ] || return 0 ;;
    esac
  done
  return 1
}
left="$2"
while works "$1" "$3"; do
  [ "$left" -gt 0 ] || exit 1
  left=$((left - 1))
  sleep 1
done
