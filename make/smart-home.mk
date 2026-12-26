.PHONY: setup-home deploy-home home-restore home-memory test-home

deploy-home:
	bash scripts/household/home/deploy.sh

home-memory:
	bash scripts/household/home/memory.sh

home-restore:
	bash scripts/household/home/restore.sh

setup-home:
	bash scripts/household/home/setup.sh

test-home:
	HOME_LIVE_IMAGE="$(HOME_LIVE_IMAGE)" bash scripts/household/home/test.sh
