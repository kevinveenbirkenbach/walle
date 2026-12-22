# Voice on the real Pi

Run these steps inside walle's box, in a checkout of this repository. The camera is plugged in, and [the guide](../../docs/guide/voice.md) says how to set the button and the light.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `sudo make voice-install` | ends with `OK: walle listens` |
| 2 | `sudo make voice-check` | `OK: sound cards, speech service and walle's API answer` |
| 3 | say 20 times "Hey walle, wie spät ist es?" and 20 times "Hey walle, what time is it?", with at least two voices and from three metres away | an answer aloud in the language of the question; write down how often, and the seconds until he speaks |
| 4 | `sudo make voice-packets SECONDS=600`, then talk and watch television without his name | `packets 0`; when it is not 0, `journalctl -u walle-voice` says that he dropped a sound that was not his name. Those packets stay in the box |
| 5 | `top -b -d 60 -n 2 -p "$(systemctl show -p MainPID --value walle-voice)" \| tail -1` while nobody speaks | processor below 20 percent of one core, memory below 200 MB; write both down |
| 6 | say "walle, mute", then `cat /proc/asound/card*/pcm*c/sub*/status` | `closed` within a second, and the light is off |
| 7 | restart the box, then `sudo walle-voice status` | `the mute file is there`; press the button and `state idle` comes back |
| 8 | pull the camera cable, wait a minute, `journalctl -u walle-voice -n 5` | one line that he is deaf; plug it in and one line says `the microphone is back` |
| 9 | set `start` and `end` in `[quiet]` around the present time, `sudo systemctl restart walle-voice`, ask something | he answers much softer; set the times back |
