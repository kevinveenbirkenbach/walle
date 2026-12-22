---
name: tv-games
description: Show the household's own games on the projector, played with a gamepad. Use when somebody says "games", wants to play on the big screen, wants to stop, has a gamepad that does nothing, or when the menu must be installed or updated.
---

# Games on the projector

A menu with big pictures shows the games this household owns. It is one systemd unit, `walle-tv-games.service`. The menu is ES-DE, the emulator is RetroArch.

## Start

1. Somebody says "games": run `walle-screen run walle-tv-games.service`. It stops your face first and brings it back when the menu ends.
2. When `walle-screen` is not installed yet: `sudo systemctl start walle-tv-games.service`.
3. Wait ten seconds, then `systemctl is-active walle-tv-games.service`. `active`: say "The games are on. Pick up a gamepad." Anything else: see "When it does not work".

While the menu is on, the models of your local AI are out of the memory. You answer slower or through another model until the game is over. Say so when somebody waits for you.

## Play and stop

- Stick or cross: choose. The lower button starts the game.
- Start and Select together end the game. The menu comes back.
- The game saves on its own, into the folder the browser games use too.
- Start in the menu, then "Quit ES-DE", ends the evening. Or somebody says "stop the games": `walle-screen show face`, without `walle-screen` it is `sudo systemctl stop walle-tv-games.service`. The running game is saved first.

Never stop a running game because you want the screen. Ask the players.

## Who won

The menu does not know who won. The skill `game-night` keeps the score.

## When it does not work

Read `journalctl -u walle-tv-games.service -n 30 --no-pager`. A line with `FAIL:` names what is missing and what to do. Tell it in one sentence.

| What you see | What it means |
| --- | --- |
| "no game in ..." | The folder is empty. The owner copies his own games into `<roms>/<platform>/`. |
| "the folder ... is missing" | The disk is not plugged in. |
| "no connector ... is connected" | The projector is off or unplugged. |
| The menu is on, the gamepad does nothing | The owner has to allow this gamepad once: `make add-gamepad` on the control computer, then a deploy. You cannot do it from inside the box. |
| The gamepad went silent in a game | Its battery is empty. The game waits, then the menu comes back. The game goes on where it stopped when it is started again. |

## Install or update

1. Copy this skill out of your container: `sudo rm -rf /root/tv-games && sudo docker cp hermes:${HERMES_SKILL_DIR} /root/tv-games`
2. First time only: `sudo install -D -m 644 /root/tv-games/box/games.env.example /etc/walle/games.env`, then fill in every empty value. The line above each value says what it is.
3. `sudo bash /root/tv-games/install.sh /etc/walle/games.env`. The last line starts with `OK:` and counts the changes. A second run counts 0.
4. Add `walle-tv-games.service` to `SCREEN_RUN_UNITS` in `/etc/walle/screen.env`, when that file exists.

## What you never do

- You never look for games, download one, or tell somebody where to find one. Only the owner puts games into the folder, his own copies of games he owns.
- You never search for a BIOS file or a key. When a platform needs one, the owner brings it.
- You never delete a game, a save or a picture.
