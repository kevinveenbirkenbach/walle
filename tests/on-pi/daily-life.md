# Daily life on the Pi

Run these steps in the box of walle, in this order. First set it up as in [Daily life with walle](../../docs/guide/daily-life.md) and put a stand-in list and calendars or the real ones into the config. No step tells anybody anything outside of the household.

1. `sudo sh -c 'ls /var/lib/docker/volumes/hermes_hermes_data/_data/skills/charter/home/*/SKILL.md'`

   Among them these four: film-night, guest-mode, morning-round, shopping-list. Your own list of skills names the same four.
2. `sudo daily-life list add "2 test milk"; sudo daily-life list add "test milk"`

   `On the list: 2 test milk.`, then `On the list: 3 test milk.` The phone shows one entry.
3. `sudo daily-life list undo; sudo daily-life list remove "test milk"`

   `Taken back: add test milk.`, then `Off the list: 2 test milk.`
4. `sudo unshare -n daily-life list add "test eggs"; sudo daily-life list show; sudo daily-life list remove "test eggs"`

   Without a network the entry waits. `show` lists `test eggs` once, and so does the phone. The last command takes it off.
5. `sudo daily-life today`

   JSON with the day. `missing` is empty. An entry marked private in a shared calendar and the calendar of one person are not in it. Say it in German and in English: at most 90 words each, counted with `wc -w`. Then `sudo daily-life today --household`: the titles stand in the chat of the household, as a small file.
6. `sudo daily-life vote start test one two; printf 'guest 1\n1\n' | sudo daily-life vote add & printf 'guest 2\n1\n' | sudo daily-life vote add & wait; sudo daily-life vote end`

   `The winner is one (one 2, two 0).`
7. `sudo touch /dev/video99; sudo sh -c "sleep 60 3</dev/video99 & walle-guest on"; cat /run/walle/state.json`

   `Guest mode is on, but not tight: sleep (process ...) holds /dev/video99.` The state is `guest`. A real service that still holds microphone or camera is named too: add it to `units`.
8. `sudo pkill -x sleep; sudo rm /dev/video99; sudo walle-guest status; echo $?`

   `Guest mode is on since ... and no process holds microphone or camera.` and `0`.
9. `sudo reboot`, and when the box is back: `sudo walle-guest status; ls /run/walle; ls -l /dev/video* /dev/snd/pcmC*c`

   Guest mode is still on, `mute` and `state.json` are there, and every device file begins with `c---------`.
10. `sudo walle-guest off --sender "matrix:@nobody:example.org"`, then the same with the chat id of a resident who asked you in the chat, then once more with `--code` and the digits that resident writes to you

    First `Only a resident can end guest mode, in the chat.`, then a code goes to the own chat of the resident, then guest mode is off and the stopped services run again.
