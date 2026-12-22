# 007 - Smart home

Lamps, sockets and sensors of different makers lie in a drawer or need one app each, and a smoke detector beeps in an empty flat. After this work somebody says "walle, kitchen light off" and it happens. When smoke or water is found everybody hears it, even when walle himself is broken and the internet is gone.

## User Story

As a resident, I want to tell walle in plain words what a lamp or socket should do and to hear every alarm in the flat, so that I need no maker's app and no working walle to be safe.

## Decisions (all proposals, open until the operator confirms them)

1. **A second box named `home`.** Core's Home Assistant runs in its own Incus container next to walle's box. Rejected: Home Assistant in walle's box, because walle is root there and could switch off the rules that protect the flat. Rejected: Home Assistant on the Pi, because the Pi runs no applications.
2. **The Zigbee stick belongs to `home`.** `devices.hotplug` passes it by its USB id, so it keeps working when the kernel gives it another number. walle's box never gets it.
3. **Memory: 5 GiB for walle, 2 GiB for `home`, the rest for the Pi.** Today walle's box may take 6 GiB, and 6 + 2 does not fit into 8 GB. `make deploy-home` refuses a split that does not fit. The numbers are in [smart-home.md](../developer/smart-home.md#memory).
4. **One port between the boxes.** walle's box gets one Incus `proxy` device with `bind: instance`: a port on his own loopback that ends at Home Assistant and nowhere else. Port isolation and the firewall stay as they are. This needs one small change in core, see [smart-home.md](../developer/smart-home.md#the-change-in-core).
5. **walle gets no Home Assistant account.** Every Home Assistant token, even one of an account without any right, lists all devices of the flat over the websocket. walle gets a token of his own that opens one address, and Home Assistant's own MCP server answers there with what the policy exposes.
6. **One policy file sorts every device: `alone`, `ask`, `never`.** It lies in the live inventory, because names of rooms and devices are private. Home Assistant reads it, walle cannot.
7. **A floor below the policy.** Door locks, alarm systems, thermostats, water heaters and everything named as hot are `never`, whatever the file says. A socket is `ask` until the owner says what is plugged in and whether it gets hot.
8. **The yes comes from a resident, not from walle.** Home Assistant itself asks in a Matrix room, with its own account and its own words, and counts only an answer from a listed resident that carries the number of the question.
9. **Alarms need a siren that Home Assistant can switch.** A Zigbee siren sounds without internet, without walle and without the home network. A speaker in the home network needs all three to be reachable, so it is not the first choice.
10. **Three stages, switched on by the owner in this order:** watching and alarms, then lamps, then sockets.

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

### Where it lives

- [ ] `home` is an Incus container of its own, and `access.yml` lists every access of it with a reason.
- [ ] walle's box reaches the one port of Home Assistant and no other port of `home`, of the Pi or of the home network.
- [ ] `make deploy-home` ends with an error that names both limits when the boxes together leave the Pi too little memory.

### Setup

- [ ] `make setup-home` names a known stick after it is plugged in and writes its USB id into the live inventory.
- [ ] An unknown USB device is never written without the owner's yes; when nothing new appears the wizard writes nothing.
- [ ] With two sticks the wizard asks which one leads and says what the other is good for.
- [ ] A device that was paired before is recognised and keeps its name, room and rule.
- [ ] Each lamp and socket is switched once during setup, and the owner says whether it worked.
- [ ] The wizard lists the devices of the home network that Home Assistant uses without a maker's cloud account.
- [ ] The Zigbee network is saved encrypted and comes back on a new stick without pairing again.

### What walle may do

- [ ] With his token a lamp on `alone` switches, a socket on `ask` waits for a resident's yes, and a device on `never` answers exactly like one that does not exist.
- [ ] His token opens no other address of Home Assistant.
- [ ] A yes from walle's own account, from a stranger, with a wrong number or after five minutes switches nothing.
- [ ] A new device is `ask`. A socket without a word on what is plugged in is `ask`, even when the file says `alone`.
- [ ] Nothing hot, no lock and no alarm can be raised above `never` by the policy file.
- [ ] A broken policy file closes everything for walle and leaves the alarms running.

### Alarms

- [ ] Smoke and water sound the siren within five seconds while walle's box is off and the network is cut.
- [ ] The siren sounds before any message is sent, and a message that could not be sent is sent once the network is back.
- [ ] An open fridge, a low sensor battery and a sensor silent for a day chirp once and then send a message.
- [ ] Every lamp and socket keeps working by hand; nothing switches it back.

### Tests

- [ ] Unit: `tests/home/` covers the policy, the questions, the guard rules, the stick, the pairing and the saved network without Docker.
- [ ] Integration: `tests/home/live/` runs the version of Home Assistant that core pins, in a container with virtual devices; `make test-home` starts it.
- [ ] E2E: [tests/on-pi/smart-home.md](../../tests/on-pi/smart-home.md), ten steps on the real Pi with a real stick.

## Ruled out

No vendor cloud, no camera, no door lock, no change to core in this pull request.
