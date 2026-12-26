override NEWS := $(value NEWS)
export NEWS
.PHONY: grow-on grow-off grow-status

grow-off:
	bash scripts/pi/grow/grow.sh off

grow-on:
	bash scripts/pi/grow/grow.sh on "$$NEWS"

grow-status:
	bash scripts/pi/grow/grow.sh status
