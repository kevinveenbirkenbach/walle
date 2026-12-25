# 016: Drive Cozmo from the sofa

## Story

Somebody on the sofa opens a page on a laptop or a phone and picks up a controller. They see what the toy robot Cozmo sees and drive it across the floor. They make it laugh, let it speak, and send it home when they are done. Before this work only walle could move Cozmo, one order at a time.

As a resident I drive at once, without an app and without an account of a maker that closed.
As the owner I know that nobody can hurt the robot, the furniture or the privacy of guests with it, whether it is a child with a controller or a stranger in the network.

## Decisions

Every decision below is a **proposal** until the owner accepts this requirement.

### The seat

1. **Proposal: a seat inside the service.** The service that owns the connection to the robot also has the driver's seat. A driver talks to it over the local socket that is there already. No second program talks to the robot.
2. **Proposal: one driver, everybody else watches.** walle's own orders get "busy" while somebody drives. `stop` and `status` work for everybody, always. A driver who says nothing at all in the first 5 seconds loses the seat again. After 30 seconds without a touch the seat is free.
3. **Proposal: only short curves.** While the stick is held, one curve of 0.3 seconds follows the other, and the guard passes none over 0.5 seconds. There is no order to turn the wheels without an end. Whoever goes silent sends nothing more, and the last curve ends by itself.
4. **Proposal: old wishes do not count.** A wish names the last state its driver saw. When that is over a second old, nothing moves.
5. **Proposal: let go once.** After a stop, an edge, a push or the way home the driver lets go of the stick before it drives again. Else a held stick would undo the stop of somebody else. What the driver asked for before the stop and what arrives after it does not count either.

### Table and floor

6. **Proposal: the driver says where Cozmo stands.** The page asks before the first metre and after every lift. The chosen place stays in sight and can be corrected.
7. **Proposal: on a table back the way it came.** It goes back at most 60 mm over the places it has driven through within the last minute, curves included. Requirement 006 lets a turn forget the ground. That stays so for walle's own orders, which go back in a straight line only.
8. **Proposal: on a table no turn on the spot.** After a flat way to an edge the middle of the robot stands about a centimetre from the edge. A turn on the spot then swings its back over it, where no sensor looks. So the stick turns it only while it rolls.
9. **Proposal: on the floor it backs up freely.** The sensor at the front stays on. The page warns of stairs behind it.

### Actions

10. **Proposal: buttons are a list.** Name, order, icon and words stand in one place. Three come first: a happy face, a sound, "go home". Four more faces follow.
11. **Proposal: head and lift move in small steps.** The guard opens the lift only for a driver, slowly, never on the charger and never on the way home. When the seat is free the lift goes down after a few seconds. After a stop it rests for the same time, and when something holds it, it is left alone after a few tries.
12. **Proposal: a fast gear that changes nothing yet.** It works on the floor only and has a number of its own. The number is as high as the normal one until somebody has measured the real robot.
13. **Proposal: it explores alone.** A simple program makes the same wishes as a person, for at most five minutes. No language model is in that loop. Any touch of the stick takes over.
14. **Proposal: a photo belongs to who took it.** The browser saves the picture that is on the screen. The box keeps nothing.

### The page

15. **Proposal: a small web service of its own.** It is written with the Python standard library, listens on the box only, and needs neither root nor systemd. It knows nothing of walle. A web server in front of it brings name, HTTPS and login.
16. **Proposal: a foreign page cannot drive.** Every request names an allowed host. A request that acts also comes from our own page and carries a header that a foreign page cannot send.
17. **Proposal: one page without anything from elsewhere.** Its policy allows its own style and script by their hashes and nothing else.
18. **Proposal: pictures go through and stay nowhere.** The rules of 006 hold for every single frame: guests, a muted house and an unknown state mean no picture, and the page says why. The seat has the camera on only while somebody drives and somebody watches. The search for the charger on the way home needs it too, also after the driver has left. Then nobody else gets the picture, and the page says that the camera is on.

## Out of scope

- A start page for the house, access from the internet, sound from the robot, recording, the light cubes.
- The role that installs this without walle. It follows in a repository of its own.

## Approach

```mermaid
flowchart LR
    A["Page: controller, thumbs, keys"] -->|"ten wishes a second"| W["Web service<br>127.0.0.1:8095"]
    W -->|"local socket"| S["Driver's seat"]
    X["Explore alone"] --> S
    K["walle's orders"] -->|"busy while somebody drives"| S
    S -->|"curves of 0.3 s"| G["Guard: every limit"]
    G --> R["Cozmo"]
    R -->|"30 reports a second"| G
    R -->|"frames"| H{"Guests, muted, unknown?"}
    H -->|no| W
    W --> A
```

## Acceptance criteria

### Drive

- [ ] A closed page, a silent driver, a killed web service and a cut link to the robot end the wheel motion within one second. The way home is the exception: it goes on when the page closes, and the page says so. A cut link and `stop` end it too.
- [ ] An edge, a lift and `stop` end it within 200 ms, also while the stick is held, and a tip within half a second.
- [ ] A second driver steers nothing. The seat frees itself. walle's order gets "busy" and works afterwards.
- [ ] In quiet hours the seat does not drive and makes no sound.
- [ ] On a table Cozmo backs up at most 60 mm, over ground it drove over.
- [ ] Head and lift rest when the button is let go or the link is lost. The lift goes down when the seat is free, and `stop` holds it.
- [ ] Exploring ends at a lift, a block, a low battery, a touch of the stick and after five minutes.

### Page

- [ ] Wrong origin, wrong host, a missing header, a wish out of its range, a body that is too large and a hundred connections at once are refused. The robot stands still and the service lives.
- [ ] Guests who come in the middle of a drive end the picture within a second. No frame is on a disk or in a log.
- [ ] A controller drives with a dead zone, stops with B, and gives the seat back with the menu button. When it is unplugged, or the page goes into the background, the wheels stand still.
- [ ] Two thumbs, keys and a screen reader do the same.
- [ ] What somebody lets Cozmo say is in no log.

## Tests

| What | Where |
| --- | --- |
| Curves, the way back, the last exit | `tests/household/cozmo/seat/test_curve.py` |
| The seat through the real socket, with the time until the wheels stand still | `tests/household/cozmo/seat/test_seat.py` |
| The seat, the way home, the camera and walle's orders at the same time | `tests/household/cozmo/seat/test_together.py` |
| Pictures and guests | `tests/household/cozmo/seat/test_view.py` |
| Head, lift, faces, sound, speech, fast gear, way home | `tests/household/cozmo/seat/test_actions.py` |
| Exploring | `tests/household/cozmo/seat/test_explore.py` |
| The real web service, attacked | `tests/household/cozmo/seat/test_web.py` |
| The page in a real browser with an invented controller | `tests/household/cozmo/seat/test_page.py` |
| Mouse, keys, a slow or broken connection, and the focus on the page | `tests/household/cozmo/seat/test_hands.py` |
| The real robot, and the measurement before a higher speed | `tests/on-pi/cozmo.md` |

What no test here can prove: whether the real firmware puts a curve behind the last one or starts it anew, how far the real robot rolls after an edge, and how a real phone and a real controller behave. `tests/on-pi/cozmo.md` holds the steps.

## Audit

On 24 December 2026 four fresh agents tried to break it against the simulated robot: an attacker in the home network, a child with the controller, and two reviewers who read and tried the code. What they found has a test each, except what stands below the table.

| Who | What they tried | What came out | What changed |
| --- | --- | --- | --- |
| Attacker | Foreign pages, forms, frames, another name for the box, a second driver, no key, old wishes | Nothing moved | Nothing |
| Attacker | Guests that come and go, 280 frames in 25 seconds | No frame got through while guests were there | Nothing |
| Attacker | 45 seconds of random wishes on a table | No fall, no track over 60 mm/s | Nothing |
| Attacker | A house state that is a list and not a word | The driver lost the seat, the camera and the state were gone until the file was right again | Every odd state counts as unknown |
| Attacker | Giant headers on 40 connections | The web service grew to 1.3 GB | Headers end at 16384 bytes |
| Attacker | A flood of requests on every connection | "Stop" on the page came through in 2 of 27 tries | A crowded service answers one request per connection; "stop" comes through in over 9 of 10 |
| Attacker | A flood of callers on the local socket | Threads and files without a limit | At most 40 callers, and who has said nothing longest has to go |
| Child | Turning on the spot after a flat way to an edge, or put down close to it | Four falls | On a table it turns only while it rolls: no fall in the same tries |
| Child | Reloading the page at an edge | Trapped, and two texts that contradict each other | The new driver still knows the way back, and else the page says to lift Cozmo |
| Child | Hitting every button | "On the floor" chosen by accident, and shown nowhere | It has to be held, stays in sight and can be corrected |
| Child | Space while a button has the focus | No stop | It stops while a driving key is down |
| Child | A controller that comes back with the stick held | It drove on at once | The stick has to be let go once |
| Child | Faces with joined signs as a text to say | The drive stopped, the text was gone | They are cleaned and spoken |
| Child | Scrolling on a phone | "Stop" was out of sight | "Stop" stays at the top |
| Child | A slow WiFi, a failed way home, a sleeping robot | No word or the wrong one about it | The page says what is wrong |
| Reviewer | "Go home" while somebody watches | The picture for the page switched off the camera of the way home, and Cozmo searched blind | One user of the camera at a time; the next one waits until it is off |
| Reviewer | "Stop" while the button of the lift is held | The arm went on | It stays until the button is let go |
| Reviewer | Exploring, or a face, during the way home | Cozmo left its charger again; a face hid the camera sign | The first is ignored, the second waits until the camera is off |
| Reviewer | "Drive back" by walle after a driver drove a bend | Allowed over ground nobody had seen | Only ground straight behind counts, also after a driver |
| Reviewer | "Go home" at an edge | "Knows no way back", although it did | It first goes back the way it came |
| Reviewer | A mouse button let go beside the button, the right mouse button, a menu over a held key | Cozmo turned on without an end | The mouse stays with its button, and a menu or another window lets go of everything |
| Reviewer | A second controller with its stick pressed | It took over | Every controller has to be let go once |
| Reviewer | "On the floor" held on a slow WiFi | Sent up to 23 times, once after a lift | Sent once, and an answer from before a lift does not count |
| Reviewer | "Stop" that does not arrive, a login that ran out, a seat that is refused | No word or the wrong one | The page tries again and says what is wrong |

What stays: a push that Cozmo does not feel, with an edge behind it, can end in a fall. "On the floor" said on a table can too. The login is the business of the web server in front: who can run programs on the box can drive and watch the camera. Small things that are known and open: a ninth viewer reads "The picture is on its way", the screen stays awake after leaving the seat, and in a window of 333 by 187 points the question about the place does not fit.
