.PHONY: setup-home deploy-home home-restore home-memory test-home

setup-home:
	bash scripts/household/home/setup.sh

deploy-home:
	bash scripts/household/home/deploy.sh

home-restore:
	bash scripts/household/home/restore.sh

home-memory:
	bash scripts/household/home/memory.sh

test-home:
	HOME_LIVE_IMAGE="$(HOME_LIVE_IMAGE)" bash scripts/household/home/test.sh
