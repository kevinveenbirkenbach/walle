.PHONY: setup-selfcare setup-lookout setup-lockedsign why

setup-selfcare:
	bash scripts/selfcare/pi.sh

setup-lookout:
	bash scripts/selfcare/lookout.sh "$(LOOKOUT)"

setup-lockedsign:
	bash scripts/selfcare/locked.sh

why:
	bash scripts/pi/run.sh selfcare/why
