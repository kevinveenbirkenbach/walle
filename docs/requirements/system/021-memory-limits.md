# 021 - No program may take all the memory

The computer walle lives in has 8 GB of memory. When one program eats all of it, the whole house stands still: no voice, no light switch, no answer. After this work each program has a most it may take. When it wants more, only this one program starts anew, and walle says so in one sentence.

## User Story

As somebody who lives here, I want the lights and the chat to go on when a single program goes wrong, so that I do not have to pull the plug.
As the owner I want to see for each program how much it may take and how much it takes, so that I notice early when it gets tight.

## Decisions of the owner

1. Every program on the Pi gets a most it may take of the memory (24 December 2026, decision 57938a0e9f953f43).
2. The switch in the kernel needs one restart, and the owner types the password of the disk. This happens **at the next restart that is due anyway** (25 December 2026, decision 320111b5c486359b). Not chosen: a date of its own.
3. The programs that protect people and the Pi always start again, also after three stops in one hour (29 December 2026, decision db9351874b8d5201).

## Decisions of the agent (proposal, open until the owner confirms them)

| # | Question | Proposal | Why |
| --- | --- | --- | --- |
| 1 | What is missing today? | Raspberry Pi OS starts with the memory limits of the kernel switched off. Some units of walle name a limit already, and it has no effect | Nobody notices, because no program complains. |
| 2 | How is it switched on? | One line in the start options of the Pi, written by the program that sets up the Pi, and a check after the start whether it works | A second start option in another file would be forgotten. |
| 3 | Where do the numbers stand? | One table in this repository: program, most it may take, how important it is | One place to look and to change. |
| 4 | Where do the numbers come from? | Measured for a week, then the highest value plus a quarter | A guess is either too small, and the program dies, or too large, and it helps nobody. |
| 5 | What if all of them take the most at the same time? | What the Pi itself, the programs marked "always" (the smart home and the voice are two of them) and walle's box may take fits into the memory together. All other programs share what is left, under one common limit | The single limits of the others may add up to more than that, their common limit may not. So they can never take the room of the important ones. |
| 6 | What about the programs inside walle's box? | The roles of core bring their limits themselves. The box as a whole has a limit too: 6 GiB today, less when the programs marked "always" need the room | One rule in one place. |

## Approach

```mermaid
flowchart TD
    A["make setup writes the start option"] --> B["Next restart that is due anyway"]
    B --> C{"Limits on in the kernel?"}
    C -->|no| D["walle says so, with the one step that helps"]
    C -->|yes| E["Each program starts with the limit from the table"]
    E --> F{"Program wants more"}
    F --> G["The kernel ends only this program"]
    G --> I{"How often in this hour?"}
    I -->|"first time"| J["One sentence to the owner"]
    I -->|"second time"| L["Only a line in the log"]
    J --> H["systemd starts it anew"]
    L --> H
    I -->|"third time"| M{"Does it protect people or the Pi?"}
    M -->|no| K["It stays off, and walle says what is missing now"]
    M -->|yes| N["One sentence to the owner, once an hour at most"]
    N --> H
```

## Acceptance criteria

A tick means: proven with stand-in files and commands, or in a container with the real limits of a kernel. Nothing was tried on the real Pi yet. Three points are open:

- **Exactly the limit of the table**: proven for every service. It is open for the boxes, because the limit of walle's box changes only when somebody changes the inventory of the Pi, and only there it can be read.
- **Fits together**: the test reckons with 7900 MiB. `make memory` compares with what the Pi really has, and nobody read that number yet.
- **One group**: proven that a full group loses only the program that grows. But there is one group per place, on the Pi and in each box, because a group cannot reach into a box. And the program that opens the home disk stands outside of it. Whether that is right decides the owner.

### Switching it on

- [x] The setup writes the start option once, keeps every other option, and a second run changes nothing.
- [x] Nothing restarts by itself. The setup says that the limits begin with the next restart.
- [x] After a restart a check says in one sentence whether the limits work, and walle's daily look at himself repeats it.
- [x] `make undo-limits` takes the option out again.

### The limits

- [x] One table names each service and each box that this repository installs on the Pi. A test is red when one of them is missing in it.
- [ ] Each of them runs with exactly the limit of the table. A test reads it from the running system, not from a file.
- [ ] The limits of the programs marked "always", the limit of walle's box and 1 GB for the Pi itself fit together into the memory the Pi really has. A test adds them up.
- [ ] All other programs run in one group, and the limit of this group is not larger than what is left then. While the important ones take all they may, a test lets one program of this group grow until the group is full: only this program is stopped. Its neighbours in the group and the important ones go on.
- [ ] The box for the restore test starts only when its limit is free at that moment. Otherwise the test waits and says so. It has its limit in the table and does not wait yet: that is a change of the backup and comes on its own.

### When one wants too much

- [x] A test program that eats memory without an end is stopped at its limit. The program beside it does not notice.
- [x] The program that was stopped starts anew by itself after the first and the second time in one hour. After the third time it stays off, unless it is a guard: the table marks those, and they always start again.
- [x] The owner gets one sentence with the name of the program and what does not work meanwhile, after the first time and when it stays off, and none in between.
- [x] When a program takes more than nine tenths of its limit, the owner hears it within ten minutes, once a day at most for each program. A program that jumps to its limit faster gets no such warning; the sentences after a stop, as above, name it.
- [x] walle's weekly look names all programs that were above nine tenths in this week.

### Seeing it

- [x] `make memory` prints one line per program: takes now, took at most, may take.

## Tests

`tests/household/selfcare/memory/`: `test_kernel.py` in containers with real limits of the kernel, the other files with stand-ins. The steps for the real Pi stand in `tests/on-pi/selfcare.md`: the restart with the password, the check, and one look after a week.

## Open points

- The restart itself, with the owner at the computer.
- The numbers of the table: all are first values. Some stood in the units before, the others are guesses. The final ones come after a week.
- walle's box goes from 6 GiB to 3840 MiB, because the smart home, the voice and the Pi itself need the room. Whether everything in it fits there shows only the real Pi.
