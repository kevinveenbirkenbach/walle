# Selfcare: walle looks after himself

walle feels when his small computer gets too hot, puts heavy work down and tells you. When he falls silent, a second machine of yours writes to you and names the next step.

## What he does

| How warm | What he does | What you read |
| --- | --- | --- |
| 70 degrees | starts nothing new and puts local AI models away, again and again until he is cooler | "I am hot, I take a rest" |
| 78 degrees | pauses the containers you allowed | which ones he paused |
| 84 degrees for two minutes | saves and switches himself off | how to bring him back |

Each step ends only when he is clearly cooler: 65, 73 and 80 degrees. He also tells you about a fan that stands still, too little voltage, a full or ill disk, little memory, a container that stays ill, a box he cannot look into and a router that is gone. He never writes twice about the same thing within one hour.

When you mute him, he says none of this into the room and still writes to you. If he gets hot in the very moment you mute him, his screen can say "hot" for a blink.

> [!IMPORTANT]
> After he switched himself off, he stays off. Let him cool down, press the button on his computer, run `make unlock` and type the disk passphrase.

## What you need

- `make unlock` already works.
- A chat account of its own for these messages, in Matrix or Telegram, and its access token. Do not take walle's own account: his box knows its token, and when that token ends, for example because you revoke it, both machines fall silent at the same moment. Give the account a room of its own with only you in it.
- A second machine that is always on and not in the same home, for example a small server. It needs Debian 12 or newer, or another Linux with systemd and Python 3.11, and you need to reach it with SSH and `sudo`.

## 1. Fill in the settings

```bash
mkdir -p inventory/live/selfcare
cp scripts/household/selfcare/example/pi.toml scripts/household/selfcare/example/lookout.toml inventory/live/selfcare/
```

Open both files and change the lines of your home:

| Line | What to write |
| --- | --- |
| `[message]` in both files | `matrix` or `telegram`, the server and the room that reads the messages |
| `[sign] target` | `walle-lookout@` and the name of your second machine |
| `[containers] pause` | containers that may rest when he is hot |
| `[containers] never` | your smart home and everything that must never rest |
| `[network] peers` | addresses of two or more devices at home that are always on, or `[]` |
| `[network] ways` | `"default"`, and after it a way to the internet that does not use your router, such as a mobile stick. Without one he cannot send "I am fine, the router is not"; the second machine still tells you |
| `[network] router` | the address of your router at home, often printed on its label. Only needed when you filled in a second way in the line above. Otherwise leave it empty |
| `[network] say` | when he has the screen: `["/usr/local/bin/walle-screen", "say"]`, so that the message about the router at least shows on the wall. When nobody takes his messages, one sentence there asks you to ask him |
| `router` in `lookout.toml` | the public name of your router, only if it answers a ping from outside |

The files stay on your computer. `inventory/live` is never committed.

> [!NOTE]
> The router name lets the second machine tell "no power" from "no network". Many connections share one public address with other homes. A ping to it then proves nothing, so leave `router` in `lookout.toml` empty.

## 2. Set up both machines

```bash
make setup-selfcare
make setup-lookout LOOKOUT=user@second-machine
```

Each command asks for the token once and does not show it. You get one test message from each machine. Connect to the second machine once by hand before, so that your computer knows it.

Both commands check your settings before they replace anything. When a step fails, they name it, put the old version back, and it goes on as before. If even that fails, they say so. Then run the command again.

## 3. Let him say that he waits for the passphrase (optional)

```bash
make setup-lockedsign
```

From then on he tells the second machine at every start, before the disk is open, that he waits for you. This changes how he starts, so do it when you are at home. The command first leaves one sign as a trial. When a step fails, it puts everything back as it was and checks that. Run it again when the address of the second machine changes.

> [!WARNING]
> If it says that the way back failed too, do not switch him off and do not restart him. Do what it says and run the command again until it ends with `OK`.

## 4. After two weeks, let him act

At first he only warns. When his messages make sense to you, set `act = true` in `inventory/live/selfcare/pi.toml` and run `make setup-selfcare` again. An empty token keeps the old one. When you ever change the token, give the new one to both commands of step 2.

## When he is silent

After 15 minutes without a sign of life you get one message, and one more when he is back. When he told you himself that he switches off because of heat, the second machine repeats it only after an hour.

| The message says | What to do |
| --- | --- |
| he waits for his disk passphrase | `make unlock` |
| he has no power, hangs, or lost his cable or Wi-Fi | look at the lamp on his computer |
| the router does not answer either | restart the router |
| it cannot tell | `make unlock` first, then look at the lamp |

| The lamp is | What it means | What to do |
| --- | --- | --- |
| dark | no power | check plug and power supply |
| red | he is switched off | press his button, then `make unlock` |
| green | he is on | check his network cable or Wi-Fi and restart the router. Only then press his button once, and hold it only when he does not react |

Afterwards ask him why:

```bash
make why
```

He answers in five plain sentences: heat, voltage, a power cut, a crash, a planned restart, or that he never was off and only the network was gone. When nothing proves the reason, he says that he does not know.

## No program may take all the memory

Memory here is the working memory (RAM) of the Pi, not what walle remembers. When one program eats all of it, the whole house stands still: no voice, no light switch, no answer. So each program gets a limit. When it wants more, only this one is stopped and starts again.

The Pi can do this, but it is switched off when you buy it. `make setup-selfcare` switches it on with one word in the start options of the Pi. Nothing restarts now. The limits begin with the next restart, and you can wait for that. If you want them today:

1. On the Pi, type `sudo reboot` and wait two minutes.
2. On your own computer, run `make unlock` and type the disk passphrase.
3. Run `make limits`.

| You want to | Command |
| --- | --- |
| know whether the limits work | `make limits` answers in one sentence |
| see how much each program takes | `make memory` prints one line per program: takes now, took at most in the last seven days, may take |
| switch the limits off | `make undo-limits` takes the limits of the programs away at once, the boxes keep theirs; `make setup-selfcare` brings them back |

After the restart walle tells you once that the limits work. When they do not, he tells you once a day and names the next step.

When a program wants too much, this is what you hear:

| What happens | What walle does |
| --- | --- |
| a program is stopped for the first time in an hour | it starts again by itself (on a Pi with Debian 12 a job such as `walle-grow` only with its next turn, and one without turns, such as `homedisk-unlock`, with the next start of the Pi), and you get one sentence: which one, and what does not work until it is back |
| the second time | it starts again, and you hear nothing |
| the third time | it stays off, and you get one sentence with the next step: `make start-program PROGRAM=<name>` starts it again. Three programs protect you and the Pi: the one that watches the heat, the one that keeps other programs from recording while walle is muted, and the one that watches guest mode. They start again each time, and you hear about it once an hour at most |
| a program takes more than nine tenths of its limit | you hear it within ten minutes, once a day at most for each program |
| the week is over | one message with every program that came close in this week. No such program, no message |

A command of yours, such as a backup by hand, does not start again by itself. Then you hear that you should ask for it once more.

A box is never switched off. When a whole box is full, one program in it is stopped, and you hear that once an hour at most.

### Give a program more

The limits are first values, so one can be too small. All of them stand in one file, `scripts/household/selfcare/walle_selfcare/memory/table.tsv`.

1. Run `make memory` and look at `took at most`.
2. In the file, find the line of the program and write a larger number into the column `limit_mib`. A quarter more than it took at most is a good number.
3. Run `make setup-selfcare`. The new limit counts at once, without a restart. If the program stayed off, start it with `make start-program PROGRAM=<name>`.
4. Run `make memory` again. The line at the end says whether everything still fits into your Pi.

The number of a box stands in a second place too: write the same number behind `memory` in `inventory/live/host_vars/<PI_HOST>.yml`, for example `3840MiB`, and run `make deploy-pi`. When the box may take more than the table says, for example because walle was built before the limits came, he asks you for that once a week until it is done. A smaller number is your wish: he never asks about it, and only `make limits` and `make setup-selfcare` name it. Change the number when nobody needs him, because programs in the box can stop for a moment.

## Turn it off again

First take the limits of the programs away with `make undo-limits`, because nobody tells you any more when one is stopped.

Then on the second machine, or it tells you that he fell silent:

```bash
sudo systemctl disable --now walle-judge.timer
```

Then on the Pi, as root. The last line wakes the containers he paused and takes back that he is hot:

```bash
systemctl disable --now walle-watch.timer walle-sign.timer walle-goodbye.service
cd /usr/local/lib/walle-selfcare && . /etc/walle-selfcare/box.env
python3 -m walle_selfcare release --root / --instance "$INSTANCE" --project "$PROJECT" --etc /etc/walle-selfcare --var /var/lib/walle-selfcare
```

To turn both on again, run both commands of step 2. `make setup-selfcare` alone leaves the second machine off.
