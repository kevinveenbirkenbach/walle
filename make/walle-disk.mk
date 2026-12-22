.PHONY: disk-look disk-prepare disk-adopt media-copy

disk-look:
	@bash scripts/pi/terminal.sh homedisk look

disk-prepare:
	@bash scripts/pi/terminal.sh homedisk prepare "$(SERIAL)"

disk-adopt:
	@bash scripts/pi/terminal.sh homedisk adopt "$(SERIAL)"

media-copy:
	@bash scripts/pi/media-copy.sh "$(FROM)" "$(KIND)"
