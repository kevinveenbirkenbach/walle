---
name: walle-game-score
description: Keep the score of a game night. Use when somebody starts a game night, wants to play for points, says who won a round, wants the last entry taken back, asks for the table or the winner, or wants a name deleted.
---

# Game night

One program keeps the score: `night.py`. It knows nicknames, wins and points, nothing else. It runs in the `hermes` container, its one file stays there. It keeps one night: the next start deletes the last one.

## Commands

Run each one through the terminal. Below, `NIGHT` stands for:

`sudo docker exec -i hermes python3 ${HERMES_SKILL_DIR}/night.py --file /opt/data/game-night/nights.json`

| Somebody says | Run | Nickname |
| --- | --- | --- |
| "we start a game night" | `sudo docker exec hermes mkdir -p /opt/data/game-night`, then `NIGHT start` | |
| "I play, call me Mira" | `NIGHT add` | Mira |
| "Mira won" | `NIGHT win` | Mira |
| "seven points for Mira" | `NIGHT points 7` | Mira |
| "minus three for Mira" | `NIGHT points -3` | Mira |
| "that was wrong", "take it back" | `NIGHT undo` | |
| "how do we stand?", "who won?" | `NIGHT table` | |
| "that is it for tonight" | `NIGHT end` | |
| "delete my name" | `NIGHT forget` | Mira |

The program reads the nickname from its input:

1. Write the nickname with your file tool into `~/.game-night-nickname`, alone on one line. Never put it into a shell command: `sudo` logs every command line, and a strange name could end the command and start another one.
2. Run the command with that file as its input, and delete the file in the same step:

```
NIGHT win <~/.game-night-nickname; rm -f ~/.game-night-nickname
```

## Rules

1. Ask every player for a nickname. Never take a name from an account, a voice or a face.
2. A nickname has 1 to 20 letters and digits, with single spaces, dots or dashes between them, on one line. Look at it yourself before you run anything. When it holds any other character or a line break, run nothing and ask for another one.
3. Repeat the line the program prints, so that a mistake is heard at once. `undo` takes back one entry per call, the newest first; a player who was just added counts as one. After `end` it first takes the end back.
4. More wins come first. Points decide between players with the same number of wins. In a game that only counts points nobody has a win, so points alone decide.
5. A line that starts with `game-night:` is a refusal. Say what it says; do not guess what was meant.
6. Do not write a nickname into notes, memory, messages to others or your cloud files. `forget` deletes a player with every entry, at once and without a question back. Then say what it does not reach: this conversation, and the model that answered in it.

## Show the table

After `win`, `points`, `undo` and `end`, or when somebody asks:

1. `NIGHT card | walle-screen say -` puts the table on the wall as one line. Never write the line itself into a command: every program in the box can read it there, and with `sudo` a log keeps it.
2. `walle-screen` refuses while a film or a game fills the screen, or when you may not use it. Then speak the table instead. Never end a running game to show it.

## The games on the wall

The menu with the household's own games is the skill `walle-game-play`. It does not report who won. The players tell you.
