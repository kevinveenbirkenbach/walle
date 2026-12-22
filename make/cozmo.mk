.PHONY: setup-cozmo deploy-cozmo

setup-cozmo:
	bash scripts/setup/cozmo/wizard.sh

deploy-cozmo:
	bash scripts/deploy/cozmo.sh
