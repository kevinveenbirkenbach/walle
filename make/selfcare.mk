override LOOKOUT := $(value LOOKOUT)
export LOOKOUT
.PHONY: setup-selfcare setup-lookout setup-lockedsign why

setup-selfcare:
	bash scripts/household/selfcare/pi.sh

setup-lookout:
	bash scripts/household/selfcare/lookout.sh "$$LOOKOUT"

setup-lockedsign:
	bash scripts/household/selfcare/locked.sh

why:
	bash scripts/household/selfcare/why.sh
