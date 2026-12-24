# Wake up Cozmo

Cozmo is a small toy robot. Its maker closed and its app is old. With this page your walle can drive it: it rolls to somebody, shows a face, says "Dinner is ready" and drives back to its charger.

## What you need

- Cozmo with its charger. The light cubes stay in the box, walle does not use them.
- A WiFi stick for 2.4 GHz in a USB port of the Pi, for example an Edimax EW-7811Un. Linux must know it without an extra driver. Cozmo opens its own WiFi, and the stick joins it. The way of your walle to the internet stays as it is.
- A table with 30 cm of free space in front of the charger. Cozmo stops by itself when its sensor reports an edge.
- Our advice: a rim about 1 cm high around the table, for example strips of wood. Cozmo has one sensor in the middle of its front. It can miss an edge it comes to at a flat angle, and then it can fall.
- A walle that runs, as [Build your own walle](../guide/setup.md) shows.
- A core checkout whose role `svc-virt-incus` knows `devices.wifi`. Today that is the branch `feature/walle` of the owner's fork.
- For the voice of Cozmo: the role `svc-ai-speech` on the box. Open `inventory/live/servers.yml`, copy the block `svc-ai-robot`, name the copy `svc-ai-speech` and run `make deploy-instance`. Without it Cozmo drives and shows faces, but `say` fails. The voice of that role speaks English only for now.

## Connect it

1. Run the guided setup on your computer. It asks one question after the other:

   ```bash
   make setup-cozmo
   ```

   It asks whether the stick is free for the robot. Then you put Cozmo on its charger and move its lift up and down once. Its face shows the name of its WiFi and a password. You type both. The password has 12 signs. A Cozmo with a button on its back shows 15 digits and two lines instead: type the lines, too. The password stays hidden and goes straight into your vault. At the end it asks for the quiet hours and your time zone.

   You should see `OK: ... is written` two times.

2. Check that `access.yml` allows what your inventory now asks for:

   ```bash
   make check-inventory
   ```

   You should see `OK` and no line that starts with `BLOCK`.

3. Give the stick to the box, then install the service in it:

   ```bash
   make deploy-pi
   make deploy-cozmo
   ```

   You should see `OK: walle-cozmo is installed in ...`.

4. Tell walle in the chat: "Say hello with Cozmo." The page `tests/on-pi/cozmo.md` holds ten steps to try everything once.

## Live with it

- Leave the WiFi stick in its port. Without it walle runs as before, only Cozmo is out of reach. Plugged in again, the stick is back in the box after about a minute.
- When Cozmo has switched itself off, lift it off its charger and put it back to wake it up. walle finds it again within a minute.
- In the quiet hours it makes no sound and does not drive. Only when it is already backing onto its charger, it finishes that. To change them, run `make setup-cozmo` again and type `keep` when it asks about your Cozmo, then run `make deploy-cozmo`.
- A red light on its back and a camera sign on its face mean that its camera is on. It is on for a picture, and while Cozmo looks for its charger. While guests are here, or while walle is muted, the camera stays off.
- When you lift it, its wheels stop. When you say stop, walle stops it.
- When its battery gets low it drives home by itself, but not in the quiet hours.
- After a power cut it stays silent and does not drive until the Pi has fetched the time from the internet.

## When something does not work

| What you see | What to do |
| --- | --- |
| `the Pi sees no WiFi stick on USB` | Try another USB port and wait ten seconds. A stick that is built into the Pi does not count. |
| The stick is broken and you bought a new one | The new one has another name. Run `make setup-cozmo` again and type `keep` when it asks about your Cozmo, then `make deploy-pi` and `make deploy-cozmo`. |
| `The speech gateway answered with status 400` or `404` | The box has no voice yet. See the role `svc-ai-speech` under "What you need". |
| walle says that the WiFi stick hears no network at all | The stick has fallen asleep, not Cozmo. walle switches it off and on by himself about once a minute. When he still says so after five minutes, pull the stick out, wait ten seconds and plug it in again. After about a minute it is back. |
| walle says that Cozmo has not let him in | Close the old app on every phone: Cozmo talks to one device only. When that does not help, the password may be wrong. Run `make setup-cozmo` again and type `new` when it asks about your Cozmo, then run `make deploy-cozmo`. |
| walle says that Cozmo sleeps, but its face is lit | The stick hears other networks, but not the one of Cozmo. Put the charger closer to the Pi. Then lift Cozmo off it and put it back. |
| `already steers`, when `make deploy-cozmo` ends with an error | Somebody connected the stick by hand before. The line names the process. End it in the box and run `make deploy-cozmo` again. |
| The camera stays off, because `/run/walle/state.json` is missing | walle must know whether guests are here before Cozmo may see. Check `systemctl status walle-voice.service` in the box. If absent, review [voice setup](voice.md) with the owner before enabling room audio. Only the voice service should publish the state. Never create it by hand. Camera and visual charger search stay off until the state allows them. |
| Cozmo stops in front of its charger | It could not see the charger, or the camera has to stay off. Put it on by hand. |

## Take it away again

1. Take the service and its secrets out of the box:

   ```bash
   make remove-cozmo
   ```

   You should see `OK: walle-cozmo is gone from ...`.

2. Remove `wifi` in the host_vars of the Pi and the block `WALLE_COZMO` in the host_vars of the box.
3. Run `make deploy-pi`. Now the stick is yours again, and you can pull it out.
