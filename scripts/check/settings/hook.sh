#!/usr/bin/env bash
# Param: $1 - as reference-transaction: how far the change of the branches is; stdin then names the commits they take
set -euo pipefail

look=(staged)
if [ "${BASH_SOURCE[0]##*/}" = reference-transaction ]; then
  [ "$1" = prepared ] || exit 0
  look=(detached)
  while read -r _ commit name; do
    [[ "$name" != refs/heads/* ]] || look[0]=commits
    if [[ "$name" =~ ^(HEAD|refs/heads/.+)$ && "$commit" =~ ^[0-9a-f]*[1-9a-f][0-9a-f]*$ ]]; then
      look+=("$commit")
    fi
  done
  [ "${#look[@]}" -gt 1 ] || exit 0
fi

python="$(git config --get walle.python)" || {
  printf 'REFUSED: nobody can look for secrets; run make guard-settings again\n' >&2
  exit 1
}
status=0
"$python" -I "$(dirname "${BASH_SOURCE[0]}")/plain_secrets.py" "${look[@]}" || status=$?
case "$status" in
  0) ;;
  3) printf 'Nothing was committed. Encrypt the value with ansible-vault encrypt_string and try again.\n' >&2 ;;
  *) printf 'REFUSED: the look for secrets broke off, see above; run make guard-settings again\n' >&2 ;;
esac
exit "$status"
