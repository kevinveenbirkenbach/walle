# Games on the real Pi

Run step 1 on the control computer and every other step inside walle's box as root, with the projector plugged in and switched on. You need one gamepad, one free game, for example [µCity](https://github.com/AntonioND/ucity) as `ucity.gbc`, and a checkout of this repository. Fill in `/etc/walle/games.env` before step 2 as [the guide](../../docs/guide/tv-games.md) says. When `walle-screen` is installed and the unit stands in its `SCREEN_RUN_UNITS`, start step 3 with `walle-screen run walle-tv-games.service`; his face must then be back after step 9.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make add-gamepad && make check-inventory && make deploy-pi` | the name and id of the gamepad, `next: make check-inventory, then make deploy-pi`, a green check and a green deploy |
| 2 | `for i in 1 2; do bash inner/skills/home/tv-games/install.sh /etc/walle/games.env \| tail -1; done` | two lines that start with `OK:`; the second says `0 change(s)`; note the seconds of the first in the pull request |
| 3 | `. /etc/walle/games.env; cp ucity.gbc "$GAMES_ROMS_DIR/gbc/"; systemctl start walle-tv-games; sleep 20; systemctl is-active walle-tv-games` | `active`; the projector shows the Game Boy Color and moves when you use the gamepad; you hear a click |
| 4 | start µCity, choose "Random Map", name the city, press Start, choose "Save Game" and slot 1, wait ten seconds, press Start and Select together, then `ls -l "$GAMES_SAVES_DIR/gbc"; journalctl -t game.py -n 1 -o cat` | `ucity.srm` with the time of now and `ucity.gbc: ended, exit code 0`; the game had sound and ran smoothly; the menu was back within three seconds, never a black screen |
| 5 | start µCity again, then `pkill -SEGV -x retroarch; sleep 3; systemctl is-active walle-tv-games; journalctl -t game.py -n 1 -o cat` | `active`, `ucity.gbc: ended, exit code -11`, and the menu on the projector |
| 6 | start µCity, unplug the gamepad for ten seconds, plug it in and press Start, then `systemctl status walle-tv-games \| grep -c retroarch` | a number above 0; the game paused, no other menu showed up, and the game went on after Start |
| 7 | open the list of cities in µCity, unplug the gamepad, wait 70 seconds, plug it in, start µCity again, then `journalctl -t game.py -n 1 -o cat` | `ucity.gbc: pad lost, exit code 0`; the menu came back on its own; µCity goes on at the list of cities |
| 8 | in a game: `for p in $(pgrep -u walle-games); do awk '/^Pss:/ { print $2 }' /proc/$p/smaps_rollup; done \| awk '{ s += $1 } END { print int(s / 1024) " MB" }'; docker exec ollama ollama ps; free -m \| head -2` | below 1000 MB; an empty list of models; note the three in the pull request |
| 9 | in a game: `time systemctl stop walle-tv-games; systemctl is-active walle-tv-games; sleep 60; docker exec ollama ollama ps` | less than 10 seconds, `inactive`, and the models of before are back |
| 10 | ask walle for a game night with two nicknames, give one a win, the other one too, take that back, end the night and ask who won, then `docker exec hermes cat /opt/data/game-night/nights.json` | walle names the first one; the file holds one win and a time behind `ended` |
