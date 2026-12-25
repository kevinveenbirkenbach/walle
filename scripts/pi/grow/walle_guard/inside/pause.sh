#!/bin/sh
set -eu
jobs="$(hermes cron list)"
case "$jobs" in
  *skill-grow*) hermes cron pause skill-grow ;;
esac
