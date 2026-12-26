override LOOKOUT := $(value LOOKOUT)
export LOOKOUT
.PHONY: setup-selfcare setup-lookout setup-lockedsign why

setup-lockedsign:
	bash scripts/household/selfcare/locked.sh

setup-lookout:
	bash scripts/household/selfcare/lookout.sh "$$LOOKOUT"

setup-selfcare:
	bash scripts/household/selfcare/pi.sh

why:
	bash scripts/household/selfcare/why.sh
