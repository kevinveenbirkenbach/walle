#!/usr/bin/env bash
# Param: $0 - name of the program: daily-life or walle-guest
# Param: $@ - words for the program
set -uo pipefail
name="$(basename "$0")"
here="$(dirname "$(readlink -f "$0")")"
env_file="/etc/walle/$name.env"
if [ -r "$env_file" ]; then
  set -a
  # shellcheck source=/dev/null
  . "$env_file"
  set +a
fi
exec env PYTHONPATH="$here" python3 -P -m "${name//-/_}" --config "/etc/walle/$name.toml" "$@"
