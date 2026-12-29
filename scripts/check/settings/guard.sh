#!/usr/bin/env bash
# Param: $1 - guard: no branch takes a commit any more that was not looked at; check: every commit there is
# Param: $2 - folder of a repository with settings
set -euo pipefail

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

command -v git >/dev/null || fail "git is not installed"
python="$(command -v python3)" || fail "python3 is not installed"
read -r -d '' -a inherited < <(git rev-parse --local-env-vars && printf '\0')
unset "${inherited[@]}"

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
own="$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)"
[ -n "${2:-}" ] || fail "REPO is missing; name the folder of the repository with your settings"
cd -- "$2" || fail "$2 is no folder"
common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || fail "$2 is no Git repository"
[ "$common" != "$own" ] || fail "$2 is this public repository; settings lie in one of their own"
[ "$(git rev-parse --is-shallow-repository)" = false ] ||
  fail "$2 holds only the end of its history; run git fetch --unshallow there first"

status=0
"$python" -I "$here/plain_secrets.py" history || status=$?
case "$status" in
  0 | 3) ;;
  *) fail "nobody could look through the history of $2, the reason stands above; nothing was changed" ;;
esac

if [ "$1" = guard ]; then
  hooks="$(git rev-parse --path-format=absolute --git-path hooks)"
  [[ "$hooks" == "$common/"* ]] ||
    fail "$hooks may serve other repositories too, because Git has a core.hooksPath; nothing was changed"
  for name in pre-commit reference-transaction; do
    if [ -e "$hooks/$name" ] && ! grep -qF plain_secrets.py "$hooks/$name"; then
      fail "$hooks/$name exists already and does something else; nothing was changed"
    fi
  done
  mkdir -p "$hooks"
  install -m 0644 "$here/plain_secrets.py" "$hooks/plain_secrets.py"
  git config walle.python "$python"
  for name in pre-commit reference-transaction; do
    install -m 0755 "$here/hook.sh" "$hooks/$name"
  done
  printf 'OK: no branch in %s takes a new commit that was not looked at\n' "$2"
fi

[ "$status" -eq 0 ] ||
  fail "the lines above stand in the history of $2; whoever gets the repository has them, so change every secret named there and start with a new history"
printf 'OK: no commit in %s holds a secret in plain text\n' "$2"
