#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that holds the checked commit; one that a power cut tore is made anew, and locks it left behind go
set -eu
[ -d "$1/.git" ]
rm -f "$1"/.git/*.lock "$2"/*.lock "$2"/refs/heads/*.lock
if [ -e "$2" ]; then
  chown -R "$(id -u):$(id -g)" "$2"
  git --git-dir="$2" fsck >/dev/null 2>&1 || rm -rf "$2"
fi
[ -d "$2" ] || git init --quiet --bare --initial-branch=main "$2"
chown -R "$(id -u):$(id -g)" "$2"
