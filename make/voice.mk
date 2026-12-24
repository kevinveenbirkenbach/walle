.PHONY: deploy-voice voice-test voice-bench

deploy-voice:
	bash scripts/deploy/voice.sh

voice-test:
	python3 -m unittest discover -s tests/household/voice -t .

voice-bench:
	python3 -m tests.household.voice.bench "$(CONFIG)" "$(WAVES)"
