#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=../setup/wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/../setup/wizard.sh"
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

declare -A answer reason
declare -A keys=([look]='installed|1|2' [stop]='installed|3|tunnel' [chat]='installed|chat' [restore]='tunnel')
stopping=false

# Param: $1 - phase of on_pi.py
on_pi() {
  ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ANSIBLE_FORCE_COLOR=0 ansible_pi -m ansible.builtin.script \
    -a "$WALLE_ROOT/scripts/vpn/on_pi.py $1 $INSTANCE_HOST $INCUS_PROJECT $bridge $box $program"
}

# Param: $1 - phase of on_pi.py; the lines that belong to it go into answer and reason
phase() {
  local key value why
  # Exception: bash 5.2 loses a Ctrl+C that arrives while it parses a command substitution, so none may stand here.
  if [ "$1" = restore ]; then
    # Exception: Ansible ends on every Ctrl+C, also on one this shell ignores, so the restart runs out of its reach.
    set -m
    on_pi "$1" >"$work/output" 2>&1 &
    set +m
    wait "$!"
  else
    (on_pi "$1") >"$work/output" 2>&1
  fi ||
    grep -aE 'FAIL|ERROR|UNREACHABLE' "$work/output" | head -n 3 >&2
  grep -aE "^ +\"?VPN-CHECK\\|(${keys[$1]})\\|(yes|no)\\|[^\"\\\\|]*(\",?)?\$" "$work/output" >"$work/lines"
  while IFS='|' read -r _ key value why; do
    answer[$key]="$value"
    reason[$key]="${why%%\"*}"
  done <"$work/lines"
}

start_tunnel() {
  tell "" "Starting the tunnel again ..."
  answer[tunnel]=no
  phase restore
  stopping=false
  if [ "${answer[tunnel]}" = yes ]; then
    tell "OK: the tunnel runs again"
  else
    tell "FAIL: the Pi did not confirm that the tunnel runs again. It tries once more by itself within a minute." \
      "If walle stays offline after that, run make deploy-pi."
  fi
}

finish() {
  trap '' INT TERM HUP
  [ -z "${watcher:-}" ] || kill "$watcher" 2>/dev/null
  if [ "$stopping" = true ]; then
    start_tunnel
  fi
  rm -rf -- "$work"
}

watch_pi() {
  export PI_TARGET SYSTEM_KNOWN_HOSTS
  export -f ssh_pi
  while [ ! -e "$work/enough" ]; do
    if timeout 10 bash -c 'ssh_pi -o ControlPath=none true' 2>/dev/null; then
      printf 'up\n'
    else
      printf 'down\n'
    fi >>"$work/logins"
    sleep 1
  done
}

web_page() {
  local scheme code
  for scheme in https http; do
    code="$(curl -sS --insecure --noproxy '*' --max-time 20 -o /dev/null -w '%{http_code}' \
      --resolve "$HERMES_FQDN:80:$PI_ADDRESS" --resolve "$HERMES_FQDN:443:$PI_ADDRESS" \
      "$scheme://$HERMES_FQDN/" 2>/dev/null)"
    if [[ "$code" =~ ^(2..|401|403)$ || "$scheme$code" =~ ^https3..$ ]]; then
      return 0
    fi
  done
  return 1
}

judge_home() {
  answer[4]="${answer[chat]:-no}"
  reason[4]="${reason[chat]-the Pi did not answer}"
  if ! web_page; then
    answer[4]=no
    reason[4]="his web page does not answer"
  fi
}

judge_ssh() {
  local up down
  touch "$work/enough"
  wait "$watcher"
  up="$(count_matches '^up$' "$work/logins")"
  down="$(count_matches '^down$' "$work/logins")"
  answer[5]=yes
  if [ "$down" -gt 0 ] || [ "$up" -lt 3 ]; then
    answer[5]=no
    reason[5]="$down of $((up + down)) logins failed"
  fi
}

print_table() {
  local line all=true
  local questions=(
    "The internet sees another address than your flat's"
    "Name lookups go through the tunnel"
    "Tunnel stopped: nothing gets out"
    "His web page answers and his chat works"
    "The Pi answered over SSH the whole time"
  )
  tell "" "  #  Question                                            Answer"
  for line in 1 2 3 4 5; do
    printf '  %s  %-50s  %s\n' "$line" "${questions[line - 1]}" "${answer[$line]:-no}"
    if [ "${answer[$line]:-no}" != yes ]; then
      all=false
      printf '     why: %s\n' "${reason[$line]:-the Pi did not answer}"
    elif [ -n "${reason[$line]:-}" ]; then
      printf '     note: %s\n' "${reason[$line]}"
    fi
  done
  tell ""
  [ "$all" = true ]
}

require_pi_vars
command -v curl >/dev/null || fail "curl is not installed; install it with your package manager"
state="$(vpn_inventory state --pi="$VPN_PI_VARS" --instance="$INSTANCE_HOST")" || exit 1
read -r position bridge box <<<"$state"
case "$position" in
  on) ;;
  off) fail "the VPN is switched off in the inventory; run make vpn-on and make deploy-pi first" ;;
  *) fail "no VPN is set up yet; run make setup-vpn FILE=<path of the file you downloaded>" ;;
esac
[[ "$bridge" =~ ^[A-Za-z0-9._-]{1,15}$ ]] || fail "$VPN_PI_VARS names no usable bridge for the tunnel"
[[ "$box" =~ ^[0-9.]{7,15}$ ]] || fail "$VPN_PI_VARS names no usable ipv4 for $INSTANCE_HOST"
require_trusted_pi
program="$(base64 -w0 "$WALLE_ROOT/scripts/vpn/in_box.py")" || fail "base64 is not installed; install the package coreutils"
work="$(mktemp -d)" || fail "no temporary folder could be made"
trap finish EXIT

tell "This check takes one to three minutes." \
  "It stops the tunnel for real, so walle is offline for about 20 seconds, at most 60." \
  "The Pi starts the tunnel again by itself, even if you press Ctrl+C or close this window."
confirm "Start now?" || fail "nothing was checked"

trap 'exit 130' INT TERM HUP
watch_pi &
watcher=$!

tell "1/3 Asking from inside the box ..."
phase look
if [ "${answer[installed]:-yes}" = no ]; then
  fail "the tunnel is not installed on the Pi yet; run make deploy-pi first"
fi
stopping=true
tell "2/3 Stopping the tunnel and trying to get out ..."
phase stop
if [ "${answer[tunnel]:-no}" = yes ]; then stopping=false; else start_tunnel; fi
tell "3/3 Asking his web page and his chat, up to two minutes ..."
phase chat
judge_home
judge_ssh

print_table || fail "at least one answer is no; docs/guide/vpn.md says what to do for each line"
tell "OK: walle goes out through the VPN, or not at all"
