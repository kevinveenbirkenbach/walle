#!/usr/bin/env bash
# Param: $1 - name of the remote this push goes to
set -uo pipefail
guard="$(git config --get walle.privateGuard)"
words="$(git config --get walle.privateWords)"
exec python3 "${guard:?git config walle.privateGuard is not set, see the skill keep-names-private}" \
  --words "${words:?git config walle.privateWords is not set, see the skill keep-names-private}" push "$1"
