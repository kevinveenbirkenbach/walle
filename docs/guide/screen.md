# Screen: walle's face on the projector

walle's projector shows his face. It looks up when he listens and moves its mouth when he speaks. One sentence to him switches the picture to films, games, photos or off. Nobody needs a keyboard for that.

![The seven faces, a card, the dead film page, an alarm, a photo and a card in guest mode](../look/screen.png)

## What you see

| Picture | What it means |
| --- | --- |
| a smiling face that blinks | he waits |
| wide eyes, waves at both ears, "I am listening" | he hears you |
| eyes up, thought bubbles, "I am thinking" | he works on your sentence |
| a moving mouth, "I am speaking" | he answers |
| closed eyes, a crossed microphone, "I am muted" | he does not listen |
| a large sign with a crossed camera and microphone | guest mode: camera and microphone are off |
| squeezed eyes, sweat, a thermometer | he is too hot and cools down |
| a yellow card with a sentence | something he wants the room to read; it goes after twelve seconds |
| a red card that fills the picture | smoke, water or fire; it also ends a film |

After ten minutes without news his face goes black, so the room is dark at night. The next word to him lights it again. Photos stay on.

## What you say

| You say | He runs |
| --- | --- |
| "walle, show a film" | `walle-screen show films` |
| "walle, I want to play" | `walle-screen show games` |
| "walle, show the photos" | `walle-screen show photos` |
| "walle, screen off" | `walle-screen show off` |
| "walle, show your face" | `walle-screen show face` |

While a film or a game is on he puts nothing over it. He speaks instead. Only smoke, water and fire take the screen. While such a warning is shown he switches nothing; "walle, show your face" is the all-clear that takes it away.

## What you need

- A projector on the HDMI plug of his computer. The box already gets the graphics card (`devices.gpu` in `access.yml`).
- The address of your film server and of your games page, as seen from his box.
- A folder with photos that his box can read. The disk topic offers `/srv/shared/photos`.

## 1. Install

Inside walle's box, in a checkout of this repository:

```bash
sudo make screen-install SCREEN_USERS=none
```

`SCREEN_USERS` names the users that may switch the screen without `sudo`, joined by commas. When walle's voice is installed, write `SCREEN_USERS=walle-voice`, so that he can show an answer while he is quiet. Root may always switch.

## 2. Fill in the settings

Open `/etc/walle/screen.env`. Every line has a comment above it. Change these:

| Line | What to write |
| --- | --- |
| `SCREEN_FILMS_URL` | the address of your film server |
| `SCREEN_GAMES_URL` | the address of your games page |
| `SCREEN_HOSTS` | more hosts these two pages load from, for example the host of your sign-in page; leave it empty when there is none |
| `SCREEN_PHOTOS_DIR` | the photo folder; the user `walle-screen` must be able to read it |
| `SCREEN_RUN_UNITS` | units that may take the whole screen, for example a game menu; leave it empty when there is none |

Then run `sudo systemctl restart walle-screen`. The face shows within ten seconds. Do this after every change of the file. The restart ends a film or a game that is running.

> [!IMPORTANT]
> The browser can find only the hosts you name. A film page that loads its pictures or its sign-in from another host stays partly empty until that host is in `SCREEN_HOSTS`. When the address sends the browser on to such a host at once, `walle-screen show films` is refused and names the host to add.

## 3. Films: what works and what does not yet

Say "walle, show a film". The projector opens the address of your film server. That is how far this goes today.

> [!WARNING]
> His box has no keyboard, no mouse and no remote control. So nobody can press a button on the film page yet: not to sign in, and not to pick a film. This is an open decision for you, see decision 16 of [the requirement](../requirements/003-screen.md). The ways out are: walle presses the keys himself when you tell him what to pick, you pass an input device into his box through `access.yml`, or you start the film from your phone and the projector only plays.

walle never types a password on the projector.

## Photos

Put `.jpg`, `.png` or `.webp` files directly into the photo folder. Each one shows for 20 seconds, the oldest first, always whole, with its date in a corner. Folders inside the folder are not shown. Links to pictures elsewhere are not shown either, so copy the pictures in. The user `walle-screen` must be able to read them.

## Switching the projector itself off

`off` shows a black picture. It also sends the projector to standby when the projector understands HDMI-CEC and the box has the device `/dev/cec0`. The box does not have it yet. To allow it, add the device to `access.yml` with a pull request, as for every new access.

## When it does not work

| What you see | What to do |
| --- | --- |
| `walle-screen` prints `unplugged` | plug the projector in and switch it on; `cat /sys/class/drm/card*-HDMI-A-*/status` must print `connected` once |
| the projector stays dark although it is plugged in | run `journalctl -u walle-screen-kiosk -n 30` and give the lines to the developers. Leave the browser's sandbox on: it keeps a broken web page away from the rest of the box |
| "The films do not answer." | the film server is down or its address is wrong; the face stays until it answers again |
| a card "That program may not take the screen." | the unit was added to `SCREEN_RUN_UNITS` after the last start; run `sudo systemctl restart walle-screen` |
| "the user walle-screen can read no picture" | make the photo folder and its pictures readable for that user |
| "sends the browser on to ... which it may not find" | add the named host to `SCREEN_HOSTS` and restart |
| "the smoke alarm is on the screen" | say "walle, show your face" when the danger is over; then switch |
| "may not be written" | the user is not in the group `walle-screen`; run the install again with that user in `SCREEN_USERS` |

The developers' page is [developer/screen.md](../developer/screen.md).
