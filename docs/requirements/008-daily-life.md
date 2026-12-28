# 008 - Daily life: morning, shopping list, film night, guests

## Story

Every morning people in a shared flat ask the same things: what is on today, do I need an umbrella, what do we have to buy. walle tells it in half a minute, writes milk on the list when somebody calls it across the kitchen, and starts the film night with one sentence. When guests come, one sentence makes him deaf and blind, and everybody can see it.

## Decisions (proposal)

All of these are proposals until the operator confirms them. The owner has already decided number 13.

1. **One program, one command per step.** `daily-life list|today|vote` ends with 0 or 1 and one plain sentence; `today` prints JSON. It uses the Python standard library only. Rejected: a CalDAV library, because it is a new dependency.
2. **The list lives in Nextcloud.** A shared task list is the only truth, so everybody can also tick milk off on a phone. The number stands in the title of the entry (`3 milk`), because every task app shows the title.
3. **Entries wait in a file and are sent once.** Each change gets its own id. The id travels inside the entry, so a repeated send after a lost answer changes nothing. If nobody can tell any more whether a change arrived, walle says so and asks to look at the list. Every account and every list has its own file.
4. **An entry is never lost to a refusal.** When the cloud refuses walle or an entry, the command ends with 1 and the entry still waits. It leaves the queue only when the cloud takes it or a person takes it back.
5. **Shared and private are two commands.** `today` never opens the calendar of one person. `today --person <nickname>` opens only that one and writes it straight into the own chat of that person; who runs the command never sees it. The text lies in the container of Hermes only while it is sent; it is taken away also when the chat hangs or a program is killed. An entry marked private in a shared calendar, or one walle cannot read in full, is left out.
6. **The weather gets a coarse place.** The program snaps the place to a grid whose cells are at least ten kilometres wide in both directions, whatever the config says. The service is Open-Meteo: no key, free for non-commercial use, data under CC BY 4.0.
7. **Guest mode is one file everybody obeys.** `/run/walle/mute` means: no microphone, no camera, no recognition, no new memories. A boot rule of systemd brings the file back before any service starts.
8. **Guest mode also stops things itself.** It stops the services named in its config, takes every right from the device files of microphone and camera, also from the camera as a raw USB device and from the copies a container has, and takes the write right from the memory folders. A small service keeps it so, also over a restart, for a device that is plugged in later and with a config that broke meanwhile. The file alone would only ask politely.
9. **`status` believes the kernel, not the services.** It compares the open files of every process with the device files of microphone and camera and with the memory files.
10. **Everybody may switch it on, also by voice; a resident switches it off in the chat.** Changed by the owner on 25 December 2026: only the owner may switch it off, see [018](system/018-cozmo-finds-people.md). Until that is built, every resident can. The program sends a code to the own chat of that resident and wants it back. Wrong codes make the next one take longer, up to an hour, and the household hears of many of them. A voice proves nothing, and neither does a name. Rejected: the sender Hermes names in the environment, because it does not reach a terminal over SSH.
11. **Names stay at home.** Nicknames, chat ids and the place live in `/etc/walle` and `/var/lib/walle-daily-life`, readable for root only. Guest mode keeps a copy of its config with the chat ids in `/var/lib/walle-guest`, readable for root only too, so that it still holds when the config breaks. When a model outside of the box answers for walle, `today` gives him times and numbers, and the titles go straight to the chat of the household. Names out of a calendar go into Matrix rooms only, because no other chat walle has can run on a server at home. The program cannot see where a Matrix server stands, so the config and the guide ask the owner to check it. A vote prints numbers, never who voted for what, and no command holds both.
12. **Two locks, one key each.** The mute button and guest mode are independent. When guest mode ends while the button is pressed, the stopped services wait for the button. A device that another service closed is opened by that service; walle waits up to five seconds for it and names what stays closed.
13. **Decided on 23 December: two things work by voice, each with a fixed sentence.** "Hey walle, Privatmodus" (English "Hey walle, privacy mode") switches guest mode on. "Hey walle, Milch auf die Einkaufsliste" puts a thing on the shopping list. Everything else stays in the chat, also reading the list, taking things off and ending guest mode. The sentences are settings of the voice, and no model reads them.
14. **The voice gets one small door, not the commands.** The voice service has no rights of root. It writes one order into the socket `/run/walle-orders.sock`, and a program behind it does exactly these two things. Everybody in the room may say both, so the thing is only text. It takes at most five things in ten minutes, and no spoken word reaches the journal. Rejected: a tool for the model of the room, because anybody could talk it into more. Rejected: `sudo` for the voice service, because the thing would stand in a log.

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
    Q["Fixed sentence, spoken in the room"] --> R{"One of the two orders?"}
    R -- "thing for the list" --> S{"Fewer than five in ten minutes?"}
    S -- "yes" --> E
    S -- "no" --> T["Refused, walle asks for a message in the chat"]
    R -- "guest mode" --> K
    R -- "anything else" --> T
```

## Acceptance criteria

### List

- [x] `two milk` and then `milk` give one entry with the number 3.
- [x] `undo` takes back the last change, also a removal.
- [x] While the cloud is away, a change ends with 0 and waits. The next command sends it once.
- [x] A lost answer does not double an entry, also when a phone saved the entry meanwhile.
- [x] A change never touches an entry that became something else, and `undo` never one of somebody else, also when it is said twice.
- [x] What the cloud refuses waits and is named.

### Today

- [x] The JSON holds events, birthdays, bins of today and tomorrow, weather and the length of the list.
- [x] A private entry is never part of it.
- [x] The own entries of a person reach the own chat and nobody else, not even who runs the command.
- [x] When the chat hangs or a program is killed while it sends, no file with the day stays behind.
- [x] A name out of a calendar goes to no chat but Matrix; with another one the command ends with 1 and says why.
- [x] With a model outside of the box the JSON holds no title and no name.
- [x] A source that does not answer is named under `missing`; the others are still there.
- [x] No request holds a place more exact than ten kilometres.

### Vote

- [x] One vote per person; a second one replaces the first.
- [x] Two votes at the same moment both count.

### Guest mode

- [x] `on` writes the mute file and the state `guest` within one second.
- [x] After a restart guest mode is still on.
- [x] `status` names the process that still holds a device and ends with 1.
- [ ] No program without root opens microphone or camera while it is on, also not a device that is plugged in later.
- [x] Every device of `access.yml` that takes pictures or sound is closed.
- [x] A config that breaks while guest mode is on opens nothing, and the household hears of it.
- [x] `off` ends with 1 for everybody who does not have the code from the own chat of a resident.
- [x] `off` names a device that stays closed, and takes one that another service opens again for no error.
- [x] With the mute button pressed, `off` starts no service.
- [x] Work that needs neither microphone nor camera goes on (`test_guest.py`, `test_settings.py`).

### By voice

- [x] "Hey walle, Privatmodus" does the same as `walle-guest on`, without a model.
- [x] "Hey walle, Milch auf die Einkaufsliste" puts milk on the list, without a model.
- [x] The socket takes these two orders and nothing else: no unknown order, no second key, no order that is too long and no control character.
- [x] The sixth thing in ten minutes is refused. The chat still takes it.
- [x] This also holds after a restart and while the clock is set back.
- [x] It holds too when the clock is set back and forward again within the ten minutes (`test_install.py`).
- [x] Two orders at the same moment both count.
- [x] A thing is text: what looks like a command stands on the list and runs nothing.
- [x] The answer says that it worked only when guest mode is tight, or when the thing is on the list or waits for the cloud.
- [x] No spoken word stands in the journal.

### Skills

- [ ] Hermes lists `walle-morning-brief`, `walle-shopping-edit`, `walle-film-host` and `walle-privacy-switch`.
- [ ] The morning round has at most 90 words in German and in English.
- [ ] A missing projector or smart home costs one short sentence, not an error.

## Tests

- `tests/household/daily_life/`: unit tests with a small CalDAV server that can go away and lose an answer. The spoken orders go through a real socket.
- [tests/on-pi/daily-life.md](../../tests/on-pi/daily-life.md): the steps walle runs on his Pi, and two sentences a person says there.
