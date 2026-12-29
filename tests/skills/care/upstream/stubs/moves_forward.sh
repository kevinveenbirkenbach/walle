#!/bin/sh
# Param: $1 - a branch of the fork; only one of the program may lose a commit
# Param: $2 - the commit it is at
# Param: $3 - the commit it goes to
case "$1" in refs/heads/upstream-send/*) exit 0 ;; esac
case "$2$3" in *0000000000000000000000000000000000000000*) exit 0 ;; esac
test "$(git merge-base "$2" "$3")" = "$2"
