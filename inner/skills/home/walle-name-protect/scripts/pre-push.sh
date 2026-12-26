#!/usr/bin/env bash
# Param: $1 - name of the remote this push goes to
# Param: $2 - its address
set -uo pipefail
guard="$(git config --get walle.privateGuard)"
words="$(git config --get walle.privateWords)"
exec python3 "${guard:?git config walle.privateGuard is not set, see the skill walle-name-protect}" \
  --words "${words:?git config walle.privateWords is not set, see the skill walle-name-protect}" push "$2"
