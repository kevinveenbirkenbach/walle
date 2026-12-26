.PHONY: setup-vpn vpn-on vpn-off vpn-check

setup-vpn:
	@bash scripts/household/vpn/setup.sh "$$FILE"

vpn-check:
	@bash scripts/household/vpn/check.sh

vpn-off:
	@bash scripts/household/vpn/switch.sh off

vpn-on:
	@bash scripts/household/vpn/switch.sh on
