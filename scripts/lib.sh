#!/usr/bin/env bash
umask 077
export LOCAL_DNS_MARK="# walle-local-dns"

count_matches() {
  PATTERN="$1" awk '$0 ~ ENVIRON["PATTERN"] { n++ } END { print n + 0 }' "$2"
}

say() {
  printf '== %s %s\n' "$(date -Is)" "$*"
}

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

validate_config() {
  local name
  for name in "$PI_HOST" "$INSTANCE_HOST" "$INCUS_REMOTE"; do
    [[ "$name" =~ ^[a-z][a-z0-9-]{0,30}$ ]] || fail "host or remote name '$name' must match ^[a-z][a-z0-9-]{0,30}\$"
  done
  [[ "$PI_ADDRESS" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || fail "PI_ADDRESS '$PI_ADDRESS' is no IPv4 address"
  [[ "$PI_ADMIN_USER" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || fail "PI_ADMIN_USER '$PI_ADMIN_USER' is no valid user name"
  for name in "$DOMAIN_PRIMARY" "$HERMES_FQDN"; do
    [[ "$name" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || fail "domain '$name' is no valid DNS name"
  done
  [ "$PI_HOST" != "$INSTANCE_HOST" ] || fail "PI_HOST and INSTANCE_HOST must differ"
}

ssh_pi() {
  ssh -n -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 \
    -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" "$PI_TARGET" "$@"
}

infinito_cli() {
  (cd "$INFINITO_DIR" && PYTHONPATH="$INFINITO_DIR" "$INFINITO_BIN" "$@")
}

require_trusted_pi() {
  ssh_pi true || fail "$PI_ADDRESS does not present a key trusted in $SYSTEM_KNOWN_HOSTS; run make hostkey-verify first"
}

ansible_pi() {
  require_trusted_pi
  (cd "$INFINITO_DIR" && "$ANSIBLE_BIN" "$PI_HOST" -i "$INVENTORY_FILE" \
    --vault-password-file "$VAULT_PASSWORD_FILE" -b "$@" </dev/null)
}

ensure_vault_password() {
  if [ -s "$VAULT_PASSWORD_FILE" ]; then
    return 0
  fi
  mkdir -p "$(dirname "$VAULT_PASSWORD_FILE")"
  head -c 48 /dev/urandom | base64 -w0 >"$VAULT_PASSWORD_FILE"
  say "created $VAULT_PASSWORD_FILE (mode 0600); keep an offline copy, it decrypts every vaulted value"
}

assert_no_placeholders() {
  local file count
  for file in "$@"; do
    [ -f "$file" ] || fail "$file is missing; run make render and make provision first"
    count="$(count_matches '<(vault|set):' "$file")"
    if [ "$count" -gt 0 ]; then
      grep -noE '<(vault|set):[^>]*>' "$file" >&2
      fail "$count placeholder(s) left in $file; replace them as step 4.3 of docs/guide/setup.md describes"
    fi
  done
}

# Param: HOME_FLAGS - set here: what the inventory check has to know about the second box, empty without one
home_flags() {
  HOME_FLAGS=()
  [ -d "$INVENTORY_DIR/home" ] || return 0
  HOME_FLAGS=(--home-host "${HOME_HOST:?copy the HOME_ lines of inventory/config.env.example into config.env}")
  [ ! -f "$INVENTORY_DIR/home/lan.yml" ] || HOME_FLAGS+=(--home-lan "$INVENTORY_DIR/home/lan.yml")
}

# Param: $1 - pi or instance, the one that is about to be deployed
# Param: $2 - its inventory host
check_access() {
  [ "$(dirname "$INVENTORY_FILE")" -ef "$INVENTORY_DIR" ] \
    || fail "INVENTORY_FILE does not lie in INVENTORY_DIR, so the check would read other files than the deploy; correct config.env"
  home_flags
  "$PYTHON_BIN" "$WALLE_ROOT/scripts/check/check_inventory.py" --access "$WALLE_ROOT/access.yml" \
    "--$1" "$INVENTORY_DIR/host_vars/$2.yml" --instance-host "$INSTANCE_HOST" "${HOME_FLAGS[@]}" </dev/null \
    || fail "the inventory gives the box more than access.yml allows, see the BLOCK lines above; take it out there, or add it to access.yml with a reason"
}

recap_green() {
  local log="$1" host="$2"
  [ -f "$log" ] && grep -aqE "^${host} +:.*unreachable=0 +failed=0" "$log"
}

require_green() {
  recap_green "$1" "$2" || fail "the deploy of $2 is not green yet ($1)"
}

check_deploy_log() {
  local log="$1" host="$2" errors fatals failed ignored
  [ -s "$log" ] || fail "deploy log $log is missing or empty"
  errors="$(count_matches '^\[ERROR\]' "$log")"
  fatals="$(count_matches 'fatal: \[' "$log")"
  failed="$(count_matches 'FAILED!' "$log")"
  ignored="$(count_matches '^\.\.\.ignoring' "$log")"
  say "log check $log: [ERROR]=$errors fatal=$fatals FAILED!=$failed ignored=$ignored"
  [ "$errors" -le "$ignored" ] || fail "$((errors - ignored)) [ERROR] line(s) not ignored in $log"
  [ "$fatals" -le "$ignored" ] || fail "$((fatals - ignored)) fatal task(s) not ignored in $log"
  [ "$failed" -le "$ignored" ] || fail "$((failed - ignored)) FAILED! line(s) not ignored in $log"
  grep -aqE '^PLAY RECAP' "$log" || fail "no PLAY RECAP in $log; the run ended early"
  recap_green "$log" "$host" || fail "no green PLAY RECAP line for $host in $log"
}

run_deploy() {
  local host="$1" log="$2" extra status=0
  read -r -a extra <<<"$DEPLOY_EXTRA_ARGS"
  require_trusted_pi
  mkdir -p "$LOG_DIR"
  say "deploying $host; follow with: tail -f $log"
  infinito_cli administration deploy dedicated "$INVENTORY_FILE" -l "$host" \
    -p "$VAULT_PASSWORD_FILE" "${extra[@]}" </dev/null 2>&1 | tee "$log" || status=$?
  check_deploy_log "$log" "$host"
  [ "$status" -eq 0 ] || fail "the deploy of $host exited with status $status although its log looks green; read $log"
  say "OK: $host deployed, log $log"
}

deploy_pi() {
  local output free_gb
  assert_no_placeholders "$INVENTORY_DIR/host_vars/$PI_HOST.yml"
  check_access pi "$PI_HOST"
  require_trusted_pi
  output="$(ssh_pi df --output=avail -BG /)" || fail "could not read the free disk space of $PI_HOST over SSH"
  free_gb="$(tail -n 1 <<<"$output" | tr -dc '0-9')"
  [ -n "$free_gb" ] || fail "could not parse the free disk space of $PI_HOST from: $output"
  if [ "$free_gb" -lt "$MIN_FREE_GB" ]; then
    fail "only $free_gb GB free on / of $PI_HOST, $MIN_FREE_GB GB needed; grow the root partition first"
  fi
  say "$free_gb GB free on / of $PI_HOST"
  run_deploy "$PI_HOST" "$PI_LOG"
}

incus_remote_exists() {
  local remotes
  remotes="$(incus remote list --format csv </dev/null)"
  case "$remotes" in
    "$INCUS_REMOTE",* | "$INCUS_REMOTE (current)",* | *$'\n'"$INCUS_REMOTE",* | *$'\n'"$INCUS_REMOTE (current)",*) return 0 ;;
    *) return 1 ;;
  esac
}

open_incus_tunnel() {
  mkdir -p "$(dirname "$INCUS_SOCKET")"
  rm -f "$INCUS_SOCKET"
  ssh -nNT -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" \
    -o ExitOnForwardFailure=yes -o StreamLocalBindUnlink=yes -o ServerAliveInterval=30 \
    -L "$INCUS_SOCKET:$INCUS_REMOTE_SOCKET" "$PI_TARGET" &
  TUNNEL_PID=$!
  trap 'kill "$TUNNEL_PID" 2>/dev/null || true' EXIT
  for _ in $(seq 1 30); do
    kill -0 "$TUNNEL_PID" 2>/dev/null || fail "the SSH tunnel to $PI_ADDRESS exited"
    if [ -S "$INCUS_SOCKET" ] && [ -O "$INCUS_SOCKET" ]; then
      return 0
    fi
    sleep 0.5
  done
  fail "tunnel socket $INCUS_SOCKET did not appear"
}

validate_config
