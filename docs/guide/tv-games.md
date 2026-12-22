# Your own old games on the projector

Pick up a gamepad and tell walle "games". A menu with big pictures shows the games you own. At the end of the evening walle knows who won.

You bring the games: copies you made of games you own. walle never downloads one and never tells anybody where to find one.

## What you need

- walle, built with the [setup guide](setup.md), and a projector or TV on his HDMI plug.
- A USB gamepad, or a wireless one with its USB dongle. Bluetooth alone does not work yet.
- A core checkout whose role `svc-virt-incus` knows `devices.hotplug`. Today that is the branch `feature/walle` of the owner's fork.
- A folder your box can reach, for example on walle's home disk.

## 1. Let walle use your gamepad

On your control computer:

```bash
make add-gamepad
```

1. Unplug the gamepad from walle's Pi and press Enter.
2. Plug it in and switch it on. The command shows its name and its id, and writes both into `access.yml` and your live inventory.
3. Run `make check-inventory`, then `make deploy-pi`. Only after that deploy does the gamepad reach walle.

Do this once for each model of gamepad. Two of the same model need it once.

> [!NOTE]
> The command takes only devices with gamepad buttons. A USB stick or a keyboard is refused, so nothing else gets into the box by accident.

## 2. Install the games menu

Ask walle: "Install the games menu." His skill `tv-games` holds the steps. He asks you for these settings:

| Setting | What to answer |
| --- | --- |
| `GAMES_ROMS_DIR` | the folder of your games, for example `/srv/homedisk/games/roms` |
| `GAMES_SAVES_DIR` | the folder of the saved games, for example `/srv/homedisk/games/saves`; give the browser games the same one |
| `GAMES_PICTURES_DIR` | the folder of the pictures, for example `/srv/homedisk/games/pictures` |
| `GAMES_NON_FREE` | `yes` for Mega Drive, Master System and Game Gear. Their emulator may not be used to earn money. At home that is fine |
| `GAMES_OLLAMA_CONTAINER` | the container of your local AI, normally `ollama`, or `none` |
| `GAMES_SOUND_DEVICE` | `default:CARD=vc4hdmi0` for the first HDMI plug, `default:CARD=vc4hdmi1` for the second |

The settings live in `/etc/walle/games.env` inside the box. Every line there has a comment. When `walle-screen` is installed, `walle-tv-games.service` must stand in `SCREEN_RUN_UNITS` in `/etc/walle/screen.env`.

## 3. Copy your games in

The install made one folder for each platform. The name of the folder counts.

| Folder | Platform | Files |
| --- | --- | --- |
| `nes` | Nintendo Entertainment System | `.nes`, `.unf`, `.unif`, `.zip` |
| `snes` | Super Nintendo | `.sfc`, `.smc`, `.zip` |
| `gb` | Game Boy | `.gb`, `.zip` |
| `gbc` | Game Boy Color | `.gbc`, `.gb`, `.zip` |
| `gba` | Game Boy Advance | `.gba`, `.zip` |
| `virtualboy` | Virtual Boy | `.vb`, `.vboy`, `.zip` |
| `wonderswan`, `wonderswancolor` | WonderSwan | `.ws`, `.wsc`, `.zip` |
| `megadrive` | Mega Drive, only with `GAMES_NON_FREE=yes` | `.md`, `.gen`, `.smd`, `.bin`, `.zip` |
| `mastersystem`, `gamegear` | Master System and Game Gear, only with `GAMES_NON_FREE=yes` | `.sms`, `.gg`, `.zip` |

**Pictures.** Put a photo of the box or a screenshot into `<pictures>/<platform>/covers/`, with the same name as the game. For `snes/My Game.sfc` that is `snes/covers/My Game.png`. A game without a picture shows its name.

**A BIOS file.** None of the platforms above needs one. These do, and they are not in the menu yet: Famicom Disk System, Mega CD, PC Engine CD, PlayStation, Saturn, Neo Geo. When one of them is added, you must bring the file from your own console. walle does not look for it, and no such file belongs in this repository.

## 4. Play

| You want | You do |
| --- | --- |
| start | tell walle "games" |
| choose | stick or cross, then the lower button |
| leave a game | Start and Select together |
| end the evening | Start, then "Quit ES-DE", or tell walle "stop the games" |

A game that knows how to save writes its save within ten seconds. When walle ends a game himself, he also keeps the exact spot, and the game goes on there next time.

**An empty battery.** The game pauses. Charge or plug in the gamepad within a minute and play on. Otherwise the game is kept and the menu comes back. Some dongles stay awake while the gamepad is empty; then the game just waits for you.

**walle answers slower while you play.** The models of his local AI make room for the games and come back afterwards.

## 5. Who won?

Tell walle "game night". Every player picks a nickname. Then say "point for Fox" or "Fox won", and "take that back" when it was wrong. "Show the table" puts it on the projector. "Good night, who won?" ends the evening.

The nicknames stay in walle's box. "Forget Fox" deletes one at once from every evening. They are part of a backup of walle's data until that backup is gone.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| The menu does not start | Ask walle why. He reads the reason from `journalctl -u walle-tv-games.service` |
| "no game in ..." | The folder is empty, or the games are in a folder with another name |
| "... holds a backtick, a pipe, a backslash or a control character" | Rename that file |
| The gamepad does nothing | Step 1 again. A gamepad with two modes needs its X mode |
| Buttons sit in the wrong place in the menu | Press Up, Up, Down, Down, Left, Right, Left, Right, B, A in the list of games. Then Start, "Input device settings". This opens the full settings until the next start |
| No sound | Change `GAMES_SOUND_DEVICE` to the other HDMI plug |

## Updates

RetroArch and the emulators come from Debian and are updated with the rest of the box. The menu itself has one fixed version. A new one is a change of one line in [downloads.tsv](../../inner/skills/home/tv-games/box/downloads.tsv), and the install once more.

Why it is built this way: [requirement 004](../requirements/004-tv-games.md).
