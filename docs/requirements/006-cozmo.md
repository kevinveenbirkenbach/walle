# 006: Cozmo brings the message

## Story

A small toy robot named Cozmo sleeps in a drawer, because its maker closed and its app is old. After this work walle wakes it up: Cozmo rolls to somebody, shows a face, says "Dinner is ready" and drives back to its charger. It never falls off the table, and when guests are there its camera stays off.

As a resident I hear a message where I sit, from something small and friendly, and I do not have to look at a phone.
As the owner I connect the robot once, with one guided command, and I know that a wrong order can neither break it nor spy on anybody.

## Decisions

Every decision below is a **proposal** until the owner accepts this requirement.

### Connection

1. **Proposal: pycozmo, pinned.** The service uses the fork [Kurtisone/pycozmo](https://github.com/Kurtisone/pycozmo) (MIT), pinned by commit and sha256, with every dependency pinned by hash. Nothing else of the old app is used.
2. **Proposal: one service owns the robot.** `walle-cozmo.service` runs in the box, holds the only connection and takes orders over a local socket. It looks for a sleeping robot once a minute, asks without a pause while the WiFi of the robot is joined, and stays quiet while the robot sleeps.
3. **Proposal: the WiFi of the robot is a dead end.** The second adapter gets one fixed address and one route, to the robot. A firewall drops everything on that adapter except the robot's own port, and only for the user of the service. The box keeps its own way to the internet.
4. **Proposal: the password never rests in the clear.** It goes from a hidden prompt into the vault, from the vault into an encrypted systemd credential, and from there straight into the WiFi client. The network name stays in the live inventory, because it names one single robot.

### Safety

5. **Proposal: the limits sit at the last exit.** Every packet to the robot passes one guard. It knows a short list of allowed packets, caps the speed and closes the camera. A skill, a wrong order or a bug above it cannot pass it.
6. **Proposal: no open-ended motion.** The robot only gets short paths with an end: at most 80 mm or 60 degrees at a time, at most 60 mm/s, at most 500 mm or 180 degrees per order. `go-home` may use 4 m and eight full turns in all, in the same short paths. When the link is cut, the last short path ends by itself.
7. **Proposal: backwards only over known ground.** The cliff sensor looks down at the front only. So the robot backs up at most 60 mm, and only over ground it has driven over within the last minute. A turn, a lift or a push makes it forget that ground. The one other way back is the last piece onto the charger, right after the camera has seen it. After the first 80 mm of it the robot must lean on the ramp. If it stands flat, the charger is gone and it stops. The page to drive it may loosen this on the floor, and only there: [013](roles/013-home-page.md#driving-cozmo).
8. **Proposal: the way down from the charger is known ground.** The lip of the charger looks like a cliff to the sensor. While the robot leans on the ramp, it drives without the sensor until it is 80 mm in front of the marker. If the sensor still sees an edge then, the robot stops there. The owner keeps 30 cm free in front of the charger.
9. **Proposal: a low battery goes home by itself.** 3.75 V over 20 seconds counts as low. In quiet hours the robot stays where it is and only says so in `status`. Quiet hours that begin on the way stop it too. Only a docking that has begun is finished, so that the robot does not stand next to its charger with an empty battery. When it fails, no new one begins.
10. **Proposal: `stop` needs no turn.** `stop` and `status` never wait for a running order. A second order gets a clear answer at once and is not kept for later.

### Privacy

11. **Proposal: no state, no camera.** `look` and the search for the charger need `/run/walle/state.json`. If the file is missing or cannot be read, the camera stays off. State `guest`, state `muted` and the file `/run/walle/mute` keep it off too, also in the middle of a stream.
12. **Proposal: without a camera the robot does not dock.** `go-home` then drives to the place in front of the charger if it still knows it, stops, and asks to be put on.
13. **Proposal: a picture lives in memory only.** `look` hands one picture to the caller and forgets it. It only writes into a file, never into a terminal or a pipe, where a chat or a log would keep it.
14. **Proposal: the robot shows that it sees.** While its camera is on, a red light burns on its back and a camera sign is on its face. The guard switches the light together with the camera, so nobody can forget it.

### Faces and voice

15. **Proposal: own faces only.** The animation files of the old app have no free licence. The repository holds no picture of them: every face is drawn by code.
16. **Proposal: his own voice.** `say` asks his text-to-speech gateway and converts the answer in memory to 22 kHz mono. The gateway has one English voice today, so Cozmo speaks English until the core role brings more.

### Table

17. **Proposal: a rim around the table is advice, not a condition.** The robot stops by itself when its cliff sensor reports an edge, and no code counts on a rim. The one sensor can miss an edge the robot comes to at a flat angle. So the guide advises a rim about 1 cm high.

## Out of scope

- Light cubes and following anybody. Looking for a person who agreed to it has a page of its own: [018](system/018-cozmo-finds-people.md).
- A microphone: Cozmo has none. walle hears an answer with his own ears.
- The animations of the old app.

## Approach

```mermaid
flowchart TD
    A["walle runs walle-cozmo say, face, drive"] --> B{"Order running?"}
    B -->|yes| C["Clear answer: busy"]
    B -->|no| D{"Quiet hours, low battery, picked up, edge?"}
    D -->|yes| E["Clear answer: refused, with the reason"]
    D -->|no| F["Order becomes short steps"]
    F --> G["Guard: allowed packets, speed cap, camera gate"]
    G --> H["Cozmo over its own WiFi"]
    H -->|"30 reports a second"| I{"Edge, lifted, tipped, silent?"}
    I -->|yes| J["Stop all motors"]
    I -->|no| F
    K["walle-cozmo stop"] --> J
    L["state.json, mute"] --> G
```

## Acceptance criteria

### Connect

- [x] `make setup-cozmo` leads through the stick, the charger and the password, writes the lines for the inventory, and shows the password nowhere.
- [x] A network name or password of the wrong form is refused before anything is written.
- [ ] The service finds a robot that wakes up, and waits without noise while it sleeps.
- [ ] The box keeps its default route. Over the robot's adapter only the robot answers, on one port.

### Commands

- [ ] `status`, `look`, `say`, `face`, `drive`, `turn`, `go-home` and `stop` each end with exit code 0 or 1 and one plain sentence.
- [ ] `say` plays the gateway's voice as 22 kHz mono.
- [ ] `look` hands over one picture and leaves none on disk or in a log.
- [ ] `go-home` gives up after three failed tries and says where the robot stands.
- [ ] Two orders at once: one runs, the other gets a clear answer.

### Limits

- [ ] An edge, a lifted robot and `stop` end the wheel motion within 200 ms, a robot on its side within half a second. A short jolt, as on the way off the charger, does not count as a fall.
- [ ] A cut connection ends the wheel motion too.
- [ ] Speed, distance per order and turn per order are capped in code.
- [ ] A low battery sends the robot home.
- [ ] In quiet hours there is no sound and no driving. Only a docking that has begun is finished.
- [ ] In state `guest`, in state `muted` and under `/run/walle/mute`, `look` refuses and a running camera stream ends.
- [ ] A light and a sign on the robot show that its camera is on.

### Skill

- [ ] Hermes lists the skill from `inner/skills/care/walle-cozmo-send/`.
- [ ] The skill brings a message, reports when nobody reacted, and never follows a person, watches in secret or drives while somebody holds the robot.

## Tests

| What | Where |
| --- | --- |
| A simulated Cozmo that answers the real protocol: handshake, battery, cliff, lifted, camera, charger | `tests/household/cozmo/service/robot/` |
| Every command against it, through the real socket and the real command line | `tests/household/cozmo/service/test_commands.py` |
| Each limit once, with the time until the wheels stand still | `tests/household/cozmo/service/test_limits.py` |
| Camera and privacy | `tests/household/cozmo/service/test_camera.py` |
| The way home, and three tries at most | `tests/household/cozmo/service/test_home.py` |
| The guided setup in a real terminal, and the lines that reach the box | `tests/household/cozmo/test_setup.py` |
| The firewall, between two real network rooms | `tests/household/cozmo/test_wifi.py` |
| Contact sheet of all faces | `docs/look/cozmo-faces.png` |
| The real robot | `tests/on-pi/cozmo.md` |

What no test here can prove, because it needs the real robot: that the firmware itself ends a path when the link is cut, that the fixed address is accepted, that the way off the charger clears its lip, that the robot leans far enough on the ramp to feel it, and that it counts from new coordinates after a lift. `tests/on-pi/cozmo.md` checks these on the Pi.
