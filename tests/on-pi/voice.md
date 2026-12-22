# Voice on the real Pi

Follow [the guide](../../docs/guide/voice.md) first and connect the light and the button. Step 1 runs on your computer, all others in walle's box as root.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make deploy-voice` | ends with `OK: walle-voice.service runs` |
| 2 | `walle-voice status; ls -l /dev/snd /dev/gpiochip*; cat /proc/asound/cards` | `state idle`; the group of every node is `video` or `audio`; the camera is listed by name; the light burns |
| 3 | say 20 times "Hey walle, wie spät ist es?" and 20 times "Hey walle, what time is it?", from three metres away, with at least one high and one deep voice | an answer aloud in the language of the question; write down how often for each voice, and the seconds until he speaks |
| 4 | `bash /opt/walle-voice-source/tests/voice/bench/packets.sh 600`, then talk and watch television without his name | `packets 0`; when it is not 0, `journalctl -u walle-voice` says that he dropped a sound that was not his name. Those packets stay in the box |
| 5 | `top -b -d 60 -n 2 -p "$(systemctl show -p MainPID --value walle-voice)" \| tail -1` while nobody speaks | processor below 20 percent of one core, memory below 200 MB; write both down |
| 6 | say "walle, mute", then `cat /proc/asound/card*/pcm*c/sub*/status` | `closed`, and the light is off, not only dim |
| 7 | restart the box, then `walle-voice status`; then press the button and ask again | first `state muted` and `the mute file is there`; then `state idle` and the light burns |
| 8 | pull the camera cable, wait a minute, plug it in, then `journalctl -u walle-voice -n 5` | one line that he is deaf and one that says `the microphone is back` |
| 9 | `kill -9 "$(systemctl show -p MainPID --value walle-voice)"`, then `sleep 1; walle-voice status`, then the same after 20 seconds | first `state muted` and the light is off; then `state idle` and the light burns |
| 10 | set `start` and `end` in `[quiet]` around the present time, `systemctl restart walle-voice`, ask something | he answers much softer; set the times back |
