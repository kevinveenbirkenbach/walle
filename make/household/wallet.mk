.PHONY: wallet-test wallet-opened wallet-gift wallet-copies wallet-real

wallet-copies:
	bash scripts/household/wallet/setup.sh copies

wallet-gift:
	bash scripts/household/wallet/setup.sh gift "$(ADDRESS)"

wallet-opened:
	bash scripts/household/wallet/setup.sh opened "$(COIN)" "$(ADDRESS)"

wallet-real:
	bash scripts/household/wallet/setup.sh real

wallet-test:
	bash scripts/household/wallet/setup.sh test
