#!/usr/bin/env bash
# Param: GITHUB_EVENT_NAME - what started the run
# Param: BEFORE - for a push, the last commit main had before it
set -euo pipefail
if [ "$GITHUB_EVENT_NAME" = push ] && [ "$(git rev-parse HEAD^1)" != "$BEFORE" ]; then
	git fetch --quiet --no-tags --depth=1 origin "$BEFORE"
	git replace --graft HEAD "$BEFORE"
fi
exec bash tests/pi/grow/journey/needed.sh
