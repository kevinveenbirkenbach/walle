#!/usr/bin/env bash
# Param: $1 - on: walle grows by himself; off: he goes back to your main and stays there; status: show what is live and what waits
# Param: $2 - with on: messenger that brings the messages, matrix or telegram; empty keeps the one from before
set -uo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../../config.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../../lib.sh"

HERE="$WALLE_ROOT/scripts/pi/grow"
SKILL="$WALLE_ROOT/inner/skills/care/walle-skill-grow"
WISH="$1"

put_program() {
  local stage said
  stage="$(mktemp -d)" || fail "could not make a folder for the files"
  cp -R "$HERE/walle_guard" "$HERE/units" "$HERE/settings.toml" "$SKILL/walle_grow" "$SKILL/places.toml" "$stage/" \
    || fail "could not copy the program"
  find "$stage" -type d -name __pycache__ -prune -exec rm -rf {} +
  said="$(ansible_pi -m ansible.builtin.copy -a "src=$stage/ dest=/usr/local/lib/walle-grow.new/ mode=0600 directory_mode=0700")" \
    || fail "could not copy the program to $PI_HOST: $said"
  rm -rf "$stage"
}

case "$WISH" in
  on)
    [[ "$2" =~ ^(matrix|telegram)?$ ]] || fail "NEWS is matrix or telegram, not '$2'"
    put_program
    bash "$WALLE_ROOT/scripts/pi/run.sh" household/grow/on "$2" || fail "the reason stands above, in the line with FAIL"
    echo "OK: growing is on. See it: make grow-status. Stop it: make grow-off"
    ;;
  off)
    bash "$WALLE_ROOT/scripts/pi/run.sh" household/grow/off || fail "the reason stands above, in the line with FAIL"
    echo "OK: growing is off, and it stays off"
    ;;
  status)
    said="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.command \
      -a "chdir=/usr/local/lib/walle-grow python3 -m walle_guard status --instance $INSTANCE_HOST --project $INCUS_PROJECT --settings /usr/local/lib/walle-grow --var /var/lib/walle-grow")" \
      || fail "no answer from $PI_HOST. If growing was never on, start it with make grow-on NEWS=matrix or NEWS=telegram. $said"
    printf '%s\n' "${said#*$'\n'}"
    ;;
  *) fail "write on, off or status, not '$WISH'" ;;
esac
