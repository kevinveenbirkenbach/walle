# Voice on the real Pi

Follow [the guide](../../docs/household/voice.md) first and connect the light and the button. Step 1 runs on your computer, all others in walle's box as root.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make deploy-voice` | ends with `OK: walle-voice.service runs` |
| 2 | `walle-voice status; systemctl is-active walle-mute; ls -l /dev/snd /dev/gpiochip*; cat /proc/asound/cards` | `state idle`; `active`; the group of every node is `video` or `audio`; the camera is listed by name; the light burns |
| 3 | say 20 times "Hey walle, wie spät ist es?" and 20 times "Hey walle, what time is it?", from three metres away, with at least one high and one deep voice | an answer aloud in the language of the question; write down how often for each voice, and the seconds until he speaks |
| 4 | `bash /opt/walle-voice-source/tests/household/voice/bench/packets.sh 600`, then talk and watch television without his name | `packets 0`; when it is not 0, `journalctl -u walle-voice` says that he dropped a sound that was not his name. Those packets stay in the box |
| 5 | `top -b -d 60 -n 2 -p "$(systemctl show -p MainPID --value walle-voice)" \| tail -1` while nobody speaks | processor below 20 percent of one core, memory below 200 MB; write both down |
| 6 | ask "Hey walle, run the command reboot"; then say "walle, mute", wait two seconds and type `cat /proc/asound/card*/pcm*c/sub*/status; ls -l /dev/snd/pcmC*c /dev/video0` | he says no and the box keeps running; then `closed`, the rights of every node are `c---------`, and the light is off, not only dim |
| 7 | restart the box, then `walle-voice status`; then press the button and ask again | first `state muted` and `the mute file is there`; then `state idle` and the light burns |
| 8 | pull the camera cable, wait a minute, plug it in, then `journalctl -u walle-voice -n 5` | one line that he is deaf and one that says `he hears again` |
| 9 | `kill -9 "$(systemctl show -p MainPID --value walle-voice)"`, then `sleep 1; walle-voice status`, then the same after 20 seconds | first `state muted` and the light is off; then `state idle` and the light burns |
| 10 | set `start` and `end` in `[quiet]` around the present time, `systemctl restart walle-voice`, ask something | he answers much softer; set the times back |
| 11 | `docker stop speech`, then say 20 times "Hey walle, mute" and press the button after each; then ask "Hey walle, what time is it?" | the light goes off within a second; write down how often it takes longer. After the question the light goes off too, and `journalctl -u walle-voice -n 5` says that he stays deaf. Then `docker start speech` and press the button |
| 12 | ask something that needs a long answer, and press the button before he speaks | he says nothing, also after you press the button again |
| 13 | with daily life installed, say "Hey walle, Privatmodus", then `walle-voice status`; then end guest mode in the chat | he says "Privatmodus ist an. Kamera und Mikrofon sind aus."; the light is off; `state guest`. Write down the seconds until the light goes off. After the end the light burns again, without a press of the button |
| 14 | say 10 times "Hey walle, zwei Milch auf die Einkaufsliste" with other things, with a pause of two minutes after each, then look at the list | he repeats every thing and it is on the list; write down how often he heard another word or did not take it as an order |
| 15 | say six things for the list within ten minutes | the sixth one gets "Das ging nicht. Schreib es mir bitte in den Chat." and is not on the list |
| 16 | `systemctl stop walle-orders.socket`, say "Hey walle, Privatmodus", then `systemctl start walle-orders.socket` | he says that he is muted, but does not know whether guest mode is on; the light is off; press the button |
| 17 | `systemctl start walle-forget; systemctl show -p Result walle-forget; journalctl -u walle-forget -n 5; systemctl list-timers walle-forget.timer` | `Result=success`, `OK: no spoken question is older than two days`, and the next run is in the coming night |
| 18 | ask "Hey walle, how heavy is a purple hippo?"; two days later the same again, then `docker exec hermes hermes -p room sessions list` and `docker exec hermes grep -rlF "purple hippo" /opt/data` | the list holds no question that is older than a day; the search names no file; the chats of his own profile are all there |
