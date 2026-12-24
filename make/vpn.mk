.PHONY: setup-vpn vpn-on vpn-off vpn-check

setup-vpn:
	@bash scripts/household/vpn/setup.sh "$$FILE"

vpn-on:
	@bash scripts/household/vpn/switch.sh on

vpn-off:
	@bash scripts/household/vpn/switch.sh off

vpn-check:
	@bash scripts/household/vpn/check.sh
