#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that holds the checked commit; one that a power cut tore is made anew
# Param: $3... - locks that a killed git left behind; they go
set -eu
clone="$1"
held="$2"
shift 2
[ -d "$clone/.git" ]
rm -f -- "$@"
if [ -e "$held" ]; then
  chown -R "$(id -u):$(id -g)" "$held"
  git --git-dir="$held" fsck >/dev/null 2>&1 || rm -rf "$held"
fi
[ -d "$held" ] || git init --quiet --bare --initial-branch=main "$held"
chown -R "$(id -u):$(id -g)" "$held"
