# 008 - Daily life: morning, shopping list, film night, guests

## Story

Every morning people in a shared flat ask the same things: what is on today, do I need an umbrella, what do we have to buy. walle tells it in half a minute, writes milk on the list when somebody calls it across the kitchen, and starts the film night with one sentence. When guests come, one sentence makes him deaf and blind, and everybody can see it.

## Decisions (proposal)

All of these are proposals until the operator confirms them.

1. **One program, one command per step.** `daily-life list|today|vote` ends with 0 or 1 and one plain sentence; `today` prints JSON. It uses the Python standard library only. Rejected: a CalDAV library, because it is a new dependency.
2. **The list lives in Nextcloud.** A shared task list is the only truth, so everybody can also tick milk off on a phone. The number stands in the title of the entry (`3 milk`), because every task app shows the title.
3. **Entries wait in a file and are sent once.** Each change gets its own id. The id travels inside the entry, so a repeated send after a lost answer changes nothing. If nobody can tell any more whether a change arrived, walle says so and asks to look at the list. Every account and every list has its own file.
4. **An entry is never lost to a refusal.** When the cloud refuses walle or an entry, the command ends with 1 and the entry still waits. It leaves the queue only when the cloud takes it or a person takes it back.
5. **Shared and private are two commands.** `today` never opens the calendar of one person. `today --person <nickname>` opens only that one and writes it straight into the own chat of that person; who runs the command never sees it. An entry marked private in a shared calendar, or one walle cannot read in full, is left out.
6. **The weather gets a coarse place.** The program snaps the place to a grid whose cells are at least ten kilometres wide in both directions, whatever the config says. The service is Open-Meteo: free, no key.
7. **Guest mode is one file everybody obeys.** `/run/walle/mute` means: no microphone, no camera, no recognition, no new memories. A boot rule of systemd brings the file back before any service starts.
8. **Guest mode also stops things itself.** It stops the services named in its config, takes every right from the device files of microphone and camera, also from the copies a container has, and takes the write right from the memory folders. A small service keeps it so, also over a restart and for a device that is plugged in later. The file alone would only ask politely.
9. **`status` believes the kernel, not the services.** It compares the open files of every process with the device files of microphone and camera and with the memory files.
10. **Everybody may switch it on, a resident switches it off in the chat.** The program sends a code to the own chat of that resident and wants it back. A voice proves nothing, and neither does a name. Rejected: the sender Hermes names in the environment, because it does not reach a terminal over SSH.
11. **Names stay in the box.** Nicknames, chat ids and the place live in `/etc/walle` and `/var/lib/walle-daily-life`, readable for root only. When a model outside of the box answers for walle, `today` gives him times and numbers, and the titles go straight to the chat of the household. A vote prints numbers, never who voted for what, and no command holds both.
12. **Two locks, one key each.** The mute button and guest mode are independent. When guest mode ends while the button is pressed, the stopped services wait for the button.

## Approach

```mermaid
flowchart TD
    A["Somebody asks, calls or writes"] --> B{"What is it?"}
    B -- "good morning" --> C["today: calendars, birthdays, bins, weather, list"]
    C --> D["At most 90 spoken words"]
    B -- "milk" --> E["list add milk"]
    E --> F{"Cloud there?"}
    F -- "yes" --> G["Entry in the shared task list"]
    F -- "no" --> H["Entry waits in a file"]
    H -- "next list command" --> F
    B -- "film night" --> I["vote start, add, count, end"]
    I --> J["Film on the projector, lights down"]
    B -- "guests are here" --> K["walle-guest on"]
    K --> L["mute file and state guest"]
    L --> M["Devices and memory closed, services stopped"]
    M --> N{"Does a process still hold microphone or camera?"}
    N -- "no" --> O["One friendly sentence for the guests"]
    N -- "yes" --> P["Error, named in the chat"]
```

## Acceptance criteria

### List

- [ ] `two milk` and then `milk` give one entry with the number 3.
- [ ] `undo` takes back the last change, also a removal.
- [ ] While the cloud is away, a change ends with 0 and waits. The next command sends it once.
- [ ] A lost answer does not double an entry, also when a phone saved the entry meanwhile.
- [ ] A change never touches an entry that became something else, and `undo` never one of somebody else, also when it is said twice.
- [ ] What the cloud refuses waits and is named.

### Today

- [ ] The JSON holds events, birthdays, bins of today and tomorrow, weather and the length of the list.
- [ ] A private entry is never part of it.
- [ ] The own entries of a person reach the own chat and nobody else, not even who runs the command.
- [ ] With a model outside of the box the JSON holds no title and no name.
- [ ] A source that does not answer is named under `missing`; the others are still there.
- [ ] No request holds a place more exact than ten kilometres.

### Vote

- [ ] One vote per person; a second one replaces the first.
- [ ] Two votes at the same moment both count.

### Guest mode

- [ ] `on` writes the mute file and the state `guest` within one second.
- [ ] After a restart guest mode is still on.
- [ ] `status` names the process that still holds a device and ends with 1.
- [ ] No program without root opens microphone or camera while it is on, also not a device that is plugged in later.
- [ ] `off` ends with 1 for everybody who does not have the code from the own chat of a resident.
- [ ] With the mute button pressed, `off` starts no service.
- [ ] Work that needs neither microphone nor camera goes on.

### Skills

- [ ] Hermes lists `morning-round`, `shopping-list`, `film-night` and `guest-mode`.
- [ ] The morning round has at most 90 words in German and in English.
- [ ] A missing projector or smart home costs one short sentence, not an error.

## Tests

- `tests/household/`: unit tests with a small CalDAV server that can go away and lose an answer.
- [tests/on-pi/daily-life.md](../../tests/on-pi/daily-life.md): the steps walle runs on his Pi.
