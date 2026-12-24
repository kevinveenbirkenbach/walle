#!/usr/bin/env bash
set -uo pipefail
# Param: FAKE_STATE - folder with what this stand-in for a Debian box remembers; each command is a copy of this file

state="${FAKE_STATE:?the test sets FAKE_STATE}"
name="${0##*/}"
printf '%s %s\n' "$name" "$*" >>"$state/calls"

case "$name $*" in
  "id -u") echo 0 ;;
  "id -nG "*) cat "$state/groups" ;;
  "id "*) [ -e "$state/account" ] ;;
  "dpkg --print-architecture") echo arm64 ;;
  "dpkg-query "*) grep -qx "${!#}" "$state/packages" && echo installed ;;
  "apt-get install "*) printf '%s\n' "$@" | grep -vx -e install -e '-.*' >>"$state/packages" ;;
  "apt-cache show "*) cat "$state/offers" ;;
  "curl "*) while [ "$1" != -o ]; do shift; done && cp "$state/download" "$2" ;;
  "useradd "*) touch "$state/account" ;;
  "usermod "*) printf ' %s' "$3" >>"$state/groups" ;;
  "runuser "*" test -w "*) ! grep -qx "${!#}" "$state/locked" ;;
  "runuser "*) shift 3 && "$@" ;;
  "install "*)
    words=()
    while [ "$#" -gt 0 ]; do
      case "$1" in -o | -g) shift 2 ;; *) words+=("$1") && shift ;; esac
    done
    /usr/bin/install "${words[@]}"
    ;;
  "apt-get update" | "getent "* | "chown "* | "systemctl "*) ;;
  *) echo "the stand-in does not know: $name $*" >&2 && exit 99 ;;
esac
