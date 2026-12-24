# Your own old games on the projector

Pick up a gamepad and tell walle "games". A menu with big pictures shows the games you own. At the end of the evening walle knows who won.

![The menu with the platforms, the list with a free game, and the game itself](../look/games.png)

You bring the games: copies you made of games you own. walle never downloads one and never tells anybody where to find one.

## What you need

- walle, built with the [setup guide](../guide/setup.md), and a projector or TV on his HDMI plug.
- A USB gamepad, or a wireless one with its USB dongle. Bluetooth alone does not work yet.
- A core checkout whose role `svc-virt-incus` knows `devices.hotplug`. Today that is the branch `feature/walle` of the owner's fork.
- Room for the games in walle's box.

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

Ask walle: "Install the games menu." His skill `walle-game-play` holds the steps. He asks you for these settings:

| Setting | What to answer |
| --- | --- |
| `GAMES_ROMS_DIR` | the folder of your games, for example `/srv/games/roms` |
| `GAMES_SAVES_DIR` | the folder of the saved games, for example `/srv/games/saves`; give the browser games the same one |
| `GAMES_PICTURES_DIR` | the folder of the pictures, for example `/srv/games/pictures` |
| `GAMES_NON_FREE` | `yes` for Mega Drive, Master System and Game Gear. Their emulator may not be used to earn money. At home that is fine |
| `GAMES_OLLAMA_CONTAINER` | the container of your local AI, normally `ollama`, or `none` |
| `GAMES_SOUND_DEVICE` | `default:CARD=vc4hdmi0` for the first HDMI plug, `default:CARD=vc4hdmi1` for the second |

All three are folders as the box sees them. Games and pictures may lie on a disk the box can only read; then you make the folders of step 3 there yourself. The saved games need a folder walle can write.

The settings live in `/etc/walle/games.env` inside the box. Every line there has a comment. When `walle-screen` is installed, `walle-tv-games.service` must stand in `SCREEN_RUN_UNITS` in `/etc/walle/screen.env`.

## 3. Copy your games in

The install made one folder for each platform. The name of the folder counts. On your control computer, keep `make tunnel` open in one terminal. In a second one, copy a folder of games, here the one for the Game Boy, with `PI_HOST` and `INSTANCE_HOST` from your `config.env`:

```bash
chmod -R a+rX ~/my-games/gb
incus file push --recursive ~/my-games/gb <PI_HOST>:<INSTANCE_HOST>/srv/games/roms/ --project home-<INSTANCE_HOST>
```

| Folder | Platform | Files |
| --- | --- | --- |
| `nes` | Nintendo Entertainment System | `.nes`, `.unf`, `.unif`, `.zip` |
| `snes` | Super Nintendo | `.sfc`, `.smc`, `.zip` |
| `gb` | Game Boy | `.gb`, `.zip` |
| `gbc` | Game Boy Color | `.gbc`, `.gb`, `.zip` |
| `gba` | Game Boy Advance | `.gba`, `.zip` |
| `virtualboy` | Virtual Boy | `.vb`, `.vboy`, `.zip` |
| `wonderswan` | WonderSwan | `.ws`, `.zip` |
| `wonderswancolor` | WonderSwan Color | `.wsc`, `.zip` |
| `megadrive` | Mega Drive, only with `GAMES_NON_FREE=yes` | `.md`, `.gen`, `.smd`, `.bin`, `.zip` |
| `mastersystem` | Master System, only with `GAMES_NON_FREE=yes` | `.sms`, `.zip` |
| `gamegear` | Game Gear, only with `GAMES_NON_FREE=yes` | `.gg`, `.zip` |

New games appear when the menu starts the next time.

**Names.** Give every game of a platform its own name, also in subfolders and with different endings. The saved game carries the name of the game, so `Zelda.gb` and `Zelda.zip` would overwrite each other. The menu does not start until one of them has another name.

**Pictures.** Put a photo of the box or a screenshot into `<pictures>/<platform>/covers/`, with the same name as the game. For `snes/My Game.sfc` that is `snes/covers/My Game.png`. Copy them with the same command, into `/srv/games/pictures/`. A game without a picture shows its name.

**A BIOS file.** None of the platforms above needs one. These do, and they are not in the menu yet: Famicom Disk System, Mega CD, PC Engine CD, PlayStation, Saturn, Neo Geo. When one of them is added, you must bring the file from your own console. walle does not look for it, and no such file belongs in this repository.

## 4. Play

| You want | You do |
| --- | --- |
| start | tell walle "games" |
| choose | stick or cross, then the lower button |
| leave a game | Start and Select together |
| end the evening | tell walle "stop the games" |

A game that knows how to save writes its save within ten seconds. When walle ends a game himself, he also keeps the exact spot, and the game goes on there next time.

**An empty battery.** The game pauses. Plug the gamepad in within a minute and press Start to play on. Otherwise the game is kept and the menu comes back. Some dongles stay awake while the gamepad is empty; then the game just waits for you.

**walle answers slower while you play.** The models of his local AI make room for the games and come back afterwards.

## 5. Who won?

Tell walle "game night". Every player picks a nickname. Then say "point for Fox" or "Fox won", and "take that back" when it was wrong. "Show the table" puts it on the projector. "That is it for tonight" ends the evening, and walle says who won.

The score file stays in walle's box and holds one evening. The next one replaces it. "Delete my name, Fox" takes Fox out of it at once. What you say to walle is a conversation like any other: it stays in his chat history, and the AI model that answers him reads it, also one in the cloud. So take a nickname that says nothing about you. A backup of walle's data keeps the file until that backup is gone.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| The menu does not start | Ask walle why. He reads the reason from `journalctl -u walle-tv-games.service` |
| "no game in ..." | The folder is empty, or the games are in a folder with another name |
| "... holds a backtick, a pipe, ..." | Rename that file |
| "... have the same name ..." | Rename one of the two games, and its picture with it |
| A game goes back to the menu at once | Ask walle why. Often its saved game belongs to another program and cannot be written. He can allow it |
| You cannot leave the menu | It has no button for it, so that nobody ends the evening by accident. Tell walle "stop the games" |
| The gamepad does nothing | Step 1 again. A gamepad with two modes needs its X mode |
| Buttons are swapped in the menu | Tell walle "swap the buttons of the games menu". The menu itself shows no settings for it, so that no guest changes them |
| No sound | Change `GAMES_SOUND_DEVICE` to the other HDMI plug |

## Updates

RetroArch and the emulators come from Debian and are updated with the rest of the box. The menu itself has one fixed version. A new one is a change of one line in [downloads.tsv](../../inner/skills/home/walle-game-play/box/downloads.tsv), and the install once more.

Why it is built this way: [requirement 004](../requirements/004-tv-games.md).
