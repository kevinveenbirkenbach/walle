override NEWS := $(value NEWS)
export NEWS
WALLE_UPSTREAM := /opt/data/upstream
UPSTREAM := WALLE_UPSTREAM="$(WALLE_UPSTREAM)" bash inner/skills/care/walle-skill-grow/walle-upstream-send/run.sh
.PHONY: grow-on grow-off grow-status upstream upstream-deploy upstream-fault upstream-off upstream-on upstream-state

grow-off:
	bash scripts/pi/grow/grow.sh off

grow-on:
	bash scripts/pi/grow/grow.sh on "$$NEWS"

grow-status:
	bash scripts/pi/grow/grow.sh status

upstream:
	$(UPSTREAM) run $(if $(DRY),--dry)

upstream-deploy: override export ROLE := $(value ROLE)
upstream-deploy: override export COMMAND := $(value COMMAND)
upstream-deploy:
	$(UPSTREAM) deploy "$$ROLE" -- bash -c "$$COMMAND"

upstream-fault: override export ROLE := $(value ROLE)
upstream-fault:
	$(UPSTREAM) fault "$$ROLE"

upstream-off:
	$(UPSTREAM) off

upstream-on:
	$(UPSTREAM) on

upstream-state:
	$(UPSTREAM) state
