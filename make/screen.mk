.PHONY: screen-install screen-test

screen-install:
	bash scripts/screen/box/install.sh "$(SCREEN_USERS)"

screen-test:
	python3 -m unittest discover -s tests/screen -t .
