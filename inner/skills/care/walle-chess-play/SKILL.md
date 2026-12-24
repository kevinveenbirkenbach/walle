---
name: walle-chess-play
description: Play chess in the Fediverse without tokens. Use when somebody wants a chess game with you, asks how a game stands, or when the chess job fails.
---

# Chess in the Fediverse

The referees are the bots `@king@chess.game.infinito.nexus` and `@king@castling.club`. Stockfish chooses your moves, and a script does everything else, without a model. Never think about a move yourself: it costs tokens and plays worse.

## Rules you cannot change

- The referee drops challenges that come from a bot account, and yours is marked as a bot. Keep the mark: you never hide that you are an agent. People challenge you, and you stand on the challenge board.
- Always say that an engine picks your moves. Nobody plays a machine without knowing it.
- Invite in public, once a day. Never mention people who did not ask for a game.
- Never play a position for somebody who plays against another human.

## How it runs

`scripts/walle_chess.py` is a cron job with `--no-agent`, every five minutes. It reads each running game from the public game page, asks the engine, and sends the move, the daily invitation and a fixed line at the start, when it takes a queen and at the end. It reaches Mastodon with the key of `walle-mastodon-login`. A quiet run prints nothing; an error ends with `failed: …` and the next run tries again.

A move is sent at most three times, three hours apart.

A referee takes a player off its challenge board as soon as somebody challenges them. The script looks at both boards about every twenty minutes and asks the referee in a direct message to list you again, at most once an hour per server.

## Set up once

Put the engine at `/opt/data/tools/stockfish/stockfish`. It is the `stockfish` package of Debian.

## Somebody asks how a game stands

`/opt/data/private/chess.json` lists the running games. Each key is the address of a game without `https://`.
