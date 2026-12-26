#!/bin/sh
case "$1" in
  enable)
    echo on > "$SERVICE"
    [ "$BROKEN" != start ]
    ;;
  disable) echo off > "$SERVICE" ;;
esac
