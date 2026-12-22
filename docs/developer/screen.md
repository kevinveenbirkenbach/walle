# Screen

The owner's page is [guide/screen.md](../guide/screen.md), the requirement is [003](../requirements/003-screen.md), and walle's own rules are in [his skill](../../inner/skills/home/screen/SKILL.md). This page explains how the screen is built, why, and what was measured.

![Twelve pictures of the screen: the seven states, a card, the dead film page, an alarm, a photo and a card in guest mode](../look/screen.png)

A recording of idle, listening, thinking and speaking in a row, taken from the real kiosk, is [screen.mp4](../look/screen.mp4).

## Parts

| Part | Runs as | What it does |
| --- | --- | --- |
| `walle-screen.service`, the director | root | reads the projector's plug every second, starts and stops the kiosk, hands the screen to a listed unit, sends HDMI-CEC |
| `walle-screen-kiosk.service`, the kiosk | `walle-screen` | `cage` with one full-screen browser, and a page server on `127.0.0.1` |
| `walle-screen`, the command | root or a member of the group `walle-screen` | checks the wish and writes `/run/walle-screen/control.json` |

The browser never runs as root. The director never draws. The command starts nothing; it writes one file and the two services follow it.

| File | Holds |
| --- | --- |
| `scripts/screen/config.py` | every setting, its type and the values that are impossible |
| `scripts/screen/control.py` | the control file: read, check, replace by rename under a lock |
| `scripts/screen/state.py` | the reader of `/run/walle/state.json` |
| `scripts/screen/cli.py` | the command |
| `scripts/screen/director.py` | plug, kiosk, native program, HDMI-CEC |
| `scripts/screen/projector.py`, `reach.py` | the connector's status file, `cec-ctl`, and "does this address answer" |
| `scripts/screen/kiosk/session.py` | starts the browser and brings the face back |
| `scripts/screen/kiosk/server.py`, `frame.py`, `photos.py` | the page server, the black rule, the photo list |
| `scripts/screen/box/` | the two units, the start script, the command wrapper, the installer, the settings example |
| `inner/screen/` | the page: plain HTML, CSS, SVG and JavaScript, no build step |

## How a switch travels

1. `walle-screen show photos` checks the wish. For films and games it asks the address first. For photos it looks into the folder.
2. It replaces `control.json`. The file holds `show`, `run`, `card`, `alarm`, `card_until` and `news`.
3. The director reads it every second. The session reads it twice per second and starts the browser again when the address changes. The page server reads it four times per second and sends the page a new frame.
4. The page draws the frame. It asks for nothing but its own files, the frames and the photos.

The shared file `/run/walle/state.json` is only read, by the page server. A missing or broken file, a wrong shape or an unknown word means `idle`.

## Rules that keep it safe

- **The browser finds one host.** It is started with a resolver rule that maps every name to "not found", except the host it is meant to show. For the face that is `127.0.0.1`. For films and games it is the host of the address plus the hosts in `SCREEN_HOSTS`. It also ignores any proxy. A browser's own calls to its maker never leave the box this way.
- **The page may load only itself.** The page server sends a content security policy with `default-src 'none'` and `'self'` for scripts, styles, pictures and frames of data. The page has no inline script, no inline style and no link to the outside.
- **The page server listens on the box alone.** It binds `127.0.0.1`. It serves files of two folders only, by plain name, with a fixed list of endings. A name with a slash or a leading dot is not found.
- **Cards are text.** A card holds at most 120 printable characters. The page writes it as text, never as markup.
- **A film is never covered.** `say` is refused while films, games or a native program are on. Only `--alarm smoke`, `water` and `fire` take the screen, and a plain card never replaces a warning that is still shown.
- **A list for native programs.** `run` takes only units of `SCREEN_RUN_UNITS`. The director checks the list again before it starts anything, because the control file is writable by a group.
- **One writer at a time.** The control file is replaced by rename while a lock on its folder is held. A reader never sees half a file.
- **No secret.** The settings file holds addresses and paths, no token. The film page is signed in by a human; the browser profile in `/var/lib/walle-screen/profile` keeps that, and only the user `walle-screen` may read it.

## The return to the face

| What happens | What follows |
| --- | --- |
| the browser ends or is killed | the session sets `show` back to `face` and starts the browser at once; a browser that dies again and again is started after growing pauses of at most 30 seconds |
| the film or games address stops answering three times in a row, asked every ten seconds | the face comes back with a card |
| the face page stops listening for 40 seconds | the browser is started again |
| a native program ends, crashes or never starts | the director starts the kiosk again |
| the compositor ends | systemd stops what is left of the kiosk and starts it again after two seconds |
| the plug is pulled | the kiosk stops; the wish is kept and shows once the plug is back |

## The face

The face is one inline SVG on a 16:9 stage. The stage is measured in hundredths of its height, so 1280x720 and 1920x1080 show the same picture. `body[data-state]` selects the shapes of a state. Every state has its own eyes or mouth, its own sign and its own words, so colour is never the only difference.

No state runs an endless animation. A timer steps the waves, the thought bubbles and the mouth two to six times per second, and blinks and glances come from timers too. Between two steps the browser draws nothing. With `prefers-reduced-motion` no timer of the face runs and no transition is set; photos change without a fade.

## The seat

A compositor wants a seat. The box has no virtual terminal, no logind seat and no input device. So `cage` runs with `LIBSEAT_BACKEND=noop`, which opens the graphics card directly, and with `WLR_LIBINPUT_NO_DEVICES=1`.

The fallback is `seatd` that is not bound to a virtual terminal. It needs the package `seatd`, the line `Environment=SEATD_VTBOUND=0` in a drop-in for `seatd.service`, and `SCREEN_SEAT=seatd` in the settings. The user `walle-screen` is already in the group `video`, which may use the seat.

## What was measured

All of this ran on a cloud machine with four x86 cores at 2.1 GHz, without a graphics card, in a container without systemd. The kiosk was the real one: `kiosk.sh`, `cage` 0.1.5 with the headless backend, the session and a real Chromium.

**Screenshots.** 17 scenes at 1920x1080 and at 1280x720, taken through the real command: the seven states, a short and a long card, a card in guest mode, the dead film page, the three alarms, photos, photos with a card, and off. Each one was looked at. The same 34 were taken again with reduced motion.

**Text.** Measured in the page at both sizes, every scene: the smallest capital letter is 50 pixels high at 1080 lines, with a font size of 68 pixels. The lowest contrast is 7.96:1, the yellow title on the red alarm ground. Nothing reaches outside the picture.

**Movement.** Without reduced motion the page changes in listening, thinking and speaking, and the idle face blinked six to seven times in 30 seconds and glanced aside. With reduced motion eight pictures over five seconds are the same picture in every state.

**Killed browser.** `kill -9` on the browser, five times in a row: the face page listened again after 1.2 to 1.5 seconds. On a film page: 1.3 seconds, with the card "The films stopped."

**Network cut.** The whole kiosk ran in a network namespace with only the loopback device. Face, states, a card, photos, off and the kill test worked. `show films` and `show games` were refused within a second with exit code 1 and a card.

**Reach of the browser.** A network log of the face browser showed connections to `127.0.0.1` only and no name lookup. Without the resolver rule the same browser made 26 connections to the name server.

**Seat.** `cage` opened a session with the `noop` seat and with `seatd` under `SEATD_VTBOUND=0`. With logind it failed, as it would in the box. The graphics card itself could not be proved: this machine has none.

**Cost.** The processor time of every process of the kiosk was read from `/proc` over 60 seconds per state, at 1920x1080. This machine draws everything in software, the compositor included.

| State | Percent of one core here | Scaled to one Pi 5 core |
| --- | --- | --- |
| idle | 3.5 | 2.6 |
| listening | 7.2 | 5.3 |
| thinking | 5.4 | 4.0 |
| speaking | 6.0 | 4.5 |
| muted | 1.1 | 0.8 |
| photos, 12 megapixels each, one every 20 seconds | 5.1 | 3.8 |

The scale is the single-thread 7-Zip benchmark: 2374 MIPS here, measured with `7z b -mmt1`, against 3196 to 3305 MIPS for a Pi 5 at 2.4 GHz in the public sbc-bench table. So one core here does about 0.74 of the work of one Pi 5 core, and the numbers were multiplied by 0.74. This is a rough scale: the processors differ in kind, and the Pi may draw with its graphics chip or in software. Guest and hot are as still as muted; at 1280x720 they cost 0.4 and 0.5 percent here. Even the unscaled numbers stay below half of the limit of 15 percent. Before the timers replaced the endless animations, listening cost 43 percent here; that is why they were replaced. Step 10 of [the on-pi test](../../tests/on-pi/screen.md) measures the real number.

## Not proved here

- The real projector: the graphics card with the `noop` seat, the plug file in `/sys`, and HDMI-CEC. Steps 1, 2 and 9 of the on-pi test prove them.
- The calls to `systemctl`: the tests use a stand-in. Steps 2, 7 and 9 prove start and stop of the kiosk.
- The browser's own sandbox inside the container. When Chromium does not start, `journalctl -u walle-screen-kiosk` says so, and `SCREEN_BROWSER_FLAGS=--no-sandbox` is the way out. The box is already the fence around the browser.
- Sound of films. The user `walle-screen` is in the group `audio`; which device a film uses is not set here.
- `run` with a real program. No native program exists yet.
- HDMI-CEC needs `/dev/cec0` in the box. That is a new device in `access.yml` and the owner's decision. Without it `off` shows black and the projector stays on.
