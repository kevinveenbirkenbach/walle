# Screen on the real Pi

Run these steps inside walle's box as root, in a checkout of this repository, with the projector plugged in and switched on. Fill in `/etc/walle/screen.env` after step 2 as [the guide](../../docs/guide/screen.md) says. Step 3 writes the shared state by hand: stop `walle-voice` for it when it runs, and start it again afterwards.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `cat /sys/class/drm/card*-HDMI-A-*/status; ls /dev/dri` | one line `connected`; at least one `card` and one `renderD` entry |
| 2 | `make screen-install SCREEN_USERS=none`, fill in the settings, `systemctl restart walle-screen; sleep 10; walle-screen; systemctl is-active walle-screen-kiosk` | `OK: the screen is installed`, then `face` and `active`; the projector shows the yellow face. When it stays dark, note `journalctl -u walle-screen-kiosk -n 30` for the developers |
| 3 | `mkdir -p /run/walle; for s in listening thinking speaking muted guest hot idle; do printf '{"state":"%s","since":"%s","by":"test"}' "$s" "$(date -u +%FT%TZ)" > /run/walle/state.tmp; mv /run/walle/state.tmp /run/walle/state.json; sleep 5; done` | seven pictures, five seconds each; stand four metres away and name each one without reading the words; the words are readable too |
| 4 | `walle-screen say "Dinner is ready."; walle-screen show cinema; echo $?` | a yellow card for twelve seconds; an error that names `face, films, games, photos, off`; `2` |
| 5 | `walle-screen show films`, sign in with Quick Connect, start a film, then `walle-screen say "Hello"; echo $?` | the film page fills the projector and the film plays; the card is refused with a reason and `1`; note whether the film has sound |
| 6 | `walle-screen say --alarm smoke "This is a test. No danger."`, then `walle-screen show face` | a red card fills the picture and the film is gone; then the face |
| 7 | `walle-screen show films; sleep 15; pkill -KILL -u walle-screen chromium; sleep 5; walle-screen` | `face`; the projector shows the face with the card "The films stopped." and never a browser error page |
| 8 | `walle-screen show photos`, watch one minute, then `walle-screen show games` | photos fade into each other, each one whole with its date; then the games page |
| 9 | `walle-screen show off`, then `walle-screen show face`, then pull the HDMI plug, `sleep 5; walle-screen; systemctl is-active walle-screen-kiosk`, and plug it in again | black, and standby when the projector understands HDMI-CEC; the face; `unplugged` and `inactive`; the face within ten seconds after the plug is back |
| 10 | set the state to `listening` as in step 3, then `a=$(systemctl show -p CPUUsageNSec --value walle-screen-kiosk); sleep 60; b=$(systemctl show -p CPUUsageNSec --value walle-screen-kiosk); echo "$(( (b - a) / 600000000 )) percent of one core"`; repeat it with `walle-screen show photos`, then leave the face alone for ten minutes | both numbers below 15; note them in the pull request; after ten minutes the face is black, and `walle-screen show face` lights it within a second |
