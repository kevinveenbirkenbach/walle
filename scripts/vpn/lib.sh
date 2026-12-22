#!/usr/bin/env bash
# Param: VPN_PI_VARS - live host_vars file of the Pi, the only place the tunnel is described
# Param: VPN_ACCESS - access.yml with the devices at home the box may reach

# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../setup/wizard.sh"

VPN_ACCESS="$WALLE_ROOT/access.yml"
VPN_PI_VARS="$INVENTORY_DIR/host_vars/$PI_HOST.yml"
VPN_CORE_TUNNEL="$INFINITO_DIR/roles/svc-net-wireguard/templates/provider.conf.j2"
VPN_CORE_RULES="$INFINITO_DIR/roles/svc-virt-incus/templates/nftables.conf.j2"
export VPN_ACCESS VPN_PI_VARS

vpn_inventory() {
  "$PYTHON_BIN" "$WALLE_ROOT/scripts/vpn/vpn_inventory.py" "$@" </dev/null
}

require_pi_vars() {
  [ -f "$VPN_PI_VARS" ] || fail "$VPN_PI_VARS is missing; run make render and make provision first"
}

require_core_passage() {
  [ -f "$VPN_CORE_TUNNEL" ] || fail "the core checkout in $INFINITO_DIR has no VPN tunnel yet; update that checkout"
  [ -f "$VPN_CORE_RULES" ] || fail "$VPN_CORE_RULES is missing; update the core checkout in $INFINITO_DIR"
  # Exception: a bridge rule of core that knows only the uplink drops every packet into the tunnel and leaves the box offline for good.
  if grep -qF 'oifname != "{{ INCUS_INSTANCE_UPLINK }}" drop' "$VPN_CORE_RULES"; then
    fail "this version of core would keep walle offline with a VPN: its firewall lets the box out through the network cable only; do not buy a VPN yet, docs/requirements/011-vpn.md says what core has to change"
  fi
}

require_core_on_pi() {
  local table
  require_trusted_pi
  tell "Asking the Pi whether core's firewall is ready for a VPN ..."
  table="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.raw \
    -a "nft list table inet infinito_svc_virt_incus" 2>&1)" || {
    grep -aE 'FAIL|ERROR|UNREACHABLE' <<<"$table" | head -n 3 >&2
    fail "the Pi did not show core's firewall, so nobody knows whether walle would stay offline with a VPN; do not buy a VPN yet, run make deploy-pi and then this command again"
  }
  "$PYTHON_BIN" "$WALLE_ROOT/scripts/vpn/core_rules.py" <<<"$table" ||
    fail "the firewall on the Pi would keep walle offline with a VPN, core's change is not deployed there yet; do not buy a VPN yet, run make deploy-pi and then this command again"
}

# Param: $1 - a question; returns 0 for yes and 1 for no
confirm() {
  local reply
  while :; do
    read -r -p "$1 [yes/no]: " reply </dev/tty || fail "no answer came"
    case "${reply,,}" in
      y | yes) return 0 ;;
      n | no) return 1 ;;
      *) tell "Please type yes or no." ;;
    esac
  done
}
