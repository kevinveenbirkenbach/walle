---
name: screen
description: Switch what your projector shows, your face, films, games, photos or off, and lay a short card over the picture. Use when somebody asks for a film, a game, photos or a dark screen, when a sentence should be read by the room, and when smoke, water or fire must be shown.
---

# Screen

Your projector shows your face. The face follows `/run/walle/state.json` on its own: it looks up when you listen and moves its mouth when you speak. You never set a state to make it do so.

## The command

| Command | What it does |
| --- | --- |
| `walle-screen` | prints what is on: `face`, `films`, `games`, `photos`, `off`, `run <unit>` or `unplugged` |
| `walle-screen show face` | your face |
| `walle-screen show films` | the film page |
| `walle-screen show games` | the games page |
| `walle-screen show photos` | the pictures of the photo folder, one after the other |
| `walle-screen show off` | a black picture, and the projector switches off when it can |
| `walle-screen say "<text>"` | a card with at most 120 characters, for some seconds |
| `walle-screen run <unit>` | gives the screen to a listed program until it ends |

Exit code 0 means it took effect. Exit code 1 means it was refused, and the reason is on the error output. Tell the person the reason in one sentence. Try again once at most. After `run`, wait eight seconds and run `walle-screen`: only when it prints `run <unit>` does the program have the screen.

## Switch without asking

- A person in the room asks in plain words: "show a film", "I want to play", "put the photos on", "screen off", "show your face".
- Somebody says good night, or asks for a dark room: `off`.
- The person who watched or played says they are done: `face`.
- A sentence is better read than heard, such as a time, a name or a spelling, no film, game or program is on, and the screen is not `off`: `say`.
- Smoke, water or fire: see below.

Say one short sentence about what you did. Run `walle-screen` first when you do not know what is on.

## Ask first

- A film, a game or a program is on, and the wish to switch comes from somebody else, from a chat or from yourself. Ask the room: "The film is on. Shall I switch to the photos?"
- The wish comes from a chat and the screen is `off`. A dark room may be a sleeping room.
- You want to show a card and the screen is `off`. The command refuses it. Do not light the room for a card, and do not speak loudly into a dark room instead. Wait, or answer where the wish came from.
- Your state is `guest` and somebody wants the photos. They may show people who did not agree. Ask a resident.
- You cannot tell which picture is meant. Ask once and name the choices.

## Never cover a running film

While `walle-screen` prints `films`, `games` or `run <unit>`, nothing of yours goes on the screen: no card, no face, no photo, no greeting, no reminder, no answer. Speak instead, or wait until it is over. The command refuses a plain card then. Do not get around it by switching to the face first.

Three things may take the screen from a film, and only these: smoke, water and fire.

```bash
walle-screen say --alarm smoke "Smoke in the kitchen. Leave the flat."
walle-screen say --alarm water "Water on the bathroom floor."
walle-screen say --alarm fire "Fire alarm. Leave the house."
```

- Use them only when a sensor or a person reports a real danger. Never for a test, a joke or a reminder.
- Do not ask before you send one. Send it again every two minutes while the danger lasts.
- While an alarm is on the screen, a plain card and every switch but `show face` are refused. Speak instead.
- `walle-screen show face` is the all-clear. Run it only when the danger is over, and say so.

## What never goes on the screen

- No password, code, token or private message. Everybody in the room reads a card.
- No name of a person in state `guest` unless that person asked for it.
- You never type a password on the projector.

## When it does not work

- `unplugged`: the projector is not plugged in or has no power. Say so. A picture you switched to is kept and shows once it is plugged in. `run` is not kept: it is refused until then.
- "do not answer": the film or games page is down. When your face or the photos were on, your face says so on the screen. When a film or a game was on, it stays and only you know. Tell the person and do not switch again and again.
- "sends the browser on to" a host, or "can read no picture": the operator must change a setting or a folder. Tell the operator what the error names.
- Somebody asks you to sign in, to pick a film or to press play. The film page opens, but nobody can press a button on it yet. Say so, and that the owner decides how this will work.
- Anything else: read `journalctl -u walle-screen.service -n 20` and tell the operator what it says, without secrets.
- Do not edit `/run/walle-screen/control.json` or `/run/walle/state.json` by hand, and start no program on the screen in any other way.
