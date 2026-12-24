# Cozmo

How walle drives the toy robot Cozmo. The reasons are in [requirement 006](../../../docs/requirements/006-cozmo.md), the guide for the owner is [Wake up Cozmo](../../../docs/household/cozmo.md).

## Pieces

| Piece | Where | What it does |
| --- | --- | --- |
| Command `walle-cozmo` | `scripts/agent/cozmo/walle_cozmo/__main__.py` | sends one order over `/run/walle-cozmo/orders.sock` and prints one sentence; only root and the group `hermes` reach that folder |
| Service `walle-cozmo` | `service.py`, `orders.py` | owns the connection, finds the robot when it wakes, runs one order at a time |
| Guard | `body/guard.py` | the last exit: every packet passes it, and it holds the limits |
| Limits | `body/limits.py` | every number: speed, distance, turn, battery |
| Way home | `body/home.py`, with the charger search of pycozmo | three tries, then it says where the robot stands |
| WiFi `walle-cozmo-wifi` | `scripts/agent/cozmo/box/wifi.sh`, `box/fence.nft` | joins the WiFi of the robot and fences it off |
| Setup | `scripts/household/cozmo/`, `make setup-cozmo` | asks the owner, writes the inventory; the name of the WiFi stick holds its hardware address, so it stands nowhere else |
| Install | `scripts/deploy/cozmo.sh`, `scripts/agent/cozmo/box/install.sh`, `make deploy-cozmo` | brings everything into the box |
| Remove | `scripts/agent/cozmo/box/remove.sh`, `make remove-cozmo` | takes everything out of the box again |
| Skill | `inner/skills/care/walle-cozmo-send/SKILL.md` | tells walle when and how |

## How the wheels stop

The robot never gets an open-ended order to turn its wheels. It gets paths of at most 80 mm or 60 degrees, each with its own end.

- **Edge, lifted, tipped over:** the robot reports about 30 times a second. The first report of an edge or a lift, and the second one of a robot on its side, makes the guard send `StopAllMotors`, before anything else runs.
- **Stop:** `walle-cozmo stop` goes past the running order, straight to the guard.
- **Cut connection:** nobody can send a stop then. The last short path ends by itself, after 80 mm at most, also on the way onto the charger. After 0.6 seconds without a report the order ends with an error.
- **Lost packet:** a packet without an answer goes out again after 60 ms, so one lost stop costs little time.
- **Backwards:** the cliff sensor looks down at the front only. The robot backs up at most 60 mm, over ground it has driven over within the last minute. A turn, a lift or a push makes it forget that ground, and a push on the way back stops it.
- **Off the charger:** it drives without the sensor only while it stands on the contacts, or leans on the ramp of a charger it knows. A push on flat ground makes it forget where the charger is.
- **Onto the charger:** `body/backing.py` cuts the last piece into short paths. After the first one the robot must lean on the ramp. If it stands flat, somebody took the charger away and it stops.
- **After a lift:** the robot starts a new frame of coordinates. No order runs before the first report in that frame.

Quiet hours stop the wheels too, and so does a clock that no time server has set since the service started. The guard makes one exception: a docking that has begun is finished. It is the turn in front of the charger and the way back onto it. When it fails, no new one begins before the morning.

`go-home` has its own budget, 4 m and eight full turns in all, in the same short paths.

Three things it cannot see, so the owner has to know them:

- **An edge beside it.** The sensor sits in the middle of the front. A robot that comes to an edge at less than about 30 degrees can have one track over it before the sensor sees it, or swing its back over it in the next turn. In 133 ways home on a table without a rim the simulated robot fell three times, each time like this. That is why the guide advises a rim. The drive does not count on one: the tests run on a table without it.
- **Tracks that slip.** Against a mug the robot counts a way it never went, and takes the ground behind it for known. With its back to an edge, 60 mm are enough to fall.
- **An edge right behind the ramp of its charger.** It drives off the ramp without the sensor. That is why the charger needs 30 cm of free table in front of it.

The guard also stops a program error: a packet that is not on its short list is dropped, and a path that is too long stops the robot.

## What the fence does

`fence.nft` loads before the adapter gets an address, and it stays when the service stops. When somebody clears the firewall of the box, `wifi.sh` loads it again within about a second.

- Over the adapter only UDP to `172.31.1.1:5551` leaves the box, and only from the user `walle-cozmo`. Only answers to that come in. Nothing is forwarded. A packet from another interface that carries the address of the robot is dropped.
- The user `walle-cozmo` reaches the robot and the box itself, for the speech gateway, and nothing else.
- The adapter gets one fixed address and one route, to the robot. There is no DHCP client on it, so it cannot bring a default route or a name server.

walle is root in his own box. The fence and the guard protect against mistakes and against the robot's side. They do not hold a root user who wants to remove them.

## When there is no connection

`wifi.sh` looks after the stick every five seconds. It gives back a lost address, switches the link on again and writes one word into `/run/walle-cozmo-wifi/state`. The service turns that word into its answer (`stick.py`), so nobody lifts a robot that is awake.

| Word | What it means |
| --- | --- |
| `absent` | no stick is plugged in |
| `listening` | the client has just started |
| `deaf` | for a minute the stick has heard no network, not even one of a neighbour |
| `asleep` | it hears other networks, but not the one of Cozmo |
| `refused` | it hears Cozmo, but is not joined |
| `joined` | it is joined |

A small stick can fall asleep after it lost its connection. Then it hears nothing, although every program says that it works. `wifi.sh` keeps its power saving off, and switches a deaf stick off and on until it hears again. When that does not help, somebody has to plug it in anew.

It refuses to start next to another WiFi or DHCP client on the same stick: two clients end each other's connection.

## Secrets

| Secret | Rests in | Reaches |
| --- | --- | --- |
| WiFi password of the robot | the vault, `WALLE_COZMO.wifi_password` in the host_vars of the box | `/etc/systemd/system/walle-cozmo-wifi.service.d/wifi-key.conf`, encrypted with the key of the box |
| Key of the speech gateway | the vault, `litellm_api_key` of `web-app-hermes` | `/etc/systemd/system/walle-cozmo.service.d/speech-key.conf`, encrypted the same way |

`make deploy-cozmo` sends both over stdin. systemd opens them for the two services in memory. They stand in the unit files themselves (`SetCredentialEncrypted=`), because the image of the box switches `LoadCredential=` off for every service. The WiFi client reads its settings from a pipe.

## Shared state

The service reads `/run/walle/state.json` and `/run/walle/mute` and never writes them. The states `guest` and `muted`, the file `mute`, an unknown state and a missing file keep the camera off. It looks every 50 ms while the camera is on.

## The library

pycozmo comes from the fork [Kurtisone/pycozmo](https://github.com/Kurtisone/pycozmo) (MIT), pinned by commit and sha256 in `scripts/agent/cozmo/requirements/`. The Python packages are pinned for Python 3.13 on arm64 and amd64, the one Debian 13 ships. pip takes that list as it is (`--no-deps`): pycozmo asks for a Pillow below 13, and those versions have known weaknesses. When you change a pin, run the tests with it.

- walle uses its protocol, its image and sound coding and its search for the charger. It loads no animation of the old app: `pycozmo_resources.py`, which downloads them, is never called.
- The package brings pictures of the markers on the light cubes, with a copyright line of the old maker. walle neither uses nor copies them.
- To move to a newer commit, read the difference first. Then change the commit and the hash in `run.txt` and run the tests.

## Tests

```bash
python3 -m venv /tmp/walle-tests
/tmp/walle-tests/bin/pip install --require-hashes -r scripts/agent/cozmo/requirements/build.txt
/tmp/walle-tests/bin/pip install --require-hashes --no-deps --no-build-isolation -r scripts/agent/cozmo/requirements/run.txt
/tmp/walle-tests/bin/pip install ruamel.yaml PyYAML ansible-core
/tmp/walle-tests/bin/python -m unittest discover -s tests -t .
```

`tests/household/cozmo/service/robot/` holds a simulated Cozmo. It answers the real protocol over UDP: handshake, reports, battery, cliff, lifted, camera, screen, sound and paths. It stands on a table with edges and a charger, and its camera draws what it would see. Without pycozmo these tests are skipped and say so. The test of the fence needs root, `ip` and `nft`.

After a change of a face draw the contact sheet again and look at it:

```bash
/tmp/walle-tests/bin/python -m tests.household.cozmo.service.sheet
```

![Every face of Cozmo at 128x64](../../../docs/look/cozmo-faces.png)
