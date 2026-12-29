<p align="center">
  <img src="docs/look/waving.png" alt="walle, a small friendly robot, waving hello" width="280">
</p>

<h1 align="center">walle</h1>

<p align="center"><b>Your own AI helper in a small box on your desk.</b><br>
It runs on your hardware, inside a locked box, and only touches what you allow.</p>

<p align="center">
  <a href="docs/guide/setup.md">🛠️ Build one</a> ·
  <a href="docs/guide/troubleshooting.md">🩺 Help</a> ·
  <a href="#%E2%80%8D-for-developers">👩‍💻 Developers</a>
</p>

---

## 👋 What is walle?

walle is a chatbot that lives at your home instead of in someone else's data centre.
You write to it, it answers, and it can help with small tasks: answer questions,
look things up, keep notes, or watch a camera or sensor you connect.
It can even send the toy robot Cozmo across the table with a message ([Cozmo](docs/household/cozmo.md)).

- 🔒 **Private**: the disk is encrypted. A thief who takes the box gets nothing.
- 💿 **One home for films, music, games and photos**, if you add a big disk ([the big disk](docs/household/disk.md)).
- 🧱 **Sealed off**: the AI lives in a closed box inside the Pi and cannot reach the rest of it.
- 🕶️ **Discreet**, if you want: the pages walle opens do not see your home address ([VPN](docs/household/vpn.md)).
- 🛑 **Rules and limits**: [this page](docs/guide/what-walle-may-do.md) says what walle may do on its own, and who can stop it.
- 🔒 **Your data**: [Privacy](docs/guide/privacy.md) says what walle sees, what it keeps and how you get it deleted.
- 🔑 **Yours**: this repository holds **no passwords or keys**. You add your own, and they stay on your computers.
- 💡 **Handy at home**: lamps, sockets, smoke and water alarms, once you connect them ([smart home](docs/household/smart-home.md)).
- 🔄 **Easy to update**: one command keeps everything current, done by [Infinito.Nexus](https://github.com/infinito-nexus/core).
- 🪙 **His own small wallet**, if you want: walle takes donations and pays for what he needs, first with play money ([wallet](docs/guide/wallet.md)).
- 🎮 **Fun in the evening**: your own old games on the projector, played with a gamepad ([games](docs/household/tv-games.md)).

## 💬 How do I talk to walle?

Is he right, and was he allowed to do that? Find out with the [everyday tests](docs/household/everyday-tests.md). You need no technical knowledge.

| Where | What you need |
| --- | --- |
| 🌐 In your web browser | Nothing extra: walle brings its own chat page. |
| 📱 On your phone, in Matrix | A Matrix account for the bot ([extras](docs/guide/extras.md)). |
| ✈️ On your phone, in Telegram | A Telegram bot ([extras](docs/guide/extras.md)). |
| 🎙️ Aloud, in the room | A microphone, a speaker, and a light or a screen ([voice](docs/household/voice.md)). |

What he does for you at home, from the shopping list to guest mode: [Daily life with walle](docs/household/daily-life.md).

## ⚙️ How does walle work?

```mermaid
flowchart LR
    you["🙂 You<br>browser or phone"] -- browser --> pi["📦 Raspberry Pi 5<br>encrypted disk"]
    you -- chat app --> chat["💬 Chat server<br>Matrix or Telegram"]
    chat --> pi
    subgraph pi_box [" "]
        pi --> box["🧱 Sealed box<br>Hermes agent"]
    end
    box --> ai["🧠 AI provider<br>your own API key"]
    ai --> box
    box --> you
```

1. You write a message in the browser or the chat app.
2. The message reaches the Raspberry Pi on your desk: from the browser directly, from a chat app through its chat server.
   Telegram's servers can read every message you send to the bot; for private matters use the browser or Matrix.
3. Inside the Pi, the AI agent [Hermes](https://hermes-agent.nousresearch.com/) reads it in its sealed box.
4. Hermes asks the AI provider you chose (for example OpenAI or Anthropic) with **your** key.
5. The answer comes back to you. With a projector you also see walle's face, and films, games and photos ([the screen](docs/household/screen.md)).

> [!IMPORTANT]
> Everything you write in the chat goes to the AI provider you chose. Anthropic, OpenAI
> and OpenRouter process it in the USA, outside the EU. Use a separate account with a
> spending limit, so a mistake can never cost you much.

## 🛠️ Build your own

You need a Raspberry Pi 5, an SSD, a Linux computer and about two hours.
The guide walks you through every step, one command at a time.

| Step | Guide |
| --- | --- |
| 1️⃣ Shopping list and the big picture | [Build your own walle](docs/guide/setup.md) |
| 2️⃣ Words you will meet on the way | [Glossary](docs/guide/glossary.md) |
| 3️⃣ Chat on your phone, GitHub, KeePass, more AI models | [Optional extras](docs/guide/extras.md) |
| 🌱 Let him learn new skills by himself | [How walle grows](docs/guide/growing.md) |
| 🎬 Let your laptop make his films | [Films from the laptop](docs/guide/films.md) |
| 🌡️ Let him look after his own computer | [Selfcare](docs/household/selfcare.md) |
| 👀 A second AI reads his repairs before others get them | [The second pair of eyes](docs/guide/growing/second-reader.md) |
| 🩺 Something does not work | [If something goes wrong](docs/guide/troubleshooting.md) |
| 💾 A copy of walle every night | [Copies of walle](docs/household/backup.md) |
| 🔁 What walle gives back to others, and the switch that stops it | [What walle sends back](docs/guide/growing/upstream.md) |
| 🔎 What he keeps about you | [What stays, and for how long](docs/guide/your-data.md) |
| 🚨 A password or key leaked | [Revoking credentials](docs/guide/revoking.md) |
| 🧯 The Pi is broken or gone | [The Pi is broken](docs/household/pi-is-broken.md) |

## 👩‍💻 For developers

| Topic | Page |
| --- | --- |
| Layers, SSH tunnel, when a deploy is green | [Connection](docs/developer/connection.md) |
| How the pieces fit together | [Architecture](docs/developer/architecture.md) |
| The second box with Home Assistant, what walle may switch | [Smart home](docs/developer/smart-home.md) |
| Settings files, `access.yml`, placeholders, upcoming options | [Configuration](docs/developer/configuration.md) |
| What the projector shows and how fast it reacts | [Screen](docs/developer/screen.md) |
| Inventories and vault | [Inventories](docs/developer/inventories.md) |
| Matrix and Telegram channels | [Channels](docs/developer/channels.md) |
| How he hears and speaks | [Voice](docs/developer/voice.md) |
| Checks every change passes | [Quality](docs/developer/quality.md) |
| How he feels heat and who notices when he is silent | [Selfcare](docs/developer/selfcare.md) |
| How his own changes go live, and who checks them | [Growing](scripts/pi/grow/README.md) |
| Periodic cleanup of the agent host | [Housekeeping](docs/developer/housekeeping.md) |
| How the copies are made, tested and brought back | [Backup](docs/developer/backup.md) |
| How his changes go back to the original | [Upstream](inner/skills/care/walle-skill-grow/walle-upstream-send/README.md) |
| Avatar, images and 3D model | [Look](docs/look/README.md) |
| Toy robot Cozmo: service, limits, drive page, tests | [Cozmo](scripts/agent/cozmo/README.md) |
| walle's own board: body, camera, beamer, limits | [Whiteboard](docs/whiteboard/README.md) |

## 🙏 Thanks

- [cozmonaute](https://github.com/ssavrim/cozmonaute) (MIT) steers a Cozmo in a browser too. We read it for ideas before we wrote our own drive page; no code of it is in here.
- [pycozmo](https://github.com/Kurtisone/pycozmo) (MIT) speaks the language of the robot.

## 📄 License

[MIT](LICENSE)
