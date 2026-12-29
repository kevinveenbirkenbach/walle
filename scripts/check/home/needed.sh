#!/usr/bin/env bash
# Param: HEAD - the change as merged into main, with what was there before as its first parent
set -euo pipefail
if git diff --quiet HEAD^1 HEAD -- scripts/household/home tests/household/home make/household/smart-home.mk scripts/check/home .github/workflows/tests.yml; then
  echo needed=false
else
  echo needed=true
fi
