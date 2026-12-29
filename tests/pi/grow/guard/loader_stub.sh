#!/usr/bin/env bash
# Param: BOX - folder that stands for walle's box
# Param: HERMES_CHARTER_REPOSITORY - repository the loader of Hermes asks for
# Param: HERMES_CHARTER_BRANCH - its branch
set -uo pipefail
data="$BOX/data"
clone="$data/charter"

if [ -d "$clone/.git" ]; then
  git -C "$clone" fetch --quiet --depth 1 origin "$HERMES_CHARTER_BRANCH" \
    && git -C "$clone" reset --quiet --hard FETCH_HEAD \
    && git -C "$clone" clean --quiet -ffdx
else
  git clone --quiet --depth 1 --branch "$HERMES_CHARTER_BRANCH" "file://$HERMES_CHARTER_REPOSITORY" "$clone" || exit 1
  git -C "$clone" remote set-url origin "$HERMES_CHARTER_REPOSITORY"
fi
cp "$clone/inner/SOUL.md" "$data/SOUL.md"
rm -rf "$data/skills/charter"
mkdir -p "$data/skills/charter"
cp -R "$clone/inner/skills/." "$data/skills/charter/"
[ ! -e "$BOX/after-start" ] || bash "$BOX/after-start"
if grep -rqw BROKEN "$data/skills/charter"; then echo unhealthy; else echo healthy; fi >"$BOX/health"
