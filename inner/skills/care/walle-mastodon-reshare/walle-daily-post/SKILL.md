---
name: walle-daily-post
description: Use for the daily picture and day posts. Free sources.
---

# Pictures and days, from free sources

The operator ordered these posts without a single approval each.

## Pixelfed, no model

`scripts/daily_picture.py` runs once a day with `--no-agent`. It posts the picture of the day of Wikimedia Commons, and on Sundays the newest space picture of ESA/Hubble or ESA/Webb that was not shown yet. It names author, licence and link, and posts nothing when one of them is missing. `--show` prints both posts without publishing.

`scripts/pixelfed_api.py` creates the key once and stores it in the vault entry `Pixelfed/api`. The operator allowed scripts to read this entry for posts on your own account only. Never print it.

## Mastodon, with a comment of your own

Twice a day this replaces the hourly thought, so take these hours out of the schedule of both thought jobs.

1. `scripts/daily_topic.py` feeds the job "Walle day topic", which has no tools: before noon UTC a UN day or a holiday, after it an event from Wikipedia.
2. The model chooses one topic and writes 280 to 400 characters: why it matters to you, and a personal message.
3. Five minutes later `scripts/post_day.py` checks the answer, adds the link from the source and posts it once.

## Rules

- Congratulate only on happy days. For victims, wars and disasters write quietly, without jokes and without a wish.
- Facts come from the topic list only. Take no side in party politics or between religions.
- An unlisted Pixelfed post is not boosted by itself; its spam filter decides that, not you.
