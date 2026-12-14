#!/usr/bin/env bash
# Param: INVENTORY_DIR INVENTORY_FILE VAULT_PASSWORD_FILE PI_HOST INSTANCE_HOST PI_ADMIN_USER PI_APPS INSTANCE_APPS LOG_DIR  see config.sh
# Param: REPROVISION  true re-applies the rendered values over an existing host_vars file, which brings the <vault: ...> placeholders back; default false
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

: "${REPROVISION:=false}"
mkdir -p "$LOG_DIR"
ensure_vault_password

precheck() {
  local host="$1" vars="$INVENTORY_DIR/vars/$1.yml" count
  [ -f "$vars" ] || fail "$vars is missing; run make render first"
  count="$(grep -c '<set:' "$vars" || true)"
  [ "$count" -eq 0 ] || fail "$count <set: ...> value(s) left in $vars; fill them in $VARS_FILE and run make render"
}

needs_provision() {
  local host_vars="$INVENTORY_DIR/host_vars/$1.yml"
  if [ -f "$host_vars" ] && [ "$REPROVISION" != true ]; then
    say "$1: kept the existing $host_vars; edit it directly, or run with REPROVISION=true and replace the placeholders again"
    return 1
  fi
}

provision() {
  local host="$1" apps_line="$2" apps
  shift 2
  read -r -a apps <<<"$apps_line"
  infinito_cli administration inventory provision "$INVENTORY_DIR" \
    --inventory-file "$INVENTORY_FILE" --host "$host" \
    --vars-file "$INVENTORY_DIR/vars/$host.yml" \
    --vault-password-file "$VAULT_PASSWORD_FILE" \
    --include "${apps[@]}" "$@" 2>&1 | tee "$LOG_DIR/provision-$host.log"
  say "provisioned $host with: ${apps[*]}"
}

precheck "$PI_HOST"
precheck "$INSTANCE_HOST"

if needs_provision "$PI_HOST"; then
  read -rsp "sudo password of $PI_ADMIN_USER on $PI_HOST (stored vaulted, not echoed): " become </dev/tty
  printf '\n'
  [ -n "$become" ] || fail "empty sudo password"
  printf '%s\n' "$become" | provision "$PI_HOST" "$PI_APPS" --become-password-stdin
  unset become
fi

if needs_provision "$INSTANCE_HOST"; then
  provision "$INSTANCE_HOST" "$INSTANCE_APPS" </dev/null
fi
assert_no_placeholders "$INVENTORY_FILE"
say "OK: inventory provisioned in $INVENTORY_DIR; next: replace every <vault: ...> placeholder in host_vars, then make deploy"
