# Selfcare

The owner's page is [household/selfcare.md](../household/selfcare.md), the requirement is [009](../requirements/system/009-selfcare.md). This page explains how it is built and why.

## Parts

| Where | What | Runs |
| --- | --- | --- |
| Pi | `walle-watch.timer`: read, keep, act, warn | every minute |
| Pi | `walle-sign.timer`: sign of life over SSH | every five minutes |
| Pi | `walle-goodbye.service`: writes down an orderly end | at every shutdown |
| Second machine | account `walle-lookout`: two keys, each may only leave its own sign | when the Pi calls |
| Second machine | `walle-judge.timer` with the account `walle-judge`: reads the signs and decides whether the owner gets a message | every minute |
| Start image of the Pi | optional: "I wait for the passphrase" | before the disk is open |

All of it is one Python package without foreign libraries, `scripts/household/selfcare/walle_selfcare`. The Pi and the second machine get the same package and different tasks. `python3 -m walle_selfcare --help` lists the tasks; every argument is required.

| File | Holds |
| --- | --- |
| `config.py` | every key, its type and the values that are impossible |
| `store.py` | the value file of seven days |
| `why.py` | silences, proofs and causes |
| `lookout.py` | the second machine: signs, cases, messages |
| `pi/watch.py` | the order of one run |
| `pi/heat.py`, `pi/care.py`, `pi/topics.py` | the steps, the restarts and the one-hour rule, without any command |
| `pi/box.py`, `pi/network.py`, `pi/sensors.py` | everything that touches the box, the network and the sensors |
| `pi/tell.sh` | runs inside the box and shares the state |
| `memory/table.tsv` | the one table: program, place, how important it is, the most it may take |
| `memory/option.py` | the start option of the memory limits, and the sentence whether they work |
| `memory/place.sh`, `memory/stopped.sh`, `memory/start.sh` | run on the Pi and in both boxes: hand each unit its limit, count how often one wanted too much, start it again |
| `memory/use.py` | what each program takes and may take, read from the kernel |
| `memory/look.py`, `memory/programs.py` | what the watcher does about it: the daily sentence, the messages, the highest numbers of the week |

Beside the package lies `swap.sh`. Both setups use it to put a new version in its place, and to bring the old one back when a step fails.

## Rules that keep it safe

- **The box is not trusted.** The watcher reads container names from it and checks each against a pattern. No text from the box reaches a shell or a file name on the Pi. Names of ill containers do reach a message: at most five, cut to 40 characters, without dots, and at most one such message per hour. A list of more than 200 containers is not believed as a whole: he then touches none of them.
- **The box gets a time budget.** All commands into it together get one minute per run and 20 seconds before a shutdown. So a box that hangs delays neither a message nor the shutdown. What a command complains is cut to one line of 200 characters before it reaches the system log.
- **Heat protection needs no disk.** When `values.db` takes no values, the run starts again with a spare file in `/run/walle-selfcare`, which lies in memory. It takes over all states, so nothing is told twice and nothing stays paused. The first run with a working disk brings states and values back and deletes the spare file. Only the watcher and the goodbye do that. The sign of life can run at the same time as the watcher, so it only uses the file it finds. A damaged file is set aside as `values.broken`, the spare one as well.
- **Write first, then act.** Before a container is paused, its name goes into the value file. Every run compares that list with what Docker says, so a run that was killed is finished by the next one. When the value file was damaged and `act` is true, paused containers of the `pause` list count as his. A new installation has lost nothing, so there they belong to whoever paused them.
- **Pause is a list of permission.** Only containers on `pause` are ever paused. A name on both `pause` and `never` is an error.
- **Three tries mean three tries.** A container that is missing for a while keeps its tries until `well_minutes` have passed, so a new container with the same name does not start at zero. One that ended with exit code 0 or 143 was stopped by somebody and stays stopped. Code 137 is not enough for that: it also stands for too little memory.
- **Warm keeps models out.** While he is at least warm, every run puts the models of `[containers] models` away again. Nobody is kept from loading one; it only leaves the memory again with the next run.
- **Backups and deploys win.** While a service that matches `[backup] units`, on the Pi or in the box, or a container that matches `[backup] containers` runs, nothing is paused or restarted, and what rests is woken. `make deploy-instance` starts the service `walle-deploy` in the box for that and stops it at the end; after six hours it ends by itself. An unanswered question counts as "a backup runs". Only the shutdown does not wait: at 84 degrees it is the smaller harm, and systemd stops the backup in order.
- **Silence is told as well.** A box that does not list its containers for as long as the first of `waits`, counters of the disk that do not answer, and messages nobody takes are troubles of their own. The last one shows in `selfcare.json`, and after five minutes `[network] say` brings one sentence into the room that names no trouble, because a guest may read it.
- **A disk can get worse.** The counters of the disk stay over a restart. So the sum he told last is kept, and another sum is told again, at most once per hour.
- **Uptime, not clock.** A Pi without a clock battery starts with an old time. Waiting times count in uptime, and `make why` corrects the times of each start by its last known one.
- **Two minutes that he felt.** Too hot must last for two whole minutes before he switches himself off. A reading without a value, or more than five and a half minutes between two runs, starts them again. The timer may come five seconds early.
- **The router at home.** He asks the router of the default way whether the home network carries him. With a second way in `ways`, that can be the router of the mobile stick. So `[network] router` must name the one at home then, and an empty value is an error.
- **Secrets.** The token sits in a file of root on the Pi. On the second machine only `walle-judge` may read it: `walle-lookout`, which takes the signs, cannot. It reaches `curl` on standard input, never on a command line.
- **Two accounts, two folders.** `walle-lookout` writes `signs.json`, and `walle-judge` may read that file but not change it. The judge keeps its own memory in a folder that only it can open. It checks every sign before it believes it. The setup refuses an account that shares a group or a number with another one.
- **The old version runs until the new one stands.** Both setups build every file and folder beside the old one, with the ending `.next`, and swap them by rename. When a later step fails, files and timers are as they were before. Start images cannot be swapped like that. So `make setup-lockedsign` first keeps the images, the hooks and the two files of the boot sign, and after a failure it puts them back and compares each byte by byte. When there is no room to keep them, it changes nothing. When it was cut off, its next run puts them back first. After a restart or a new package the kept images can be too old. Then it puts back only the hooks and the two files, and builds new images from them.

## State in the box

Every minute the watcher writes two files into `/run/walle`, each replaced by rename.

`state.json` is shared with other services:

```json
{"state": "idle|listening|thinking|speaking|muted|guest|hot", "since": "2026-01-31T12:00:00Z", "by": "selfcare"}
```

- `muted` and `guest` win, and `listening`, `thinking` and `speaking` stay visible: the watcher writes `hot` only over `idle` or a missing file, and shows it in the minute after they end.
- While `/run/walle/mute` exists, it writes no state at all, and nothing is said into the room, whatever the state says. The guest mode and the voice service set that file.
- It takes back only a `hot` it wrote itself, and leaves `idle` behind.
- There is no common lock. So the watcher moves the state aside, looks at it and at the mute file again, and puts its own state only into an empty place. What another service wrote shortly before or in between stays. The price: when he turns warm or cool, the file is missing for some milliseconds, so whoever reads it takes a missing file as `idle`, as after every start.
- Whoever mutes him sets the mute file first and writes the state after it. Then `hot` can only show for the blink between the two.

`selfcare.json` holds the last values for the skill: `at`, `step`, `temperature`, `fan`, `low_voltage`, `memory_free`, `disk_used`, `disk_errors`, `ill`, `resting`, `network`, `acts`, `waiting` (messages nobody took yet), `limits` (one sentence that says whether the memory limits work). A sensor that said nothing is `null`. Whoever reads it must refuse values older than three minutes.

## Memory limits

The requirement is [021](../requirements/system/021-memory-limits.md).

Raspberry Pi OS starts with `cgroup_disable=memory`: its firmware puts that word in front of the options of `/boot/firmware/cmdline.txt`. Of several such words the kernel follows the last one. So `make setup-selfcare` adds `cgroup_enable=memory` to the end of the first line, as its last step. The new file takes the place of the old one by rename, and every other sign in it stays as it was.

Whether the limits work is read from the kernel that runs, in `/sys/fs/cgroup/cgroup.controllers`, and never from the file. `/proc/cgroups` is no proof: newer kernels leave `memory` out there although it works. The value file remembers in which start the option was written. When the Pi started anew since then and the kernel still has no limits, walle says so: then `config.txt` names another file, or the kernel does not know the word.

### The table

[`memory/table.tsv`](../../scripts/household/selfcare/walle_selfcare/memory/table.tsv) is the only place where a number stands. `tests/household/selfcare/memory/test_table.py` is red when a service or a box of this repository has no line in it, and when the numbers do not fit into a Pi with 8 GB.

| Column | Says |
| --- | --- |
| `kind` | `system` is the Pi itself, `box` an Incus box, `group` the shared limit of all others, `service` a unit of systemd |
| `program` | the name. One that ends in `@` or `-` stands for every unit that begins like it |
| `place` | `pi`, `box` (walle's box) or `home` (the box of the smart home) |
| `importance` | `always` has its own room. `group` shares the common limit. `start` runs before the boxes start and uses their room. `free` is made to start only when its limit is free at that moment; the box of the restore test does not look yet |
| `limit_mib` | the most it may take |
| `value` | `first` is a careful first value. Measure for a week, take the highest value and a quarter more, and write `measured` |
| `ends` | `all`: the kernel ends the whole program and systemd starts it again. `part`: only the greedy part ends, and the program notices. `call`: it ends, and the next call starts a new one |
| `unit` | the file the unit comes from |
| `without` | what does not work while it is off, as walle says it |
| `guard` | `yes`: it protects people or the Pi, so it starts again however often it was stopped |

The important programs of the Pi, both boxes and 1 GB for the Pi itself take 7312 MiB together, the group of the Pi 576. A Pi 5 with 8 GB has a little more than 7900 MiB. The programs in a box are part of the limit of that box, so they are not added again. A group of the kernel cannot reach from the Pi into a box. That is why each place has a group `walle.slice` of its own.

`homedisk-unlock` stands outside of the group. A disk with a passphrase of its own can need 1 GiB for some seconds to open, more than the whole group has. It runs before the boxes start.

### How a unit gets its limit

`make setup-selfcare` brings the table and two small programs to `/usr/local/lib/walle-memory` on the Pi and in both boxes. `place.sh` writes one file `90-walle-memory.conf` per line of the table beside the unit, takes files away that have no line any more, and hands the numbers to every unit that runs. It does so each time, so a second run repairs one that broke off. After `make undo-limits` the file stays beside a unit that carries a limit of its own, such as one of an older setup, and says `infinity`. The file may be there before its unit is, so the order of the setups does not matter. After a new line in the table, or when a box was built again from nothing, run `make setup-selfcare` again. Until then walle says which program runs without its limit.

The limit of a box is a setting of Incus. A new inventory gets it from the table with `make render`. An old one keeps its number until somebody changes it, because a box that suddenly gets less can lose programs. `access.yml` stays the highest number that is allowed at all.

When a group is full, the kernel ends the largest program in it. That is nearly always the one that grew. It can be another one when that is larger at this moment.

### When a program wants too much

1. The kernel ends the whole program, because its unit has `OOMPolicy=kill`. systemd calls that `oom-kill`.
2. systemd runs `stopped.sh`. It writes one line into `/run/walle-memory/stops`: uptime, how often in this hour, program.
3. After the first and the second time systemd starts the program again. On a Pi with Debian 12 a job that ends by itself, such as `walle-grow`, comes with its next turn instead, or with the next start of the Pi when it has no timer: a systemd before 256 refuses to start such a job again, so `place.sh` leaves that line out there. `stopped.sh` asks systemd for both settings and for the timer, writes `later` or `restart` behind the program, and the message says when it comes back. After the third time `stopped.sh` stops the unit, unless it is a guard, and with it the timer or the socket that would start it. Their names stay in `/run/walle-memory/off/<program>`, and `make start-program` reads them there. It also puts a mark `/run/walle-memory/shut/<unit>` there. While the mark is there, nobody can start this one unit: its limit file holds an `AssertPathExists=` for it. It is no `Condition...=`, because then the voice could run without its mute guard. `make start-program` and `make setup-selfcare` take the marks away.
4. The watcher reads that file every minute and writes to the owner after the first and the third time. In a box it looks only after the kernel counted an ended process there. It believes a box only names that the table has.

Everything in `/run` is gone after a restart, so a program that stayed off starts with the Pi or with its box.

- The guards `walle-watch`, `walle-mute` and `walle-guest` are never kept off. `stopped.sh` writes down at most three stops of a guard in one hour, so one that is stopped every second fills no file, and the owner gets the sentence about the third stop once an hour at most.
- While `walle-watch` is away, nobody looks after the heat, and no message about memory goes out. When it is stopped in every run, the second machine notices it and tells the owner. Without a second machine nobody does.
- `walle-voice` needs `walle-mute`. So while `walle-mute` is away, the voice is away too. Then nothing holds other programs back from microphone and camera while walle is muted, and his message says so.
- The watcher sends what it knows about heat, fan and disk first and looks at the limits after that. So a fault in the limits holds no such message back.
- A backup by hand has no unit that stays, so it never stays off.
- Docker keeps the roles of core in walle's box. When the box is full, Docker starts what ended again. No role is counted or kept off, because core brings its limits itself.
- A program that jumps from little to its limit within a minute gets no warning. It is named when it is stopped.

The watcher looks once a minute, and many programs run for a few seconds only. So `stopped.sh` writes the most a run of less than a minute took into `/run/walle-memory/most/<program>`, one number per day. `make memory` counts it, for programs in a box within an hour.

What a program takes is counted without the copies of files the kernel keeps beside it. The kernel drops those by itself when room is needed.

## Core's health roles

[infinito-nexus/core](https://github.com/infinito-nexus/core) has nine health roles, `sys-ctl-hlth-*`. They stay on in the box. None of them can be the watcher on the Pi: they are pulled in by the web roles, which the Pi does not have, they run hourly to daily, and they need core's alarm roles.

| Role | Fits | Does not fit |
| --- | --- | --- |
| container | the question: unhealthy or ended with an error | runs hourly, repairs by restarting whole compose projects, without a growing wait |
| disc-space | the measure: percent used as `df` counts it | four times a day, only an alarm |
| btrfs | the method: error counters of `btrfs device stats` | daily, no ext4 |
| journalctl | nothing | alarms on every line with "error", so it cannot name a cause |
| runtime, volumes, csp, msmtp, webserver | nothing | about web applications, volumes and mail |

Taken over: the measure of disc-space, the counters of btrfs and the meaning of unhealthy. No role reads temperature, fan or voltage, and every one of them falls silent together with the Pi.

Core's container role and the watcher can both restart an ill container. Core comes hourly and the watcher waits at least five minutes between two tries, so they do not fight, but one more restart than three is possible.

## Who notices: prometheus, checkmk or a small script

| | prometheus | checkmk | small script |
| --- | --- | --- | --- |
| Role in core | `web-app-prometheus`: 43 files, five containers and a login proxy | `web-app-checkmk`: 50 files, one large container | none |
| Needs on the second machine | Docker, 0.5 to 1.5 GB of memory for the server alone, a domain | Docker, 1 to 2 GB of memory, two processors, only amd64 | Python and systemd, nothing stays in memory |
| Way of the data | fetches from the Pi, so it needs an open way into the home | agent on the Pi | outgoing SSH |
| Tells passphrase, power and network apart | only with rules and probes of our own | only with checks of our own | yes |

The script is the smaller one. When the owner runs prometheus anyway, its blackbox probe can watch the second machine, which nobody watches today except the Pi.

## How a case gets its proof

The second machine asks in this order and stops at the first yes:

1. A sign from the start image within the last eleven minutes: he waits for the passphrase.
2. A goodbye: too hot, switched off or restarted on purpose.
3. No router name in the config: it says that it cannot tell.
4. The router does not answer three pings: network.
5. The router answers and the start image never spoke before: passphrase, power, a hang or his own cable.
6. The router answers and the start image did speak before: power, a hang or his own cable.

What his last sign said about heat and router is added as a fact, not as a proof. A sign with the key of the start image while he runs is a trial and does not count as "spoke before".

The memory is written before a message goes out, so a full disk on the second machine cannot send the same message every minute. It then takes no signs either, and the Pi tells you that. A message that is tried again keeps its number, so Matrix shows it once. Telegram knows no such number: when its answer is lost, the message can come again, so both machines wait about five minutes before they try it again.

## How make why finds the cause

It takes the last silence longer than `[why] silent_minutes`. Of several within ten minutes the last one with a new start counts, because a router often needs longer than he does after a power cut. Then it asks in this order. The first proof wins.

1. The values went on but the router, the home or the way out was gone: he never was off.
2. The values stopped and went on in the same start: only the watcher stood still, unknown.
3. He wrote down a goodbye because of heat.
4. The kernel log ends with "critical temperature reached".
5. He wrote down another goodbye, or the log ends with an orderly shutdown: planned.
6. The power chip reports a reset because of heat or low voltage.
7. The kernel log ends with a panic, an oops or a lockup: crash.
8. The log of that start is empty: unknown.
9. The voltage was too low in the last value or the last word of the log: voltage.
10. The power chip reports a watchdog reset: crash.
11. The log breaks off and the chip reports a cold start: power cut, a pulled plug or a button held for long.
12. Anything else: unknown.

Only the last ten minutes of the log count, back from its last line or from his last values, whichever came later. A log that ended hours before the silence proves nothing.

Only the kernel, systemd itself and `systemd-logind` count as witnesses in the log. Kernel lines can carry names a program chose, so each pattern must match the start of the line and be longer than such a name. So no program can fake a crash. Setup makes the log persistent, because Raspberry Pi OS may keep it in memory only.

## Facts about the Pi 5

Checked in the [official documentation](https://github.com/raspberrypi/documentation) in December 2026:

- The processor slows down step by step from 80 degrees, and more strongly from 85. The limit cannot be raised.
- A Pi that was shut down stays off until its button is pressed or its power is plugged in again.
- The official fan starts at 50 degrees and runs at full speed from 75. The firmware shows the fan only when it turned at the start, so a missing fan counts as one that stands still.
- `vcgencmd get_throttled`: bit 0 is low voltage now, bit 16 low voltage since the start.
- The lamp is green while he runs, red when he is switched off but has power, and dark without power.
- The official supply gives 5.1 V and 5 A, 27 W. Low voltage is reported below 4.63 V.

Not checked on real hardware: that the reset report `/proc/device-tree/chosen/bootloader/rsts` sets bit 12 after a cold start on a Pi 5. The meaning comes from the kernel sources of older models. Without the bit, `make why` answers unknown instead of power cut. Step 9 of [the test on the Pi](../../tests/on-pi/selfcare.md) checks it.

## Tests

`tests/household/selfcare` plays the whole program against a made-up machine: sensor files in a folder and one script, `stand_in.sh`, that answers as `vcgencmd`, `incus`, `docker`, `systemctl`, `curl`, `ssh`, `ping`, `btrfs` and `journalctl`.

`tests/household/selfcare/setup` plays the setup scripts of both machines and of the start image. The paths of the system are moved into a folder, and `_admin.py` answers as `install`, `useradd`, `systemctl`, `update-initramfs` and the other commands of an administrator. It writes down who owns each file and lets single steps fail. So the tests see who may read what, and what is left after a failure in the middle. No real account, timer or start image is touched.

```bash
python3 -m unittest discover -s tests -t . -k selfcare
```

## What one run costs

Measured on 2026-12-22 in a cloud container with an Intel Xeon at 2.1 GHz, with stand-in commands and a value file of seven days. The real `incus` client costs more, and it was not measured on a Pi yet: step 10 of the test on the Pi does that.

| Run | Processor time with all commands | Largest process |
| --- | --- | --- |
| cool | 0.12 seconds | 26 MiB |
| hot, pauses and unloads | 0.18 seconds | 26 MiB |

Nothing stays in memory between two runs. Seven days of values need 1.2 MiB.
