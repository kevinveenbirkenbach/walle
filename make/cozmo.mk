.PHONY: setup-cozmo deploy-cozmo remove-cozmo

setup-cozmo:
	bash scripts/household/cozmo/wizard.sh

deploy-cozmo:
	bash scripts/deploy/cozmo.sh install

remove-cozmo:
	bash scripts/deploy/cozmo.sh remove
