#!/usr/bin/env bash
# Param: $1 - on, off or status
# Param: $2 - only for on: the folder in the cloud where walle puts his orders
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROGRAM="$HOME/.local/share/walle-films"
WORK="$HOME/.local/state/walle-films"
SETTINGS="$HOME/.config/walle-films"
UNITS="$HOME/.config/systemd/user"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

need() {
  command -v "$1" >/dev/null || fail "$1 is missing on this computer"
}

on() {
  local cloud="$1" before
  [ -n "$cloud" ] || fail "name the folder: make films-on FOLDER=/path/to/the/cloud/folder/render"
  [[ "$cloud" =~ ^/[A-Za-z0-9_./-]+$ ]] || fail "the folder must be a whole path without spaces"
  [ -d "$(dirname "$cloud")" ] || fail "$(dirname "$cloud") does not exist"
  need docker
  need nvidia-smi
  docker build --tag walle-films:next "$HERE/box"
  if ! docker run --rm --network=none --gpus=all --entrypoint true walle-films:next; then
    docker image rm walle-films:next || echo "the trial image walle-films:next stays; remove it with: docker image rm walle-films:next" >&2
    fail "Docker cannot use the graphics card, so nothing is switched on; install the NVIDIA Container Toolkit: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html"
  fi
  before="$(docker image ls --no-trunc --quiet walle-films:latest)"
  docker tag walle-films:next walle-films
  docker image rm walle-films:next || echo "the trial image walle-films:next stays; remove it with: docker image rm walle-films:next" >&2
  if [ -n "$before" ] && docker image ls --filter dangling=true --no-trunc --quiet | grep -xF -- "$before" >/dev/null; then
    docker image rm "$before" || echo "the image of the last version stays, perhaps a film is being made with it; remove it later with: docker image rm $before" >&2
  fi
  mkdir -p "$cloud/auftraege" "$cloud/ergebnisse" "$PROGRAM/walle_films" "$PROGRAM/box" "$SETTINGS" "$UNITS"
  install -m 0644 "$HERE"/walle_films/*.py "$PROGRAM/walle_films/"
  install -m 0644 "$HERE/box/Dockerfile" "$HERE"/box/*.py "$PROGRAM/box/"
  install -m 0644 "$HERE/units/make.service" "$UNITS/walle-films.service"
  install -m 0644 "$HERE/units/look.timer" "$UNITS/walle-films.timer"
  printf 'CLOUD=%s\n' "$cloud" >"$SETTINGS/folder.env"
  systemctl --user daemon-reload
  systemctl --user enable --now walle-films.timer
  echo "OK: this computer looks for new film orders in $cloud/auftraege every 5 minutes and makes them at once"
}

off() {
  systemctl --user disable --now walle-films.timer
  systemctl --user stop walle-films.service
  docker ps --quiet --filter 'name=^walle-films$' | xargs --no-run-if-empty docker kill
  echo "OK: no films are made any more; pieces that were ready stay in $WORK"
}

status() {
  systemctl --user list-timers walle-films.timer --no-pager
  journalctl --user --unit walle-films.service --lines 15 --no-pager --output cat
}

case "$1" in
  on) on "$2" ;;
  off | status) "$1" ;;
  *) fail "say on, off or status" ;;
esac
