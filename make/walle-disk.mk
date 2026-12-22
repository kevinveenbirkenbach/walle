.PHONY: disk-look disk-prepare disk-adopt media-copy

disk-look:
	@bash scripts/pi/terminal.sh disk look

disk-prepare:
	@bash scripts/pi/terminal.sh disk prepare "$(SERIAL)"

disk-adopt:
	@bash scripts/pi/terminal.sh disk adopt "$(SERIAL)"

media-copy:
	@bash scripts/media/copy.sh "$(FROM)" "$(KIND)"
