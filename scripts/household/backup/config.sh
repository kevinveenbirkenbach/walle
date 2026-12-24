#!/usr/bin/env bash
# Param: BACKUP_* - the settings of inventory/config.env.example that start with BACKUP_; the environment wins over config.env
BACKUP_HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export BACKUP_HERE
BACKUP_SETTINGS=(
  BACKUP_DIR BACKUP_KEEP_DAILY BACKUP_KEEP_WEEKLY BACKUP_KEEP_MONTHLY BACKUP_SECOND BACKUP_SECOND_PORT
  BACKUP_NEWS BACKUP_NEWS_SERVER BACKUP_NEWS_TO BACKUP_AGENT_DATA BACKUP_DATABASE_CONTAINER
)
declare -A backup_environment=()
for backup_key in "${BACKUP_SETTINGS[@]}"; do
  if [[ -v $backup_key ]]; then
    backup_environment[$backup_key]="${!backup_key}"
  fi
done
# shellcheck source=/dev/null
. "$BACKUP_HERE/../../config.sh"
# shellcheck source=/dev/null
. "$BACKUP_HERE/../../lib.sh"
for backup_key in "${!backup_environment[@]}"; do
  printf -v "$backup_key" '%s' "${backup_environment[$backup_key]}"
done
unset backup_environment backup_key

require_backup_config() {
  local key
  for key in "${BACKUP_SETTINGS[@]}"; do
    [[ -v $key && -n ${!key} ]] ||
      fail "$key is not set; copy the lines that start with BACKUP_ from inventory/config.env.example to $WALLE_CONFIG_FILE and fill them in"
    export "${key?}"
  done
  [[ "$BACKUP_DIR" =~ ^/[A-Za-z0-9._/-]+$ ]] || fail "BACKUP_DIR '$BACKUP_DIR' is no absolute path"
  for key in BACKUP_KEEP_DAILY BACKUP_KEEP_WEEKLY BACKUP_KEEP_MONTHLY BACKUP_SECOND_PORT; do
    [[ "${!key}" =~ ^[1-9][0-9]{0,4}$ ]] || fail "$key '${!key}' is no number of 1 or more"
  done
  ((BACKUP_KEEP_DAILY <= 200 && BACKUP_KEEP_WEEKLY <= 30 && BACKUP_KEEP_MONTHLY <= 6)) ||
    fail "BACKUP_KEEP_DAILY, BACKUP_KEEP_WEEKLY and BACKUP_KEEP_MONTHLY may be 200, 30 and 6 at most: walle promises a deleted person that the last copy is gone after about seven months"
  [[ "$BACKUP_SECOND" = none || "$BACKUP_SECOND" =~ ^[a-z_][a-z0-9_-]{0,31}@[A-Za-z0-9][A-Za-z0-9.-]*$ ]] ||
    fail "BACKUP_SECOND '$BACKUP_SECOND' is neither none nor <user>@<server>"
  case "$BACKUP_NEWS" in
    matrix | telegram | none) ;;
    *) fail "BACKUP_NEWS '$BACKUP_NEWS' is not matrix, telegram or none" ;;
  esac
}

require_news_server() {
  [[ "$BACKUP_NEWS_SERVER" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?$ ]] ||
    fail "BACKUP_NEWS_SERVER '$BACKUP_NEWS_SERVER' is no address such as https://matrix.example.org"
}

require_news_config() {
  case "$BACKUP_NEWS" in
    matrix)
      require_news_server
      [[ "$BACKUP_NEWS_TO" =~ ^![^[:space:]]+$ ]] || fail "BACKUP_NEWS_TO '$BACKUP_NEWS_TO' is no Matrix room id; it starts with !"
      ;;
    telegram)
      [[ "$BACKUP_NEWS_TO" =~ ^-?[0-9]+$ ]] || fail "BACKUP_NEWS_TO '$BACKUP_NEWS_TO' is no number; make backup-account shows yours"
      ;;
    none) return 0 ;;
  esac
  grep -q '^BACKUP_NEWS_TOKEN:' "$INVENTORY_DIR/host_vars/$PI_HOST.yml" ||
    fail "$INVENTORY_DIR/host_vars/$PI_HOST.yml holds no BACKUP_NEWS_TOKEN; run make backup-account first"
}

on_pi() {
  ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.command \
    -a "systemd-run --unit walle-backup-by-hand-$$ --quiet --wait --pipe --collect -p UMask=0077 -p Nice=10 /usr/bin/python3 -I /usr/local/lib/walle-backup.pyz $*"
}
