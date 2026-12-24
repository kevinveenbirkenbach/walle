# Screen

The owner's page is [household/screen.md](../household/screen.md), the requirement is [003](../requirements/003-screen.md), and walle's own rules are in [his skill](../../inner/skills/home/walle-screen-switch/SKILL.md). This page explains how the screen is built, why, and what was measured.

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
| `scripts/household/screen/config.py` | every setting, its type, its bounds and the values that are impossible |
| `scripts/household/screen/control.py` | the control file: read, check, replace by rename under a lock |
| `scripts/household/screen/files.py` | opens a file that a less trusted user may have put there: no link, no pipe, a size limit |
| `scripts/household/screen/state.py` | the reader of `/run/walle/state.json` |
| `scripts/household/screen/cli.py` | the command |
| `scripts/household/screen/director.py` | plug, kiosk, native program, HDMI-CEC |
| `scripts/household/screen/service.py` | the start that the director and the session share: stop signals, settings, one error line |
| `scripts/household/screen/projector.py`, `reach.py` | the connector's status file, `cec-ctl`, "does this address answer" and "where does it send the browser" |
| `scripts/household/screen/kiosk/session.py` | starts the browser and brings the face back |
| `scripts/household/screen/kiosk/server.py`, `frame.py`, `photos.py` | the page server, the black rule and the guest rule, the photo list |
| `scripts/household/screen/kiosk/caller.py`, `keys.py` | who owns the other end of a local connection; the nine keys and the command of the virtual keyboard |
| `scripts/household/screen/box/` | the two units, the start script, the command wrapper, the installer, the settings example, the states run of the on-pi test |
| `inner/screen/` | the page: plain HTML, CSS, SVG and JavaScript, no build step |

## How a switch travels

1. `walle-screen show photos` checks the wish. For films and games it asks the address first and follows where the address sends the browser, as far as the browser may go. For photos it looks into the folder and asks the page server how many pictures the user `walle-screen` can read.
2. It replaces `control.json`. The file holds `show`, `run`, `card`, `alarm`, `card_until`, `news`, `guests`, `keys`, `keys_at` and `asked`. `asked` is the time at which the last command began. A command whose check took time is thrown away when a command that began later has written meanwhile: the slow one ends with an error and the later one stays. What the kiosk or the director write does not count as a command.
3. The director reads it every second. The session reads it twice per second and starts the browser again when the address changes. Before a film or games address it asks whether a web server answers there, and it never waits for that answer inside a round. The page server reads it four times per second and sends the page a new frame.
4. The page draws the frame. It asks for nothing but its own files, the frames and the photos.

The shared file `/run/walle/state.json` is only read, by the page server. A missing or broken file, a wrong shape or an unknown word means `idle`.

## Rules that keep it safe

- **The browser finds one host.** It is started with a resolver rule that maps every name to "not found", except the host it is meant to show. For the face that is `127.0.0.1`. For films and games it is the host of the address plus the hosts in `SCREEN_HOSTS`. It also ignores any proxy, and WebRTC may send no packet of its own. A browser's own calls to its maker never leave the box this way. The command and the session never ask a host the browser may not find: a redirect to such a host is read, not followed. Across the hosts the browser may find they follow the way to its end, so a sign-in server that is down counts as no answer.
- **The page may load only itself.** The page server sends a content security policy with `default-src 'none'` and `'self'` for scripts, styles, pictures and frames of data. The page has no inline script, no inline style and no link to the outside.
- **The page server listens on the box alone.** It binds `127.0.0.1`. It serves files of two folders only, by plain name, with a fixed list of endings. A name with a slash or a leading dot is not found, and neither is a link, a pipe or a folder. A request under any other host name than `127.0.0.1` with its port is refused, so no outside page can talk to it through the browser.
- **Only the kiosk reads what the screen shows.** The frames, the photo list and the photos go only to a caller that runs as the kiosk's own user. The server looks the caller up in the kernel's socket table. Any other user of the box gets a refusal, root too. `/health` and the number of pictures stay open, because the command needs them. Photos are served only while photos are on the screen. A picture is sent in small blocks and never read whole; a file above 64 megabytes is left out.
- **Guests see no photos by themselves.** In guest mode running photos give way to the face with the guest sign, and come back when the guests have left. Photos that somebody asks for during the visit are shown for that visit only, with the guest sign above them. A visit that the kiosk saw lasts until the state says `idle`, `listening` or `muted`, with a writer or a start in the file. Another state such as `hot`, or a file that cannot be read, does not end it. A kiosk that starts while the state is none of these three takes guests for there.
- **Addresses are web addresses.** The command and the session open `http` and `https` only, also at the end of a redirect. The settings refuse an address with a user name, a password, a question mark, a hash sign, a semicolon or a percent sign, and never repeat it in the error. No program prints an address: an error names the setting, and the journal names only the host. A secret that looks like a plain path cannot be told from a path, and the browser's command line holds the address. So the address must hold no secret; the guide says so.
- **Keys, not text.** `walle-screen press` takes nine named keys, at most twenty per command, and only while films or games are on. The session passes them to `wtype` once, within ten seconds, and never again after a restart. It waits four seconds after a page opened, runs one keyboard at a time, stops it when the page changes, and clears the keys it took. The command waits until the keys sent before are taken, so two commands in a row lose nothing. Nothing can type a letter, so nothing can type a password.
- **Cards are text.** A card holds at most 120 printable characters. The page writes it as text, never as markup. `say -` reads the words from standard input, because every user of the box can read the arguments of a command.
- **A film is never covered.** `say` is refused while films, games or a native program are on. Only `--alarm smoke`, `water` and `fire` take the screen, and a plain card never replaces a warning that is still shown. While a warning is shown, only `show face` and a new warning are taken, and whatever fails meanwhile leaves the warning in its place.
- **A list for native programs.** `run` takes only units of `SCREEN_RUN_UNITS`. The director checks the list again before it starts anything, because the control file is writable by a group. A value in that file that does not look like a unit name makes the whole file count as broken.
- **One writer at a time.** The control file is replaced by rename while a lock on its folder is held. A reader never sees half a file. A lock that another program keeps ends with an error after five seconds; the director then tries again in its next round.
- **Nothing in a shared folder is trusted.** The run folder is writable by a group and the photo folder by whoever fills it. So the control file, the state file and every picture are opened only as regular files, never through a link and never waiting on a pipe, and the two JSON files only up to 16 kilobytes. A draft gets a random name that nothing can stand in for. A broken control file starts again with the face, and so does one that is closed to the group or has a folder in its place. No writer stores a file that a reader would refuse.
- **Python loads only its own code.** Every program starts with `python3 -P -B`. With `-P` a file in the folder somebody stands in is never imported. With `-B` no program writes bytecode, so no user can plant code for root. The installer removes old bytecode and leaves the code owned by root and closed to everybody else. No unit loosens the file mask.
- **The kiosk sees two kinds of device.** The box passes camera, microphone, GPIO and sound to one group. The kiosk unit therefore gets a private `/dev` that holds only the graphics card and the sound outputs. The account `walle-screen` itself is in no device group; an installer run takes an account of an earlier install out of them.
- **One owner of the screen.** The director starts the kiosk or a native program only after it saw that the other one stopped. A unit that does not stop keeps the screen, the director says so in the journal and tries again every second. A start that still waits is called off before the face returns, and a state that systemd does not tell counts as "still there". `off` reaches the projector also while a unit is stuck.
- **A message to the projector counts once it was acknowledged.** Every new command and every alarm sends one, a plain card and a start of the director send none, because nobody wants a projector to light up at night. Without an answer the director tries five times, ten seconds apart, and then gives up. An alarm during `off` leaves `show` on `off`; the page shows the face while the alarm lasts. A new plug signal during `off` sends nothing, since somebody may have switched the projector on by hand.
- **systemd owns the kiosk's folders.** `/var/lib/walle-screen` and `/run/walle-screen-kiosk` are made by the kiosk unit for the user `walle-screen`. The installer, which runs as root, creates nothing below them.
- **No secret.** The settings file holds addresses and paths, no token. The film page is signed in once, see [the guide](../household/screen.md); the browser profile in `/var/lib/walle-screen/profile` keeps that, and only the user `walle-screen` may read it.

## The return to the face

| What happens | What follows |
| --- | --- |
| the browser ends or is killed | the session sets `show` back to `face` and starts the browser at once, with a card that says what stopped when films, games or photos were on; `off` stays off; a browser that dies again and again is started after growing pauses of at most 30 seconds |
| a switch from a running film to games finds no answer at the kiosk | the film stays on and `show` names it again; nothing is covered |
| the kiosk starts while `show` names a film or games address that does not answer | the address is never opened; the face comes with a card after at most the reach time |
| the film or games address stops answering three times in a row, asked every ten seconds | the face comes back with a card |
| the face page stops listening for 40 seconds | the browser is started again |
| a native program ends, crashes or never starts | the director starts the kiosk again |
| the director starts while a listed unit still runs from before | it stops that unit, or takes it over when the control file still names it; a director that ends stops its unit and the kiosk |
| the compositor ends | systemd stops what is left of the kiosk and starts it again after two seconds |
| the plug is pulled | the kiosk stops; a picture that was asked for is kept and shows once the plug is back. A native program is not kept: it ends, and `run` is refused until the plug is back |

## The face

The face is one inline SVG on a 16:9 stage. The stage is measured in hundredths of its height, so 1280x720 and 1920x1080 show the same picture. `body[data-state]` selects the shapes of a state. Every state has its own eyes or mouth, and every state but `idle` its own sign and its own words, so colour is never the only difference. `idle` is the plain face.

No state runs an endless animation. A timer steps the waves, the thought bubbles and the mouth two to six times per second, and blinks and glances come from timers too. Between two steps the browser draws nothing. With `prefers-reduced-motion` no timer of the face runs and no transition is set; photos change without a fade.

## The seat

A compositor wants a seat. The box has no virtual terminal, no logind seat and no input device. So `cage` runs with `LIBSEAT_BACKEND=noop`, which opens the graphics card directly, and with `WLR_LIBINPUT_NO_DEVICES=1`.

The fallback is `seatd` that is not bound to a virtual terminal. It needs the package `seatd`, the line `Environment=SEATD_VTBOUND=0` in a drop-in for `seatd.service`, and `SCREEN_SEAT=seatd` in the settings. The kiosk unit runs with the group `video`, which may use the seat.

## What was measured

All of this ran on a cloud machine with four x86 cores at 2.1 GHz, without a graphics card, in a container without systemd. The kiosk was the real one: `kiosk.sh`, `cage` 0.1.5 with the headless backend, the session and a real Chromium.

**Screenshots.** 17 scenes at 1920x1080 and at 1280x720, taken through the real command: the seven states, a short and a long card, a card in guest mode, the dead film page, the three alarms, photos, photos with a card, and off. Each one was looked at. The same 34 were taken again with reduced motion.

**Text.** Measured in the page at both sizes, every scene: the smallest capital letter is 50 pixels high at 1080 lines, with a font size of 68 pixels. The lowest contrast is 7.96:1, the yellow title on the red alarm ground. Nothing reaches outside the picture.

**Movement.** Without reduced motion the page changes in listening, thinking and speaking, and the idle face blinked six to seven times in 30 seconds and glanced aside. With reduced motion eight pictures over five seconds are the same picture in every state.

**Killed browser.** `kill -9` on the browser, five times in a row: the face page listened again after 0.9 to 1.5 seconds. On a film page: 1.3 to 2.0 seconds, with the card "The films stopped."

**Films.** A film server that vanished brought the face back after 31 seconds, which is three misses ten seconds apart. A kiosk that started while `show` named a dead film address opened the face page only, with the card.

**Network cut.** The whole kiosk ran in a network namespace with only the loopback device. Face, states, a card, photos, off and the kill test worked. `show films` and `show games` were refused within a second with exit code 1 and a card.

**Reach of the browser.** A network log of the face browser showed connections to `127.0.0.1` only and no name lookup. Without the resolver rule the same browser made 26 connections to the name server. A test page that asked WebRTC for a STUN server on another address of this machine sent 5 packets there without the WebRTC flag and none with it.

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

The scale is the single-thread 7-Zip benchmark: 2374 MIPS here, measured with `7z b -mmt1`, against 3196 to 3305 MIPS for a Pi 5 at 2.4 GHz in the public sbc-bench table. So one core here does about 0.74 of the work of one Pi 5 core, and the numbers were multiplied by 0.74. This is a rough scale: the processors differ in kind, and the Pi may draw with its graphics chip or in software. Guest and hot are as still as muted; at 1280x720 they cost 0.4 and 0.5 percent here. Even the unscaled numbers stay below half of the limit of 15 percent. Before the timers replaced the endless animations, listening cost 43 percent here; that is why they were replaced. After the audit fixes four scenes were measured again and stayed the same within the noise: idle 3.4, listening 6.8, speaking 6.3 and photos with small files 4.2 percent here. Step 10 of [the on-pi test](../../tests/on-pi/screen.md) measures the real number.

**After review round 1.** The real kiosk ran again with the final code. All scenes were taken again at both sizes, with two new ones: photos that give way to the guest sign, and photos asked for during a visit with the sign above them. A killed browser brought the face back after 0.9 seconds on films and 1.3 seconds on photos, each with its card; killed while `off`, the screen stayed off. With the network cut, face, a state, a card, photos and off worked, and films and games were refused after 0.1 seconds. `walle-screen press tab tab back enter down` reached a test page as five keys in that order, and the same command on the face was refused. That test found a trap: without a pause before the first key, the first key was lost.

## Not proved here

- The real projector: the graphics card with the `noop` seat, the plug file in `/sys`, and HDMI-CEC. Steps 1, 2 and 9 of the on-pi test prove them.
- `make screen-states` with real systemd. It reads the settings, never writes them, and points the kiosk at a private state file through a unit setting below `/run/systemd/system`, which a reboot forgets. It takes a lock, wants the face on the screen, and clears what a killed run left. The tests use stand-ins for `systemctl` and the command; step 3 of the on-pi test runs the real thing.
- The calls to `systemctl`: the tests use a stand-in. Steps 2, 8 and 9 prove start and stop of the kiosk.
- The browser's own sandbox inside the container. When Chromium does not start, `journalctl -u walle-screen-kiosk` says so. The sandbox stays on; the journal lines go to the developers.
- The private `/dev` of the kiosk. This machine has no systemd, so `PrivateDevices` and the bound device folders could not run here. Steps 2 and 4 of the on-pi test prove that the kiosk still draws and sees no camera, microphone or GPIO.
- Sound of films. The kiosk unit runs with the group `audio` and sees the sound outputs; which device a film uses is not set here.
- `run` with a real program. No native program exists yet.
- The real film page. The phone starts the film through the film server's "play on another device", and walle uses the same interface. The keys of `walle-screen press` reached a test page in the kiosk here, five of five, three runs. Step 7 of the on-pi test tries both on the real page.
- Waking a projector that dropped its plug signal while it slept. The director sends the wake up to five times, but without a plug signal the HDMI-CEC adapter may have no address to send from. Step 9 of the on-pi test shows it.
- HDMI-CEC. `access.yml` now passes `/dev/cec0` and `/dev/cec1` into the box. That takes effect with the next deploy from the host, and only when the host has these devices. Step 1 of the on-pi test shows it. Without them `off` shows black and the projector stays on.
