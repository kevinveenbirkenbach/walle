# 004 - Old games on the projector

A household owns old games and its own safety copies of them, and a projector that is free in the evening. Somebody picks up a gamepad, tells walle "games", and a menu with big pictures shows their own games. At the end of the evening walle knows who won.

## User Story

As a person in walle's home, I want to play my own old games on the projector with a gamepad and have walle keep the score, so that an evening of games needs no keyboard, no second computer and no sheet of paper.

## What was compared

"Tried" means tried for this page on 2026-12-22. A real Pi 5 was not at hand; [the last section](#what-was-tried-and-what-was-not) says what stood in for it.

| | RetroPie | ES-DE with RetroArch | Batocera, Recalbox, Lakka |
| --- | --- | --- | --- |
| What it is | A [setup script](https://github.com/RetroPie/RetroPie-Setup) around EmulationStation and RetroArch | [ES-DE 3.5.0](https://gitlab.com/es-de/emulationstation-de), the living successor of EmulationStation, and [RetroArch from Debian](https://packages.debian.org/trixie/retroarch) | Whole systems: [Batocera](https://github.com/batocera-linux/batocera.linux), [Lakka](https://github.com/libretro/Lakka-LibreELEC), [Recalbox](https://www.recalbox.com) |
| Pi 5 with Debian 13 arm64 | The script knows the Pi 5. Support for Debian 13 is ["still beta"](https://github.com/RetroPie/RetroPie-Setup/issues/4241). The newest image is 4.8 of March 2022, older than the Pi 5 | An official arm64 AppImage, called experimental by its makers and tested by them [on a Pi 5](https://gitlab.com/es-de/emulationstation-de/-/blob/v3.5.0/USERGUIDE.md). RetroArch 1.20 and the emulators are Debian packages for arm64 | They replace the system, so walle would be gone |
| In an unprivileged Incus box | Tried only in part: a game starts through `runcommand.sh`, which needs a terminal. Without one it ended with exit code 0 and no game | Tried: menu and game ran on arm64 as a normal user, with nothing but `/dev/dri` and the gamepad passed in | No |
| Updates | Its own menu, one package at a time. 91 of the 97 emulator recipes take the newest state of a branch, without a version or a checksum | `apt` for RetroArch and the emulators. ES-DE is one line with version and sha256 in [downloads.tsv](../../inner/skills/home/walle-game-play/box/downloads.tsv) | n/a |
| Install | Ready packages exist [up to Debian 12](https://github.com/RetroPie/RetroPie-Setup/blob/master/scriptmodules/system.sh). On Debian 13 everything is compiled. Tried on a PC with two processor cores: EmulationStation 159 s, one Super Nintendo emulator 68 s, one Game Boy Advance emulator 40 s. RetroArch was not reached, its server was blocked here | Nothing is compiled. About 450 MB of downloads. From an empty Debian 13 on an emulated arm64 processor it took 645 s; the second run took 10 s and changed nothing. The Pi itself was not timed | n/a |
| What breaks | An update compiles again and may bring untested code. It breaks this topic's rule that every download is pinned | ES-DE needs `MESA_GL_VERSION_OVERRIDE=3.3` on a Pi. Debian has no RetroArch emulator for PlayStation, PC Engine or Nintendo 64 | n/a |
| Verdict | Out | **Taken** | Out |

Also looked at:

- [game2pi](https://github.com/archie2x/game2pi) runs ES-DE under `cage` on a Pi 5. It confirmed the design. It is a set-up for a whole Pi, so nothing of it was copied.
- [Pegasus](https://github.com/mmatyas/pegasus-frontend) is another menu. Its last build is from October 2024 and there is none for Linux on arm64.

## Facts of the order, checked

| Fact | Result |
| --- | --- |
| RetroPie's newest image is 4.8 from 2022 and does not start on a Pi 5 | The date is right: the tag 4.8 is from 2022-03-13. The Pi 5 came out in 2023. The start itself was not tried |
| Debian 13 counts as beta, issue 4241 | Right. The issue itself is about one emulator, Dolphin, that did not compile. It is closed. A maintainer wrote the beta sentence in it on 2026-10-19 |
| ES-DE 3.5.0 has an official arm64 AppImage | Right: 132 MB. Its checksum matches the [release list](https://gitlab.com/es-de/emulationstation-de/-/blob/master/latest_release.json) |
| RetroArch is in Debian | Right, version 1.20 |
| `devices.hotplug` in the role `svc-virt-incus` | Right, on the branch `feature/walle` of the owner's fork of core. Core itself does not have it yet |

## Decisions (proposal 2026-12-22, open until the owner confirms them)

1. **Software**: ES-DE as the menu, RetroArch as the emulator, both in `cage`, which shows one window full screen. RetroPie is out because of unpinned sources, compiling on every update and the terminal it needs.
2. **One unit**: `walle-tv-games.service`. `walle-screen run walle-tv-games.service` starts it, and `systemctl start` does until that command exists. It runs as the user `walle-games`, never as root. It gets the projector, the sound cards for playing and the gamepads, and nothing else: no camera, no microphone, no network. A helper unit that comes and goes with it, `walle-tv-games-models.service`, asks the local AI to unload its models; that needs Docker, so it runs as root.
3. **Pins**: ES-DE has a version and a sha256. Every Debian package the script names has both as well, checked against Debian's signed list before the first install. What those packages pull in rests on Debian's signature alone. Later updates come from `apt`, so security fixes are not held back.
4. **One folder**: `<root>/roms/<platform>/<file>` and `<root>/saves/<platform>/`, shared with the browser games. The settings give both paths, so the games may lie on a disk the box can only read. The spot in a game that was cut off is not shared: it only fits the emulator that wrote it. A game whose saved game was written by the other program and cannot be changed does not start, so nobody plays an evening that is not kept. [platforms.json](../../inner/skills/home/walle-game-play/box/platforms.json) holds the platform names both programs understand; a test compares it with the lists of both.
5. **Read only**: the game user cannot change or delete a game or a picture. The menu is forced into its kiosk mode, so a guest finds no button for it and the menu's own button code does not unlock one: [its source](https://gitlab.com/es-de/emulationstation-de/-/blob/v3.5.0/es-app/src/UIModeController.cpp) never calls the full mode on while the kiosk mode is forced. The emulator's own menu has no button either: its [list for gamepads](https://github.com/libretro/RetroArch/blob/v1.20.0/input/input_autodetect_builtin.c) names none, and Debian's packages bring no other list. That mode has no button that ends the menu either: walle does it when somebody says "stop the games".
6. **Emulators that are not free software**: Mega Drive, Master System and Game Gear only come with `GAMES_NON_FREE=yes`. Their emulator forbids commercial use.
7. **Gamepads by name**: each gamepad's USB id stands in `access.yml`. `make add-gamepad` finds it and writes it. A Bluetooth gamepad needs its USB dongle or cable. A new gamepad is a new access, so the owner deploys it.
8. **Lost gamepad**: the game pauses, and Start goes on when the gamepad is back. After 60 seconds without any gamepad it is saved and the menu comes back. Started again, it goes on where it stopped. A dongle that stays awake while the gamepad behind it is empty cannot be noticed. Incus takes the folder `/dev/input` away with the last gamepad, and the menu would then never see one again. So the install puts a folder of its own inside, and `/dev/input` stays.
9. **Crash**: a crashed game brings back the menu. The spot where it was cut off before is then dropped, because it may be what crashed; its saves stay. A crashed menu starts again, and stops with an error after three crashes in a row.
10. **Memory**: the models of the local AI leave the memory while the menu is on, not only while a game runs. Between two games they would come back for a minute and leave again. They return when the menu ends.
11. **Names of game files**: a name with a backtick, a pipe, a backslash, a control character or a word like `%THIS%` is refused at the start, because the menu does not protect them on their way through the shell. Two games of a platform with the same name are refused too, because both would write the same saved game. Every other name works.
12. **Score**: a program keeps it, not the language model. State is one JSON file with one night; the next night replaces it. A name is a nickname the player chooses. The file stays in the box, and a player who asks is deleted from it. The conversation with walle is outside of that: his chat history and the model that answers know the nickname too.

## Approach

```mermaid
flowchart TD
    A["🧍 Somebody says: games"] --> B["⌨️ walle-screen run<br>walle-tv-games.service"]
    B --> C{"🔎 Projector, folders<br>and games there?"}
    C -- "no" --> D["❌ Error that names what is missing,<br>the face comes back"]
    C -- "yes" --> E["🖼️ Menu with big pictures"]
    C -- "yes" --> M["🧠 Local AI models leave the memory"]
    E -- "game chosen" --> F["🎮 Game, saves every 10 seconds"]
    F -- "Start and Select" --> E
    F -- "game crashed" --> E
    F -- "no gamepad for 60 seconds" --> G["💾 Save the game and the spot"]
    G --> E
    E -- "somebody says: stop the games" --> H["🙂 The face comes back"]
    H --> N["🧠 Models come back"]
    A --> P["🏆 Game night: nicknames and points"]
    P --> Q["📋 walle says who won,<br>the table is on the projector"]
    H --> Q
```

## Acceptance Criteria

- [ ] `install.sh` runs twice on Debian 13 arm64. The second run changes nothing.
- [x] A download that is not the pinned one stops the install with its name, and nothing is installed.
- [ ] The unit shows the menu full screen with the games of the shared folder.
- [ ] A save made in a game is in `<root>/saves/<platform>/` while the game still runs.
- [ ] After a game ends or crashes the menu is back, never a black screen.
- [ ] After a gamepad is lost for the set time the game is saved and the menu is back. The game goes on where it stopped.
- [x] Two games of a platform with the same name stop the start with both names. A game whose saved game cannot be written does not start and says why.
- [ ] Neither the button code of the menu nor the home button of a gamepad opens any settings.
- [ ] Stopping the unit in a game saves the game first and takes less than 30 seconds.
- [x] A missing folder, setting, projector or game ends with an error that names it.
- [ ] The games cannot open the camera, the microphone or a network connection.
- [ ] `make add-gamepad` prints the name and id of the gamepad that was plugged in, writes both files once and tells the owner to deploy. Any other USB device is refused.
- [ ] While the menu is on no local model is in the memory. Afterwards the same models are back.
- [ ] A game night survives a restart. A wrong entry and a wrong name can be taken back. A player who asks is gone from the file. No nickname is in the log of `sudo`.
- [ ] No game, key or BIOS file and no address of a game site is in the repository.

### Tests

- **Unit** (`python -m unittest discover -s tests -t .`): the platform folders against the lists of ES-DE and of the browser games; the menu's settings and refused names; start, end, crash, stop and lost gamepad with a stand-in emulator; the model unloader with a stand-in server; the install script on a stand-in system, twice, with a wrong download and a wrong package; the scripts that start and stop the menu; the gamepad finder with recorded device data; the score program with a wrong entry taken back.
- **Integration** (on a developer machine): see the next section.
- **E2E** (on the Pi): the steps of [tests/on-pi/tv-games.md](../../tests/on-pi/tv-games.md) with the real projector and a real gamepad.

## What was tried and what was not

The games were two free ones: [µCity](https://github.com/AntonioND/ucity) (GPL 3 or later) and [Libbet and the Magic Floor](https://github.com/PinoBatch/libbet) (zlib licence).

![The menu with the platforms, the list with µCity, the running game, and the city after it was saved](../look/games.png)

The picture comes from the emulated arm64 machine below. It shows the theme that comes with ES-DE.

| Where | What came out |
| --- | --- |
| Debian 13 arm64 container, emulated processor | The install script ran twice, the second time without a change. The menu listed both games with their pictures. A city saved in µCity was in the shared folder after 10 seconds. Start and Select, then the menu was back |
| A whole arm64 machine, emulated, Debian 13 with Incus and an unprivileged box | The unit drew on the machine's own screen through `/dev/dri`. A simulated USB gamepad was passed in by its id, plugged in while the menu ran, and worked. Pulled out and put back eight times in the menu, it came back each time. In a game it paused the game, and Start went on; left out for longer, the game was saved, the menu came back, and the game went on later where it had stopped. The games did not see a stand-in camera and microphone, also after the camera was taken away and came back, and could open no internet connection. A city saved in µCity was in the shared folder while the game still ran. A games folder the box could only read worked. Seven stops within 20 seconds after the start all ended in order |
| Debian 13 on a PC | After each of these the menu was back or an error named the cause: killed emulator, killed menu, stop in the menu, stop in a game, a games folder that vanished, five odd file names |

Not tried, because it needs the real Pi: the graphics chip, HDMI sound, a real gamepad, the real speed, and the time of the install.

### How much memory it needs

Measured in the emulated arm64 box with a Game Boy Color game at 1280x720. The number for each program is its share of the memory, `Pss` in `/proc/<pid>/smaps_rollup`.

| | Menu | cage and Xwayland | Emulator | Starter | Sum |
| --- | --- | --- | --- | --- | --- |
| Menu alone | 174 MB | 121 MB | | | 296 MB |
| Menu and game | 194 MB | 112 MB | 97 MB | 11 MB | 415 MB |

The kernel's own count for the unit, `memory.peak`, was 287 MB; it leaves out what other programs share. So the games need less than half a gigabyte. The box has 6 GB. Core keeps a loaded model in the memory for good, and the [example settings](../../inventory/vars.example.yml) let the local AI take up to 4 GB. That is why the models leave. [Step 9 on the Pi](../../tests/on-pi/tv-games.md) measures it again with the real screen.
