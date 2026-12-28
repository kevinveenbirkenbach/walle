---
name: walle-compaction-tune
description: Check once a day without a model how your chats were compacted, and move the limit by one small step when it does not fit. Use when somebody asks why you compact so often or forget so early, what became of the limit, or when you set up, read or replace the daily job.
---

# Tune the compaction of your chats

A long chat is compacted when its prompt reaches `compression.threshold_tokens`. A low limit compacts often and loses details, a high one costs more tokens in each call. Once a day a program without a model reads `agent.log`, measures how the limit worked and moves it by one step at most. It reads times, chat IDs and numbers, keeps only the times and numbers, and stays silent when nothing changes.

## Set up once

1. Save this as `/opt/data/scripts/walle-compaction-tune.sh`, the only folder Hermes starts job scripts from:

   ```sh
   exec python3 -B /opt/data/skills/charter/care/walle-health-check/walle-compaction-tune/scripts/compaction_tune.py run
   ```

2. Create one cron job without an agent: `40 4 * * *` in the zone `UTC`, script `walle-compaction-tune.sh`, `--no-agent`, delivered to the private chat of the operator.

Paths, bounds and messages stand in `settings.toml` beside this page.

## Replace the interim job

An older job runs the single file `compaction-tune.py`. Two jobs would work against each other, so never let both run.

1. Wait until this skill is in your box, then look with `show`, as below.
2. Write the script of step 1 above and point the old job to it: `hermes cron edit <job> --script walle-compaction-tune.sh`. Schedule and destination stay.
3. Check with `hermes cron list` that only one job is left and that it runs without an agent.
4. This program starts from the limit that is set and keeps its own state. Leave the old file and `/opt/data/compaction` until the operator says that they may go.

## Look without a change

```sh
sudo docker exec --user hermes hermes python3 -B /opt/data/skills/charter/care/walle-health-check/walle-compaction-tune/scripts/compaction_tune.py show
```

## Read the history

`/opt/data/private/compaction-tune/history.jsonl` holds one line for each check:

| Key | Meaning |
|---|---|
| `limit`, `new` | Limit before and after the check. |
| `why` | `too few cases`, `too often`, `room to spare`, `fits` or `outside the bounds`. An addition with `but` says why a step was left out. |
| `cases` | Compactions that this limit caused since its last change. |
| `floor` | Median size of the prompt right after them, `null` with too few cases. |
| `runway` | Median number of calls between two compactions. |
| `stuck`, `seen` | How many of the newest compactions of any cause had no effect. |
| `unread` | Records of the log that the program did not understand. More than 0 after an update of Hermes means that the format has changed: mend `log_reader.py`. |

## How it decides

- Only compactions that the limit caused count. Hermes compacts by other rules, too: the gateway tidies up before a turn, and a model with a small window has a lower limit of its own. No step changes those.
- It goes up when fewer than 15 calls lie between two compactions, or when more than 60 % of the limit is still filled right after one. It goes down when more than 80 calls lie between them and the lower limit would not be too full.
- It does not swing: for 30 days it never goes down to a limit that was too low.
- A limit you or the operator set by hand is the new base. Beyond the bounds it stays as it is, and the program only says so once.
- A new container loses the limit, and the program sets it again. When you set the limit of the template by hand on the day of such a start, the program takes it for lost; set it once more after the next check.
- To have no limit at all, pause the job first, else it sets the limit again.

## When compactions have no effect

The message says that the chat was too large again at once. A higher limit does not mend that. Look in the log for what fills these chats: a large file, many tools, or a compaction that failed. You hear of it again only after it was gone for a while.

Never copy lines of the log into a pull request, an issue or a chat with others.
