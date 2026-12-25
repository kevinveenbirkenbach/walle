override NEWS := $(value NEWS)
export NEWS
.PHONY: grow-on grow-off grow-status

grow-on:
	bash scripts/pi/grow/grow.sh on "$$NEWS"

grow-off:
	bash scripts/pi/grow/grow.sh off

grow-status:
	bash scripts/pi/grow/grow.sh status
