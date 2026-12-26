#!/usr/bin/env bash
# Param: $1 - a step of the backup program on the Pi: now, list, test, fetch or news-test
# Param: $2 - the value of that step, such as newest
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
require_backup_config

case "${1:-}" in
  now | list | news-test) [ "$#" -eq 1 ] || fail "$1 takes no value" ;;
  test) [ "${2:-}" = newest ] || fail "usage: run.sh test newest" ;;
  fetch) [[ "${2:-}" =~ ^(newest|[0-9]{4}-[0-9]{2})$ ]] || fail "MONTH '${2:-}' is neither newest nor a month such as 2026-12; use make backup-fetch MONTH=newest" ;;
  *) fail "usage: run.sh now|list|test|fetch|news-test [value]" ;;
esac
on_pi "$@"
