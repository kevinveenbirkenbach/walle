#!/usr/bin/env bash
# Param: $1 - loader of Hermes the box starts with: tests/pi/grow/guard/loader_stub.sh, or charter-sync.sh of core
set -euo pipefail
IMAGE=python:3.14-trixie@sha256:1a2244eb9c1f40330594e20bc12c862ec8c3aba4ad6f8d027305f24e5330f561
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../../.." && pwd)"
GUARD="$REPO/tests/pi/grow/guard"
RUN="grow-$$"
PI="$RUN-pi"
BOX="$RUN-box"
LOADER="$(realpath "$1")"

clean() {
  docker rm --force "$PI" "$BOX" >/dev/null
  docker volume rm --force "$RUN-site" "$RUN-data" >/dev/null
}
trap clean EXIT

docker volume create "$RUN-site" >/dev/null
docker volume create "$RUN-data" >/dev/null

docker run --detach --name "$PI" --network none \
  --volume "$RUN-site:/site" \
  --volume "$REPO:/walle:ro" \
  --volume /var/run/docker.sock:/var/run/docker.sock \
  --volume "$(readlink -f "$(command -v docker)"):/usr/local/bin/docker:ro" \
  --env BOX=/run --env BOX_NAME="$BOX" --env PYTHONDONTWRITEBYTECODE=1 \
  "$IMAGE" bash /walle/tests/pi/grow/journey/timer.sh >/dev/null

docker create --name "$BOX" --network "container:$PI" \
  --volume "$RUN-site:/site" \
  --volume "$RUN-data:/opt/data" \
  --volume "$HERE/hermes.sh:/hermes.sh:ro" \
  --volume "$HERE/_vault.py:/vault.py:ro" \
  --volume "$GUARD/hermes_stub.sh:/hermes_stub.sh:ro" \
  --volume "$LOADER:/loader.sh:ro" \
  --env BOX=/opt \
  --env HERMES_CHARTER_REPOSITORY=/site/owner/walle.git \
  --env HERMES_CHARTER_BRANCH=main \
  --env HERMES_CHARTER_CLONE=/opt/data/charter \
  --env HERMES_CHARTER_SOURCE=/opt/data/charter/inner \
  --env HERMES_CHARTER_TARGET=/opt/data \
  --env HERMES_CHARTER_SKILLS_SOURCE=/opt/data/charter/inner/skills \
  --env HERMES_CHARTER_SKILLS_TARGET=/opt/data/skills/charter \
  --health-cmd 'grep -qx healthy /opt/health' --health-interval 1s --health-retries 3 \
  "$IMAGE" bash /hermes.sh >/dev/null

docker exec --workdir /walle "$PI" python3 -u -m tests.pi.grow.journey._play
