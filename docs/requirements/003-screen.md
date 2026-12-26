# 003 - Screen

A projector hangs on walle's computer, but it shows nothing. After this work it shows a friendly face that looks up when he listens and moves its mouth when he speaks. One sentence to him switches the picture to films, games, photos or off, and nobody needs a keyboard.

## User Story

As a person in walle's home, I want his projector to show his face and to switch to films, games, photos or off when I ask him, so that I see from across the room what he does and never need a keyboard or a remote.

## Decisions (proposal 2026-12-22, open until the owner confirms them)

1. **Compositor**: `cage`, a Wayland kiosk that shows one window full-screen and nothing else. Its seat library runs with the `noop` backend, which opens `/dev/dri` without a virtual terminal, without logind and without an input device. This is proved here with the headless backend and stays to be proved with the real projector, see [the on-pi test](../../tests/on-pi/screen.md). Rejected: `labwc` and `sway`, because they bring window rules and a config of their own that one window does not need. `seatd` with `SEATD_VTBOUND=0` stays a fallback; [the developer page](../developer/screen.md#the-seat) says how.
2. **Three parts**: a director that runs as root and owns the projector, a kiosk that runs as the user `walle-screen` and holds the page server and the browser, and the command `walle-screen`. Rejected: one program for all, because then the browser would run as root.
3. **Plug**: the director reads the connector's `status` file every second. A container gets no kernel event for a plug, so there is nothing to wait for.
4. **One control file**: `/run/walle-screen/control.json` says what is on. It is replaced by rename under a lock. Root and the group `walle-screen` may write it. The command only writes this file. Every reader takes it only as a small regular file with the known fields, and every writer goes through a draft with a random name, so a link or a pipe that somebody put there does no harm. Rejected: a socket service, because it adds a protocol and gains nothing.
5. **Shared state**: the screen only reads `/run/walle/state.json`. A missing or broken file, a wrong shape or an unknown state means `idle`.
6. **Films and games**: the browser is started again on the address from the settings. Rejected: a frame inside the face page, because Jellyfin forbids it, and a remote control port of the browser, because it would be an open door. An address answers when a web server replies within five seconds with a status below 500. It is asked at the switch, again before the browser opens it, and every 10 seconds after it; three misses in a row bring the face back with a card. The kiosk never waits for the answer, so a slow server holds up neither an alarm nor the return to the face. The question follows the way the address sends a browser, across the hosts the browser may find, to its end; a dead end, a way without an end and a way that takes longer than five seconds count as no answer. An address that sends the browser on to a host it may not find is refused, and the error names the host to add to `SCREEN_HOSTS`.
7. **Reach of the browser**: the browser can look up only the host it is meant to show. For the face that is the box itself, so no call of the page or of the browser leaves the box. For films and games it is the host of the address and the hosts in `SCREEN_HOSTS`. WebRTC may not send its own packets past this rule.
8. **Native program**: `walle-screen run <unit>` takes only units listed in `SCREEN_RUN_UNITS`. The kiosk stops fully, so the program gets the projector alone. The face comes back when the unit is no longer active, whether it ended, crashed or never started. While no projector is plugged in, `run` is refused and not kept. A director that starts stops a listed unit that still runs from before, and a director that ends takes its unit along.
9. **Black after ten minutes**: news is a new state, a new `since` or a command. After 600 seconds without news the face goes black; the projector stays on, so the next news shows at once. Photos never go black. Films, games and a native program are left alone, because a film has no news for two hours and would go black ten minutes in. A reviewer read the order as "every picture but photos goes black"; that reading is not built, and the owner decides. The signs for `muted` and `guest` go black as well; the lamp on his body stays the lasting sign. This last point is open too.
10. **Off**: `off` shows black and sends HDMI-CEC standby; every later command, and every alarm, sends wake, also when the projector dropped its plug signal while it slept or went to sleep by its own remote control. A message nobody acknowledges is sent up to five times. An alarm during `off` lights the picture, and `off` comes back when its time is over. A projector switched on by hand during `off` stays on. A projector without HDMI-CEC only gets the black picture. `access.yml` passes `/dev/cec0` and `/dev/cec1` into the box for this, each with its reason. This is a new access: the owner checks it before the next deploy, and a host without these devices needs the two entries taken out again.
11. **Cards**: `say` shows at most 120 characters for 12 seconds over the face or the photos. Over a film, a game or a native program it is refused. Only `--alarm smoke`, `--alarm water` and `--alarm fire` take the screen: the film ends and a full-screen warning stays for 120 seconds. The sender repeats it while the alarm lasts. A plain card never replaces a warning that is still shown. While a warning is shown, only the all-clear `show face` and a new warning are taken; every other switch is refused. A switch that fails leaves a running film, game or program alone and says why on the terminal only.
12. **Face**: an own drawing after [docs/look](../look/README.md): yellow display, black eyes, small smile, round ears. It has no binocular eyes, no neck and no box body, so it cannot be taken for the film robot. Every state but `idle` has its own shape and its own words, so colour and sound are never the only sign. `idle` is the plain smiling face without words.
13. **Photos**: one folder, pictures directly in it, oldest first. A picture is always shown whole, with black bars where needed, so no head is cut off. The date comes from the picture itself and else from the file.
14. **One layout**: the page is a 16:9 stage measured in hundredths of its height. 1280x720 and 1920x1080 show the same picture. The smallest text is 6.3 units, so its capital letters are 50 pixels high at 1080 lines. The words are English for now.
15. **Cost**: no state runs an endless animation. Timers step the waves, the thought bubbles and the mouth two to six times per second, and the idle face blinks and glances by timers. So the browser rests between two steps.
16. **Sign-in and choosing a film**: decided by the owner. The phone starts the film: the film server can be steered from its phone app with "play on another device", and walle uses the same interface when somebody asks him. For the one sign-in walle sends a few key presses through a virtual keyboard: `walle-screen press` takes the nine keys tab, back, enter, up, down, left, right, escape and space, at most twenty at once, and only while films or games are on. It cannot type a letter, so walle never types a password on the projector. No input device goes into the box.
17. **Who may read the screen**: the frames, the photo list and the photos go only to the kiosk's own user. Every other user of the box is refused, so no other program can read what the home looks at. Photos are served only while photos are on.
18. **Guests and photos**: in guest mode running photos give way to the face with the guest sign and come back when the guests have left. Photos that somebody asks for during a visit show for that visit only, with the guest sign above the picture. A visit lasts until the state says `idle`, `listening` or `muted`; `hot`, `thinking`, `speaking` and a file that cannot be read do not end it.
19. **Devices of the kiosk**: the box passes camera, microphone, GPIO and sound to one group. The kiosk gets a private `/dev` with the graphics card and the sound outputs only, and its account is in no device group. The browser keeps its own sandbox.
20. **One owner of the screen**: the kiosk or a native program starts only after the other one has stopped. A command that needed time for a check never undoes a command that came after it.
21. **Desktop of the Pi**: decided by the owner: walle has the projector, the desktop comes on request. `make desktop-off` stops the desktop and keeps it off after every start of the Pi. `make desktop-on` stops walle's screen and starts the desktop until the next `make desktop-off` or the next start. Each one waits until the other has let go. They run from the control computer, because the box must not reach the Pi around it.

## Approach

```mermaid
flowchart TD
    subgraph C["🗣️ One sentence"]
        A["🧍 A person asks walle"] --> B["⌨️ walle-screen show, say or run"]
        B --> K{"🔎 Allowed and reachable?"}
        K -- "no" --> E["❌ Error that names the next step;<br>for a dead film address the face says so"]
        K -- "yes" --> F["📝 control.json, replaced by rename"]
    end
    subgraph D["🎬 Director, as root, every second"]
        P{"🔌 Projector plugged in?"}
        P -- "no" --> Q["😴 Stop the kiosk and wait"]
        P -- "yes" --> R{"🕹️ Native program asked?"}
        R -- "yes" --> N["🎮 Stop the kiosk,<br>start the unit"]
        N -- "ended or crashed" --> S
        R -- "no" --> S["🖥️ Keep the kiosk running"]
        S --> O{"🌙 off?"}
        O -- "yes" --> T["📴 HDMI-CEC standby"]
    end
    subgraph G["🙂 Kiosk, as walle-screen"]
        H["📄 Page server on the box only"] --> I["🌐 One full-screen browser in cage"]
        J["👂 state.json, read only"] --> H
        I -- "killed or film gone" --> L["↩️ Back to the face<br>within five seconds"]
        L --> I
        H --> M{"⏱️ Ten minutes without news?"}
        M -- "yes, and the face is on" --> U["⬛ Black"]
    end
    F --> P
    F --> H
    S --> H
```

## Acceptance Criteria

- [ ] With a projector plugged in, `walle-screen` prints `face` and the projector shows the face; with none it prints `unplugged` and no kiosk process runs.
- [ ] `walle-screen show face`, `films`, `games`, `photos` and `off` each switch the picture and are printed by `walle-screen` afterwards.
- [x] `walle-screen show cinema` ends with an error that names the five choices and changes nothing.
- [ ] `walle-screen show films` with a dead address ends with an error, and the face shows a card that says so; no browser error page appears, also not when the kiosk starts again on that address.
- [ ] `make desktop-off` gives walle the projector, also after a restart of the Pi. `make desktop-on` shows the desktop, and after a restart walle has the projector again. When one of the two does not start, the other one keeps the projector.
- [ ] `walle-screen say "<text>"` shows the text over the face and over the photos for 12 seconds.
- [x] `walle-screen say "<text>"` is refused while a film, a game or a native program is on; with `--alarm smoke`, `water` or `fire` the warning takes the screen.
- [x] `walle-screen run <unit>` starts a listed unit with the kiosk stopped, refuses any other unit and every unit while no projector is plugged in, and the face is back after the unit ends or crashes.
- [x] While a smoke, water or fire warning is shown, every switch but `show face` and a new warning is refused, and nothing that fails meanwhile takes the warning away.
- [ ] Killing the browser brings the face back within five seconds, from films, games and photos alike.
- [ ] `walle-screen press tab enter` presses these keys on the film page; any other word ends with an error that names the nine keys; on the face it is refused.
- [ ] In guest mode running photos give way to the face with the guest sign; photos asked for during the visit show with the sign above them.
- [ ] A user of the box other than `walle-screen` gets neither the frames nor a photo from the page server.
- [ ] The kiosk process sees no camera, no microphone and no GPIO device.
- [ ] With the network cut, face, photos, cards and off still work, and films and games are refused with a card.
- [ ] After ten minutes without news the face is black; photos are not; a new state or a command lights it again within a second.
- [ ] `off` sends HDMI-CEC standby once and leaving `off` sends wake once; without an answer each is tried again, at most five times.
- [ ] Each of the seven states has its own shape, and each but `idle` its own words, readable at 1280x720 and 1920x1080.
- [ ] No text on the page is smaller than 48 pixels at 1080 lines, and each text has a contrast of at least 7:1 to its ground.
- [ ] With `prefers-reduced-motion` nothing on the page moves.
- [x] The page files name no outside address, and the face browser looks up no host but the box.
- [ ] The page costs at most 15 percent of one Pi 5 core in every state.
- [ ] A missing settings file or key ends every program with an error that names it.

### Tests

- **Unit** (`make screen-test`): the command with every picture, unknown words, dead addresses, addresses that send the browser elsewhere, cards, alarms and the unit list; the state reader with missing, broken and wrong files; the return to the face after a killed browser, a film that stops answering, and a native program that ends, crashes or never starts; the black rule with a clock; the page server, its folder limits and the page's own links; settings, photo dates, the control file under parallel writers, with planted links, pipes, huge and nested files and a held lock, HDMI-CEC with a stand-in tool and the kiosk script with a stand-in compositor; the key presses, the guest rule, the callers of the page server, large photos, the photo script of the page in a stand-in document, the installer and the states run with stand-in tools, and a stop that fails under the director.
- **Integration** (on a developer machine): the real kiosk in `cage` with the headless backend and a real browser. Screenshots of every state, a card, the alarms, the photos and the dead film page at both sizes, a recording of four states in a row, the kill test, the test with the network cut and the cost of the page, see [the developer page](../developer/screen.md#what-was-measured).
- **E2E** (on the Pi): the ten steps of [tests/on-pi/screen.md](../../tests/on-pi/screen.md) with the real projector.
