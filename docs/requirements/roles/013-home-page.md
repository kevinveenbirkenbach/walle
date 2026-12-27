# 013: One page for everything at home

## Story

Somebody on the sofa opens `https://walle.local`. One page with big tiles: talk to walle, drive Cozmo, lamps, films, photos, the state of the computer. They tap "Drive Cozmo", sign in, pick up an Xbox controller, see what the little robot sees and drive it across the floor.

As a resident I open one address on any device at home and find everything there.
As the owner I let walle build and care for these parts himself, and I know that nobody outside my home can open them.

## Decided by the owner, 23 December 2026

| Question | Decision |
| --- | --- |
| What is the way in? | The dashboard of Infinito.Nexus (`web-app-dashboard`), at `walle.local`. It shows every installed role as a tile and says whether it runs. |
| Which tiles? | Chat with walle, Cozmo, walle's own page, lamps and sensors, state of the Pi, films, files and whiteboards. Added later that day: the skills hub. |
| Who may see what? | Free inside the home network. Private things and the camera need a login. Nothing on the internet without the owner's yes. |
| Where do the parts run? | Inside walle's box, all of them. |
| In which form? | Each part is a role of its own for Infinito.Nexus, public, so that others can use it too, in a repository of its own at Infinito.Nexus. walle works in his fork of it. [014](014-walle-in-roles.md) describes each one and the way with the forks. |
| Who builds and maintains them? | walle, under his own GitHub account. He offers finished roles to Infinito.Nexus by pull request. |
| What can Cozmo's controller do? | Drive, see, stop, faces, sounds, go home, head, lift arm, say a typed sentence, fast gear on the floor, take a photo, drive by itself. |

## What follows from "everything in walle's box"

- **Speed: nearly nothing is lost.** The box is a container. It shares the kernel and the graphics chip with the Pi, there is no second computer in between. Only writing many small files is slower. The first role measures it.
- **Memory is the real limit.** The Pi has 8 GB. Not every part can run at the same time, see [Memory](#memory).
- **The rules for lamps and sockets become a promise.** In [007](../007-smart-home.md) Home Assistant got a box of its own, because walle is root in his. In the same box he could change the rules. So smoke and water detectors have to sound by themselves, without Home Assistant and without walle, and locks, heating and alarm systems are not connected.

## The parts

| Part | Role | Exists today | Order |
| --- | --- | --- | --- |
| Dashboard | `web-app-dashboard` | in core | 1 |
| Chat | `web-app-hermes` | runs already | 1, only its tile |
| Files and whiteboards | none, a link to the owner's Nextcloud | runs already | 1, only its tile |
| walle's own page | new | no | 2 |
| State of the Pi | first a page from the recorder `walle-pulse`, later `web-app-grafana` | the recorder runs | 3 |
| Cozmo | `web-app-cozmo` | the program is in this repository, the page is being built | 4 |
| Skills hub, questions to the owner as buttons | from the [skills](https://github.com/kevinveenbirkenbach/skills) repository | on the laptop, too big for the Pi | 5 |
| Backup to own disks | from [010](../system/010-backup.md) | in this repository | early, needs no tile |
| Lamps, sockets, sensors | `web-app-homeassistant` | in core, policy in this repository | 6 |
| Films | `web-app-jellyfin`, see [005](../005-disk.md) | in core | 7 |
| Games, screen, voice | from [004](../004-tv-games.md), [003](../003-screen.md), [002](../002-voice.md) | in this repository | 8 |

## Decisions, proposals until this requirement is merged

1. **Name and certificate.** The Pi announces `walle.local` on the home network, so no device needs an entry of its own. The certificate comes from the box's own authority; each device trusts it once, a guide shows how.
2. **No new port.** Everything uses port 443, which already leads into the box, the controller and the picture too.
3. **The internet stays out in two places.** The router forwards nothing, and the Pi takes ports 80 and 443 only from the home network. The box cannot check this itself, because every visitor reaches it through the Pi.
4. **One login.** The box has no login server. Each role brings one generated password, and the browser remembers it. A login server comes only when a third person needs an account of their own.
5. **walle's own page is two folders.** What he puts into `public` is there a moment later, what he puts into `private` needs the login. No build, no deploy. Films play there as plain files until Jellyfin runs.
6. **Every role has a repository of its own,** `i8-role-<name>`, because core takes one role per repository. What only walle needs lies in his own account, what guards him at Infinito.Nexus ([024](024-walle-owns-his-roles.md)). His inventory names the repository and one commit. For a role that is not his he works in a fork, and a script without AI sends his changes back as pull requests. An old way in this repository stays until its role runs on the Pi.
7. **walle works alone, but not without a check.** Tests on GitHub have to be green before a release. The owner's word is needed for money, accounts, deleting, and for loosening a safety limit.

### Driving Cozmo

8. **The browser reads the controller.** Nothing is installed, and the Pi needs no Bluetooth. Two thumbs on a phone do the same.
9. **Every limit of [006](../006-cozmo.md) stays, but one:** on the floor Cozmo may back up over ground it has not seen, see point 11. The page is one more door to the same guard. While the stick is held, it sends one short path after the other; when the page closes or the WiFi drops, the last one ends by itself.
10. **One driver at a time.** The others watch. walle waits, and `stop` works for everybody.
11. **Table or floor.** The page asks before the first metre. At a table it backs up only over ground it has just driven over, as 006 says. On the floor there is no edge behind it, so it may back up freely, still in short paths. Only there is a fast gear, after its stopping distance has been measured.
12. **The picture is never kept.** With guests or while muted there is none. A photo is saved on the driver's device, not in the box.

## Memory

| Part | Reserved | At most |
| --- | --- | --- |
| Dashboard | 256 MB | 512 MB |
| Cozmo | to be measured | 512 MB |
| Home Assistant | 1 GB | 2 GB |
| Skills hub | to be measured | goal 512 MB |
| Films | 1 GB | 1 GB |
| Grafana and Prometheus with their helpers | about 1 GB | about 4 GB |
| walle's own page, chat, files | nothing more | nothing more |

**Proposal:** dashboard, Cozmo and Home Assistant always run. Films and games start when somebody opens them and end afterwards. The state of the Pi begins as a small page from the recorder that already runs. Grafana comes only if a week of measuring shows room for it.

## Approach

```mermaid
flowchart TD
    device["📱 Phone, laptop, TV at home"] -- "walle.local" --> pi["Pi: home network only"]
    pi --> web["Web server in walle's box"]
    web --> dash["🏠 Dashboard with tiles"]
    dash --> chat["💬 Chat with walle"]
    dash --> own["📰 walle's own page"]
    dash --> drive["🤖 Drive Cozmo"]
    dash --> home["💡 Lamps and sensors"]
    dash --> skills["🧩 Skills hub"]
    dash --> state["🌡️ State of the Pi"]
    dash --> films["🎬 Films"]
    dash --> files["📁 Files and whiteboards"]
    pad["🎮 Xbox controller"] --> device
    drive -- "short paths only" --> guard["Guard of 006"] --> cozmo["Cozmo"]
    walle["walle"] -- "builds and maintains" --> own & drive & skills & home & state & films
```

## Acceptance criteria

### Way in

- [ ] Phone, laptop and TV open `https://walle.local` without an entry of their own, also after the Pi got a new address.
- [ ] The dashboard shows the tiles named above, and a part that is down is marked as down.
- [ ] A request from outside the home network gets no answer.
- [ ] Without the login nobody sees a private file, a picture of Cozmo's camera or a moving wheel.

### Own page

- [ ] A file in `public` is on the page a moment later, a file in `private` only behind the login, also under its full address.
- [ ] A film plays and jumps to any place. A link that leads out of the two folders is not served.
- [ ] A deploy keeps both folders, and a restored backup brings them back.

### Cozmo

- [ ] An Xbox controller drives Cozmo from a browser on another device.
- [ ] Closed page, lost WiFi, controller without battery: the wheels stand still within one second.
- [ ] Every action the owner picked works, and none of them loosens a limit of 006, except backing up on the floor.

### Roles

- [ ] Each role deploys without walle and without his hardware in a demo variant, and core's checks are green.
- [ ] walle releases a new version of the Cozmo role himself, from the change to the running robot.

### Room

- [ ] For seven days with all parts that always run, at least 1 GB of memory stays free.

## Order of work

1. walle runs again on a disk that is tested, with a nightly copy of his memory.
2. Dashboard at `walle.local` with the tiles for what runs already.
3. The other parts one after the other, in the order that [014](014-walle-in-roles.md) gives. The page for Cozmo comes from a cloud agent as a package, and walle makes a role of it when its turn comes.

## Left out

- Access on the way or from the internet.
- Locks, heating, alarm systems.
- More robots. With several of them ROS 2 and Foxglove become worth their size; for one toy robot they do not.
