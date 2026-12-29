#!/usr/bin/env bash
# Param: $1 - script that prints needed=true when the last merge into main touched its part
# Param: GITHUB_EVENT_NAME - what started the run
# Param: BEFORE - for a push, the last commit main had before it, only zeros when the push made the branch
set -euo pipefail
if [ "$GITHUB_EVENT_NAME" = push ] && [[ "$BEFORE" =~ ^0+$ ]]; then
	echo needed=true
	exit
fi
if [ "$GITHUB_EVENT_NAME" = push ] && [ "$(git rev-parse HEAD^1)" != "$BEFORE" ]; then
	git fetch --quiet --no-tags --depth=1 origin "$BEFORE"
	git replace --graft HEAD "$BEFORE"
fi
exec bash "$1"
