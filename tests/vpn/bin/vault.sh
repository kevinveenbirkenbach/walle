#!/usr/bin/env bash
# Param: FAKE_VAULT_LOG - file that receives the arguments and the environment of every call
# Param: $@ - what ansible-vault encrypt_string gets; the secret comes on stdin and is stored as hex
set -uo pipefail
{
  printf '%s\n' "$@"
  env
} >>"$FAKE_VAULT_LOG"
printf '%s: !vault |\n          \x24ANSIBLE_VAULT;1.1;AES256\n          ' "${!#}"
od -An -v -tx1 | tr -d ' \n'
printf '\n'
