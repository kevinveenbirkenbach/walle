#!/usr/bin/env bash
# Param: BROKEN - set when the key of the box cannot be read
# Param: $3 - --name=<name>
set -euo pipefail
[ "$*" = "encrypt --with-key=host $3 --pretty - -" ] || exit 2
[ -z "${BROKEN-}" ] || exit 1
printf 'SetCredentialEncrypted=%s: \\\n        %s\n' "${3#--name=}" "$(rev)"
