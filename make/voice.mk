.PHONY: voice-install voice-check voice-mute voice-unmute voice-status voice-test voice-bench voice-packets

voice-install:
	bash scripts/voice/box/install.sh

voice-check:
	walle-voice check

voice-mute:
	walle-voice mute

voice-unmute:
	walle-voice unmute

voice-status:
	walle-voice status

voice-test:
	python3 -m unittest discover -s tests/voice -t .

voice-bench:
	python3 -m tests.voice.bench "$(CONFIG)" "$(WAVES)"

voice-packets:
	bash tests/voice/bench/packets.sh "$(SECONDS)"
