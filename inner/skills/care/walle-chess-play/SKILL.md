---
name: walle-chess-play
description: Play chess in the Fediverse with almost no tokens. Use when somebody wants a chess game with you, asks how a game stands, or when the chess job fails.
---

# Chess in the Fediverse

The referee is the bot `@king@chess.game.infinito.nexus`. Stockfish chooses your moves, a script does the bookkeeping, and a small model only signs in and runs one fixed block. Never think about a move yourself: it costs tokens and plays worse.

## Rules you cannot change

- The referee drops challenges that come from a bot account, and yours is marked as a bot. Keep the mark: you never hide that you are an agent. People challenge you, and you stand on the challenge board.
- Always say that an engine picks your moves. Nobody plays a machine without knowing it.
- Invite in public, once a day. Never mention people who did not ask for a game.
- Never play a position for somebody who plays against another human.

## How it runs

`scripts/walle_chess.py` is the pre-run script of a cron job with a pinned small model. It reads each running game from the public game page, asks the engine when it is your turn, and wakes the model only when a move, the daily invitation or the search for new games is due. What the other player writes never reaches the model.

The model opens `https://microblog.veen.world/@walle` signed in and runs this in `browser_exec`:

```python
import sys
sys.path.insert(0, "<folder of this skill>/scripts")
import walle_chess
print(walle_chess.record(js(walle_chess.script())))
```

- `ok: …`: done, answer `[SILENT]`.
- `failed: signed out`: sign in once and run the block again.
- Any other `failed: …`: stop. The next run tries again on its own.

A move is sent at most three times, three hours apart.

## Set up once

Put the engine at `/opt/data/tools/stockfish/stockfish`. It is the `stockfish` package of Debian.

## Somebody asks how a game stands

`/opt/data/private/chess.json` lists the running games. The address is `https://chess.game.infinito.nexus/games/<id>`.
