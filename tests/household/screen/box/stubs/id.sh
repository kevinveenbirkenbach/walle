#!/bin/sh
[ "$1" = -u ] && echo 0 && exit 0
[ "$1" = "$ACCOUNT" ] && exit 0
exit 1
