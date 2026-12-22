# Selfcare

The owner's page is [guide/selfcare.md](../guide/selfcare.md), the requirement is [009](../requirements/009-selfcare.md). This page explains how it is built and why.

## Parts

| Where | What | Runs |
| --- | --- | --- |
| Pi | `walle-watch.timer`: read, keep, act, warn | every minute |
| Pi | `walle-sign.timer`: sign of life over SSH | every five minutes |
| Pi | `walle-goodbye.service`: writes down an orderly end | at every shutdown |
| Second machine | `walle-lookout` account: two keys, each may only leave its own sign | when the Pi calls |
| Second machine | `walle-judge.timer`: decides whether the owner gets a message | every minute |
| Start image of the Pi | optional: "I wait for the passphrase" | before the disk is open |

All of it is one Python package without foreign libraries, `scripts/selfcare/walle_selfcare`. The Pi and the second machine get the same package and different tasks. `python3 -m walle_selfcare --help` lists the tasks; every argument is required.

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

## Rules that keep it safe

- **The box is not trusted.** The watcher reads container names from it and checks each against a pattern. No text from the box reaches a shell, a message or a file name on the Pi.
- **Write first, then act.** Before a container is paused, its name goes into the value file. Every run compares that list with what Docker says, so a run that was killed is finished by the next one. After a lost value file, paused containers of the `pause` list count as his.
- **Pause is a list of permission.** Only containers on `pause` are ever paused. A name on both `pause` and `never` is an error.
- **Backups win.** While a service that matches `[backup] units`, on the Pi or in the box, or a container that matches `[backup] containers` runs, nothing is paused or restarted, and what rests is woken. An unanswered question counts as "a backup runs". Only the shutdown does not wait: at 84 degrees it is the smaller harm, and systemd stops the backup in order.
- **Uptime, not clock.** A Pi without a clock battery starts with an old time. Waiting times count in uptime, and `make why` corrects the times of each start by its last known one.
- **Secrets.** The token sits in a file of root on the Pi and in a file only `walle-lookout` may read on the second machine. It reaches `curl` on standard input, never on a command line.

## State in the box

Every minute the watcher writes two files into `/run/walle`, each replaced by rename.

`state.json` is shared with other services:

```json
{"state": "idle|listening|thinking|speaking|muted|guest|hot", "since": "2026-01-31T12:00:00Z", "by": "selfcare"}
```

- `muted` and `guest` win: the watcher leaves them alone and shows `hot` in the minute after they end.
- It takes back only a `hot` it wrote itself, and leaves `idle` behind.
- There is no lock. A service that writes `muted` within the same few milliseconds can lose, so whoever sets `muted` reads the file again after writing.

`selfcare.json` holds the last values for the skill: `at`, `step`, `temperature`, `fan`, `low_voltage`, `memory_free`, `disk_used`, `disk_errors`, `ill`, `resting`, `network`, `acts`. A sensor that said nothing is `null`. Whoever reads it must refuse values older than three minutes.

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
3. His last sign already said that the router was gone: network.
4. No router name in the config: it says that it cannot tell.
5. The router does not answer three pings: network.
6. The router answers and the start image never spoke before: passphrase, power or a hang.
7. The router answers and the start image did speak before: power or a hang.

## How make why finds the cause

It takes the last silence longer than `[why] silent_minutes` and asks in this order. The first proof wins.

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
11. The log breaks off and the chip reports a cold start: power cut or a pulled plug.
12. Anything else: unknown.

Only the kernel, systemd itself and `systemd-logind` count as witnesses in the log, so no program can fake a crash. Setup makes the log persistent, because Raspberry Pi OS may keep it in memory only.

## Facts about the Pi 5

Checked in the [official documentation](https://github.com/raspberrypi/documentation) in December 2026:

- The processor slows down step by step from 80 degrees, and more strongly from 85. The limit cannot be raised.
- A Pi that was shut down stays off until its button is pressed or its power is plugged in again.
- The official fan starts at 50 degrees and runs at full speed from 75. The firmware shows the fan only when it turned at the start, so a missing fan counts as one that stands still.
- `vcgencmd get_throttled`: bit 0 is low voltage now, bit 16 low voltage since the start.
- The official supply gives 5.1 V and 5 A, 27 W. Low voltage is reported below 4.63 V.

Not checked on real hardware: that the reset report `/proc/device-tree/chosen/bootloader/rsts` sets bit 12 after a cold start on a Pi 5. The meaning comes from the kernel sources of older models. Without the bit, `make why` answers unknown instead of power cut. Step 9 of [the test on the Pi](../../tests/on-pi/selfcare.md) checks it.

## Tests

`tests/selfcare` plays the whole program against a made-up machine: sensor files in a folder and one script, `stand_in.sh`, that answers as `vcgencmd`, `incus`, `docker`, `systemctl`, `curl`, `ssh`, `ping`, `btrfs` and `journalctl`.

```bash
python3 -m unittest discover -s tests -t . -k selfcare
```

## What one run costs

Measured on 2026-12-22 in a cloud container with an Intel Xeon at 2.1 GHz, with stand-in commands and a value file of seven days. The real `incus` client costs more, and it was not measured on a Pi yet: step 10 of the test on the Pi does that.

| Run | Processor time with all commands | Largest process |
| --- | --- | --- |
| cool | 0.12 seconds | 26 MiB |
| hot, pauses and unloads | 0.19 seconds | 26 MiB |

Nothing stays in memory between two runs. Seven days of values need 1.2 MiB.
