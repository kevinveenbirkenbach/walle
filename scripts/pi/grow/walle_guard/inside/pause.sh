#!/bin/sh
set -eu
jobs="$(hermes cron list --all)"
if printf '%s\n' "$jobs" | grep -qx ' *Name: *skill-grow'; then
  hermes cron pause skill-grow
fi
