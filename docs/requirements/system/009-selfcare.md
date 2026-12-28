# 009 - Selfcare

One night walle's small computer went silent, and nobody could say whether it was the heat, the power or the network. After this work he feels the heat early, puts heavy work down and says "I am hot, I take a rest". If he does fall silent, the owner's phone says within minutes what happened and which step comes next.

## User Story

As the owner of walle, I want him to look after his own computer and somebody else to notice when he falls silent, so that I know what happened and what to do without standing in front of him.

## Decisions (proposal 2026-12-22, open until the owner confirms them)

1. **Place**: the watcher runs on the Pi, not in the box. walle is root in his box only, and the box reaches nothing on the Pi. The watcher reaches into the box with `incus exec`; nothing reaches out.
2. **Form**: one Python program without any package outside the standard library, started by systemd timers. Rejected: a service that runs all day, because a run of a second per minute leaves nothing in memory.
3. **Config**: one TOML file per machine, kept next to the live inventory and never committed. A missing or unknown key ends with an error that names it. Rejected: new keys in `config.env`, because every key there is required and all other make targets would stop until the owner adds them.
4. **Memory of seven days**: one SQLite file with a full sync on every commit. It is one file, it survives a power cut in the middle of a write, and it needs no code of our own for that. Rejected: a CSV file, because half a line after a crash needs repair code.
5. **Warn first**: `act = false` for the first two weeks. He then only writes messages and shows `hot` in his box. He pauses, unloads, restarts and switches off nothing. The owner sets `act = true` and runs `make setup-selfcare` again.
6. **Three steps**: warm from 70 degrees, hot from 78, too hot from 84 for two minutes. They end below 65, 73 and 80. The gap keeps a value that jumps around a limit from causing ten actions. The two minutes count only while he feels them: a minute without a reading starts them again. As long as he is warm, local AI models are put away in every run, because somebody may load one again.
7. **Shutdown last**: a Pi 5 that was switched off stays off until somebody presses its button, and after every start a human types the disk passphrase. The message of step 3 names both.
8. **Smart home and backups**: a container on the `never` list cannot stand on the `pause` list; the program refuses such a config. While a backup or a deploy of the box runs, he pauses and restarts nothing, and he wakes what he had paused. When he cannot tell whether a backup runs, he behaves as if one does.
9. **Messages**: the Pi writes to the owner directly, over Matrix or Telegram, with an account of its own. His box knows the token of walle's account, so an alarm must not depend on it. The second machine writes only when the Pi is silent. Rejected: sending everything through the second machine, because then a dead second machine also silences the heat warning.
10. **Same thing, same hour**: a message has a topic. A topic is told once when it starts, again only after it was over, and never twice within one hour. Two silences with different causes are two things. A shutdown is told every time, because after a new start it is a new one. When the Pi told it, the second machine repeats it only after an hour. All ill containers are one topic: the box chooses their names, so it could otherwise write as often as it wants.
11. **Sign of life**: every five minutes the Pi opens an SSH connection to the second machine, with a key that may do nothing but leave a sign. No port is opened at home. A small script on the second machine keeps the last sign and writes after 15 silent minutes. Two accounts share that work: one takes the signs, the other one judges them, and only the second one can read the token. Rejected: prometheus and checkmk of core, see [the comparison](../../developer/selfcare.md#who-notices-prometheus-checkmk-or-a-small-script).
12. **Three cases**: the second machine only names a case it has a proof for. A sign from the boot stage proves that he waits for the passphrase. A home router that answers while he does not proves that it is him and not the network. Then he has no power, he hangs, or his own cable or Wi-Fi is gone, and the colour of his lamp tells which. As long as the sign from the boot stage never came, he may also wait for the passphrase: the message says so and starts with `make unlock`. A router that is silent as well proves that the home network is gone. Without a proof it says so and tells how to find out.
13. **Sign from the boot stage**: optional, with a make target of its own, because it changes the start of an encrypted machine. Its key lies on the unencrypted part of the disk, so it may only say "I wait for the passphrase". The files of today's start are kept until the new ones are checked, and they come back when a step fails.
14. **Protection first**: a full or broken disk must not switch off the heat protection. When the value file takes nothing, the watcher goes on with a spare file in memory and says so. When the value file was damaged and he may act, the paused containers of the list count as his, so he wakes them. On a new installation they do not, because there somebody else paused them. A box that answers slowly gets one minute per run and twenty seconds before a shutdown.
15. **Why**: `make why` names a cause only with a proof from the values, the system log or the reset report of the chip. In every other case it answers "unknown". It counts in uptime, because a Pi without a clock battery starts with an old time.
16. **Router at home**: with one way to the internet he asks the router of that way. With a second one, such as a mobile stick, that could be the wrong router, so the owner must then write down the address of the one at home.
17. **Setup without a gap**: a new version is built beside the old one, checked, and put in its place by rename. When a step fails, the old version comes back with its timers.

## Approach

```mermaid
flowchart TD
    subgraph P["🩺 On the Pi, every minute"]
        S["🌡️ Read temperature, fan, voltage,<br>memory, disk, containers, router"] --> D["💾 Keep the values for seven days"]
        D --> H{"🔥 How hot?"}
        H -- "below 65" --> OK["🙂 Go on, wake what was paused"]
        H -- "from 70" --> W["😮‍💨 Warm: start nothing new,<br>unload local models, show hot"]
        H -- "from 78" --> R["😴 Hot: pause the containers of the list"]
        H -- "from 84 for 2 minutes" --> X["🛑 Too hot: message, save, shut down"]
        D --> C{"🧩 Container ill?"}
        C -- "yes" --> CR["🔁 Restart, wait longer each time"]
        CR -- "ill after three tries" --> M
        W --> M["📱 One short message to the owner"]
        X --> M
    end
    subgraph L["👀 On the second machine, every minute"]
        G{"⏱️ Silent for 15 minutes?"}
        G -- "sign from the boot stage" --> A1["🔑 He waits for the passphrase:<br>make unlock"]
        G -- "router answers" --> A2["🔌 No power, he hangs or his cable is loose:<br>look at the colour of his lamp"]
        G -- "router is silent too" --> A3["📡 The home network is gone:<br>restart the router"]
    end
    D -- "💓 sign of life every 5 minutes,<br>outgoing only" --> G
    A1 --> B["📱 One message, and one when he is back"]
    A2 --> B
    A3 --> B
    D --> Y["🕵️ make why: five plain sentences"]
    X --> Y
```

## Acceptance Criteria

A tick means: proven with stand-in sensors and commands, or on containers. Nothing was tried on the real Pi yet, so what only the Pi can prove stays open.

### Watcher

- [x] `make setup-selfcare` installs the program and its timers on the Pi and ends with an error that names the missing file, key or tool (`FirstTime` and `SomethingIsMissing` in `tests/household/selfcare/setup/test_pi.py`).
- [x] A setup that fails in the middle leaves the old version running, on the Pi and on the second machine.
- [x] A warm day with stand-in sensors goes up and down through all three steps and leaves nothing paused.
- [x] A temperature that jumps around a limit causes one action and one message.
- [x] With `act = false` no container is paused, restarted or unloaded and no shutdown happens.
- [x] A full or broken disk and a box that hangs keep neither the messages nor the shutdown.
- [x] A container on the `never` list is never paused, and nothing is paused while a backup runs.
- [x] A watcher killed in the middle of a step leaves nothing paused forever: the next run goes on.
- [x] An ill container is restarted three times with growing waits, then one message follows.
- [x] No topic is told twice within one hour.
- [x] What another service writes into the shared state in the same moment stays, and the mute file alone keeps him quiet in the room.
- [x] A local AI model that comes back while he is warm is put away again.
- [x] The value file holds seven days and stays readable after a kill in the middle of a write.

### Sign of life

- [x] After 15 silent minutes the owner gets exactly one message, and exactly one when he is back.
- [x] The message tells passphrase, power and network apart and names the next step.
- [x] The keys of the Pi can do nothing on the second machine but leave a sign.
- [x] The account that takes the signs cannot read the token.
- [x] A router that does not carry him leads to "I am fine, the router is not" over a way that still works, also when that way is a mobile stick.
- [x] A failed setup of the sign from the boot stage leaves every start image as it was.

### Why

- [x] `make why` names heat, voltage, power cut, crash, planned restart and network from recorded data, in five sentences.
- [x] `make why` answers unknown for a log that says nothing, or that ended long before the silence.

### Skill

- [x] `inner/skills/care/walle-health-check/SKILL.md` is found by the skill scan of Hermes.
- [x] Its script gives real values and refuses values that are missing or old.

### Tests

- [x] **Unit**: heat steps, topics, restarts, why and the judgement of the second machine, in `tests/household/selfcare/`.
- [x] **Integration**: the whole program against stand-in sensor files and stand-in commands, including a kill in the middle of a step. The three setup scripts run with a made-up administrator, including failures in the middle.
- [ ] **E2E**: [tests/on-pi/selfcare.md](../../../tests/on-pi/selfcare.md), run by hand on the real Pi.
