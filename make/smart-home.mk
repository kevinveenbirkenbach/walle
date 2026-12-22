.PHONY: setup-home deploy-home home-restore home-memory test-home

setup-home:
	bash scripts/home/setup.sh

deploy-home:
	bash scripts/home/deploy.sh

home-restore:
	bash scripts/home/restore.sh

home-memory:
	bash scripts/home/memory.sh

test-home:
	HOME_LIVE_IMAGE="$(HOME_LIVE_IMAGE)" bash scripts/home/test.sh
