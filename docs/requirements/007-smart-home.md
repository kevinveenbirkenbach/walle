# 007 - Smart home

Lamps, sockets and sensors of different makers lie in a drawer or need one app each, and a smoke detector beeps in an empty flat. After this work somebody says "walle, kitchen light off" and it happens. When smoke or water is found everybody hears it, even when walle himself is broken and the internet is gone.

## User Story

As a resident, I want to tell walle in plain words what a lamp or socket should do and to hear every alarm in the flat, so that I need no maker's app and no working walle to be safe.

## Decisions (all proposals, open until the operator confirms them)

1. **A second box named `home`.** Core's Home Assistant runs in its own Incus container next to walle's box. Rejected: Home Assistant in walle's box, because walle is root there and could switch off the rules that protect the flat. Rejected: Home Assistant on the Pi, because the Pi runs no applications.
2. **The Zigbee stick belongs to `home`.** `devices.hotplug` passes it by its USB id, so it keeps working when the kernel gives it another number. walle's box never gets it.
3. **Memory: 5 GiB for walle, 2 GiB for `home`, the rest for the Pi.** Today walle's box may take 6 GiB, and 6 + 2 does not fit into 8 GB. `make deploy-home` refuses a split that does not fit. The numbers are in [smart-home.md](../developer/smart-home.md#memory). Since [requirement 021](system/021-memory-limits.md) walle's box gets 3840 MiB, so that the Pi itself and the voice fit too.
4. **One port between the boxes.** walle's box gets one Incus `proxy` device with `bind: instance`: a port on his own loopback that ends at Home Assistant and nowhere else. Port isolation and the firewall stay as they are. This needs one small change in core, see [smart-home.md](../developer/smart-home.md#the-change-in-core).
5. **walle gets no Home Assistant account.** Every Home Assistant token, even one of an account without any right, lists all devices of the flat over the websocket. walle gets a token of his own. It opens one address on a port of its own, and Home Assistant's own MCP server answers there with what the policy exposes.
6. **One policy file sorts every device: `alone`, `ask`, `never`.** It lies in the live inventory, because names of rooms and devices are private. Home Assistant reads it, walle cannot.
7. **A floor below the policy.** Door locks, alarm systems, thermostats and water heaters are `never`, whatever the file says. So is everything named as hot, as a door, a gate, a lock or an alarm, because a door opener on a relay looks like a socket. The owner's name and the maker's name count, and for doors, gates, locks and alarms the name in Home Assistant, too. A socket is `ask` until the owner says what is plugged in and whether it gets hot.
8. **The yes comes from a resident, not from walle.** Home Assistant itself asks in a Matrix room, with its own account and its own words, and counts only a reply of a listed resident to exactly this message. A plain message in a thread below it is no reply. A number to type would not do: walle reads the same room and could put it under another question.
9. **Alarms need a siren that Home Assistant can switch.** A Zigbee siren sounds without internet, without walle and without the home network. A speaker in the home network needs all three to be reachable, so it is not the first choice.
10. **Three stages, switched on by the owner in this order:** watching and alarms, then lamps, then sockets.
11. **The power of a projector goes only after a yes.** Its fan has to cool the lamp down, and Home Assistant cannot see the fan. So a socket that is called projector or Beamer, or that has one plugged in, may be switched on by its rule, but switching it off always asks a resident, and the wizard does not try it out.

Proposed by an agent on 24 December 2026, after a try in an invented flat. Nobody has decided them yet:

12. **"Done" needs a word of the device.** Only a report that came after the order counts, also when it repeats the old state. Without one walle says that he does not know. Rejected: the state that Home Assistant shows, because it can be hours old.
13. **`guard: must be on` in the policy file.** It is for a socket that must never lose its power, like the one of a freezer. When it is off or cannot be reached for 5 minutes, one message comes, and one more when it has been on again for 5 minutes, at night too. The guard switches nothing.
14. **A device on `never` that comes back switched on is told once.** Home Assistant cannot see a power cut. So the guard takes every device on `never` that was out of reach and is on within 5 minutes after it came back. It tells it again only after the device was off for 10 minutes. A device that must be on is left out. walle still switches nothing.
15. **`standby` in the policy file: the watts that a device draws when it is off.** Above it walle refuses to cut the socket of a projector or a printer, also after a yes. A resident is still asked each time (decision 11), and without a power reading or without this number the question is all there is. Every other socket with this number is asked about as well before its power goes.
16. **One message for a lost stick.** When nothing answers any more over a stick or hub with a detector and at least one more detector or siren, one message tells how many are deaf. A single detector is told as before.

## Approach

```mermaid
flowchart TD
    subgraph S["🧰 1 · Setup by the owner: make setup-home"]
        S1["🔌 Plug in the stick"] --> S2{"🔎 Known stick?"}
        S2 -- "❔ no" --> S3["🙋 Ask, change nothing alone"]
        S2 -- "✅ yes" --> S4["📝 Lines for the inventory"]
        S3 -- "✅ it is one" --> S4
        S4 --> S5["🔘 Pair one device, name it, try it"]
        S5 -- "➕ next" --> S5
        S5 --> S6["💾 Save the Zigbee network"]
    end
    S5 -- "📄 policy file" --> P
    subgraph H["🏠 2 · Box home, Home Assistant"]
        P{"📋 Rule of the device?"}
        G["🚨 Smoke, water, fridge,<br>battery, silence"] -- "first" --> N["📢 Siren in the flat"]
        G -- "second" --> M["💬 Message"]
        D["💡 Switch, read the state back"]
        P -- "🟢 alone" --> D
        P -- "🟡 ask" --> Q["❓ Question in the chat"]
        P -- "🔴 never" --> X["🚫 No such device"]
        Q -- "👍 yes of a resident" --> D
        Q -- "👎 no, or five minutes" --> Z["✋ Nothing switched"]
    end
    subgraph W["🤖 3 · walle's box"]
        W1["🗣️ Kitchen light off"] --> W2["🔧 Skill smart-home"]
        W2 -- "🔑 own token, one port" --> P
        D --> W3["✅ Says done with the real state"]
    end
```

## Acceptance Criteria

A ticked line is proven in a container: a real Home Assistant with virtual devices and an emulated radio. An open line needs the real Pi, the change in core or what it names itself.

### Where it lives

- [x] `home` is an Incus container of its own, and `access.yml` lists every access of it with a reason.
- [ ] walle's box reaches the one port of Home Assistant and no other port of `home`, of the Pi or of the home network. It waits for the change in core.
- [x] `make deploy-home` ends with an error that names both limits when the boxes together leave the Pi too little memory.

### Setup

- [x] `make setup-home` names a known stick after it is plugged in and writes its USB id into the live inventory.
- [x] An unknown USB device is never written without the owner's yes; when nothing new appears the wizard writes nothing.
- [x] With two sticks the wizard asks which one leads and says what the other is good for.
- [x] A device that was paired before is recognised and keeps its name, room and rule.
- [x] Each lamp is switched once during setup, and each socket as soon as the owner said what is plugged in and that it does not get hot; the owner says whether it worked.
- [x] The wizard lists the devices of the home network that Home Assistant uses without a maker's cloud account.
- [x] The Zigbee network is saved encrypted and comes back on a new stick without pairing again.
- [x] No later run replaces the saved network by another one.

### What walle may do

- [x] With his token a lamp on `alone` switches, a socket on `ask` waits for a resident's yes, and a device on `never` answers exactly like one that does not exist.
- [x] His token opens no other address of Home Assistant.
- [x] A yes from walle's own account, from a stranger, to another message or after five minutes switches nothing.
- [x] A new device is `ask`. A socket without a word on what is plugged in is `ask`, even when the file says `alone`.
- [x] Nothing hot, no door, no lock and no alarm can be raised above `never` by the policy file, also when it hangs on a relay.
- [x] The wizard names the rule that really holds.
- [x] Switching off a projector asks a resident first, also when its rule is `alone` (`_asking.py` in `tests/household/home/live/inside/`).
- [x] A broken policy file closes everything for walle and leaves the alarms running.

### Alarms

- [x] Smoke and water sound the siren within five seconds while walle's box is off and the network is cut.
- [x] The siren sounds before any message is sent, and a message that could not be sent is sent once the network is back.
- [x] The siren sounds even when Home Assistant cannot tell the name of the sensor or cannot read another device (`_alarms.py`, `_devices.py` in `tests/household/home/live/inside/`).
- [x] Each detector and each siren that cannot be reached for ten minutes is told, also while other sirens still work; a whole stick or hub that is gone sends one message for all of them (decision 16) (`_alarms.py`, `_stick.py` in `tests/household/home/live/inside/`).
- [x] An open fridge, a low sensor battery and a sensor silent for a day chirp once and then send a message.
- [x] A resident silences a running alarm in the chat; walle and a stranger cannot.
- [x] A sensor that dies during its alarm does not make the sirens ring for ever.
- [ ] Every lamp and socket keeps working by hand; nothing switches it back. It needs a real lamp.
- [x] Neither time without power nor a clock that was set makes a sensor count as silent (`_alarms.py`, `_stick.py` in `tests/household/home/live/inside/`).

### The home tells only what is true (proposal of an agent)

- [x] A lamp that says nothing after the order is never "done", also when Home Assistant already showed the wanted state; one that repeats its old state is.
- [x] A device whose state is only assumed is never "done".
- [x] A device with `guard: must be on` that is off or out of reach for 5 minutes brings one message, and one more when it is on again, also at night.
- [x] A device on `never` that comes back switched on brings one message and no order.
- [x] A projector or a printer that draws more than its `standby` keeps its power, also after a yes; without a power reading a resident is asked.
- [x] A stick that is gone for ten minutes brings one message with the number of deaf detectors; a single silent detector is told as before.

### Tests

- [x] Unit: `tests/household/home/` covers the policy, the questions, the guard rules, the stick, the pairing and the saved network without Docker.
- [x] Integration: `tests/household/home/live/` runs the version of Home Assistant that core pins, in a container with virtual devices and an emulated radio; `make test-home` starts it.
- [ ] E2E: [tests/on-pi/smart-home.md](../../tests/on-pi/smart-home.md), ten steps on the real Pi with a real stick.

## Ruled out

No vendor cloud, no camera, no door lock, no change to core in this pull request.
