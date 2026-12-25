#!/usr/bin/env bash
# Param: HEAD - the change as merged into the owner's main, with what was there before as its first parent
set -euo pipefail
PARTS=(inner/skills/care/walle-skill-grow scripts/pi/grow scripts/pi/remote/household/grow tests/pi/grow .github/workflows/tests.yml)
changed="$(git diff --name-only HEAD^1 HEAD -- "${PARTS[@]}")"
if [ -n "$changed" ]; then echo needed=true; else echo needed=false; fi
