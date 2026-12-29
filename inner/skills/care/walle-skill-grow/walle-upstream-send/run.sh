#!/usr/bin/env bash
# Param: $@ - words for the program: run, run --dry, deploy, fault, state, off or on
# Param: WALLE_UPSTREAM - the folder with settings.toml, where the program also keeps its notes
set -euo pipefail
here="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
folder="${WALLE_UPSTREAM:?set it to the folder with settings.toml, see the skill walle-upstream-send}"
exec env PYTHONPATH="$here" python3 -P -m walle_upstream --folder "$folder" "$@"
