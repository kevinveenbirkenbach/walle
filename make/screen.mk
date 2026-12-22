.PHONY: screen-install screen-states screen-test

screen-install:
	bash scripts/screen/box/install.sh "$(SCREEN_USERS)"

screen-states:
	bash scripts/screen/box/states.sh /etc/walle/screen.env 5 /run /run/systemd/system

screen-test:
	python3 -m unittest discover -s tests/screen -t .
