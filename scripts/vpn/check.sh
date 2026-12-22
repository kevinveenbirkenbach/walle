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
stopping=false

# Param: $1 - phase of on_pi.py; its lines go into answer and reason
phase() {
  local output key value why
  output="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.script \
    -a "$WALLE_ROOT/scripts/vpn/on_pi.py $1 $INSTANCE_HOST $INCUS_PROJECT $bridge $program" 2>&1)" ||
    grep -aE 'FAIL|ERROR|UNREACHABLE' <<<"$output" | head -n 3 >&2
  while IFS='|' read -r _ key value why; do
    answer[$key]="$value"
    reason[$key]="$why"
  done < <(grep -aoE 'VPN-CHECK\|[a-z0-9]+\|(yes|no)\|[^"\\|]*' <<<"$output")
}

start_tunnel() {
  tell "" "Starting the tunnel again ..."
  answer[tunnel]=no
  phase restore
  if [ "${answer[tunnel]}" = yes ]; then
    tell "OK: the tunnel runs again"
  else
    tell "FAIL: the Pi did not confirm that the tunnel runs again; it starts it by itself within a minute." \
      "Until then walle is offline, not open. Run make vpn-check again to be sure."
  fi
}

finish() {
  trap '' INT TERM HUP
  [ -z "${watcher:-}" ] || kill "$watcher" 2>/dev/null
  [ -z "${samples:-}" ] || rm -f -- "$samples"
  if [ "$stopping" = true ]; then
    start_tunnel
  fi
}

watch_pi() {
  while :; do
    if ssh_pi -o ControlPath=none true 2>/dev/null; then printf 'up\n'; else printf 'down\n'; fi >>"$samples"
    sleep 1
  done
}

web_page() {
  local scheme code
  for scheme in https http; do
    code="$(curl -sS --insecure --noproxy '*' --max-time 20 -o /dev/null -w '%{http_code}' \
      --resolve "$HERMES_FQDN:80:$PI_ADDRESS" --resolve "$HERMES_FQDN:443:$PI_ADDRESS" \
      "$scheme://$HERMES_FQDN/" 2>/dev/null)"
    case "$code" in
      2?? | 3?? | 401 | 403) return 0 ;;
    esac
  done
  return 1
}

judge_home() {
  answer[4]="${answer[chat]:-no}"
  reason[4]="${reason[chat]:-the Pi did not answer}"
  if ! web_page; then
    answer[4]=no
    reason[4]="his web page does not answer"
  fi
}

judge_ssh() {
  local up down
  up="$(count_matches '^up$' "$samples")"
  down="$(count_matches '^down$' "$samples")"
  answer[5]=no
  reason[5]="$down of $((up + down)) logins failed"
  if [ "$down" -eq 0 ] && [ "$up" -ge 3 ]; then
    answer[5]=yes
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
    fi
  done
  tell ""
  [ "$all" = true ]
}

require_pi_vars
command -v curl >/dev/null || fail "curl is not installed; install it with your package manager"
read -r position bridge < <(vpn_inventory state --pi="$VPN_PI_VARS")
case "$position" in
  on) ;;
  off) fail "the VPN is switched off in the inventory; run make vpn-on and make deploy-pi first" ;;
  *) fail "no VPN is set up yet; run make setup-vpn FILE=<path of the file you downloaded>" ;;
esac
[[ "$bridge" =~ ^[A-Za-z0-9._-]{1,15}$ ]] || fail "$VPN_PI_VARS names no usable bridge for the tunnel"
require_trusted_pi

tell "This check takes about two minutes." \
  "It stops the tunnel for real, so walle is offline for about 20 seconds, at most 60." \
  "The Pi starts the tunnel again by itself, even if you press Ctrl+C or close this window."
confirm "Start now?" || fail "nothing was checked"

trap finish EXIT
trap 'exit 130' INT TERM HUP
program="$(base64 -w0 "$WALLE_ROOT/scripts/vpn/in_box.py")" || fail "base64 is not installed; install the package coreutils"
samples="$(mktemp)" || fail "no temporary file could be made"
watch_pi &
watcher=$!

tell "1/3 Asking from inside the box ..."
phase look
if [ "${answer[installed]:-yes}" = no ]; then
  fail "the tunnel is not installed on the Pi yet; run make deploy-pi first"
fi
tell "2/3 Stopping the tunnel and trying to get out ..."
stopping=true
phase stop
[ "${answer[tunnel]:-no}" != yes ] || stopping=false
tell "3/3 Tunnel started again, asking his web page and his chat ..."
phase chat
judge_home
judge_ssh

print_table || fail "at least one answer is no; docs/guide/vpn.md says what to do for each line"
tell "OK: walle goes out through the VPN, or not at all"
