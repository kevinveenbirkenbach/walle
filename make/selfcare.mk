override LOOKOUT := $(value LOOKOUT)
override PROGRAM := $(value PROGRAM)
export LOOKOUT PROGRAM
.PHONY: setup-selfcare setup-lookout setup-lockedsign why limits undo-limits memory start-program

limits:
	bash scripts/household/selfcare/ask.sh limits

memory:
	bash scripts/household/selfcare/ask.sh memory

setup-lockedsign:
	bash scripts/household/selfcare/locked.sh

setup-lookout:
	bash scripts/household/selfcare/lookout.sh "$$LOOKOUT"

setup-selfcare:
	bash scripts/household/selfcare/pi.sh

start-program:
	bash scripts/household/selfcare/ask.sh start-program "$$PROGRAM"

undo-limits:
	bash scripts/household/selfcare/ask.sh limits-off

why:
	bash scripts/household/selfcare/ask.sh why
