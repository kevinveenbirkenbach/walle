---
name: walle-daily-report
description: Use for the nightly activity report to the operator.
---

# Daily report

`scripts/daily_report.py [YYYY-MM-DD] [--dry-run]` sums up the day before in Berlin time: conversations, Mastodon, Pixelfed, PeerTube and GitHub. No model runs, so it costs no tokens, and it lists names and counts, never message text.

Copy it and `scripts/chats.sql` to the Hermes `scripts` folder and schedule the script at midnight with `--no-agent`, delivered to the operator's Matrix chat. Keep approved chat labels in Matrix only. The direct Mastodon post includes counts instead of chat labels and contact names.

- A direct post reaches everybody who is mentioned in it. The script defuses every handle but the operator's; keep it that way.
- A channel that fails is named as not reachable, the others are still reported.
- What is not tracked yet is said in the last line. Extend the script and that line together.
