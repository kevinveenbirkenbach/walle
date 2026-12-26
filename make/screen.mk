.PHONY: screen-install screen-states screen-test desktop-on desktop-off

desktop-off:
	bash scripts/pi/run.sh household/desktop off

desktop-on:
	bash scripts/pi/run.sh household/desktop on

screen-install:
	bash scripts/household/screen/box/install.sh "$(SCREEN_USERS)"

screen-states:
	bash scripts/household/screen/box/states.sh /etc/walle/screen.env 5 /run /run/systemd/system

screen-test:
	python3 -m unittest discover -s tests/household/screen -t .
