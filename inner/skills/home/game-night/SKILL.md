---
name: game-night
description: Keep the score of a game night. Use when somebody starts a game night, wants to play for points, says who won a round, wants the last entry taken back, asks for the table or the winner, or wants a name deleted.
---

# Game night

One program keeps the score: `night.py`. It knows nicknames, wins and points, nothing else. It runs in the `hermes` container, its one file stays there.

## Commands

Run each one through the terminal. Below, `NIGHT` stands for:

`sudo docker exec hermes python3 ${HERMES_SKILL_DIR}/night.py --file /opt/data/game-night/nights.json`

| Somebody says | Run |
| --- | --- |
| "we start a game night" | `sudo docker exec hermes mkdir -p /opt/data/game-night`, then `NIGHT start` |
| "I play, call me Mira" | `NIGHT add 'Mira'` |
| "Mira won" | `NIGHT win 'Mira'` |
| "seven points for Mira" | `NIGHT points 'Mira' 7` |
| "minus three for Mira" | `NIGHT points 'Mira' -3` |
| "that was wrong", "take it back" | `NIGHT undo` |
| "how do we stand?" | `NIGHT table` |
| "that is it for tonight" | `NIGHT end` |
| "delete my name" | `NIGHT forget 'Mira'` |

## Rules

1. Ask every player for a nickname. Never take a name from an account, a voice or a face.
2. A nickname has 1 to 20 letters and digits, with single spaces, dots or dashes between them. Put it in single quotes. The program refuses anything else; ask for another one then.
3. Repeat the line the program prints, so that a mistake is heard at once. `undo` takes back one entry per call, the newest first.
4. More wins come first. Points decide between players with the same number of wins. In a game that only counts points nobody has a win, so points alone decide.
5. A line that starts with `game-night:` is a refusal. Say what it says; do not guess what was meant.
6. Names stay in this box. Do not write them into chats, notes, memory or your cloud files. `forget` deletes a player from tonight and from every past night, at once and without a question back.

## Show the table

After `win`, `points`, `undo` and `end`, or when somebody asks:

1. `CARD="$(NIGHT card)"` prints the table as one line of at most 120 characters. Take it before `end`; after `end` no night is on.
2. `walle-screen say "$CARD"` puts it on the wall.
3. `walle-screen` refuses while a film or a game fills the screen. Then speak the table instead. Never end a running game to show it.

## The games on the wall

The menu with the household's own games is the skill `tv-games`. It does not report who won. The players tell you.
