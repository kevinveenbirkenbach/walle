#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that holds the checked commit
# Param: $3 - address the loader asks for, answered by that repository from now on
set -eu
git config --file "$1/.git/config" "url.$2.insteadOf" "$3"
