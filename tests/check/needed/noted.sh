#!/usr/bin/env bash
printf '%s %s %s\n' "$(basename "$0")" "$*" "${HOME_LIVE_IMAGE:-}" >>"$HOME/ran"
