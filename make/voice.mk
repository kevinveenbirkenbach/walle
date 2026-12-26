.PHONY: deploy-voice deploy-privacy voice-test voice-bench

deploy-privacy:
	bash scripts/deploy/voice.sh privacy

deploy-voice:
	bash scripts/deploy/voice.sh voice

voice-bench:
	python3 -m tests.household.voice.bench "$(CONFIG)" "$(WAVES)"

voice-test:
	python3 -m unittest discover -s tests/household/voice -t .
