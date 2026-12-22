# Selfcare: walle looks after himself

walle feels when his small computer gets too hot, puts heavy work down and tells you. When he falls silent, a second machine of yours writes to you and names the next step.

## What he does

| How warm | What he does | What you read |
| --- | --- | --- |
| 70 degrees | starts nothing new, puts local AI models away | "I am hot, I take a rest" |
| 78 degrees | pauses the containers you allowed | which ones he paused |
| 84 degrees for two minutes | saves and switches himself off | how to bring him back |

Each step ends only when he is clearly cooler: 65, 73 and 80 degrees. He also tells you about a fan that stands still, too little voltage, a full or ill disk, little memory, a container that stays ill and a router that is gone. He never writes twice about the same thing within one hour.

> [!IMPORTANT]
> After he switched himself off, he stays off. Let him cool down, press the button on his computer, run `make unlock` and type the disk passphrase.

## What you need

- `make unlock` already works.
- The access token of a chat account that may write to you, in Matrix or Telegram. walle's own bot account is fine.
- A second machine that is always on and not in the same home, for example a small server. It needs Debian 12 or newer, or another Linux with systemd and Python 3.11, and you need to reach it with SSH and `sudo`.

## 1. Fill in the settings

```bash
mkdir -p inventory/live/selfcare
cp scripts/selfcare/example/pi.toml scripts/selfcare/example/lookout.toml inventory/live/selfcare/
```

Open both files and change the lines of your home:

| Line | What to write |
| --- | --- |
| `[message]` in both files | `matrix` or `telegram`, the server and the room that reads the messages |
| `[sign] target` | `walle-lookout@` and the name of your second machine |
| `[containers] pause` | containers that may rest when he is hot |
| `[containers] never` | your smart home and everything that must never rest |
| `[network] peers` | addresses of one or two devices at home that are always on |
| `router` in `lookout.toml` | the public name of your router, only if it answers a ping from outside |

The files stay on your computer. `inventory/live` is never committed.

> [!NOTE]
> The router name lets the second machine tell "no power" from "no network". Many connections share one public address with other homes. A ping to it then proves nothing, so leave `router` empty.

## 2. Set up both machines

```bash
make setup-selfcare
make setup-lookout LOOKOUT=user@second-machine
```

Each command asks for the token once and does not show it. You get one test message from each machine. Connect to the second machine once by hand before, so that your computer knows it.

## 3. Let him say that he waits for the passphrase (optional)

```bash
make setup-lockedsign
```

From then on he tells the second machine at every start, before the disk is open, that he waits for you. This changes how he starts, so do it when you are at home. When a check fails, the command takes everything back. Run it again when the address of the second machine changes.

## 4. After two weeks, let him act

At first he only warns. When his messages make sense to you, set `act = true` in `inventory/live/selfcare/pi.toml` and run `make setup-selfcare` again. An empty token keeps the old one.

## When he is silent

After 15 minutes without a sign of life you get one message, and one more when he is back.

| The message says | What to do |
| --- | --- |
| he waits for his disk passphrase | `make unlock` |
| he has no power or hangs | look at the lamp on his computer, then at plug and power supply |
| the home network is gone | restart the router |
| it cannot tell | `make unlock` first, then look at the lamp |

Afterwards ask him why:

```bash
make why
```

He answers in five plain sentences: heat, voltage, a power cut, a crash, a planned restart, or that he never was off and only the network was gone. When nothing proves the reason, he says that he does not know.

## Turn it off again

On the Pi, as root:

```bash
systemctl disable --now walle-watch.timer walle-sign.timer walle-goodbye.service
```

On the second machine:

```bash
sudo systemctl disable --now walle-judge.timer
```

Run `make setup-selfcare` to turn it on again. When he paused something just before, that command also wakes it.
