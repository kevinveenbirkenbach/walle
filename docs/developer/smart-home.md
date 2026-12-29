# Smart home, how it is built

The story, the decisions and the acceptance criteria are in [requirement 007](../requirements/007-smart-home.md). The steps for the owner are in the [guide](../household/smart-home.md).

## Who can do what

| Part | Where | What it can do |
|---|---|---|
| skill `walle-home-control` | walle's box, he is root there | call three tools with his own token |
| `walle_home` | Home Assistant, box `home` | read the policy, switch, ask, ring |
| policy, secrets, saved network | `inventory/live/home/` on the control host | the only place where rules change |

- walle's token is no Home Assistant token. Every Home Assistant token, even one of an account without any group, lists all devices over the websocket. So `door.py` opens a port of its own (8092), compares the SHA-256 of the token and hands the request to Home Assistant's own MCP server. Login, webhooks and the websocket are not on that port.
- The door holds at most 8 connections and answers 2 requests per second, 60 at once. More gets 429 or is cut off, so walle cannot keep Home Assistant from ringing.
- A device on `never` and a device that does not exist get the same answer. Groups, templates and other helpers are never shown, because they could switch a device on `never`. When the entities of a device change, its line in the policy still holds, or the device is `never` until the owner looks at it.
- The floor in `things.py` and `policy.py` cannot be raised by the policy file: locks, alarm panels, thermostats, water heaters and everything that sounds hot or like a door, a gate, a lock or an alarm. What is plugged in, the owner's name and the maker's name count; for doors, gates, locks and alarms the room and the name in Home Assistant count too. The words are English and German. `rule_for` in `policy.py` decides it for walle and for the wizard, so both always say the same.
- The question for a device on ask is written by Home Assistant. A yes counts only as a Matrix reply to the event of exactly this question. A plain message in a thread names an event too, for old programs, and carries `is_falling_back`; it is no reply. walle gets a number, with which he can ask how it went. After a no and after a question without an answer the device rests for 10 minutes.
- walle reads the same room. So a device on `never` is not named there; the message sends the resident to Home Assistant. A real alarm of such a sensor tells the danger and the room, because people have to find it. A door or a valve that cannot be switched is hidden with everything it measures; `watched` in `things.py` holds only the ids of these sensors, so that the guard can tell when they are silent for a day. As long as there was no good policy file since the start, nobody knows what is on `never`, so no device is named there at all.
- `switch` in `things.py` says "done" only after a report that came later than the order. `last_reported` counts, because `last_changed` and `last_updated` stand still when a device repeats its state. `update_entity` asks the device again, but Home Assistant then writes the state once more even when nothing answered, so this one report is left out unless the state is a new one. A device that Home Assistant polls gets such a write already within the order, so only a new state counts for it; when it shows the wanted state before the order, walle says that he does not know. A device with `assumed_state` is never "done".
- What walle's requests write into the log of Home Assistant is cut to 500 characters and 30 lines per hour. The MCP library logs a wrong request as a whole, many times its size, and would fill the disk.
- What could not be sent waits in the outbox and survives a restart. Questions lose their place after 5 minutes, alarms do not. `KEEP` in `chat.py` leaves room for 500 lines, so that an alarm is not pushed out by small messages while the chat server is away. What that means for the people in the house stands in [What stays, and for how long](../guide/your-data.md).
- `guard.py` does not need the policy, the chat or the MCP server. A broken policy closes the door for walle and leaves smoke, gas and water running. Home Assistant itself then shows the names it knows.
- In an alarm `guard.py` first remembers the sensor and rings. Only then it looks for the name and writes. When no name can be found, the message goes out without one.
- A stick or a hub is a config entry of Home Assistant, because that is what all its entities share. It counts as gone when every entity of it is unavailable or unknown and at least two devices with a detector or a siren hang on it. While it is gone the clocks for deaf and mute devices on it stand still, and they start again when it is back; the day of a silent one is only longer by that time. `ask.Sticks` keeps these clocks. A device that was already gone before the stick keeps its clock, so nothing that comes and goes on the same stick can hide it. The ten minutes of the stick count from the check that found it gone, not from a state of Home Assistant, so a clock that is set changes nothing. The message does not name a hub, because walle reads it.
- `standby` in the policy is the power in watts that a device draws at rest. `ask.py` compares it with the highest power that the same device measures: before it asks, and again after the yes, because the device may have been switched on in between. More than that is refused. No number, no readable power or several switches on one device mean that nobody knows, and then the resident decides. A low power never replaces the yes, because Home Assistant does not know how old it is.
- `guard: must be on` in the policy makes `rules.Sockets` watch the switch of that device. Missing, unreachable and `assumed_state` count as not on, because nobody can know. The message goes out once and once more when the device has been on for 5 minutes, so one that comes and goes every minute brings no flood; `told` is stored, so a restart neither repeats the first nor loses the second. The state of a socket on `never` is told with its room and without its name, because people have to find it.
- Home Assistant cannot see a power cut. So `rules.Sockets` notes when a switch or a lamp was out of reach and came back; every one counts as just back when `walle_home` starts. One on `never` that is on within 5 minutes after that is told once. Zigbee needs these minutes: after a start it shows what it knew last and asks the device later. Only 10 minutes of "off" end it, so neither a second cut nor a restart nor a loose contact repeats the message. A device that ran and was away for less than a minute did not come back from a power cut. One with `guard: must be on` is left out, because it has to run.
- A device that Home Assistant describes in a way we cannot read is on `never`. The other devices stay watched, and the log says once which one it is.
- Addresses in the home network that Home Assistant may reach stand in `inventory/live/home/lan.yml`, not in `access.yml`, because they say something about the flat. `make deploy-home` puts them into `lan_egress` of the box.

## Memory

Measured in an Incus container on x86-64 with Home Assistant 2026.7, not on the Pi:

| What | MiB |
|---|---|
| Home Assistant after the start | 289 |
| with ZHA, the MCP server and `walle_home` | 426 |
| Docker in the box | 148 |
| the whole box, highest value, file cache included | 713 |

Core's web server in the box is not in these numbers; core reserves 1 GB for it and 1 GB for Home Assistant.

How the 8 GB are shared between the boxes, the programs of the Pi and the Pi itself stands in one table, [memory/table.tsv](../../scripts/household/selfcare/walle_selfcare/memory/table.tsv); [selfcare](selfcare.md) explains it.

A limit is no reservation: the boxes take only what they use. But walle's local model server alone may take 4 GiB by its own setting, more than his whole box. So with a smart home give it less, or leave local models off. `make deploy-home` refuses a split that leaves the Pi less than `HOME_PI_RESERVE_MB`. `make home-memory` prints the real numbers of the Pi.

## The change in core

walle's box reaches nothing on the Pi and no other box, and that stays. The smallest opening is one Incus `proxy` device in his box that listens inside of it:

```yaml
- listen: tcp:127.0.0.1:8123
  connect: tcp:127.0.0.1:18123
  bind: instance
```

Core renders `devices.proxy` always with the port on the host. It needs one optional key, `bind: host` or `bind: instance`, in `roles/svc-virt-incus/filter_plugins/incus_proxy.py`. To keep it narrow, core refuses `bind: instance` unless `connect` is the loopback end of another box's proxy. The tested patch is in the pull request of this requirement.

The way of a request: port 8123 on walle's own loopback, port 18123 on the loopback of the Pi, port 8092 on the loopback of `home`, `door.py`.

Until core has it, the alarms, the lamps by hand and Home Assistant itself work; walle does not reach them. Afterwards:

1. Add the entry above with a `reason` to `network.proxies` in `access.yml`.
2. Add it without the reason to `devices.proxy` of walle's box in `inventory/live/host_vars/<Pi>.yml`.
3. Run `make deploy-home`. It ends with "walle reaches his home".

Do not add it earlier: today core ignores `bind` and would open the port on the Pi instead.

## What the deploy adds to core's Home Assistant

Core's role has no setting for a device or a second port. `scripts/household/home/remote/install.sh` writes `compose.override.yml` next to core's file, which core's compose wrapper reads: the devices of the box without its terminals and its Incus socket, the USB serial classes 188 and 166, and port 8092 on the loopback.

Traps, all found by running it:

- `/dev` is mounted with `rslave`. Without it a stick that was pulled out and plugged in again shows up in the container as an empty file.
- There is no udev in the box. `walle-zigbee.path` watches `/dev` and points `/dev/zigbee` to the stick with the right serial number.
- `incus exec ... | grep -q` hangs, because Incus does not notice that grep left.
- ZHA answers with an error when a dead stick still counts as alive. The restore reloads it first.
- Before its first setup is finished, Home Assistant forms a new Zigbee network without asking for the saved one. The wizard stops then.
- A stick with a saved network must count on from the old one, or the devices drop its messages. The saved copy gets 200 000 for every day since it was made; one socket that measures power is asked some 5 000 times a day.
- An access token of Home Assistant ends after 30 minutes, and pairing takes longer. `bridge.py` renews it.

## Tests

- `python -m unittest discover -s tests -t .` runs without Docker. The pairing events in `tests/household/home/recorded/` come from a real Home Assistant with an emulated radio. The USB names are the ones Home Assistant ships in its manifests; they were not read from a stick.
- `make test-home HOME_LIVE_IMAGE=<image core pins>` starts a real Home Assistant with virtual devices, a Matrix server for tests and an emulated Zigbee radio. It takes about 45 minutes, and most of it is `test_evening.py`, which waits for the real minutes of one bad evening. GitHub runs it on each change below `scripts/household/home` and `tests/household/home`.
- `tests/household/home/live/inside/` runs within that image and moves the clock, so ten minutes of quiet or a day of silence take no time.
- [tests/on-pi/smart-home.md](../../tests/on-pi/smart-home.md) is the test on the real Pi.
