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
| a large sign with a crossed camera and microphone | guest mode: nobody may use camera or microphone. When one of them does not close, walle tells the household in the chat |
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

"walle, press enter" makes him press that key on the film page or the games page: `walle-screen press enter`.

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
| `SCREEN_CEC_DEVICE` | the wire he uses to switch the projector off: `/dev/cec0` for the first HDMI plug, `/dev/cec1` for the second one; `none` when the projector does not listen to it |

Then run `sudo systemctl restart walle-screen`. The face shows within ten seconds. Do this after every change of the file. The restart ends a film or a game that is running.

> [!IMPORTANT]
> The browser can find only the hosts you name. A film page that loads its pictures or its sign-in from another host stays partly empty until that host is in `SCREEN_HOSTS`. When the address sends the browser on to such a host at once, `walle-screen show films` is refused and names the host to add.

> [!IMPORTANT]
> An address that starts with `https://` needs a certificate that every browser trusts. A certificate you made yourself is not enough: the browser would show its warning page. Inside your home an address with `http://` works too.

## 3. When the Pi has a desktop of its own

A Pi with a desktop, for example GNOME, shows it on the projector. Only one of the two can have the projector. Run this once on your control computer, and save your work on the Pi first, because its windows close:

```bash
make desktop-off
```

Now walle has the projector, also after every start of the Pi. When you want the desktop for an evening:

```bash
make desktop-on
```

`make desktop-off` or a restart of the Pi gives the projector back to walle. He cannot run these two commands himself: his box does not reach the Pi around it. To give the projector back to the desktop for good, run `sudo systemctl set-default graphical.target` on the Pi.

## 4. Films: the phone picks, the projector plays

1. Say "walle, show a film". The projector opens your film server.
2. Sign the projector in, once. The film page offers a short code for that (Jellyfin calls it Quick Connect). Read the code from the projector and confirm it in the film app on your phone. When the page needs a button pressed first, tell walle, for example "press down and enter". He runs `walle-screen press down enter`.
3. Pick a film in the app on your phone and choose "play on" with the projector as the device. The film starts on the projector. Pause, sound and the next film work from the phone too.

When you ask walle for a film by name, he uses the same "play on another device" interface of the film server.

> [!IMPORTANT]
> walle can press nine keys on the film page: tab, back, enter, up, down, left, right, escape and space. He cannot type a letter. So he never types a password on the projector, and nobody should read one out to him. No keyboard and no remote control goes into his box.

The sign-in is kept in the browser's own folder, which only the user `walle-screen` can read. Write the film address without a user name, a password or a key in it; the settings refuse such an address. The address is no secret place: other programs in his box can see it.

## Photos

Put `.jpg`, `.png` or `.webp` files directly into the photo folder. Each one shows for 20 seconds, the oldest first, always whole, with its date in a corner. Folders inside the folder are not shown. Links to pictures elsewhere are not shown either, so copy the pictures in. The user `walle-screen` must be able to read them. A file above 64 megabytes is left out.

In guest mode the photos give way to his face with the guest sign, and they come back when the guests have left, which is when he is idle, listens or is muted again. When you ask for the photos while guests are there, he shows them for this visit, with the guest sign above the picture.

## Switching the projector itself off

`off` shows a black picture. It also sends the projector to standby when the projector understands HDMI-CEC and the box has the device `/dev/cec0` or `/dev/cec1`. `access.yml` passes both into the box. They arrive with the next deploy from the host. Run `ls /dev/cec*` on the Pi itself first: when it shows nothing, take the two entries out of `access.yml` again, and `off` only blackens the picture.

Every wish you say wakes the projector again, also when you switched it off with its own remote control. So does a warning of smoke, water or fire. When you had said "screen off" before, he goes back to off two minutes after the last warning. A yellow card alone wakes nobody. When you switch the projector on by hand after "screen off", for example for a laptop, he leaves it on.

## When it does not work

| What you see | What to do |
| --- | --- |
| the projector shows the desktop of the Pi | run `make desktop-off` on your control computer, see step 3 |
| `walle-screen` prints `unplugged` | plug the projector in and switch it on; `cat /sys/class/drm/card*-HDMI-A-*/status` must print `connected` once |
| the projector stays dark although it is plugged in | run `journalctl -u walle-screen-kiosk -n 30` and give the lines to the developers. Leave the browser's sandbox on: it keeps a broken web page away from the rest of the box |
| "The films do not answer." | the film server is down, its address is wrong, or its certificate is one you made yourself; the face stays until it answers again |
| "screen off" makes the picture black, but the projector stays on | write the other device into `SCREEN_CEC_DEVICE`, `/dev/cec1` instead of `/dev/cec0`, and restart |
| a card "That program may not take the screen." | the unit was added to `SCREEN_RUN_UNITS` after the last start; run `sudo systemctl restart walle-screen` |
| "the user walle-screen can read no picture" | make the photo folder and its pictures readable for that user |
| "sends the browser on to ... which it may not find" | add the named host to `SCREEN_HOSTS` and restart |
| "the smoke alarm is on the screen" | say "walle, show your face" when the danger is over; then switch |
| "another command changed the screen" | two wishes came at once and the later one stays; ask again when you still want the first |
| "is no plain web address" | the address in the settings holds a user name, a password, a question mark, a hash sign, a semicolon or a percent sign, or no host; write the plain address of the page |
| "holds an entry that is no host name" | `SCREEN_HOSTS` takes host names only, such as `login.example`; never a whole address |
| "guest mode is on and ... names no usable start" | the photos stay away until guest mode ends |
| "may not be written" | the user is not in the group `walle-screen`; run the install again with that user in `SCREEN_USERS` |

The developers' page is [developer/screen.md](../developer/screen.md).
