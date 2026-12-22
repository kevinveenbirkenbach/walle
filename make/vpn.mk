.PHONY: setup-vpn vpn-on vpn-off vpn-check

setup-vpn:
	@bash scripts/vpn/setup.sh "$$FILE"

vpn-on:
	@bash scripts/vpn/switch.sh on

vpn-off:
	@bash scripts/vpn/switch.sh off

vpn-check:
	@bash scripts/vpn/check.sh
