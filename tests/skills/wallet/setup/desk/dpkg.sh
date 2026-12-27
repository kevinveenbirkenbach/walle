#!/usr/bin/env bash
# Param: $3 - what dpkg-query shall show
case "$3" in
  *Version*) echo 'installed 4.8.4+dfsg-1~bpo13+1' ;;
  *) printf 'installed' ;;
esac
