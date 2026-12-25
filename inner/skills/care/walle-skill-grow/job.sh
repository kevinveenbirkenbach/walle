#!/usr/bin/env bash
# Param: HERMES_VAULT_URL - set by the deploy, like every other setting the vault tool reads
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
vault=/opt/data/plugins/infinito-vault/__init__.py

exported="$(HERMES_VAULT_EXPORTS='{"GITHUB_TOKEN": "GitHub/token"}' python3 "$vault" env)"
GITHUB_TOKEN="${exported#GITHUB_TOKEN=}"
[ -n "$GITHUB_TOKEN" ] || { echo "the vault entry GitHub/token is empty" >&2; exit 1; }
export GITHUB_TOKEN

cd "$here"
exec python3 -B -m walle_grow work places.toml
