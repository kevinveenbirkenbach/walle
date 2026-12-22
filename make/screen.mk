.PHONY: screen-install screen-test screen-shots

screen-install:
	bash scripts/screen/box/install.sh "$(SCREEN_USER)"

screen-test:
	python3 -m unittest discover -s tests/screen -t .

screen-shots:
	python3 -m scripts.screen.shots "$(BROWSER)" "$(OUT)"
