#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

if [[ ! -v BACKUP_DIR ]]; then
  echo "backup: not set up; docs/guide/backup.md shows how"
  exit 0
fi
require_backup_config
on_pi status || echo "backup: no answer from $PI_HOST, so the age of the copies is unknown"
