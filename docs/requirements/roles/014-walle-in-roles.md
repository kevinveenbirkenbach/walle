# 014: walle in roles

## Story

Somebody likes walle's page for driving Cozmo, but has no walle. They install one role of Infinito.Nexus and drive their own robot ten minutes later.

As the owner I want every part of walle to be a building block that works alone, so that a broken part never takes the others with it and other people can use it.
As walle I want one page that tells me what to build, in which order, by which rules and when it is finished, so that I can do it without asking for every step.

[013](013-home-page.md) says what the residents see. This page says how it is built. It is written for walle.

## Decided by the owner, 23 December 2026

| Question | Decision |
| --- | --- |
| Who builds the roles? | Agents in the cloud build the first version of each and hand it in as a package. The repositories are created from the packages. |
| Who goes on with them? | walle maintains them under his own GitHub account. |
| Where? | Changed on 27 December 2026: a role that only walle needs belongs to him and lies in his account. What guards him stays at Infinito.Nexus, and there he works in a fork, his inventory points to the fork, and his changes go back by pull request. [024](024-walle-owns-his-roles.md#who-owns-what) says which role is which. |
| Where do they run? | In walle's box. |
| For whom? | Public. Everybody gets what walle improves, and walle never waits for anybody. |
| How? | As modules, with [Quality](https://github.com/infinito-nexus/quality), and as many parts as possible as a role. walle sets the example. |
| Which roles? | What he needs himself, what he needs for testing, and the [skills](https://github.com/kevinveenbirkenbach/skills) collection with its hub as a part of the home page. |
| Which hub? | The same hub, made of modules that can be switched on and off, with three profiles: `power`, `default` and `light`. The Pi loads `light`: everything that is needed to manage and to steer, made for Hermes. Each change is a pull request of its own and is measured on GitHub first. |
| Where are the tests? | On GitHub, with everything simulated, so that the Pi keeps its strength for walle. |
| Who lets a new version run at home? | walle alone. For delicate roles the owner gets a card first. |
| When does a change go back to the original? | After one day at home without a fault. A script does it, as a daily routine in walle's system or started by hand. |
| Who accepts it there? | The owner, every pull request one by one. |

## What walle asked for himself

He was asked on the same day, right after his disk had failed. His greatest wish: *"After an outage I want to know not only who I am, but also where I left off."*

| His wish | Where it went |
| --- | --- |
| Remember steps, progress, errors and the next safe step of a task | a role of its own, [`svc-ai-task-log`](#2-svc-ai-task-log-where-was-i) |
| A tile "What am I doing?" | [task log](#2-svc-ai-task-log-where-was-i), shown on the home page |
| A tile "What did I see today?", his diary | [noticeboard](#1-web-app-noticeboard-walles-own-page), public and private entries |
| A tile "What can we do together?" | [skills hub](#6-web-app-skills-the-skills-hub) and games |
| A small test box that can be reset, with invented devices | [the test box](#the-test-box) |
| Failures in the middle of a task: power, connection, battery, disk | [the test roles](#the-test-roles) |
| Ansible and Quality within his reach, and a proven way back | [step 0](#how-walle-builds-one-role) |
| Measure which program writes how much to the disk | [`web-app-pulse`](#4-web-app-pulse-how-is-the-computer) |

## What makes a role a module

Ten rules. A role that breaks one of them is not finished.

| # | Rule | Checked by |
| --- | --- | --- |
| 1 | **One job.** It fits into one sentence without "and". | second reader |
| 2 | **It runs alone.** It deploys on an empty machine without walle, and without the device it was made for. | deploy on GitHub |
| 3 | **It can be pulled out.** Remove it, and every other role still works. Its tile disappears, nothing else. A role that names it under "Needs" may do less or nothing without it: its tile says what is missing, and it goes on by itself when that is back. | deploy without it |
| 4 | **It has doors, not holes.** Others reach it over a web address, a socket, a command or a folder that its README names. Nobody reads its files or its database. | test per door |
| 5 | **It says what it needs.** Other roles stand in `meta/services.yml`, and each of them can be switched off. | variants |
| 6 | **It knows nobody.** No name, address, serial number or room of a home stands in it. Such values come from the inventory. | search before every commit |
| 7 | **It has a limit.** Memory, processor and disk are capped, and the cap was measured. | `meta/services.yml`, a run of one day |
| 8 | **It keeps its data in one place.** A backup finds it there, and a restore brings it back. | restore test |
| 9 | **It has as few rights as possible.** Normal user, read-only file system, no Docker socket, no password in a log or a process list. | test in the container |
| 10 | **It explains itself.** The README says in the first two sentences what it is, for people without technical knowledge. | second reader |

Code that two roles need becomes a small Python package with its own tests in one of them, reached through a door. It is never copied. When a third role needs it, it becomes a role or a package of its own.

## Where a role lives

A role of walle lives in his account, and his inventory names it and one exact commit. There is no fork and no way back. The picture and the four points below hold for everything that belongs to somebody else: the roles that stay at Infinito.Nexus, the skills collection and core. The table in [024](024-walle-owns-his-roles.md#who-owns-what) says who owns what.

```mermaid
flowchart LR
    up["🏛️ Original<br>infinito-nexus/i8-role-&lt;name&gt;"] -- "fork" --> fork["🔧 walle's fork"]
    fork -- "every change" --> ci["GitHub: Quality, tests,<br>everything simulated"]
    ci -- "green" --> inv["walle's inventory<br>names fork and commit"]
    inv -- "deploy from inside" --> box["🧱 walle's box"]
    box -- "one day without a fault" --> script["Upstream script,<br>fixed rules only"]
    script -- "pull request" --> up
    up -- "release" --> all["Everybody else"]
    up -- "every day" --> fork
```

1. **The original** is an official role: `infinito-nexus/i8-role-<name>`, one role per repository, as core asks ([requirement 142](https://github.com/infinito-nexus/core/blob/main/docs/requirements/142-official-roles.md)).
2. **The fork** belongs to walle. There he works alone, as fast as he likes, and breaks nothing for others.
3. **The inventory** decides what runs at home. It names the fork and one exact commit, never a branch. Going back one version is one changed line.
4. **The way back** to the original is a script, see below.

The same way holds for the skills collection and for core itself. This repository keeps what is only walle: his character, his rules, the build of the Pi and of the box.

### The upstream script

`make upstream` looks at every fork and does the same thing for the same state, each time. No AI decides in it: the second reader of [020](../system/020-second-reader.md) only hands in a list, which is stored for this commit, and the script follows its fixed rules. It runs once a day as a routine in walle's system, and walle or the owner can start it by hand.

| It does | When |
| --- | --- |
| Brings news of the original into the fork | every day, if the tests stay green. A conflict becomes a task for walle |
| Opens a pull request, one per change | all checks are green on this very commit, it ran at home for one day without a fault, and a second reader found nothing that has to stop it ([020](../system/020-second-reader.md)) |
| Updates that pull request | the change got a new commit |
| Points the inventory back to the original | the original has a release that holds the change |
| Deletes the finished branch in the fork | after that |

It takes title and text from the commit. It stops at a name, an address or a serial number of a home. It never merges, never overwrites history and opens at most five pull requests a day. `make upstream DRY=1` only prints what it would do.

**Two places on the Pi.** walle deploys what runs in his box. Some parts need the Pi around the box: the copy of the box, the heat sensors, the VPN. walle builds and tests these too, but the owner deploys them, because the Pi is the wall around walle.

## What core already has

These are switched on, not built again. When something is missing, walle opens a pull request in core.

| For | Role |
| --- | --- |
| Home page | `web-app-dashboard` |
| Chat | `web-app-hermes` |
| Lamps, sockets, sensors | `web-app-homeassistant` |
| Films | `web-app-jellyfin` |
| Workflows | `web-app-n8n` |
| Curves over weeks | `web-app-prometheus`, `web-app-grafana` |
| VPN | `svc-net-wireguard` |
| AI models | `svc-ai-litellm`, `svc-ai-ollama` |

## Ports and networks

Every role needs a port of its own on the machine and a network of its own, and two roles must never share one. Core does not use these two blocks, so they are kept for walle's roles: ports 8400 to 8419 and networks 192.168.150.0/24 to 192.168.169.0/24. A new role takes the next free line and writes itself down here first.

| Role | Port | Network |
| --- | --- | --- |
| `svc-ai-task-log` | 8400 | 192.168.150.0/24 |
| `svc-ai-model-fixture` | 8401 | 192.168.151.0/24 |
| `web-app-noticeboard` | none, only its login: 16519 and 16559 | 192.168.152.0/24 |
| `web-app-home-fixture` | 8402 | 192.168.153.0/24 |
| `web-app-pulse` | 8403 | 192.168.154.0/24 |
| `svc-bkp-box-2-device` | 8404 | 192.168.155.0/24 |
| `svc-ai-home-guard` | 8405 | 192.168.156.0/24 |
| `dsk-screen` | 8406 | 192.168.157.0/24 |
| `svc-ai-voice` | 8407 | 192.168.158.0/24 |
| `dsk-games` | 8408 | 192.168.159.0/24 |
| `web-app-cozmo` | 8409 | 192.168.160.0/24 |

## The new roles

"Taken from" names the code of today. Most of it exists and has tests; it is packed, not written again.

### 1. `web-app-noticeboard`: walle's own page

| | |
| --- | --- |
| Job | Turns two folders into a web page: `public` for everybody at home, `private` behind a login. |
| Taken from | new, about 200 lines |
| Doors | the page; the two folders, into which walle writes |
| Needs | the web server of core, nothing else |
| Data | the two folders |
| Secret | one generated password |
| Memory | none of its own, the web server delivers the files |
| Without walle | an empty page that explains how to put something on it |
| Finished when | a file is there one second after it was saved; a film can be wound; a link that leads out of the folders is not served; a private address without login answers with the login |

It comes first because it is the smallest. walle learns the whole way with it, from the empty folder to the release.

### 2. `svc-ai-task-log`: where was I?

| | |
| --- | --- |
| Job | Keeps the steps of a running task, so that an agent goes on after an interruption instead of starting again. |
| Taken from | new. First read what Hermes already keeps about tasks, and build only what is missing |
| Doors | five tools for the agent: begin, step done, stuck, next safe step, finished; a line of state for the home page |
| Needs | nothing |
| Data | one small file per task, written completely or not at all, so that a power cut never leaves half a step |
| Secret | none; a task never stores passwords |
| Memory | nearly nothing |
| Without walle | any agent that speaks MCP |
| Finished when | walle is switched off hard in the middle of a task, and after the start he names the last finished step and goes on with the next one, without doing a finished step twice |

A step that cannot be taken back, for example sending or deleting, is noted **before** it starts. After an outage walle first looks whether the interrupted step did succeed, and never simply repeats it. Otherwise a message would go out twice.

### 3. `web-app-cozmo`: drive Cozmo

| | |
| --- | --- |
| Job | Drives a Cozmo robot from a browser, with an Xbox controller or two thumbs. |
| Taken from | `scripts/agent/cozmo` (robot, guard, faces, voice), `scripts/household/cozmo`; the page comes from a cloud agent |
| Doors | the page; a local socket and the command `cozmo`, with which walle sends him |
| Needs | a WiFi stick for the robot's own network; joining it stays a small unit outside the container |
| Data | settings, no pictures |
| Secret | one generated password for the page, the password of the robot's WiFi |
| Memory | at most 512 MB, to be measured |
| Without walle | full use; without a robot it drives the invented one |
| Finished when | the criteria for Cozmo in [013](013-home-page.md) hold and no other limit of [006](../006-cozmo.md) got looser |

### 4. `web-app-pulse`: how is the computer?

| | |
| --- | --- |
| Job | Shows whether the computer is healthy and warns before it breaks. |
| Taken from | `scripts/household/selfcare` |
| Doors | the page; one line of state for the home page; a message to the owner |
| Needs | the Pi around the box for sensors, SSD health and restarts |
| Data | seven days of values |
| Secret | none |
| Memory | nearly nothing between two measurements |
| Without walle | full use |
| Finished when | it notices each of these within two minutes and tells the owner: too hot, disk full, **disk takes no more writes**, disk wears out, restart without a reason, memory full. It also names the three programs that write most to the disk |

The warning must not depend on the disk or the box that is broken. So the program that warns runs on the Pi, keeps its last values in memory and sends the message itself.

### 5. `svc-bkp-box-2-device`: copies that really work

| | |
| --- | --- |
| Job | Copies a box to a disk every night and proves once a month that the copy can live. |
| Taken from | `scripts/household/backup`, [010](../system/010-backup.md) |
| Doors | a command for "copy now" and "bring back"; one line of state for `web-app-pulse` |
| Needs | the Pi around the box; two disks as an encrypted btrfs mirror, made with [linux-image-manager](https://github.com/kevinveenbirkenbach/linux-image-manager) (`raid1`, then `raid1-boot`) |
| Data | the copies |
| Secret | the key of the copies, which also lies outside the home |
| Memory | about 220 MB for less than a minute; the monthly test takes 1 GB at night |
| Without walle | copies any Incus box |
| Finished when | a box is brought back from the copy of last night on an empty machine, and all its databases open |

The mirror is made by btrfs and not by the switch of the disk case. btrfs knows from its checksums which of the two disks is wrong and repairs it from the other one; a case only knows that they differ. Once a month the role reads both disks completely (`btrfs scrub`) and reports what it had to repair. This replaces decision 13 of [005](../005-disk.md).

### 6. `web-app-skills`: the skills hub

| | |
| --- | --- |
| Job | Shows what an agent can do, what he is doing and what he wants to know, and lets the owner steer him. |
| Taken from | [skills](https://github.com/kevinveenbirkenbach/skills), folder `orchestrator`, pinned to a release |
| Doors | the page; the tools through which an agent asks a question or reports a task |
| Needs | an agent; Hermes first |
| Data | questions, answers, tasks |
| Secret | the public part of the owner's passkey |
| Memory | goal: at most 512 MB. Today the hub may take 2 GB |
| Without walle | the hub with invented tasks |
| Finished when | the owner answers a question of walle on the phone, and walle goes on with the answer |

**One hub, three profiles.** There is no second program. The hub is taken apart into modules, and a profile says which ones are on: `power` all of them, `default` what most people need, `light` the left column of the table and a few small ones. The Pi takes `light`, and a single module can still be switched on. Which modules belong to which profile is decided in the skills collection, not here.

| Always there | Can be switched off |
| --- | --- |
| Cards for decisions | Usage and limits of the AI |
| Tasks | GitHub: pull requests and tests |
| Skills with search and start button | Look at changes before a release |
| Rules | Radio between several agents |
| Timetable | Free text commands through an AI |
| Messages to the agent | Speaking and listening |
| Settings | 3D views and the sky |
| Emergency stop | Queue and load of the machine |
| | Tree of all branches |
| | OpenProject and Matrix |
| | Offices and organigram |
| | Music, sounds and games |

**What "off" means.** The part is not loaded by the server, asks for nothing in the background, is not on the page, and a slim image does not even contain it. Speech alone is a model of 264 MB, a voice and a build that takes long.

**What has to change:**

| Today, on a laptop | On the Pi |
| --- | --- |
| Every part is loaded at the start | A list of parts, one switch each |
| Reads the logs of Claude Code and Codex | Reads skills, tasks and timetable from Hermes. The place where the hub asks "what is this agent doing?" becomes a small interface with one part per agent. |
| Looks for news again and again | Is told when something changed, and sleeps in between |
| Built on a PC | Built for the processor of the Pi as well |
| Reachable from the same computer only, passkey for `localhost` | Reachable at `walle.local` in the home network, over HTTPS, passkey for that name |
| One big page | The first view loads alone, every other view when it is opened |

**Small steps, measured on GitHub first.** The skills collection takes the hub apart; what is only for Hermes walle adds in his fork. Each module gets its switch in a pull request of its own. GitHub builds the slim hub on a machine with the processor of the Pi, gives it 512 MB and one core, and writes these numbers into the pull request, before and after:

| Number | Goal for the slim hub |
| --- | --- |
| Memory after ten minutes with 200 tasks and 100 skills | below 256 MB, never above 512 MB |
| Processor while nobody looks | below 1 % of one core |
| First view on a phone | below two seconds, below 500 KB |
| Image | below 250 MB |

A pull request that makes one of them worse by more than a tenth turns red. Only a version that is green there is ever started on the Pi.

**Which skills walle takes over.** The collection has about ninety, made for several agents on one laptop. Each name costs him room in every conversation. He starts with those for thinking, writing code, checking and Git, leaves out those for organising many agents, and measures before and after: how long the start text is, and whether ten everyday tasks still work. His own skills keep the prefix `walle-`.

**What a button is worth.** walle is root in his box. So the hub there can ask and note down, but it cannot stop him. What really has to be locked stays outside: changes of the Pi, the internet, money. Those keep needing the owner's click on GitHub or on the laptop.

### 7. `svc-ai-home-guard`: what may be switched

| | |
| --- | --- |
| Job | Lets an agent switch lamps and sockets, and only those that a list allows. |
| Taken from | `scripts/household/home/walle_home`, [007](../007-smart-home.md) |
| Doors | three tools for the agent: look, switch, ask |
| Needs | `web-app-homeassistant` |
| Data | the list, the last switches |
| Secret | the token for Home Assistant |
| Memory | runs inside Home Assistant |
| Without walle | any agent that speaks MCP |
| Finished when | a socket that is not on the list cannot be switched, neither by a wrong name nor by a sentence in a message |

Smoke and water detectors have to sound without this role, without Home Assistant and without walle.

### 8. `dsk-screen`: projector and face

| | |
| --- | --- |
| Job | Shows pages full screen on a projector and switches it on and off. |
| Taken from | `scripts/household/screen`, `inner/screen`, [003](../003-screen.md) |
| Doors | the command "show this"; a folder with faces |
| Needs | the graphics chip |
| Memory | to be measured, a browser needs the most |
| Without walle | a picture frame |
| Finished when | the projector goes off only after it has cooled down, and with guests no private page is visible |

### 9. `svc-ai-voice`: hear and speak

| | |
| --- | --- |
| Job | Waits for a spoken name, passes on the question and says the answer. |
| Taken from | `scripts/household/voice`, [002](../002-voice.md) |
| Doors | a question goes to any chat address that speaks the OpenAI format; a sentence to be said comes in over a socket |
| Needs | microphone and speaker |
| Data | none; spoken questions are deleted after one day |
| Memory | 121 MB measured |
| Without walle | the name is free to choose, the brain too |
| Finished when | the page only says "muted" when the microphone is really off, and nothing said before the name is kept |

### 10. `dsk-games`: old games

| | |
| --- | --- |
| Job | Starts old games with a gamepad on the screen. |
| Taken from | `scripts/household/gamepad`, [004](../004-tv-games.md) |
| Doors | the commands "menu on" and "menu off" |
| Needs | `dsk-screen` or any screen |
| Memory | 415 MB measured, only while somebody plays |
| Without walle | a games menu |
| Finished when | the menu is on in ten seconds, and afterwards nothing of it is left in memory |

No game comes with the role.

## The test roles

A test role plays a device. It is a role like the others, so that others can test with it too. Core already does this with `web-app-agent-fixture`, and the names follow that example.

| Role | Plays | Must be able to go wrong like this |
| --- | --- | --- |
| `svc-ai-model-fixture` | an AI provider with fixed answers, so tests cost nothing | slow, limit reached, half an answer, nonsense instead of a tool call |
| `web-app-cozmo-fixture` | Cozmo with battery, table edge and an invented picture; a page shows him from above | WiFi gone, battery empty, falls asleep, lifted up |
| `web-app-home-fixture` | a flat with lamps, sockets, smoke and water detectors | device silent, wrong state, alarm at night |
| `dsk-room-fixture` | microphone, speaker, projector and gamepad | unplugged, plugged into another port, loud room |
| `svc-storage-disk-fixture` | a disk | **suddenly takes no more writes**, full, slow, gone |

### The test box

One command puts the chosen test roles into a machine of its own, one more takes everything away again. Afterwards nothing is left: no container, no volume, no entry in the inventory. Another command plays one accident in the middle of a task: `power`, `connection`, `battery`, `disk` or `full`. A full disk is something else than a broken one.

It runs on GitHub, for every change, and not at home. walle may add any other test role he needs, as long as it stays there.

Rules for test roles:

- They refuse to deploy unless the inventory says `<NAME>_FIXTURE: true`. So none of them ever runs at home.
- A real role does not know that it talks to an invented device. The same door, the same messages.
- Voices, faces, names and flats are invented.

## How walle builds one role

The first version of a role on this page comes from the cloud. For those walle begins at step 7: he forks the repository, reads HANDOVER.md, runs the checks and brings the role home. For every new role and every bigger change he goes the whole way. One role at a time; the next one begins when this one runs at home.

0. **Tools, only once.** `make role-tools` puts Ansible, Quality and passledger into an environment of their own, in the versions that this repository pins. A second command proves the way back: install the example role, check it, take it away completely.
1. **Read.** The sheet above, the requirement it names, and in core `docs/contributing/design/role/`, `docs/contributing/artefact/files/role/` and the newest release's notes.
2. **Check the name** against the roles of core and `meta/official_roles.yml`. A taken name stops the work; ask in the pull request.
3. **Start from core's template**, never from an empty folder: `python -m cli.contributing.role.repository schema` shows the fields, `render` writes the files. `python -m cli.meta.roles.mapping types` says which files a role must have.
4. **Write the tests for the doors first**, against the test role. They have to be red.
5. **Move the code** together with its history: `git subtree split --prefix=<folder> --branch <name>` cuts the folder out of this repository, and `git subtree add --prefix=<folder> <path of this repository> <name>` puts it into the role's repository. The old command keeps working and calls the new place.
6. **Quality:** `quality check --staged` in the version that GitHub pins, without a finding. A finding that is wrong gets a reason in the change, never a silent exception.
7. **Core's checks** on GitHub, through the short workflow file that `render` writes. Nothing of this runs on the Pi.
8. **Pull request in his fork.** GitHub deploys the role without a device, with every variant, on both kinds of processor. A second reader who did not build it follows the README word for word and writes down where he had to guess.
9. **At home:** his inventory names the new commit, and he deploys it. For one day he measures memory and heat.
10. **Give it back:** `make upstream` opens the pull request at the original. The old way goes, `make` targets and pages point to the role, this page gets its tick.

**Where the tests run:** on GitHub's free machines. The Pi only runs a short look at the real device after a deploy. It never builds images and never runs core's whole test suite, that would take the memory from walle himself. The Pi is never a machine for GitHub: this repository is public, and a stranger's pull request would run inside the home.

### Who lets a new version run at home?

| Role | Release |
| --- | --- |
| Noticeboard, task log, pulse, games, skills hub, all test roles | walle alone, when everything is green |
| Cozmo, voice, screen, home guard, backup, and any change of a login | the owner gets a card first |

## Open points for core

Each is a question or a pull request in core, before the first role is offered there.

- **An inventory may point an official role to a fork.** Today it may name a repository only for a private role; for an official one the original always wins. Needed: a clear word in the inventory, for example `fork` with address and commit. The deploy names the fork in its log, and nobody gets a fork without having written it down. This comes first, the whole way depends on it.
- A role inside core, such as the dashboard, cannot be replaced this way. For those walle works in his fork of core, as he already does.
- There is no category for devices or for test roles. The names above use the categories that exist.
- Does the check run on the processor of the Pi? If not, it needs an extra job.

## Memory

The box may take 6 GB of the 8 GB. It is a budget, not a wish list.

| Always on | Only when used |
| --- | --- |
| Hermes, gateway, database, web server | Films |
| Home page, Cozmo, noticeboard, pulse | Games |
| Home Assistant with its guard | Local AI models |
| Task log, slim skills hub, voice | |

A new role that is always on needs a week of measuring before, and at least 1 GB has to stay free after it. When memory gets short, films, games and local models go first, then the hub. The home page, the guard and walle himself stay.

## Acceptance criteria

### Modules

- [ ] Every role on this page has its repository, keeps the ten rules, and Quality reports nothing.
- [ ] Each role deploys alone on an empty machine, and the whole set still deploys when any single one is left out.
- [ ] No role names a person, an address or a device of a home.
- [ ] `scripts/` and `inner/` only hold what builds the Pi, the box and walle's character.

### Skills hub

- [ ] The home page has a tile for it, and it opens on a phone in the home network.
- [ ] walle asks a question there, the owner answers with one tap, and walle works on with that answer.
- [ ] It stays below 512 MB for a week, and every part in the right column of the table can be switched off alone.
- [ ] A part that is off is neither loaded nor in the image, and the laptop version behaves as before.
- [ ] Each pull request shows its numbers from GitHub, before and after.

### Forks

- [ ] walle's inventory points an official role to his fork, the deploy says so, and one changed line brings the original back.
- [x] `make upstream` run twice in a row does nothing the second time (`tests/skills/care/upstream/test_whole_way.py`).
- [x] A change with a red check, with less than a day at home or with a private value in it opens no pull request (`test_opening.py` and `test_private.py` there).
- [ ] Every change walle needed is merged into the original or waits there as a pull request.

### Skills in daily life

- [ ] Ten everyday tasks work at least as well with the chosen skills as before, and the start text did not grow.

### Tests

- [ ] Every role runs its tests on GitHub without a device and without a paid model.
- [ ] With `svc-storage-disk-fixture`, a disk that takes no more writes is reported to the owner within two minutes, although the box cannot write a log any more.

### walle works on his own

- [ ] After a hard power cut in the middle of a task walle goes on at the right step, three times out of three.
- [ ] walle has forked `web-app-noticeboard`, improved it, run it at home, and the script has sent the change to the original without anybody's help.
- [ ] walle has built one role that is not on this page from the first line to the running page.
- [ ] A role that turned red after a release goes back to the last version by itself, and the owner hears it.
- [ ] One role stands in the official roles of Infinito.Nexus.

## Order of work

| Step | Role | Why now |
| --- | --- | --- |
| 1 | `web-app-dashboard` switched on, with a tile that says whether walle works, waits or needs help | everything else needs its tile, and walle put it first himself |
| 2 | `web-app-noticeboard`, then `svc-ai-task-log` | the smallest, to learn the way with a fork; then the one walle misses most |
| 3 | `svc-storage-disk-fixture`, `web-app-pulse`, `svc-bkp-box-2-device` | a disk that fails must never surprise anybody again |
| 4 | `web-app-cozmo-fixture`, `web-app-cozmo` | the page is being built already |
| 5 | `svc-ai-model-fixture`, `web-app-skills` | from here on questions come as buttons |
| 6 | `web-app-home-fixture`, `svc-ai-home-guard` | as soon as the Zigbee stick is there |
| 7 | `dsk-room-fixture`, `dsk-screen`, `svc-ai-voice`, `dsk-games` | they work today, so they can wait |

## Left out

- A second copy of anything core already has.
- A server for logins. One generated password per role is enough for two people.
- Moving walle's character, his rules and his memory into a role. They are his, not a building block.
