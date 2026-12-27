#!/usr/bin/env bash
# Param: stdin - one line for the owner
set -euo pipefail
[ ! -e /practice/chat-is-down ]
cat >>/practice/chat
printf '\n' >>/practice/chat
