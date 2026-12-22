# Wake up Cozmo

Cozmo is a small toy robot. Its maker closed and its app is old. With this page your walle can drive it: it rolls to somebody, shows a face, says "Dinner is ready" and drives back to its charger.

## What you need

- Cozmo with its charger. The light cubes stay in the box, walle does not use them.
- A WiFi stick for 2.4 GHz in a USB port of the Pi, for example an Edimax EW-7811Un. Linux must know it without an extra driver. Cozmo opens its own WiFi, and the stick joins it. The way of your walle to the internet stays as it is.
- A table with a rim all around, about 1 cm high. Strips of wood or a big tray do it. Cozmo has one sensor in the middle of its front: it sees an edge it drives straight at, but not one it comes to at a flat angle. Without a rim it can fall, so somebody has to stand next to the table whenever it drives. With a low battery it drives home by itself, so lift it off such a table when you leave.
- 30 cm of free space in front of the charger.
- A walle that runs, as [Build your own walle](setup.md) shows.
- For the voice of Cozmo: the role `svc-ai-speech` on the box. Open `inventory/live/servers.yml`, copy the block `svc-ai-robot`, name the copy `svc-ai-speech` and run `make deploy-instance`. Without it Cozmo drives and shows faces, but `say` fails. The voice of that role speaks English only for now.

## Connect it

1. Run the guided setup on your computer. It asks one question after the other:

   ```bash
   make setup-cozmo
   ```

   It asks whether the stick is free for the robot. Then you put Cozmo on its charger and move its lift up and down once. Its face shows the name of its WiFi and a password. You type both. The password stays hidden and goes straight into your vault. At the end it asks for the quiet hours and your time zone.

   You should see `OK: ... is written` three times.

2. Look at what changed in `access.yml`. It says that the box may use the WiFi stick:

   ```bash
   git diff access.yml
   make check-inventory
   ```

   You should see `OK` and no line that starts with `BLOCK`. If your walle repository is your own fork, commit the change.

3. Give the stick to the box, then install the service in it:

   ```bash
   make deploy-pi
   make deploy-cozmo
   ```

   You should see `OK: walle-cozmo is installed in ...`.

4. Tell walle in the chat: "Say hello with Cozmo." The page `tests/on-pi/cozmo.md` holds ten steps to try everything once.

## Live with it

- Leave the WiFi stick in its port. The box of walle only starts while the stick is there.
- When Cozmo has switched itself off, lift it off its charger and put it back to wake it up. walle finds it again within a minute.
- In the quiet hours it makes no sound and does not drive. To change them, run `make setup-cozmo` again and type `keep` when it asks about your Cozmo, then run `make deploy-cozmo`.
- A red light on its back and a camera sign on its face mean that its camera is on. It is on for a picture, and while Cozmo looks for its charger. While guests are here, or while walle is muted, the camera stays off.
- When you lift it, its wheels stop. When you say stop, walle stops it.
- When its battery gets low it drives home by itself, but not in the quiet hours.

## When something does not work

| What you see | What to do |
| --- | --- |
| `the Pi sees no WiFi stick on USB` | Try another USB port and wait ten seconds. A stick that is built into the Pi does not count. |
| walle does not start after the stick was pulled out or moved | Put the stick back into the same port and run `make deploy-pi`. Is the stick broken? Then do steps 2 and 3 of "Take it away again" first and step 1 after them. |
| `The speech gateway answered with status 400` or `404` | The box has no voice yet. See the role `svc-ai-speech` under "What you need". |
| walle says that Cozmo sleeps, but its face is lit | The password may be wrong. Run `make setup-cozmo` again and type `new` when it asks about your Cozmo, then run `make deploy-cozmo`. Close the old app on every phone: Cozmo talks to one device only. |
| The camera stays off, because `/run/walle/state.json` is missing | walle must know whether guests are here before Cozmo may see. The file comes from walle's voice service. |
| Cozmo stops in front of its charger | It could not see the charger, or the camera has to stay off. Put it on by hand. |

## Take it away again

1. Take the service and its secrets out of the box:

   ```bash
   make remove-cozmo
   ```

   You should see `OK: walle-cozmo is gone from ...`.

2. Remove these lines: `wifi` below `devices` and `walle-cozmo` below `secrets` in `access.yml`, `wifi` in the host_vars of the Pi, and the block `WALLE_COZMO` in the host_vars of the box.
3. Run `make deploy-pi`. Now the box no longer needs the stick, and you can pull it out.
