#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

if [[ ! -v BACKUP_DIR ]]; then
  echo "backup: not set up; docs/household/backup.md shows how"
  exit 0
fi
if ! answer="$( (
  require_backup_config
  on_pi status
) 2>&1)"; then
  echo "backup: the age of the copies is unknown, because $PI_HOST gave no answer or make backup-install did not run yet:"
fi
printf '%s\n' "$answer"
