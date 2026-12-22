# Wake up Cozmo

Cozmo is a small toy robot. Its maker closed and its app is old. With this page your walle can drive it: it rolls to somebody, shows a face, says "Dinner is ready" and drives back to its charger.

## What you need

- Cozmo with its charger. The light cubes stay in the box, walle does not use them.
- A WiFi stick for 2.4 GHz in a USB port of the Pi, for example an Edimax EW-7811Un. Cozmo opens its own WiFi, and the stick joins it. The way of your walle to the internet stays as it is.
- A table with 30 cm of free space in front of the charger. Cozmo sees an edge in front of it, but not behind it.
- A walle that runs, as the setup guide shows.

## Connect it

1. Run the guided setup on your computer. It asks one question after the other:

   ```bash
   make setup-cozmo
   ```

   It asks you to put Cozmo on its charger and to move its lift up and down once. Then the face of Cozmo shows the name of its WiFi and a password. You type both. The password stays hidden and goes straight into your vault.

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

- When Cozmo has switched itself off, put it on its charger to wake it up. walle finds it again within a minute.
- In the quiet hours it makes no sound and does not drive. Run `make setup-cozmo` again to change them, then `make deploy-cozmo`.
- A red light on its back and a camera sign on its face mean that its camera is on. While guests are here, or while walle is muted, the camera stays off.
- When you lift it, its wheels stop. When you say stop, walle stops it.
- When its battery gets low it drives home by itself.

## When something does not work

| What you see | What to do |
| --- | --- |
| `the Pi sees no WiFi stick on USB` | Try another USB port and wait ten seconds. A stick that is built into the Pi does not count. |
| walle says that Cozmo sleeps, but its face is lit | The password may be wrong. Run `make setup-cozmo` again, then `make deploy-cozmo`. Close the old app on every phone: Cozmo talks to one device only. |
| The camera stays off, because `/run/walle/state.json` is missing | walle must know whether guests are here before Cozmo may see. The file comes from walle's voice service. |
| Cozmo stops in front of its charger | It could not see the charger, or the camera has to stay off. Put it on by hand. |

## Take it away again

Remove `wifi` below `devices` and `walle-cozmo` below `secrets` in `access.yml`, `wifi` in the host_vars of the Pi and the block `WALLE_COZMO` in the host_vars of the box. Then run `make deploy-pi`. The password of Cozmo opens nothing but Cozmo.
