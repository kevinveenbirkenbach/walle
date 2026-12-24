.PHONY: disk-look disk-prepare disk-adopt media-copy

disk-prepare disk-adopt media-copy: override export SERIAL := $(value SERIAL)
disk-prepare disk-adopt media-copy: override export FROM := $(value FROM)
disk-prepare disk-adopt media-copy: override export KIND := $(value KIND)

disk-look:
	@bash scripts/pi/terminal.sh homedisk look

disk-prepare:
	@bash scripts/pi/terminal.sh homedisk prepare "$$SERIAL"

disk-adopt:
	@bash scripts/pi/terminal.sh homedisk adopt "$$SERIAL"

media-copy:
	@bash scripts/pi/media-copy.sh "$$FROM" "$$KIND"
