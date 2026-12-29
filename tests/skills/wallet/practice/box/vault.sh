#!/usr/bin/env bash
set -euo pipefail
export HERMES_VAULT_PATH=/cloud/walle.kdbx HERMES_VAULT_BOOTSTRAP=/practice/vault.key
exec python3 -I /practice/vault_door.py /practice/credential_store.py
