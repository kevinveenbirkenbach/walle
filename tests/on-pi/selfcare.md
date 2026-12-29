# Selfcare on the real Pi

Run these steps on the control host unless a step says otherwise. Fill in both files as [the guide](../../docs/household/selfcare.md) says first and keep `act = false`. Steps 8, 9, 13 and 15 switch walle off, so stay close to him.

| # | Command | What must come out |
| --- | --- | --- |
| 1 | `make setup-selfcare` | ends with `OK: walle looks after himself`; your phone shows one test message |
| 2 | `make setup-lookout LOOKOUT=user@second-machine` | ends with `OK: ... notices when walle falls silent`; your phone shows a second test message |
| 3 | on the Pi: `sudo systemctl start walle-watch.service && systemctl list-timers 'walle-*'` | no error; `walle-watch.timer` within a minute, `walle-sign.timer` within five |
| 4 | ask walle in the chat: `How are you?` | one friendly sentence with a temperature close to `vcgencmd measure_temp` on the Pi |
| 5 | on the Pi: `sudo sed -i 's/^warm_on = .*/warm_on = 41/; s/^warm_off = .*/warm_off = 40/' /etc/walle-selfcare/pi.toml`, then wait two minutes | one message that he is hot but only warns; in his box `cat /run/walle/state.json` shows `hot` |
| 6 | `make setup-selfcare` again, with an empty token | the limits are back; two minutes later `state.json` shows `idle` when he is below 65 degrees |
| 7 | on the Pi: `sudo systemctl stop walle-sign.timer`, wait 20 minutes, then `sudo systemctl start walle-sign.timer walle-sign.service` | one message after about 15 minutes, one that he is back and never was off |
| 8 | on the Pi: `sudo reboot`, wait 20 minutes, then `make unlock`, then `make why` | a message that names the passphrase; five sentences that name a planned restart |
| 9 | one hour after step 7: pull his plug, wait 20 minutes, plug it in, `make unlock`, then `make why` | a message about power or passphrase; five sentences that name a power cut. When they say unknown, note `xxd /proc/device-tree/chosen/bootloader/rsts` for the developers |
| 10 | on the Pi: `sudo bash -c 'cd /usr/local/lib/walle-selfcare && . /etc/walle-selfcare/box.env && time python3 -m walle_selfcare watch --root / --instance $INSTANCE --project $PROJECT --etc /etc/walle-selfcare --var /var/lib/walle-selfcare'` | three lines `real`, `user` and `sys`, and `real` stays below ten seconds; `user` plus `sys` is the processor time of one run, note it in the pull request |
| 11 | on the second machine: `sudo runuser -u walle-lookout -- cat /etc/walle-lookout/token` | `Permission denied`, and no token |
| 12 | on the Pi: `sudo bash -c 'cksum /boot/initrd.img-* /boot/firmware/initramfs*'` and `printf '#!/bin/sh\nexit 1\n' \| sudo install -m 0755 /dev/stdin /etc/initramfs-tools/hooks/walle-fail`, then `make setup-lockedsign`, then on the Pi `sudo rm /etc/initramfs-tools/hooks/walle-fail` and the first command again | the setup says `FAIL` and that every file of the start is as it was before; both lists of numbers are the same |
| 13 | `make setup-lockedsign`, then on the Pi `sudo reboot`, wait 20 minutes, then `make unlock` | the setup ends with `OK`; a message that he waits for his disk passphrase, and one that he is back |
| 14 | `make setup-selfcare`, then `make limits`, then on the Pi `cat /boot/firmware/cmdline.txt` | the setup says that the limits begin with the next restart; `make limits` says the same; the line ends with `cgroup_enable=memory` and everything before it is as it was |
| 15 | with the next restart that is due anyway: on the Pi `sudo reboot`, then `make unlock` with the disk passphrase, then `make limits` | `The memory limits of my computer work`, and one message that says the same. When both name a box with another number, do the step they name, then `make limits` again |
| 16 | `make memory` | one line per program, a number in all three columns for each one that runs, and below them `Together this fits.` |
| 17 | on the Pi: `sudo systemd-run --unit walle-backup-by-hand-test --wait --collect python3 -c 'b = b"x" * (1 << 30)'` | the command ends with a failure after some seconds; within a minute one message names `walle-backup-by-hand`; the voice and the lamps work all the time |
| 18 | one week after step 15: `make memory` | write the column `took at most` into the pull request. The highest number and a quarter more become the new limit in `memory/table.tsv`, and `first` becomes `measured` |
