#!/usr/bin/env bash
WALLE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WALLE_CONFIG_FILE="$WALLE_ROOT/config.env"
WALLE_CONFIG_KEYS=(
  PI_HOST INSTANCE_HOST PI_ADDRESS PI_ADMIN_USER DOMAIN_PRIMARY HERMES_FQDN
  INCUS_REMOTE INCUS_PROJECT INCUS_SOCKET INCUS_REMOTE_SOCKET BOOT_HOST_ALIAS
  PINNED_KNOWN_HOSTS SYSTEM_KNOWN_HOSTS UNLOCK_COMMAND UNLOCK_TIMEOUT
  INFINITO_DIR INFINITO_BIN ANSIBLE_BIN ANSIBLE_VAULT_BIN
  INVENTORY_DIR INVENTORY_FILE VAULT_PASSWORD_FILE VARS_FILE PI_APPS INSTANCE_APPS
  DEPLOY_EXTRA_ARGS MIN_FREE_GB INSTANCE_WAIT HOSTS_SELF_RESOLVE LOG_DIR PYTHON_BIN
  CHECK_PI_VARS CHECK_INSTANCE_VARS REPROVISION HERMES_CLIENT_DIR
)

walle_environment=()
for walle_key in "${WALLE_CONFIG_KEYS[@]}"; do
  if [[ -v $walle_key ]]; then
    walle_environment+=("$walle_key")
  fi
done
if [ -f "$WALLE_CONFIG_FILE" ]; then
  declare -A walle_given=()
  while read -r walle_key; do
    [[ " ${WALLE_CONFIG_KEYS[*]} " != *" $walle_key "* && $walle_key != @(BACKUP|HOME)_* ]] || walle_given[$walle_key]="${!walle_key-}"
  done < <(compgen -e)
  # shellcheck source=/dev/null
  . <(WALLE_SKIP="${walle_environment[*]} $(compgen -e)" awk 'BEGIN { n = split(ENVIRON["WALLE_SKIP"], k, " "); for (i = 1; i <= n; i++) s[k[i]] } { v = $0; sub(/^[[:blank:]]*(export[[:blank:]]+)?/, "", v); sub(/=.*/, "", v) } !(v in s)' "$WALLE_CONFIG_FILE")
  for walle_key in "${!walle_given[@]}"; do
    if [ "${!walle_key-}" != "${walle_given[$walle_key]}" ]; then
      printf 'FAIL: %s changes %s, which is already set in the environment; give it a line of its own there: %s=value\n' "$WALLE_CONFIG_FILE" "$walle_key" "$walle_key" >&2
      exit 1
    fi
  done
fi
for walle_key in "${WALLE_CONFIG_KEYS[@]}"; do
  if [[ ! -v $walle_key || -z ${!walle_key} ]]; then
    printf 'FAIL: %s is not set; copy inventory/config.env.example to %s and fill it in, or set it in the environment\n' "$walle_key" "$WALLE_CONFIG_FILE" >&2
    exit 1
  fi
  export "${walle_key?}"
done
unset walle_environment walle_given walle_key

export PI_TARGET="$PI_ADMIN_USER@$PI_ADDRESS"
export PI_LOG="$LOG_DIR/deploy-$PI_HOST.log"
export INSTANCE_LOG="$LOG_DIR/deploy-$INSTANCE_HOST.log"
